"""Fee defaulters & recovery: who owes what, and what we did about it.

IMPORTANT: nothing in this module blocks a student from academics. Outstanding
fees are a financial conversation - reminders, notes and commitments only. Any
school policy about restricting activities must be authorised and implemented
separately.
"""

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_any_permission, require_permission
from app.models.fee_invoice import FeeInvoice
from app.models.fee_payment import FeePayment
from app.models.financial import FeeFollowup
from app.models.notification import Notification
from app.models.school_class import SchoolClass
from app.models.section import Section
from app.models.student import Student
from app.models.user import User
from app.schemas.financial import FeeFollowupCreate, FeeFollowupResponse, FeeFollowupUpdate
from app.services.ledger import audit

router = APIRouter(prefix="/fee-defaulters", tags=["Fee Defaulters"])

OPEN_STATUSES = ("pending", "partially_paid")
ACADEMIC_BLOCK_NOTE = (
    "Outstanding fees never block a student from academic activities. "
    "Any such policy must be separately authorised and implemented."
)


def _name(student: Student) -> str:
    return f"{student.first_name} {student.last_name}".strip()


def _followup_response(row: FeeFollowup) -> FeeFollowupResponse:
    response = FeeFollowupResponse.model_validate(row)
    if row.student:
        response.student_name = _name(row.student)
        response.admission_no = row.student.student_id
    if row.creator:
        response.created_by_name = f"{row.creator.first_name} {row.creator.last_name}".strip()
    return response


# ------------------------------- defaulter list ---------------------------- #


@router.get("/")
def list_defaulters(
    class_id: int | None = None,
    section_id: int | None = None,
    search: str | None = None,
    min_outstanding: float | None = Query(default=None, ge=0),
    min_months: int = Query(default=1, ge=1),
    skip: int = 0,
    limit: int = 200,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_report")),
):
    """Students with unpaid or partially paid invoices, newest arrears first."""
    query = (
        db.query(FeeInvoice)
        .join(Student, Student.id == FeeInvoice.student_id)
        .filter(FeeInvoice.school_id == current_user.school_id, FeeInvoice.status.in_(OPEN_STATUSES))
    )
    if class_id is not None:
        query = query.filter(Student.class_id == class_id)
    if section_id is not None:
        query = query.filter(Student.section_id == section_id)
    if search:
        term = f"%{search}%"
        query = query.filter(
            (Student.first_name.ilike(term)) | (Student.last_name.ilike(term)) | (Student.student_id.ilike(term))
        )
    invoices = query.all()

    month_start = date.today().replace(day=1)
    grouped: dict[int, dict] = {}
    for invoice in invoices:
        student = invoice.student
        if student is None:
            continue
        bucket = grouped.setdefault(
            student.id,
            {
                "student_id": student.id,
                "student_name": _name(student),
                "admission_no": student.student_id,
                "class_id": student.class_id,
                "section_id": student.section_id,
                "class_name": student.school_class.name if student.school_class else None,
                "section_name": student.section.name if student.section else None,
                "outstanding": 0.0,
                "previous_balance": 0.0,
                "current_balance": 0.0,
                "unpaid_months": 0,
                "open_invoices": [],
                "earliest_due": None,
            },
        )
        due = round(float(invoice.amount or 0) - float(invoice.paid_amount or 0), 2)
        if due <= 0:
            continue
        bucket["outstanding"] = round(bucket["outstanding"] + due, 2)
        bucket["unpaid_months"] += 1
        bucket["open_invoices"].append(
            {
                "invoice_id": invoice.id,
                "invoice_number": invoice.invoice_number,
                "period": invoice.period,
                "due_date": invoice.due_date.isoformat(),
                "amount": invoice.amount,
                "paid_amount": invoice.paid_amount,
                "balance": due,
                "status": invoice.status,
                "fine_amount": invoice.fine_amount,
            }
        )
        if invoice.due_date < month_start:
            bucket["previous_balance"] = round(bucket["previous_balance"] + due, 2)
        else:
            bucket["current_balance"] = round(bucket["current_balance"] + due, 2)
        if bucket["earliest_due"] is None or invoice.due_date < bucket["earliest_due"]:
            bucket["earliest_due"] = invoice.due_date

    rows = list(grouped.values())

    # Previous payments + last contact per student (one query each, small N).
    student_ids = [row["student_id"] for row in rows]
    last_payment: dict[int, FeePayment] = {}
    late_count: dict[int, int] = {}
    if student_ids:
        payments = (
            db.query(FeePayment)
            .join(FeeInvoice, FeeInvoice.id == FeePayment.invoice_id)
            .filter(FeeInvoice.school_id == current_user.school_id, FeeInvoice.student_id.in_(student_ids))
            .all()
        )
        invoice_due = {
            inv.id: inv.due_date
            for inv in db.query(FeeInvoice).filter(FeeInvoice.id.in_({p.invoice_id for p in payments})).all()
        }
        for payment in payments:
            current = last_payment.get(payment.invoice.student_id if payment.invoice else 0)
            if current is None or payment.payment_date > current.payment_date:
                last_payment[payment.invoice.student_id] = payment
            due_date = invoice_due.get(payment.invoice_id)
            if due_date and payment.payment_date > due_date:
                sid = payment.invoice.student_id
                late_count[sid] = late_count.get(sid, 0) + 1

    followups: dict[int, FeeFollowup] = {}
    if student_ids:
        for row in (
            db.query(FeeFollowup)
            .filter(FeeFollowup.school_id == current_user.school_id, FeeFollowup.student_id.in_(student_ids))
            .order_by(FeeFollowup.followup_date.desc(), FeeFollowup.id.desc())
            .all()
        ):
            followups.setdefault(row.student_id, row)

    for row in rows:
        payment = last_payment.get(row["student_id"])
        row["last_payment_date"] = payment.payment_date.isoformat() if payment else None
        row["last_payment_amount"] = payment.amount_paid if payment else None
        row["last_payment_method"] = payment.payment_method if payment else None
        row["previous_payments"] = sum(
            p.amount_paid for p in payments if p.invoice and p.invoice.student_id == row["student_id"]
        )
        row["late_payment_count"] = late_count.get(row["student_id"], 0)
        row["is_repeated_late_payer"] = row["late_payment_count"] >= 2
        followup = followups.get(row["student_id"])
        row["last_followup_date"] = followup.followup_date.isoformat() if followup else None
        row["last_followup_note"] = followup.note if followup else None
        row["commitment_amount"] = followup.commitment_amount if followup else None
        row["commitment_date"] = followup.commitment_date.isoformat() if followup and followup.commitment_date else None
        row["open_invoices"].sort(key=lambda inv: inv["due_date"])
        row["earliest_due"] = row["earliest_due"].isoformat() if row["earliest_due"] else None

    rows = [row for row in rows if row["unpaid_months"] >= min_months]
    if min_outstanding is not None:
        rows = [row for row in rows if row["outstanding"] >= min_outstanding]
    rows.sort(key=lambda row: row["outstanding"], reverse=True)
    total = len(rows)
    return {
        "count": total,
        "total_outstanding": round(sum(row["outstanding"] for row in rows), 2),
        "policy_note": ACADEMIC_BLOCK_NOTE,
        "items": rows[skip : skip + limit],
    }


