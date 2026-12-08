"""Fee challan (3-copy bank voucher with PSID) business logic.

A challan groups ALL of one student's invoices for a single billing month.
It is the unit the bank/1Link recognises: paying the PSID settles the challan,
which in turn settles its linked invoices through the normal fee-payment
accounting path (fee_invoices.paid_amount / status).
"""

from __future__ import annotations

import re
from datetime import UTC, date, datetime

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.academic_year import AcademicYear
from app.models.fee_challan import FeeChallan, FeeChallanInvoice
from app.models.fee_invoice import FeeInvoice
from app.models.fee_payment import FeePayment
from app.models.school import School
from app.models.student import Student
from app.schemas.fee_challan import FeeChallanBulkCreate, FeeChallanCreate, FeeChallanSettle
from app.services.gateway import GatewayStatus, PaymentResult, get_gateway
from app.services.psid import PsidError, generate_psid, parse_period

PERIOD_RE = re.compile(r"(\d{4}-\d{2})")
MONTHLY_DUE_DAY = 10  # challans are due on the 10th of the billing month


# --------------------------------------------------------------------------- #
# Period bucketing
# --------------------------------------------------------------------------- #
def bucket_period(invoice: FeeInvoice) -> str | None:
    """Map an invoice to its 'YYYY-MM' challan bucket.

    Monthly invoices carry period='2026-09'. Annual/one-time invoices carry
    'year'/'once' and board invoices 'board-2026-09' - for those we fall back
    to the period suffix or the due date.
    """
    if invoice.period:
        match = PERIOD_RE.search(invoice.period)
        if match:
            return match.group(1)
    if invoice.due_date:
        return invoice.due_date.strftime("%Y-%m")
    if invoice.created_at:
        return invoice.created_at.strftime("%Y-%m")
    return None


def _due_date_for(period: str) -> date:
    year, month = parse_period(period)
    next_month = date(year + (1 if month == 12 else 0), 1 if month == 12 else month + 1, 1)
    # 10th of the billing month, unless that is already in the past relative to
    # the month end - bank challans are typically due near month start.
    return date(year, month, MONTHLY_DUE_DAY) if date(year, month, MONTHLY_DUE_DAY) <= next_month else next_month


# --------------------------------------------------------------------------- #
# Lookups
# --------------------------------------------------------------------------- #
def get_fee_challan(db: Session, challan_id: int) -> FeeChallan | None:
    return db.query(FeeChallan).filter(FeeChallan.id == challan_id).first()


def get_challan_by_psid(db: Session, psid: str, school_id: int | None = None) -> FeeChallan | None:
    query = db.query(FeeChallan).filter(FeeChallan.psid == psid)
    if school_id is not None:
        query = query.filter(FeeChallan.school_id == school_id)
    return query.first()


def get_open_challan(db: Session, school_id: int, student_id: int, period: str) -> FeeChallan | None:
    return (
        db.query(FeeChallan)
        .filter(
            FeeChallan.school_id == school_id,
            FeeChallan.student_id == student_id,
            FeeChallan.period == period,
            FeeChallan.status.in_(("pending", "partially_paid")),
        )
        .first()
    )


def list_fee_challans(
    db: Session,
    school_id: int,
    period: str | None = None,
    student_id: int | None = None,
    status: str | None = None,
    class_id: int | None = None,
    section_id: int | None = None,
    skip: int = 0,
    limit: int = 100,
) -> list[FeeChallan]:
    query = db.query(FeeChallan).filter(FeeChallan.school_id == school_id)
    if period:
        query = query.filter(FeeChallan.period == period)
    if student_id is not None:
        query = query.filter(FeeChallan.student_id == student_id)
    if status:
        query = query.filter(FeeChallan.status == status)
    if class_id is not None:
        query = query.join(Student, Student.id == FeeChallan.student_id).filter(Student.class_id == class_id)
    if section_id is not None:
        query = query.join(Student, Student.id == FeeChallan.student_id).filter(Student.section_id == section_id)
    return query.order_by(FeeChallan.period.desc(), FeeChallan.id.desc()).offset(skip).limit(limit).all()


def count_fee_challans(db: Session, school_id: int, **filters) -> int:
    return list_fee_challans(db, school_id, **filters).__len__()


# --------------------------------------------------------------------------- #
# Invoice selection
# --------------------------------------------------------------------------- #
def invoices_for_challan(db: Session, school_id: int, student_id: int, period: str) -> list[FeeInvoice]:
    """Open (unpaid or partly paid) invoices of this student in this bucket."""
    rows = (
        db.query(FeeInvoice)
        .filter(
            FeeInvoice.school_id == school_id,
            FeeInvoice.student_id == student_id,
            FeeInvoice.status.in_(("pending", "partially_paid", "overdue")),
            FeeInvoice.amount - FeeInvoice.paid_amount > 0.009,
        )
        .order_by(FeeInvoice.due_date.asc(), FeeInvoice.id.asc())
        .all()
    )
    return [inv for inv in rows if bucket_period(inv) == period]


