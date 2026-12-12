"""Fee challan (3-copy PSID voucher) endpoints.

Two routers:
* ``router``       - the authenticated fee-challan CRUD used by the school staff UI
* ``bank_router``  - unauthenticated bank-facing endpoints (1Bill callback + the
                     optional payment simulator), registered under the same API prefix
"""

from __future__ import annotations

import logging
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.deps import require_permission
from app.crud.academic_year import get_current_academic_year
from app.crud.fee_challan import (
    cancel_challan,
    create_challan,
    generate_challans_bulk,
    get_challan_by_psid,
    get_fee_challan,
    inquiry_challan,
    linked_invoices,
    list_fee_challans,
    settle_challan,
)
from app.models.fee_challan import FeeChallan
from app.models.school import School
from app.models.student import Student
from app.models.user import User
from app.schemas.fee_challan import (
    FeeChallanBulkCreate,
    FeeChallanBulkResult,
    FeeChallanCancel,
    FeeChallanCreate,
    FeeChallanDetail,
    FeeChallanInvoiceLink,
    FeeChallanResponse,
    FeeChallanSettle,
    FeeChallanStatusResponse,
    GatewayInquiryResponse,
)
from app.services.challan_pdf import build_fee_challan
from app.services.fee_billing import record_manual_run
from app.services.gateway import GatewayError, get_gateway, get_mock_gateway
from app.services.ledger import bank_payment_details
from app.services.psid import validate_psid

router = APIRouter(prefix="/fee-challans", tags=["Fee Challans"])
bank_router = APIRouter(tags=["Fee Gateway"])

logger = logging.getLogger("fee.billing")


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def _school(db: Session, school_id: int) -> School:
    school = db.get(School, school_id)
    if not school:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="School not found")
    return school


def _decorate(db: Session, challan: FeeChallan, detail: bool = False) -> FeeChallanResponse | FeeChallanDetail:
    student = db.get(Student, challan.student_id)
    response: FeeChallanResponse = FeeChallanResponse.model_validate(challan)
    if student:
        response.student_name = f"{student.first_name} {student.last_name}"
        response.student_no = student.student_id
        response.class_name = student.school_class.name if student.school_class else None
        response.section_name = student.section.name if student.section else None
    response.invoice_count = len(challan.invoices)
    if detail:
        invoices = linked_invoices(db, challan)
        detail_response = FeeChallanDetail(**response.model_dump(), invoices=[])
        detail_response.student_name = response.student_name
        detail_response.student_no = response.student_no
        detail_response.class_name = response.class_name
        detail_response.section_name = response.section_name
        detail_response.invoice_count = len(invoices)
        detail_response.invoices = [
            FeeChallanInvoiceLink(
                invoice_id=inv.id,
                invoice_number=inv.invoice_number,
                amount=inv.amount,
                paid_amount=inv.paid_amount,
                balance=round(inv.amount - (inv.paid_amount or 0.0), 2),
                fee_head_name=inv.fee_head.name if inv.fee_head else (inv.fee_type.name if inv.fee_type else None),
                status=inv.status,
                due_date=inv.due_date,
            )
            for inv in invoices
        ]
        return detail_response
    return response


def _owned_challan(db: Session, challan_id: int, school_id: int) -> FeeChallan:
    challan = get_fee_challan(db, challan_id)
    if not challan or challan.school_id != school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Challan not found")
    return challan


# --------------------------------------------------------------------------- #
# Read
# --------------------------------------------------------------------------- #
@router.get("/", response_model=list[FeeChallanResponse])
def list_challans(
    period: str | None = None,
    student_id: int | None = None,
    status_filter: str | None = None,
    class_id: int | None = None,
    section_id: int | None = None,
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_feechallan")),
):
    rows = list_fee_challans(
        db,
        current_user.school_id,
        period=period,
        student_id=student_id,
        status=status_filter,
        class_id=class_id,
        section_id=section_id,
        skip=skip,
        limit=limit,
    )
    return [_decorate(db, c) for c in rows]