# --------------------------------- summary -------------------------------- #


@router.get("/summary")
def defaulter_summary(
    class_id: int | None = None,
    section_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_report")),
):
    """Class-wise and month-wise outstanding dues + repeated late payers."""
    query = (
        db.query(FeeInvoice)
        .join(Student, Student.id == FeeInvoice.student_id)
        .filter(FeeInvoice.school_id == current_user.school_id, FeeInvoice.status.in_(OPEN_STATUSES))
    )
    if class_id is not None:
        query = query.filter(Student.class_id == class_id)
    if section_id is not None:
        query = query.filter(Student.section_id == section_id)
    invoices = query.all()

    class_names = {
        c.id: c.name for c in db.query(SchoolClass).filter(SchoolClass.school_id == current_user.school_id).all()
    }
    section_names = {s.id: s.name for s in db.query(Section).filter(Section.school_id == current_user.school_id).all()}

    by_class: dict[int, dict] = {}
    by_month: dict[str, dict] = {}
    students: dict[int, float] = {}
    late: dict[int, int] = {}
    previous_balance = 0.0
    month_start = date.today().replace(day=1)

    invoice_ids = [inv.id for inv in invoices]
    due_by_invoice: dict[int, date] = {inv.id: inv.due_date for inv in invoices}
    if invoice_ids:
        late_payments = db.query(FeePayment).filter(FeePayment.invoice_id.in_(invoice_ids)).all()
        for payment in late_payments:
            due = due_by_invoice.get(payment.invoice_id)
            if due and payment.payment_date > due:
                student_id = next(inv.student_id for inv in invoices if inv.id == payment.invoice_id)
                late[student_id] = late.get(student_id, 0) + 1

    for invoice in invoices:
        student = invoice.student
        if student is None:
            continue
        balance = round(float(invoice.amount or 0) - float(invoice.paid_amount or 0), 2)
        if balance <= 0:
            continue
        cid = student.class_id or 0
        bucket = by_class.setdefault(
            cid,
            {
                "class_id": student.class_id,
                "class_name": class_names.get(student.class_id, "Unassigned"),
                "students": set(),
                "outstanding": 0.0,
                "invoices": 0,
            },
        )
        bucket["students"].add(student.id)
        bucket["outstanding"] = round(bucket["outstanding"] + balance, 2)
        bucket["invoices"] += 1

        key = invoice.period or invoice.due_date.strftime("%Y-%m")
        mbucket = by_month.setdefault(key, {"period": key, "outstanding": 0.0, "invoices": 0, "students": set()})
        mbucket["outstanding"] = round(mbucket["outstanding"] + balance, 2)
        mbucket["invoices"] += 1
        mbucket["students"].add(student.id)

        students[student.id] = round(students.get(student.id, 0.0) + balance, 2)
        if invoice.due_date < month_start:
            previous_balance = round(previous_balance + balance, 2)

    class_rows = []
    for bucket in by_class.values():
        class_rows.append(
            {
                "class_id": bucket["class_id"],
                "class_name": bucket["class_name"],
                "students": len(bucket["students"]),
                "invoices": bucket["invoices"],
                "outstanding": bucket["outstanding"],
            }
        )
    class_rows.sort(key=lambda row: row["outstanding"], reverse=True)

    month_rows = [
        {
            "period": bucket["period"],
            "students": len(bucket["students"]),
            "invoices": bucket["invoices"],
            "outstanding": bucket["outstanding"],
        }
        for bucket in by_month.values()
    ]
    month_rows.sort(key=lambda row: row["period"])

    return {
        "students_with_dues": len(students),
        "total_outstanding": round(sum(students.values()), 2),
        "previous_balance": previous_balance,
        "current_balance": round(sum(students.values()) - previous_balance, 2),
        "by_class": class_rows,
        "by_month": month_rows,
        "repeated_late_payers": [
            {"student_id": sid, "late_payments": count}
            for sid, count in sorted(late.items(), key=lambda item: item[1], reverse=True)
            if count >= 2
        ],
        "policy_note": ACADEMIC_BLOCK_NOTE,
    }


