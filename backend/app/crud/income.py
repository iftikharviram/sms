"""CRUD for the Other Income module (categories + transactions)."""

from __future__ import annotations

from datetime import date

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.income import IncomeCategory, IncomeTransaction
from app.schemas.income import (
    IncomeCategoryCreate,
    IncomeCategoryUpdate,
    IncomeTransactionCreate,
    IncomeTransactionUpdate,
)

# The school's standard non-fee income heads (seeded per school on first use,
# because seed.py must never be run against an existing database).
DEFAULT_INCOME_CATEGORIES = [
    ("Admission Charges", "One-time admission / registration money"),
    ("Registration Charges", "Registration and re-registration fees"),
    ("Transport Income", "Transport charges collected outside fee invoices"),
    ("Examination Charges", "Exam form / re-checking charges"),
    ("Certificate Charges", "Character, bonafide and duplicate certificates"),
    ("Donations", "Donations and Zakat given to the school"),
    ("Other Income", "Miscellaneous receipts"),
]


def ensure_default_income_categories(db: Session, school_id: int) -> list[IncomeCategory]:
    existing = {c.name for c in db.query(IncomeCategory).filter(IncomeCategory.school_id == school_id).all()}
    created = []
    for name, description in DEFAULT_INCOME_CATEGORIES:
        if name in existing:
            continue
        row = IncomeCategory(school_id=school_id, name=name, description=description, is_default=True)
        db.add(row)
        created.append(row)
    if created:
        # Commit immediately: the seeding runs on a READ path too, and the next
        # request opens a fresh session that would otherwise never see them.
        db.commit()
    return created


def get_income_category(db: Session, category_id: int) -> IncomeCategory | None:
    return db.query(IncomeCategory).filter(IncomeCategory.id == category_id).first()


def get_income_categories(db: Session, school_id: int, include_inactive: bool = False) -> list[IncomeCategory]:
    ensure_default_income_categories(db, school_id)
    query = db.query(IncomeCategory).filter(IncomeCategory.school_id == school_id)
    if not include_inactive:
        query = query.filter(IncomeCategory.is_active.is_(True))
    return query.order_by(IncomeCategory.name).all()


def create_income_category(db: Session, data: IncomeCategoryCreate, school_id: int) -> IncomeCategory:
    ensure_default_income_categories(db, school_id)
    row = IncomeCategory(school_id=school_id, **data.model_dump())
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def update_income_category(db: Session, row: IncomeCategory, data: IncomeCategoryUpdate) -> IncomeCategory:
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(row, field, value)
    db.commit()
    db.refresh(row)
    return row


def delete_income_category(db: Session, row: IncomeCategory) -> None:
    db.delete(row)
    db.commit()


def get_income_transaction(db: Session, transaction_id: int) -> IncomeTransaction | None:
    return db.query(IncomeTransaction).filter(IncomeTransaction.id == transaction_id).first()


def get_income_transactions(
    db: Session,
    school_id: int,
    from_date: date | None = None,
    to_date: date | None = None,
    category_id: int | None = None,
    payment_method: str | None = None,
    skip: int = 0,
    limit: int = 100,
) -> list[IncomeTransaction]:
    query = db.query(IncomeTransaction).filter(IncomeTransaction.school_id == school_id)
    if from_date is not None:
        query = query.filter(IncomeTransaction.income_date >= from_date)
    if to_date is not None:
        query = query.filter(IncomeTransaction.income_date <= to_date)
    if category_id is not None:
        query = query.filter(IncomeTransaction.income_category_id == category_id)
    if payment_method is not None:
        query = query.filter(IncomeTransaction.payment_method == payment_method)
    return (
        query.order_by(IncomeTransaction.income_date.desc(), IncomeTransaction.id.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )


def count_income(
    db: Session,
    school_id: int,
    from_date: date | None = None,
    to_date: date | None = None,
    category_id: int | None = None,
) -> int:
    query = db.query(func.count(IncomeTransaction.id)).filter(IncomeTransaction.school_id == school_id)
    if from_date is not None:
        query = query.filter(IncomeTransaction.income_date >= from_date)
    if to_date is not None:
        query = query.filter(IncomeTransaction.income_date <= to_date)
    if category_id is not None:
        query = query.filter(IncomeTransaction.income_category_id == category_id)
    return int(query.scalar() or 0)


def category_totals(
    db: Session, school_id: int, from_date: date | None = None, to_date: date | None = None
) -> dict[int, tuple[int, float]]:
    query = db.query(
        IncomeTransaction.income_category_id,
        func.count(IncomeTransaction.id),
        func.coalesce(func.sum(IncomeTransaction.amount), 0.0),
    ).filter(IncomeTransaction.school_id == school_id)
    if from_date is not None:
        query = query.filter(IncomeTransaction.income_date >= from_date)
    if to_date is not None:
        query = query.filter(IncomeTransaction.income_date <= to_date)
    return {row[0]: (int(row[1]), float(row[2])) for row in query.group_by(IncomeTransaction.income_category_id).all()}


def create_income_transaction(
    db: Session,
    data: IncomeTransactionCreate,
    school_id: int,
    received_by: int | None,
) -> IncomeTransaction:
    row = IncomeTransaction(school_id=school_id, received_by=received_by, **data.model_dump())
    db.add(row)
    db.flush()
    from app.services.ledger import post_income

    post_income(db, row, entered_by=received_by)
    db.commit()
    db.refresh(row)
    return row


def update_income_transaction(db: Session, row: IncomeTransaction, data: IncomeTransactionUpdate) -> IncomeTransaction:
    changed = data.model_dump(exclude_unset=True)
    for field, value in changed.items():
        setattr(row, field, value)

    if {"amount", "payment_method", "income_date", "description"} & set(changed):
        from app.services.ledger import account_for_method, sync_source_amount

        sync_source_amount(
            db,
            row.school_id,
            "income",
            row.id,
            amount=row.amount,
            account_id=account_for_method(db, row.school_id, row.payment_method).id,
            txn_date=row.income_date,
            description=f"{row.category.name if row.category else 'Other income'}: {row.description}",
            payment_method=row.payment_method,
        )

    db.commit()
    db.refresh(row)
    return row


def delete_income_transaction(db: Session, row: IncomeTransaction) -> None:
    from app.services.ledger import reverse_source

    reverse_source(db, row.school_id, "income", row.id, "Income entry deleted")
    db.delete(row)
    db.commit()