def linked_invoices(db: Session, challan: FeeChallan) -> list[FeeInvoice]:
    ids = [link.invoice_id for link in challan.invoices]
    if not ids:
        return []
    invoices = db.query(FeeInvoice).filter(FeeInvoice.id.in_(ids)).all()
    order = {iid: idx for idx, iid in enumerate(ids)}
    return sorted(invoices, key=lambda inv: order.get(inv.id, 0))


def refresh_challan_totals(db: Session, challan: FeeChallan) -> FeeChallan:
    """Recompute amount/status from the linked invoices + linked payments.

    Self-healing: any payment recorded against a linked invoice (counter cash,
    bank, wallet) is reflected, because ``paid_amount`` is kept in step by
    :func:`_apply_payment_to_challan`.
    """
    invoices = linked_invoices(db, challan)
    outstanding = sum(max((inv.amount or 0.0) - (inv.paid_amount or 0.0), 0.0) for inv in invoices)
    challan.amount = round(challan.paid_amount + outstanding, 2)
    if challan.status not in ("cancelled", "expired"):
        if challan.paid_amount + 1e-9 >= challan.amount and challan.amount > 0:
            challan.status = "paid"
        elif challan.paid_amount > 0:
            challan.status = "partially_paid"
        else:
            challan.status = "pending"
    db.flush()
    return challan


# --------------------------------------------------------------------------- #
# Creation
# --------------------------------------------------------------------------- #
def _next_challan_number(db: Session, school_id: int, period: str) -> str:
    year, month = parse_period(period)
    prefix = f"CHL-{school_id}-{year}{month:02d}-"
    last = (
        db.query(FeeChallan.challan_number)
        .filter(FeeChallan.school_id == school_id, FeeChallan.challan_number.like(prefix + "%"))
        .order_by(FeeChallan.id.desc())
        .first()
    )
    seq = int(last[0].rsplit("-", 1)[1]) + 1 if last else 1
    return f"{prefix}{seq:04d}"


def get_or_create_challan(
    db: Session,
    school: School,
    student: Student,
    period: str,
    academic_year: AcademicYear,
    created_by: int | None = None,
    gateway_register: bool = True,
) -> tuple[FeeChallan, bool]:
    """Idempotently create (or top up) the challan for a student's month.

    Returns ``(challan, created)``.
    """
    open_challan = get_open_challan(db, school.id, student.id, period)
    if open_challan:
        _top_up(db, open_challan, student, period, gateway_register=gateway_register)
        return open_challan, False

    # A settled/cancelled challan for the same month is kept for history; a new
    # voucher can only be issued if new invoices remain outstanding.
    existing = (
        db.query(FeeChallan)
        .filter(
            FeeChallan.school_id == school.id,
            FeeChallan.student_id == student.id,
            FeeChallan.period == period,
        )
        .first()
    )
    invoices = invoices_for_challan(db, school.id, student.id, period)
    if not invoices:
        if existing:
            return existing, False
        raise ValueError(f"No outstanding fee invoices for {student.first_name} {student.last_name} in {period}")

    if existing and existing.status == "paid":
        # fully settled already - nothing new to bill
        return existing, False

    try:
        psid = generate_psid(school.campus_code, period, student.id, school_id=school.id)
    except PsidError:
        raise ValueError(
            f"Cannot generate PSID: campus code for school '{school.code}' must be exactly 3 digits"
        ) from None

    challan = FeeChallan(
        school_id=school.id,
        student_id=student.id,
        academic_year_id=academic_year.id,
        period=period,
        psid=psid,
        challan_number=_next_challan_number(db, school.id, period),
        amount=0.0,
        paid_amount=0.0,
        due_date=_due_date_for(period),
        status="pending",
        created_by=created_by,
    )
    db.add(challan)
    db.flush()
    for invoice in invoices:
        db.add(FeeChallanInvoice(challan_id=challan.id, invoice_id=invoice.id))
    db.flush()

    refresh_challan_totals(db, challan)
    if gateway_register:
        _register_with_gateway(challan)
    db.flush()
    return challan, True


def _top_up(db: Session, challan: FeeChallan, student: Student, period: str, gateway_register: bool = True) -> None:
    existing_ids = {link.invoice_id for link in challan.invoices}
    added = False
    for invoice in invoices_for_challan(db, challan.school_id, student.id, period):
        if invoice.id not in existing_ids:
            db.add(FeeChallanInvoice(challan_id=challan.id, invoice_id=invoice.id))
            added = True
    if added:
        db.flush()
    refresh_challan_totals(db, challan)
    if gateway_register and challan.is_open:
        _register_with_gateway(challan)


