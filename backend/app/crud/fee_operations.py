from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.models.academic_year import AcademicYear
from app.models.fee_concession import FeeConcession
from app.models.fee_head import FeeHead
from app.models.fee_invoice import FeeInvoice
from app.models.student import Student
from app.models.student_fee_assignment import StudentFeeAssignment
from app.crud.fee_invoice import effective_status
from app.schemas.fee_operations import FeeLedgerResponse, FeeLedgerRow, GenerateResult, InvoiceSummary

VALID_FREQUENCIES = {"once", "monthly", "annual", "term"}

TRANSPORT_HEAD_NAME = "Transport Fee"

_FREQ_PERIOD = {
    "once": "once",
    "annual": "year",
    "term": "year",
}


def _due_date_for(period: str, days_after: int = 10) -> date:
    if period == "once":
        return date.today() + timedelta(days=days_after)
    if period == "year":
        return date.today() + timedelta(days=days_after)
    try:
        year, month = (int(p) for p in period.split("-"))
        return date(year, month, 28) + timedelta(days=days_after)
    except (ValueError, TypeError):
        return date.today() + timedelta(days=days_after)


def _period_for(frequency: str, year_month: str | None = None) -> str:
    if frequency == "monthly":
        return year_month or date.today().strftime("%Y-%m")
    return _FREQ_PERIOD.get(frequency, "once")


def effective_amount(db: Session, assignment: StudentFeeAssignment) -> float:
    """Apply active concessions (percent or fixed) to an assignment's base amount."""
    base, discount = invoice_amounts_for(db, assignment)
    return round(base - discount, 2)


def invoice_amounts_for(db: Session, assignment: StudentFeeAssignment) -> tuple[float, float]:
    """Return (base_amount, discount_amount) for an assignment.

    The original fee (base) is never modified; concessions (student-level and
    sibling/family policies) are tracked separately as a discount so invoices
    can show: Tuition 8,000 / Sibling Concession -800 / Net 7,200.
    """
    base = float(assignment.amount)
    discount = 0.0

    query = db.query(FeeConcession).filter(
        FeeConcession.student_id == assignment.student_id,
        FeeConcession.is_active == True,  # noqa: E712
    )
    concessions = query.filter((FeeConcession.fee_head_id == assignment.fee_head_id) | (FeeConcession.fee_head_id.is_(None))).all()
    for c in concessions:
        value = float(c.value)
        if c.concession_type == "percent":
            discount += base * value / 100.0
        elif c.concession_type == "fixed":
            discount += value

    discount += sibling_discount_for(db, assignment, base)

    return base, round(min(discount, base), 2)


def sibling_discount_for(db: Session, assignment: StudentFeeAssignment, base_amount: float) -> float:
    """Family-level sibling concession (2nd/3rd child) per concession_policies."""
    from app.crud.family import sibling_discount_for_student

    return sibling_discount_for_student(db, assignment, base_amount)


def get_or_create_transport_head(db: Session, school_id: int) -> FeeHead:
    """Get (or lazily create) the per-school Transport Fee head used for school-transport students."""
    head = db.query(FeeHead).filter(FeeHead.name == TRANSPORT_HEAD_NAME, FeeHead.school_id == school_id).first()
    if head:
        return head
    head = FeeHead(
        name=TRANSPORT_HEAD_NAME,
        description="School transport (monthly fee from the student's transport assignment)",
        is_recurring=True,
        is_optional=True,
        school_id=school_id,
    )
    db.add(head)
    db.flush()
    return head


def sync_transport_fee(db: Session, student: Student, academic_year_id: int) -> tuple[StudentFeeAssignment | None, bool]:
    """Keep the student's scheduled Transport Fee line in sync with their transport assignment.

    Active assignment -> upsert a monthly Transport Fee assignment at the effective fee
    (custom override > stop charge > route standard). No active assignment -> deactivate
    the scheduled line. Already-issued invoices are never touched (challans stay stable
    when route fees change later). Does not commit; the caller does.
    Returns (assignment, was_created).
    """
    from app.crud.transport import active_assignment_for, effective_transport_fee

    head = db.query(FeeHead).filter(FeeHead.name == TRANSPORT_HEAD_NAME, FeeHead.school_id == student.school_id).first()
    existing = None
    if head:
        existing = (
            db.query(StudentFeeAssignment)
            .filter(
                StudentFeeAssignment.student_id == student.id,
                StudentFeeAssignment.fee_head_id == head.id,
                StudentFeeAssignment.academic_year_id == academic_year_id,
            )
            .first()
        )

    transport = active_assignment_for(db, student.id)
    if transport is None:
        if existing and existing.is_active:
            existing.is_active = False
        return existing, False

    head = head or get_or_create_transport_head(db, student.school_id)
    amount = effective_transport_fee(transport)
    if existing:
        existing.amount = amount
        existing.frequency = "monthly"
        existing.is_active = True
        return existing, False

    assignment = StudentFeeAssignment(
        student_id=student.id,
        fee_head_id=head.id,
        amount=amount,
        frequency="monthly",
        is_active=True,
        academic_year_id=academic_year_id,
        school_id=student.school_id,
    )
    db.add(assignment)
    db.flush()
    return assignment, True