@router.get("/summary")
def challan_summary(
    period: str, db: Session = Depends(get_db), current_user: User = Depends(require_permission("view_feechallan"))
):
    rows = list_fee_challans(db, current_user.school_id, period=period, limit=10_000)
    by_status: dict[str, int] = {}
    total = collected = outstanding = 0.0
    for c in rows:
        by_status[c.status] = by_status.get(c.status, 0) + 1
        total += c.amount or 0.0
        collected += c.paid_amount or 0.0
        outstanding += c.balance
    return {
        "period": period,
        "count": len(rows),
        "by_status": by_status,
        "total_amount": round(total, 2),
        "collected": round(collected, 2),
        "outstanding": round(outstanding, 2),
    }


@router.get("/status/{psid}", response_model=FeeChallanStatusResponse)
def public_challan_status(psid: str, db: Session = Depends(get_db)):
    """Parent-facing PSID lookup - intentionally unauthenticated (used at the bank)."""
    if not validate_psid(psid):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="PSID must be exactly 15 digits")
    challan = get_challan_by_psid(db, psid)
    if not challan:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No challan found for this PSID")
    student = db.get(Student, challan.student_id)
    school = db.get(School, challan.school_id)
    return FeeChallanStatusResponse(
        psid=challan.psid,
        challan_number=challan.challan_number,
        status=challan.status,
        amount=challan.amount,
        paid_amount=challan.paid_amount,
        balance=challan.balance,
        due_date=challan.due_date,
        student_name=f"{student.first_name} {student.last_name}" if student else None,
        school_name=school.name if school else None,
        updated_at=challan.updated_at,
    )


@router.get("/{challan_id}", response_model=FeeChallanDetail)
def read_challan(
    challan_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("view_feechallan"))
):
    return _decorate(db, _owned_challan(db, challan_id, current_user.school_id), detail=True)