def _register_with_gateway(challan: FeeChallan) -> None:
    """Best-effort pre-advice of the PSID to the gateway (mock stores it locally).

    Never blocks voucher printing if the bank is unreachable - the challan still
    works, it just cannot settle online until a later inquiry registers it.
    """
    try:
        gateway = get_gateway()
        gateway.register_challan(challan.psid, challan.amount or 0.0, due_date=challan.due_date)
        if challan.gateway_status == "none":
            challan.gateway_status = GatewayStatus.PENDING.value
    except Exception:  # noqa: BLE001
        pass


def generate_challans_bulk(
    db: Session,
    school: School,
    academic_year: AcademicYear,
    data: FeeChallanBulkCreate,
    created_by: int | None = None,
) -> dict:
    """Issue a challan for every active student with outstanding invoices in a month."""
    from app.models.student import Student as StudentModel

    query = db.query(StudentModel).filter(
        StudentModel.school_id == school.id,
        StudentModel.enrollment_status == "active",
    )
    if data.class_id is not None:
        query = query.filter(StudentModel.class_id == data.class_id)
    if data.section_id is not None:
        query = query.filter(StudentModel.section_id == data.section_id)
    students = query.all()

    created = updated = skipped = 0
    challan_ids: list[int] = []
    for student in students:
        if not invoices_for_challan(db, school.id, student.id, data.period):
            skipped += 1
            continue
        challan, was_created = get_or_create_challan(
            db, school, student, data.period, academic_year, created_by=created_by
        )
        challan_ids.append(challan.id)
        if was_created:
            created += 1
        else:
            updated += 1
    db.commit()
    return {"created": created, "updated": updated, "skipped": skipped, "period": data.period, "challans": challan_ids}


def create_challan(
    db: Session, school: School, academic_year: AcademicYear, data: FeeChallanCreate, created_by: int | None = None
) -> FeeChallan:
    student = db.query(Student).filter(Student.id == data.student_id, Student.school_id == school.id).first()
    if not student:
        raise ValueError("Student not found")
    challan, _ = get_or_create_challan(db, school, student, data.period, academic_year, created_by=created_by)
    db.commit()
    db.refresh(challan)
    return challan


# --------------------------------------------------------------------------- #
# Settlement
# --------------------------------------------------------------------------- #
def _apply_payment_to_challan(db: Session, challan: FeeChallan, amount: float, method: str | None) -> None:
    challan.paid_amount = round((challan.paid_amount or 0.0) + amount, 2)
    if method:
        challan.payment_method = method
    if challan.paid_amount + 1e-9 >= challan.amount:
        challan.paid_at = datetime.now(UTC)
    refresh_challan_totals(db, challan)


def _record_invoice_payment(
    db: Session,
    invoice: FeeInvoice,
    amount: float,
    *,
    school_id: int,
    payment_date: date,
    payment_method: str,
    transaction_id: str | None,
    reference_number: str | None,
    received_by: int | None,
    challan_id: int | None,
) -> FeePayment:
    """Create a FeePayment + update the invoice in ONE transaction (no commit)."""
    seq = db.query(func.count(FeePayment.id)).filter(FeePayment.school_id == school_id).scalar() or 0
    payment = FeePayment(
        amount_paid=amount,
        payment_date=payment_date,
        payment_method=payment_method,
        transaction_id=transaction_id,
        reference_number=reference_number,
        receipt_number=f"RCP-{school_id}-{datetime.now().strftime('%Y%m%d%H%M%S')}-{seq + 1:04d}",
        invoice_id=invoice.id,
        received_by=received_by,
        school_id=school_id,
        challan_id=challan_id,
    )
    db.add(payment)

    invoice.paid_amount = (invoice.paid_amount or 0.0) + amount
    if invoice.paid_amount >= invoice.amount - 1e-9:
        invoice.status = "paid"
    elif invoice.paid_amount > 0:
        invoice.status = "partially_paid"
    db.flush()

    # Bank/counter settlement posts to the ledger exactly like a counter sale.
    from app.services.ledger import post_fee_collection

    post_fee_collection(db, payment)
    db.flush()
    return payment


