from datetime import UTC, date, datetime

from sqlalchemy.orm import Session

from app.models.expense import Expense
from app.models.financial import FinancialTransaction
from app.schemas.expense import ExpenseCreate, ExpenseUpdate


def get_expense(db: Session, expense_id: int) -> Expense | None:
    return db.query(Expense).filter(Expense.id == expense_id).first()


def get_expenses(
    db: Session,
    school_id: int,
    from_date: date | None = None,
    to_date: date | None = None,
    category_id: int | None = None,
    payment_method: str | None = None,
    status: str | None = None,
    approval_status: str | None = None,
    skip: int = 0,
    limit: int = 100,
) -> list[Expense]:
    query = db.query(Expense).filter(Expense.school_id == school_id)
    if from_date is not None:
        query = query.filter(Expense.expense_date >= from_date)
    if to_date is not None:
        query = query.filter(Expense.expense_date <= to_date)
    if category_id is not None:
        query = query.filter(Expense.expense_category_id == category_id)
    if payment_method is not None:
        query = query.filter(Expense.payment_method == payment_method)
    if status is not None:
        query = query.filter(Expense.status == status)
    if approval_status is not None:
        query = query.filter(Expense.approval_status == approval_status)
    return query.order_by(Expense.expense_date.desc(), Expense.id.desc()).offset(skip).limit(limit).all()


def count_expenses(
    db: Session,
    school_id: int,
    from_date: date | None = None,
    to_date: date | None = None,
    category_id: int | None = None,
    payment_method: str | None = None,
    status: str | None = None,
) -> int:
    from sqlalchemy import func

    query = db.query(func.count(Expense.id)).filter(Expense.school_id == school_id)
    if from_date is not None:
        query = query.filter(Expense.expense_date >= from_date)
    if to_date is not None:
        query = query.filter(Expense.expense_date <= to_date)
    if category_id is not None:
        query = query.filter(Expense.expense_category_id == category_id)
    if payment_method is not None:
        query = query.filter(Expense.payment_method == payment_method)
    if status is not None:
        query = query.filter(Expense.status == status)
    return query.scalar() or 0


def create_expense(
    db: Session,
    data: ExpenseCreate,
    school_id: int,
    created_by: int,
    approval_status: str = "none",
    submitted_by: int | None = None,
) -> Expense:
    payload = data.model_dump()
    expense = Expense(
        school_id=school_id,
        created_by=created_by,
        approval_status=approval_status,
        submitted_by=submitted_by,
        **payload,
    )
    db.add(expense)
    db.flush()
    # Approved/below-threshold expenses move money out of cash or bank now.
    from app.services.ledger import post_expense

    post_expense(db, expense, entered_by=created_by)
    db.commit()
    db.refresh(expense)
    return expense


def update_expense(db: Session, expense: Expense, data: ExpenseUpdate) -> Expense:
    changed = data.model_dump(exclude_unset=True)
    for field, value in changed.items():
        setattr(expense, field, value)

    # Keep the ledger row in step when the money part of an expense changes.
    if {"amount", "payment_method", "expense_date", "description", "reference"} & set(changed):
        from app.services.ledger import account_for_method, post_expense, reverse_source, sync_source_amount

        existing = (
            db.query(FinancialTransaction)
            .filter(
                FinancialTransaction.school_id == expense.school_id,
                FinancialTransaction.source_type == "expense",
                FinancialTransaction.source_id == expense.id,
                FinancialTransaction.status == "posted",
            )
            .first()
        )
        if existing is None:
            post_expense(db, expense, entered_by=expense.created_by)
        else:
            sync_source_amount(
                db,
                expense.school_id,
                "expense",
                expense.id,
                amount=expense.amount,
                account_id=account_for_method(db, expense.school_id, expense.payment_method).id,
                txn_date=expense.expense_date,
                description=expense.description,
                payment_method=expense.payment_method,
            )
        if expense.status == "reversed":
            reverse_source(db, expense.school_id, "expense", expense.id, expense.reversal_reason or "Reversed")

    db.commit()
    db.refresh(expense)
    return expense


def reverse_expense(db: Session, expense: Expense, reason: str, reversed_by: int) -> Expense:
    """Soft reversal - the row is kept for audit but dropped from all reports."""
    expense.status = "reversed"
    expense.reversed_at = datetime.now(UTC)
    expense.reversed_by = reversed_by
    expense.reversal_reason = reason
    from app.services.ledger import reverse_source

    reverse_source(db, expense.school_id, "expense", expense.id, reason, actor_id=reversed_by)
    db.commit()
    db.refresh(expense)
    return expense


def delete_expense(db: Session, expense: Expense) -> None:
    from app.services.ledger import reverse_source

    reverse_source(db, expense.school_id, "expense", expense.id, "Expense deleted")
    db.delete(expense)
    db.commit()