def assign_fees_from_group(db: Session, student: Student, academic_year_id: int, school_id: int) -> list[StudentFeeAssignment]:
    """Copy the fee group structure (matched by the student's class) into per-student assignments.

    Also schedules the student's per-student transport fee when they use school transport.
    """
    from app.crud.fee_group import get_fee_group_for_class
    from app.models.fee_structure import FeeStructure

    created = []
    fee_group = get_fee_group_for_class(db, student.class_id, academic_year_id, school_id) if student.class_id else None
    if fee_group:
        structures = db.query(FeeStructure).filter(FeeStructure.fee_group_id == fee_group.id).all()
        for structure in structures:
            existing = (
                db.query(StudentFeeAssignment)
                .filter(
                    StudentFeeAssignment.student_id == student.id,
                    StudentFeeAssignment.fee_head_id == structure.fee_head_id,
                    StudentFeeAssignment.academic_year_id == academic_year_id,
                )
                .first()
            )
            if existing:
                continue
            assignment = StudentFeeAssignment(
                student_id=student.id,
                fee_head_id=structure.fee_head_id,
                amount=structure.amount,
                frequency=structure.frequency,
                is_active=True,
                academic_year_id=academic_year_id,
                school_id=school_id,
            )
            db.add(assignment)
            created.append(assignment)

    transport, transport_created = sync_transport_fee(db, student, academic_year_id)
    if transport is not None and transport_created:
        created.append(transport)

    db.commit()
    for assignment in created:
        db.refresh(assignment)
    return created


def _create_invoice(db: Session, assignment: StudentFeeAssignment, period: str, school_id: int) -> FeeInvoice | None:
    base_amount, discount_amount = invoice_amounts_for(db, assignment)
    amount = round(base_amount - discount_amount, 2)
    if amount <= 0:
        return None

    academic_year = db.query(AcademicYear).filter(AcademicYear.id == assignment.academic_year_id).first()
    academic_year_id = assignment.academic_year_id

    existing = (
        db.query(FeeInvoice)
        .filter(
            FeeInvoice.student_id == assignment.student_id,
            FeeInvoice.fee_head_id == assignment.fee_head_id,
            FeeInvoice.period == period,
        )
        .first()
    )
    if existing:
        return None

    safe_period = period.replace("-", "").replace("/", "")
    invoice = FeeInvoice(
        invoice_number=f"INV-{school_id}-{academic_year_id}-{assignment.student_id}-{assignment.fee_head_id}-{safe_period}",
        base_amount=base_amount,
        discount_amount=discount_amount,
        amount=amount,
        paid_amount=0.0,
        due_date=_due_date_for(period),
        status="pending",
        fine_amount=0.0,
        student_id=assignment.student_id,
        fee_head_id=assignment.fee_head_id,
        period=period,
        academic_year_id=academic_year_id,
        school_id=school_id,
        notes=f"{academic_year.name} - {period}" if academic_year else period,
    )
    db.add(invoice)
    db.flush()
    return invoice


def generate_initial_invoices(db: Session, student_id: int, academic_year_id: int, school_id: int) -> GenerateResult:
    """Create invoices for one-time + annual heads and the first month of tuition."""
    result = GenerateResult(created=0, skipped=0)
    assignments = (
        db.query(StudentFeeAssignment)
        .filter(
            StudentFeeAssignment.student_id == student_id,
            StudentFeeAssignment.academic_year_id == academic_year_id,
            StudentFeeAssignment.is_active == True,  # noqa: E712
        )
        .all()
    )
    current_month = date.today().strftime("%Y-%m")
    for assignment in assignments:
        if assignment.frequency in ("once", "annual", "term"):
            period = _period_for(assignment.frequency)
        elif assignment.frequency == "monthly":
            period = current_month
        else:
            result.skipped += 1
            continue

        invoice = _create_invoice(db, assignment, period, school_id)
        if invoice:
            result.created += 1
            result.invoices.append(invoice.id)
        else:
            result.skipped += 1

    db.commit()
    return result


def generate_monthly_invoices(db: Session, school_id: int, academic_year_id: int, year_month: str | None = None) -> GenerateResult:
    """Create this month's tuition invoices for all active students, skipping duplicates."""
    if year_month is None:
        year_month = date.today().strftime("%Y-%m")
    try:
        year, month = (int(p) for p in year_month.split("-"))
        datetime_check = date(year, month, 1)
        del datetime_check
    except (ValueError, TypeError):
        raise ValueError(f"Invalid year_month: {year_month!r}. Use YYYY-MM.")

    result = GenerateResult(created=0, skipped=0)
    assignments = (
        db.query(StudentFeeAssignment)
        .join(Student)
        .filter(
            StudentFeeAssignment.school_id == school_id,
            StudentFeeAssignment.academic_year_id == academic_year_id,
            StudentFeeAssignment.frequency == "monthly",
            StudentFeeAssignment.is_active == True,  # noqa: E712
            Student.enrollment_status == "active",
        )
        .all()
    )

    for assignment in assignments:
        invoice = _create_invoice(db, assignment, year_month, school_id)
        if invoice:
            result.created += 1
            result.invoices.append(invoice.id)
        else:
            result.skipped += 1

    db.commit()
    return result