@router.get("/{challan_id}/pdf")
def download_challan_pdf(
    challan_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("view_feechallan"))
):
    challan = _owned_challan(db, challan_id, current_user.school_id)
    student = db.get(Student, challan.student_id)
    if not student:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Student not found")
    school = _school(db, current_user.school_id)
    academic_year = challan.academic_year
    pdf = build_fee_challan(
        school,
        student,
        challan,
        linked_invoices(db, challan),
        class_name=student.school_class.name if student.school_class else None,
        session_name=academic_year.name if academic_year else None,
        bank=bank_payment_details(db, current_user.school_id),
    )
    filename = f"challan-{challan.challan_number}-{challan.psid}.pdf"
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# --------------------------------------------------------------------------- #
# Create
# --------------------------------------------------------------------------- #
@router.post("/", response_model=FeeChallanResponse, status_code=status.HTTP_201_CREATED)
def generate_single_challan(
    data: FeeChallanCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_feechallan")),
):
    school = _school(db, current_user.school_id)
    academic_year = get_current_academic_year(db, current_user.school_id)
    if not academic_year:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No current academic year set")
    try:
        challan = create_challan(db, school, academic_year, data, created_by=current_user.id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return _decorate(db, challan)


@router.post("/generate", response_model=FeeChallanBulkResult)
def generate_bulk_challans(
    data: FeeChallanBulkCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_feechallan")),
):
    school = _school(db, current_user.school_id)
    academic_year = get_current_academic_year(db, current_user.school_id)
    if not academic_year:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No current academic year set")
    try:
        result = generate_challans_bulk(db, school, academic_year, data, created_by=current_user.id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    # Same audit trail as Generate Monthly - see fee_operations.record_manual_run.
    try:
        record_manual_run(
            db,
            school_id=current_user.school_id,
            academic_year_id=academic_year.id,
            period=data.period,
            challans_created=result.get("created", 0),
            challans_updated=result.get("updated", 0),
            challans_skipped=result.get("skipped", 0),
            message="Generate challans (vouchers only; invoices generated separately)",
        )
    except Exception:  # noqa: BLE001 - audit must not break billing
        logger.exception("could not record manual challan run")
        db.rollback()
    return FeeChallanBulkResult(**result)


# --------------------------------------------------------------------------- #
# Settlement / lifecycle
# --------------------------------------------------------------------------- #
@router.post("/{challan_id}/settle", response_model=FeeChallanResponse)
def settle_challan_endpoint(
    challan_id: int,
    data: FeeChallanSettle,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_feechallan")),
):
    challan = _owned_challan(db, challan_id, current_user.school_id)
    try:
        challan = settle_challan(db, challan, data, received_by=current_user.id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return _decorate(db, challan)


@router.post("/{challan_id}/inquiry", response_model=GatewayInquiryResponse)
def inquiry_challan_endpoint(
    challan_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_feechallan")),
):
    """Poll the bank for this PSID and settle the school DB if it reports PAID."""
    challan = _owned_challan(db, challan_id, current_user.school_id)
    try:
        challan = inquiry_challan(db, challan, received_by=current_user.id)
    except GatewayError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return GatewayInquiryResponse(
        psid=challan.psid,
        gateway_status=challan.gateway_status,
        settled=challan.status == "paid",
        status=challan.status,
        paid_amount=challan.paid_amount,
        balance=challan.balance,
        detail=None,
    )


@router.post("/{challan_id}/cancel", response_model=FeeChallanResponse)
def cancel_challan_endpoint(
    challan_id: int,
    data: FeeChallanCancel,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_feechallan")),
):
    challan = _owned_challan(db, challan_id, current_user.school_id)
    try:
        challan = cancel_challan(db, challan, data.reason, user_id=current_user.id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return _decorate(db, challan)


# --------------------------------------------------------------------------- #
# Bank-facing endpoints (no session auth; signature verified for the callback)
# --------------------------------------------------------------------------- #
@bank_router.post("/webhooks/1bill/callback")
async def onebill_callback(request: Request, db: Session = Depends(get_db)):
    body = await request.body()
    gateway = get_gateway()
    try:
        result = gateway.verify_callback(dict(request.headers), body)
    except GatewayError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    challan = get_challan_by_psid(db, result.psid)
    if not challan:
        # Acknowledge so the bank stops retrying an unknown PSID, but do not guess.
        return {"STATUS": "OK", "DETAIL": "PSID not found"}

    from app.crud.fee_challan import settle_from_gateway

    try:
        challan = settle_from_gateway(db, challan, result)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return {
        "STATUS": "OK",
        "PSID": result.psid,
        "CHALLAN": challan.challan_number,
        "RESULT": challan.status,
    }


@bank_router.post("/1bill/simulate-payment")
def simulate_payment(
    payload: dict,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_feechallan")),
):
    """Development/testing hook: pretend a customer paid this PSID at the bank.

    Only available while ``PAYMENTS_SIMULATOR=True`` (the default) - set it to
    ``false`` in production when the real ONEBILL_* credentials are in use.
    """
    if not settings.PAYMENTS_SIMULATOR:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="The payment simulator is disabled")

    psid = str(payload.get("psid") or payload.get("PSID") or "")
    if not validate_psid(psid):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="psid must be exactly 15 digits")

    challan = get_challan_by_psid(db, psid)
    if not challan or challan.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Challan not found")

    amount = payload.get("amount")
    mock = get_mock_gateway()
    mock.register_challan(psid, challan.amount)
    result = mock.simulate_payment(
        psid,
        amount=float(amount) if amount is not None else None,
        bank_ref=str(payload.get("bank_ref")) if payload.get("bank_ref") else None,
    )

    from app.crud.fee_challan import settle_from_gateway

    challan = settle_from_gateway(db, challan, result, received_by=current_user.id)
    return {
        "STATUS": "OK",
        "PSID": psid,
        "CHALLAN": challan.challan_number,
        "RESULT": challan.status,
        "PAID_AMOUNT": challan.paid_amount,
        "BALANCE": challan.balance,
    }


@bank_router.get("/1bill/health")
def gateway_health():
    return {
        "gateway": settings.PAYMENT_GATEWAY,
        "simulator": bool(settings.PAYMENTS_SIMULATOR),
        "onebill_configured": bool(settings.ONEBILL_BASE_URL),
        "today": date.today().isoformat(),
    }
