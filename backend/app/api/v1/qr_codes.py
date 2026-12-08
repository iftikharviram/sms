"""QR code endpoints.

``router``        - authenticated (school staff) QR management, mounted under /api/v1
``public_router`` - the unauthenticated page opened when a printed QR is scanned,
                    mounted at the site root so the URL is ``/s/...`` (no /api/v1).
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import HTMLResponse, Response
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_permission
from app.crud.fee_invoice import get_fee_invoice
from app.models.fee_payment import FeePayment
from app.models.qr_code import QrCode
from app.models.school import School
from app.models.student import Student
from app.models.user import User
from app.services.qr import (
    QR_TYPES,
    QrError,
    build_qr_path,
    build_qr_url,
    get_or_create_qr,
    qr_png,
    revoke_qr,
    rotate_qr,
    verify_qr,
)
from app.services.qr_page import render_error_page, render_qr_page

router = APIRouter(prefix="/qr", tags=["QR Codes"])
public_router = APIRouter(tags=["QR Public"])

FORBIDDEN_FIELDS = "Public QR pages never expose address, CNIC, phone numbers or family details."


def _owned_student(db: Session, student_id: int, school_id: int) -> Student:
    student = db.get(Student, student_id)
    if not student or student.school_id != school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Student not found")
    return student


def _payload(db: Session, qr: QrCode) -> dict:
    return {
        "id": qr.id,
        "qr_type": qr.qr_type,
        "subject_id": qr.subject_id,
        "student_id": qr.student_id,
        "is_active": qr.is_active,
        "revoked_at": qr.revoked_at.isoformat() if qr.revoked_at else None,
        "path": build_qr_path(qr.school_id, qr.qr_type, qr.subject_id, qr.salt),
        "url": build_qr_url(qr.school_id, qr.qr_type, qr.subject_id, qr.salt),
        "note": FORBIDDEN_FIELDS,
    }


# --------------------------------------------------------------------------- #
# Staff-facing management
# --------------------------------------------------------------------------- #
@router.get("/students/{student_id}")
def student_qr(
    student_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("view_qrcode"))
):
    student = _owned_student(db, student_id, current_user.school_id)
    qr = get_or_create_qr(db, student.school_id, student.id, "student", student.id, created_by=current_user.id)
    db.commit()
    return _payload(db, qr)


@router.get("/students/{student_id}/image")
def student_qr_image(
    student_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("view_qrcode"))
):
    student = _owned_student(db, student_id, current_user.school_id)
    qr = get_or_create_qr(db, student.school_id, student.id, "student", student.id, created_by=current_user.id)
    db.commit()
    if not qr.is_usable:
        raise HTTPException(status_code=status.HTTP_410_GONE, detail="This QR code has been revoked")
    png = qr_png(build_qr_url(qr.school_id, qr.qr_type, qr.subject_id, qr.salt))
    return Response(
        content=png,
        media_type="image/png",
        headers={"Cache-Control": "no-store", "Content-Disposition": 'inline; filename="student-qr.png"'},
    )


@router.post("/students/{student_id}/rotate")
def rotate_student_qr(
    student_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("manage_qrcode"))
):
    student = _owned_student(db, student_id, current_user.school_id)
    qr = get_or_create_qr(db, student.school_id, student.id, "student", student.id, created_by=current_user.id)
    qr = rotate_qr(db, qr)
    return _payload(db, qr)


@router.post("/students/{student_id}/revoke")
def revoke_student_qr(
    student_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("manage_qrcode"))
):
    student = _owned_student(db, student_id, current_user.school_id)
    qr = get_or_create_qr(db, student.school_id, student.id, "student", student.id, created_by=current_user.id)
    qr = revoke_qr(db, qr)
    return _payload(db, qr)


@router.get("/invoices/{invoice_id}")
def invoice_qr(
    invoice_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("view_qrcode"))
):
    invoice = get_fee_invoice(db, invoice_id)
    if not invoice or invoice.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found")
    qr = get_or_create_qr(db, invoice.school_id, invoice.student_id, "invoice", invoice.id, created_by=current_user.id)
    db.commit()
    return _payload(db, qr)


@router.get("/payments/{payment_id}")
def payment_qr(
    payment_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("view_qrcode"))
):
    payment = db.get(FeePayment, payment_id)
    if not payment or payment.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Receipt not found")
    if not payment.invoice:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Payment is not linked to an invoice")
    qr = get_or_create_qr(
        db, payment.school_id, payment.invoice.student_id, "receipt", payment.id, created_by=current_user.id
    )
    db.commit()
    return _payload(db, qr)


# --------------------------------------------------------------------------- #
# Public scan page
# --------------------------------------------------------------------------- #
@public_router.get("/s/{school_id}/{qr_type}/{subject_id}/{token}", response_class=HTMLResponse)
def scan_qr(school_id: int, qr_type: str, subject_id: int, token: str, db: Session = Depends(get_db)):
    """Open this URL from the QR image. No login required - the URL itself is the credential."""
    if qr_type not in QR_TYPES:
        return HTMLResponse(
            render_error_page("This QR code type is not supported."),
            status_code=404,
            headers={"Cache-Control": "no-store"},
        )
    school = db.get(School, school_id)
    school_name = school.name if school else None
    try:
        qr = verify_qr(db, school_id, qr_type, subject_id, token)
    except QrError as exc:
        return HTMLResponse(
            render_error_page(str(exc), school_name), status_code=404, headers={"Cache-Control": "no-store"}
        )
    return HTMLResponse(render_qr_page(db, qr), headers={"Cache-Control": "no-store"})