def generate_board_fee_invoices(db: Session, schedule, school_id: int) -> GenerateResult:
    """Bill the board fee to every active student in the schedule's class."""
    result = GenerateResult(created=0, skipped=0)
    period = schedule.effective_date.strftime("%Y-%m")
    academic_years = db.query(AcademicYear).filter(AcademicYear.school_id == school_id).all()

    students = (
        db.query(Student)
        .filter(Student.class_id == schedule.class_id, Student.enrollment_status == "active", Student.school_id == school_id)
        .all()
    )

    for student in students:
        academic_year_id = None
        for ay in academic_years:
            if ay.start_date <= schedule.effective_date <= ay.end_date:
                academic_year_id = ay.id
                break
        if academic_year_id is None:
            current = db.query(AcademicYear).filter(AcademicYear.school_id == school_id, AcademicYear.is_current == True).first()  # noqa: E712
            academic_year_id = current.id if current else None
        if academic_year_id is None:
            result.skipped += 1
            continue

        existing = (
            db.query(FeeInvoice)
            .filter(
                FeeInvoice.student_id == student.id,
                FeeInvoice.period == f"board-{period}",
            )
            .first()
        )
        if existing:
            result.skipped += 1
            continue

        safe_period = f"board-{period}".replace("-", "")
        invoice = FeeInvoice(
            invoice_number=f"INV-{school_id}-{academic_year_id}-{student.id}-BOARD-{safe_period}",
            amount=float(schedule.amount),
            paid_amount=0.0,
            due_date=schedule.effective_date + timedelta(days=10),
            status="pending",
            fine_amount=0.0,
            student_id=student.id,
            fee_head_id=None,
            period=f"board-{period}",
            academic_year_id=academic_year_id,
            school_id=school_id,
            notes=f"Board Fee ({period})",
        )
        db.add(invoice)
        result.created += 1
        result.invoices.append(invoice.id)

    db.commit()
    return result


def get_fee_ledger(db: Session, student: Student, school_id: int) -> FeeLedgerResponse:
    """Build the student fee ledger: per fee head amount, paid, due + totals."""
    academic_year = db.query(AcademicYear).filter(AcademicYear.school_id == school_id, AcademicYear.is_current == True).first()  # noqa: E712
    assignments = (
        db.query(StudentFeeAssignment)
        .filter(
            StudentFeeAssignment.student_id == student.id,
            StudentFeeAssignment.school_id == school_id,
            StudentFeeAssignment.academic_year_id == academic_year.id if academic_year else True,
        )
        .order_by(StudentFeeAssignment.fee_head_id)
        .all()
    )

    rows: list[FeeLedgerRow] = []
    for assignment in assignments:
        head_name = assignment.fee_head.name if assignment.fee_head else f"Head {assignment.fee_head_id}"
        invoices = (
            db.query(FeeInvoice)
            .filter(
                FeeInvoice.student_id == student.id,
                FeeInvoice.fee_head_id == assignment.fee_head_id,
                FeeInvoice.academic_year_id == assignment.academic_year_id,
            )
            .order_by(FeeInvoice.period)
            .all()
        )
        invoiced = sum(float(i.amount) for i in invoices)
        paid = sum(float(i.paid_amount) for i in invoices)
        due = invoiced - paid

        row = FeeLedgerRow(
            fee_head_id=assignment.fee_head_id,
            fee_head_name=head_name,
            frequency=assignment.frequency,
            amount=float(assignment.amount),
            invoiced=round(invoiced, 2),
            paid=round(paid, 2),
            due=round(due, 2),
            invoices=[
                InvoiceSummary(
                    id=i.id,
                    invoice_number=i.invoice_number,
                    amount=float(i.amount),
                    base_amount=float(i.base_amount or 0.0),
                    discount_amount=float(i.discount_amount or 0.0),
                    paid_amount=float(i.paid_amount),
                    balance=float(i.amount - i.paid_amount),
                    status=effective_status(i),
                    period=i.period,
                    due_date=i.due_date,
                    fee_head_name=head_name,
                )
                for i in invoices
            ],
        )
        rows.append(row)

    return FeeLedgerResponse(
        student_id=student.id,
        student_name=f"{student.first_name} {student.last_name}",
        student_no=student.student_id,
        class_name=student.school_class.name if student.school_class else None,
        session=academic_year.name if academic_year else None,
        total_invoiced=round(sum(r.invoiced for r in rows), 2),
        total_paid=round(sum(r.paid for r in rows), 2),
        total_due=round(sum(r.due for r in rows), 2),
        rows=rows,
    )