# ------------------------------- follow-ups -------------------------------- #


@router.get("/followups", response_model=list[FeeFollowupResponse])
def list_followups(
    student_id: int | None = None,
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_any_permission("view_report", "manage_feerecovery")),
):
    query = db.query(FeeFollowup).filter(FeeFollowup.school_id == current_user.school_id)
    if student_id is not None:
        query = query.filter(FeeFollowup.student_id == student_id)
    rows = query.order_by(FeeFollowup.id.desc()).offset(skip).limit(limit).all()
    return [_followup_response(row) for row in rows]


@router.post("/followups", response_model=FeeFollowupResponse, status_code=status.HTTP_201_CREATED)
def create_followup(
    data: FeeFollowupCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("manage_feerecovery")),
):
    student = db.get(Student, data.student_id)
    if not student or student.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Student not found")
    if data.contact_mode not in ("call", "sms", "visit", "reminder", "other"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid contact mode")
    row = FeeFollowup(
        school_id=current_user.school_id,
        student_id=data.student_id,
        followup_date=data.followup_date,
        contact_mode=data.contact_mode,
        contact_name=data.contact_name,
        note=data.note,
        commitment_amount=data.commitment_amount,
        commitment_date=data.commitment_date,
        status=data.status,
        created_by=current_user.id,
    )
    db.add(row)
    audit(
        db,
        current_user.school_id,
        current_user.id,
        "fee.followup",
        "student",
        data.student_id,
        data.contact_mode,
    )
    db.commit()
    db.refresh(row)
    return _followup_response(row)


@router.patch("/followups/{followup_id}", response_model=FeeFollowupResponse)
def update_followup(
    followup_id: int,
    data: FeeFollowupUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("manage_feerecovery")),
):
    row = db.get(FeeFollowup, followup_id)
    if not row or row.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Follow-up not found")
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(row, field, value)
    db.commit()
    db.refresh(row)
    return _followup_response(row)


@router.post("/{student_id}/reminders")
def send_reminder(
    student_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("manage_feerecovery")),
):
    """Queue an in-app fee reminder for every linked parent account.

    This is a communication, never a restriction: the student keeps full
    academic access regardless of the balance.
    """
    student = db.get(Student, student_id)
    if not student or student.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Student not found")

    outstanding = (
        db.query(FeeInvoice)
        .filter(
            FeeInvoice.school_id == current_user.school_id,
            FeeInvoice.student_id == student_id,
            FeeInvoice.status.in_(OPEN_STATUSES),
        )
        .all()
    )
    total = round(sum(float(inv.amount or 0) - float(inv.paid_amount or 0) for inv in outstanding), 2)
    if total <= 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="This student has no outstanding fees")

    recipients = [p.user_id for p in student.parents if p.user_id]
    sent = 0
    for user_id in recipients:
        db.add(
            Notification(
                user_id=user_id,
                title="Fee Reminder",
                message=(
                    f"Dear parent, outstanding school fees for {_name(student)} "
                    f"(Admission {student.student_id}) are PKR {total:,.2f} "
                    f"across {len(outstanding)} invoice(s). Please contact the accounts office."
                ),
            )
        )
        sent += 1

    db.add(
        FeeFollowup(
            school_id=current_user.school_id,
            student_id=student_id,
            followup_date=date.today(),
            contact_mode="reminder",
            contact_name=None,
            note=f"Fee reminder sent ({sent} parent account(s)) - PKR {total:,.2f}",
            status="open",
            created_by=current_user.id,
        )
    )
    audit(
        db,
        current_user.school_id,
        current_user.id,
        "fee.reminder_sent",
        "student",
        student_id,
        f"{sent} recipient(s), {total}",
    )
    db.commit()
    return {"sent": sent, "outstanding": total, "policy_note": ACADEMIC_BLOCK_NOTE}
