"""Approval decisions for the Accountant Portal (spec section 9).

The accountant SUBMITS, the principal/admin DECIDES. Two hard rules live here:

* nobody may approve their own request (an accountant can never sign off on
  their own restricted transaction), and
* a rejected expense never reaches the ledger or any report.
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.models.expense import Expense
from app.models.fee_concession import FeeConcession
from app.models.financial import FinancialApproval
from app.models.payroll import PayrollRun
from app.models.user import User
from app.services.ledger import audit, is_approver, post_expense


class ApprovalError(ValueError):
    """Raised for business-rule violations; the router turns it into a 400/403."""


def create_approval(
    db: Session,
    *,
    school_id: int,
    subject_type: str,
    subject_id: int | None,
    title: str,
    amount: float,
    threshold: float | None,
    requested_by: int | None,
) -> FinancialApproval:
    row = FinancialApproval(
        school_id=school_id,
        subject_type=subject_type,
        subject_id=subject_id,
        title=title[:255],
        requested_amount=round(float(amount or 0.0), 2),
        threshold=threshold,
        requested_by=requested_by,
        status="pending",
    )
    db.add(row)
    db.flush()
    return row


def _load_subject(db: Session, approval: FinancialApproval):
    if approval.subject_type == "expense":
        return db.get(Expense, approval.subject_id) if approval.subject_id else None
    if approval.subject_type == "payroll":
        return db.get(PayrollRun, approval.subject_id) if approval.subject_id else None
    if approval.subject_type == "concession":
        return db.get(FeeConcession, approval.subject_id) if approval.subject_id else None
    return None


def _finalize_run_salaries(db: Session, run: PayrollRun) -> None:
    """Approving the sheet locks it: every line is finalized in one go."""
    from app.crud.employee import finalize_salary, get_employee_salaries

    salaries = get_employee_salaries(db, school_id=run.school_id, month=run.month, year=run.year, limit=1000)
    for salary in salaries:
        if not salary.is_finalized:
            finalize_salary(db, salary)


def decide(
    db: Session, approval: FinancialApproval, user: User, decision: str, note: str | None = None
) -> FinancialApproval:
    """Approve or reject one pending request. `decision` is 'approved'|'rejected'."""
    if decision not in ("approved", "rejected"):
        raise ApprovalError("decision must be approved or rejected")
    if approval.status != "pending":
        raise ApprovalError(f"This request was already {approval.status}")
    if approval.requested_by and approval.requested_by == user.id:
        raise ApprovalError("You cannot approve your own request")
    if not is_approver(user):
        raise ApprovalError("Only the principal or school admin can decide approvals")

    subject = _load_subject(db, approval)
    if approval.subject_type == "expense" and subject is None:
        raise ApprovalError("The expense attached to this request no longer exists")

    if subject is not None:
        if approval.subject_type == "expense":
            subject.approval_status = decision
            subject.approved_by = user.id
            subject.approved_at = datetime.now(UTC)
            subject.approval_note = note
            if decision == "approved":
                # First time this expense touches the money: post it now.
                post_expense(db, subject, entered_by=user.id)
        elif approval.subject_type == "payroll":
            if decision == "approved":
                if subject.status not in ("draft", "submitted"):
                    raise ApprovalError(f"A {subject.status} payroll run cannot be approved")
                subject.status = "approved"
                subject.approved_by = user.id
                subject.approved_at = datetime.now(UTC)
                _finalize_run_salaries(db, subject)
            else:
                subject.status = "draft"
        elif approval.subject_type == "concession":
            subject.approval_status = decision
            # Concessions only reduce invoices once they are approved.
            subject.is_active = decision == "approved"

    approval.status = decision
    approval.decided_by = user.id
    approval.decided_at = datetime.now(UTC)
    approval.note = note
    audit(
        db,
        approval.school_id,
        user.id,
        f"approval.{decision}",
        approval.subject_type,
        approval.subject_id,
        f"{approval.title} ({approval.requested_amount}) {('- ' + note) if note else ''}",
    )
    db.flush()
    return approval


def submit_concession_for_approval(
    db: Session,
    *,
    school_id: int,
    concession: FeeConcession,
    threshold: float,
    requested_by: int | None,
) -> FinancialApproval | None:
    """Hold a large concession inactive until an approver signs it off."""
    value = float(concession.value or 0)
    large = (concession.concession_type == "fixed" and value >= threshold) or (
        concession.concession_type == "percent" and value >= 50
    )
    if not large:
        return None
    concession.is_active = False
    concession.approval_status = "pending"
    student = concession.student
    name = f"{student.first_name} {student.last_name}".strip() if student else "student"
    return create_approval(
        db,
        school_id=school_id,
        subject_type="concession",
        subject_id=concession.id,
        title=f"Fee concession - {name}",
        amount=value,
        threshold=threshold,
        requested_by=requested_by,
    )