def settle_challan(
    db: Session,
    challan: FeeChallan,
    data: FeeChallanSettle,
    received_by: int | None = None,
) -> FeeChallan:
    """Pay the challan at the school counter (cash/card) or record a bank trn.

    Allocates the amount across the linked invoices oldest-due-first, exactly
    like a real bank settlement would, and updates invoice + challan totals.
    """
    if challan.status == "cancelled":
        raise ValueError("A cancelled challan cannot be settled")
    if challan.status == "paid":
        raise ValueError("Challan is already fully paid")

    invoices = [inv for inv in linked_invoices(db, challan) if (inv.amount - inv.paid_amount) > 1e-9]
    if not invoices:
        raise ValueError("Challan has no outstanding invoices left to settle")

    payable = min(data.amount, round(sum(inv.amount - inv.paid_amount for inv in invoices), 2))
    if payable <= 0:
        raise ValueError("Nothing left to settle on this challan")

    remaining = payable
    payment_date = data.payment_date or date.today()
    for invoice in invoices:
        if remaining <= 1e-9:
            break
        due = round(invoice.amount - invoice.paid_amount, 2)
        portion = min(due, remaining)
        _record_invoice_payment(
            db,
            invoice,
            portion,
            school_id=challan.school_id,
            payment_date=payment_date,
            payment_method=data.payment_method,
            transaction_id=data.transaction_id,
            reference_number=data.reference_number or challan.psid,
            received_by=received_by,
            challan_id=challan.id,
        )
        remaining = round(remaining - portion, 2)

    _apply_payment_to_challan(db, challan, payable, data.payment_method)
    db.commit()
    db.refresh(challan)
    return challan


def settle_from_gateway(
    db: Session, challan: FeeChallan, result: PaymentResult, received_by: int | None = None
) -> FeeChallan:
    """Apply a confirmed bank payment (callback or inquiry) to the school DB.

    Idempotent: if the challan is already paid this is a no-op, so a bank
    retrying a webhook can never double-credit a student.
    """
    challan.gateway_status = result.status.value
    challan.gateway_checked_at = datetime.now(UTC)
    if result.bank_ref:
        challan.gateway_ref = result.bank_ref

    if not result.is_paid:
        db.flush()
        return challan
    if challan.status in ("paid", "cancelled"):
        db.flush()
        return challan

    invoices = [inv for inv in linked_invoices(db, challan) if (inv.amount - inv.paid_amount) > 1e-9]
    outstanding = round(sum(inv.amount - inv.paid_amount for inv in invoices), 2)
    payable = outstanding if result.amount is None else min(round(result.amount, 2), outstanding)
    if payable <= 0:
        refresh_challan_totals(db, challan)
        db.flush()
        return challan

    remaining = payable
    paid_at = result.paid_at.date() if result.paid_at else date.today()
    for invoice in invoices:
        if remaining <= 1e-9:
            break
        due = round(invoice.amount - invoice.paid_amount, 2)
        portion = min(due, remaining)
        _record_invoice_payment(
            db,
            invoice,
            portion,
            school_id=challan.school_id,
            payment_date=paid_at,
            payment_method="bank",
            transaction_id=result.bank_ref,
            reference_number=challan.psid,
            received_by=received_by,
            challan_id=challan.id,
        )
        remaining = round(remaining - portion, 2)

    challan.paid_at = result.paid_at or datetime.now(UTC)
    challan.payment_method = "bank"
    _apply_payment_to_challan(db, challan, payable, "bank")
    db.commit()
    db.refresh(challan)
    return challan


def inquiry_challan(db: Session, challan: FeeChallan, received_by: int | None = None) -> FeeChallan:
    """Poll the gateway for this PSID and settle the DB if it reports PAID."""
    gateway = get_gateway()
    result = gateway.query_payment(challan.psid)
    if result.is_paid and challan.status != "paid":
        return settle_from_gateway(db, challan, result, received_by=received_by)
    challan.gateway_status = result.status.value
    challan.gateway_checked_at = datetime.now(UTC)
    db.commit()
    db.refresh(challan)
    return challan


def cancel_challan(db: Session, challan: FeeChallan, reason: str, user_id: int | None = None) -> FeeChallan:
    if challan.status == "paid":
        raise ValueError("A paid challan cannot be cancelled")
    if challan.status == "cancelled":
        raise ValueError("Challan is already cancelled")
    challan.status = "cancelled"
    challan.notes = (challan.notes + "\n" if challan.notes else "") + f"Cancelled: {reason}"
    challan.gateway_status = "failed"
    db.commit()
    db.refresh(challan)
    return challan


def link_adhoc_payment(db: Session, payment: FeePayment, invoice: FeeInvoice) -> FeeChallan | None:
    """Counter/cash payment hook: settle the student's open challan for that month.

    Keeps campus collection and bank collection pointing at the same voucher.
    """
    if payment.challan_id:
        return None
    period = bucket_period(invoice)
    if not period:
        return None
    challan = get_open_challan(db, payment.school_id, invoice.student_id, period)
    if not challan:
        return None
    payment.challan_id = challan.id
    _apply_payment_to_challan(db, challan, payment.amount_paid, payment.payment_method)
    db.flush()
    return challan
