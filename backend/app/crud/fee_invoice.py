from datetime import date

from sqlalchemy.orm import Session, joinedload

from app.models.fee_invoice import FeeInvoice
from app.models.fee_payment import FeePayment
from app.schemas.fee_invoice import FeeInvoiceCreate, FeeInvoiceUpdate


def effective_status(inv: FeeInvoice) -> str:
    """Compute the real status, transitioning to 'overdue' when appropriate."""
    if inv.status == "paid":
        return "paid"
    if inv.due_date and inv.due_date < date.today() and inv.status in ("pending", "partially_paid"):
        return "overdue"
    return inv.status


def get_fee_invoice(db: Session, invoice_id: int) -> FeeInvoice | None:
    return (
        db.query(FeeInvoice)
        .options(joinedload(FeeInvoice.fee_head), joinedload(FeeInvoice.payments))
        .filter(FeeInvoice.id == invoice_id)
        .first()
    )


def get_fee_invoices(
    db: Session,
    school_id: int | None = None,
    student_id: int | None = None,
    status: str | None = None,
    class_id: int | None = None,
    section_id: int | None = None,
    skip: int = 0,
    limit: int = 100,
) -> list[FeeInvoice]:
    from sqlalchemy import or_

    from app.models.student import Student

    query = db.query(FeeInvoice).options(
        joinedload(FeeInvoice.fee_head), joinedload(FeeInvoice.payments), joinedload(FeeInvoice.student)
    )
    if school_id is not None:
        query = query.filter(FeeInvoice.school_id == school_id)
    if student_id is not None:
        query = query.filter(FeeInvoice.student_id == student_id)
    if class_id is not None or section_id is not None:
        query = query.join(Student, FeeInvoice.student_id == Student.id)
        if class_id is not None:
            query = query.filter(Student.class_id == class_id)
        if section_id is not None:
            query = query.filter(Student.section_id == section_id)
    if status is not None:
        if status == "overdue":
            query = query.filter(
                FeeInvoice.due_date < date.today(),
                FeeInvoice.status.in_(["pending", "partially_paid"]),
            )
        else:
            query = query.filter(FeeInvoice.status == status)
            if status in ("pending", "partially_paid"):
                query = query.filter(
                    or_(FeeInvoice.due_date >= date.today(), FeeInvoice.due_date.is_(None))
                )
    return query.order_by(FeeInvoice.due_date.desc()).offset(skip).limit(limit).all()


def create_fee_invoice(db: Session, data: FeeInvoiceCreate, school_id: int, academic_year_id: int) -> FeeInvoice:
    from datetime import datetime

    invoice_number = data.invoice_number or (
        "INV-{}-{}-{}-{}".format(
            school_id, academic_year_id, data.student_id, datetime.now().strftime("%Y%m%d%H%M%S%f")
        )
    )
    invoice = FeeInvoice(
        invoice_number=invoice_number,
        amount=data.amount,
        due_date=data.due_date,
        notes=data.notes,
        student_id=data.student_id,
        fee_type_id=data.fee_type_id,
        fee_head_id=data.fee_head_id,
        period=data.period,
        academic_year_id=academic_year_id,
        school_id=school_id,
    )
    db.add(invoice)
    db.commit()
    db.refresh(invoice)
    return invoice


def create_bulk_invoices(db: Session, fee_type_id: int | None, fee_head_id: int | None, amount: float, due_date, student_ids: list[int], school_id: int, academic_year_id: int, notes: str | None = None) -> list[FeeInvoice]:
    from datetime import datetime as _dt
    from app.models.fee_concession import FeeConcession
    invoices = []
    for idx, student_id in enumerate(student_ids):
        timestamp = _dt.now().strftime("%Y%m%d%H%M%S") + f"{idx:04d}"
        base_amount = amount
        discount_amount = 0.0
        if fee_head_id:
            concessions = (
                db.query(FeeConcession)
                .filter(
                    FeeConcession.student_id == student_id,
                    FeeConcession.is_active == True,  # noqa: E712
                    (FeeConcession.fee_head_id == fee_head_id) | (FeeConcession.fee_head_id.is_(None)),
                )
                .all()
            )
            for c in concessions:
                if c.concession_type == "percent":
                    discount_amount += amount * float(c.value) / 100.0
                elif c.concession_type == "fixed":
                    discount_amount += float(c.value)
            discount_amount = round(min(discount_amount, amount), 2)

        net_amount = round(amount - discount_amount, 2)
        if net_amount <= 0:
            continue

        invoice = FeeInvoice(
            invoice_number=f"INV-{school_id}-{academic_year_id}-{student_id}-{fee_type_id or fee_head_id}-{timestamp}",
            amount=net_amount,
            base_amount=base_amount,
            discount_amount=discount_amount,
            due_date=due_date,
            notes=notes,
            student_id=student_id,
            fee_type_id=fee_type_id,
            fee_head_id=fee_head_id,
            academic_year_id=academic_year_id,
            school_id=school_id,
        )
        db.add(invoice)
        invoices.append(invoice)
    db.commit()
    for inv in invoices:
        db.refresh(inv)
    return invoices


def update_fee_invoice(db: Session, invoice: FeeInvoice, data: FeeInvoiceUpdate) -> FeeInvoice:
    update_data = data.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(invoice, field, value)
    db.commit()
    db.refresh(invoice)
    return invoice


def delete_fee_invoice(db: Session, invoice: FeeInvoice) -> None:
    db.delete(invoice)
    db.commit()
