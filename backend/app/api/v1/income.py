"""Other Income module - money received outside the fee system.

A fee payment must NEVER be recorded here as well: fee collection posts its own
financial transaction. Only genuinely non-fee receipts belong in this router.
"""

from datetime import date

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_permission
from app.crud.income import (
    category_totals,
    count_income,
    create_income_category,
    create_income_transaction,
    delete_income_category,
    delete_income_transaction,
    get_income_categories,
    get_income_category,
    get_income_transaction,
    get_income_transactions,
    update_income_category,
    update_income_transaction,
)
from app.models.school import School
from app.models.user import User
from app.schemas.income import (
    IncomeCategoryCreate,
    IncomeCategoryResponse,
    IncomeCategoryUpdate,
    IncomeTransactionCreate,
    IncomeTransactionResponse,
    IncomeTransactionUpdate,
)
from app.services.ledger import audit
from app.services.uploads import save_finance_attachment

router = APIRouter(prefix="/income", tags=["Income"])

PAYMENT_METHODS = ("cash", "bank", "bank_transfer", "cheque", "online", "other")


def _category_response(row, totals: dict | None = None) -> IncomeCategoryResponse:
    response = IncomeCategoryResponse.model_validate(row)
    if totals and row.id in totals:
        response.transaction_count, response.total_amount = totals[row.id]
    return response


def _transaction_response(row) -> IncomeTransactionResponse:
    response = IncomeTransactionResponse.model_validate(row)
    if row.category:
        response.category_name = row.category.name
    if row.receiver:
        response.received_by_name = f"{row.receiver.first_name} {row.receiver.last_name}".strip()
    return response


def _load_category(db: Session, category_id: int, school_id: int):
    row = get_income_category(db, category_id)
    if not row or row.school_id != school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Income category not found")
    return row


def _load_transaction(db: Session, transaction_id: int, school_id: int):
    row = get_income_transaction(db, transaction_id)
    if not row or row.school_id != school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Income entry not found")
    return row


# ------------------------------- categories -------------------------------- #


@router.get("/categories", response_model=list[IncomeCategoryResponse])
def list_income_categories(
    include_inactive: bool = False,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_income")),
):
    rows = get_income_categories(db, current_user.school_id, include_inactive=include_inactive)
    totals = category_totals(db, current_user.school_id)
    return [_category_response(row, totals) for row in rows]


@router.post("/categories", response_model=IncomeCategoryResponse, status_code=status.HTTP_201_CREATED)
def create_category(
    data: IncomeCategoryCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_income")),
):
    row = create_income_category(db, data, current_user.school_id)
    audit(db, current_user.school_id, current_user.id, "income.category_created", "income_category", row.id, row.name)
    db.commit()
    return _category_response(row)


@router.patch("/categories/{category_id}", response_model=IncomeCategoryResponse)
def update_category(
    category_id: int,
    data: IncomeCategoryUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_income")),
):
    row = _load_category(db, category_id, current_user.school_id)
    row = update_income_category(db, row, data)
    return _category_response(row)


@router.delete("/categories/{category_id}", response_model=IncomeCategoryResponse)
def delete_category(
    category_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("delete_income")),
):
    row = _load_category(db, category_id, current_user.school_id)
    used = count_income(db, current_user.school_id, category_id=row.id)
    if used:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This category already has income entries; deactivate it instead of deleting",
        )
    delete_income_category(db, row)
    return _category_response(row)


# ----------------------------- transactions -------------------------------- #


@router.get("/transactions", response_model=list[IncomeTransactionResponse])
def list_income_transactions(
    from_date: date | None = None,
    to_date: date | None = None,
    category_id: int | None = None,
    payment_method: str | None = None,
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_income")),
):
    rows = get_income_transactions(
        db,
        school_id=current_user.school_id,
        from_date=from_date,
        to_date=to_date,
        category_id=category_id,
        payment_method=payment_method,
        skip=skip,
        limit=limit,
    )
    return [_transaction_response(row) for row in rows]


@router.get("/transactions/count")
def count_income_transactions(
    from_date: date | None = None,
    to_date: date | None = None,
    category_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_income")),
):
    return {
        "count": count_income(db, current_user.school_id, from_date=from_date, to_date=to_date, category_id=category_id)
    }


@router.post("/transactions", response_model=IncomeTransactionResponse, status_code=status.HTTP_201_CREATED)
def create_transaction(
    data: IncomeTransactionCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_income")),
):
    if data.payment_method not in PAYMENT_METHODS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"payment_method must be one of {', '.join(PAYMENT_METHODS)}",
        )
    category = get_income_category(db, data.income_category_id)
    if not category or category.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Income category not found")
    row = create_income_transaction(db, data, current_user.school_id, received_by=current_user.id)
    audit(
        db,
        current_user.school_id,
        current_user.id,
        "income.created",
        "income",
        row.id,
        f"{row.amount} {row.payment_method}",
    )
    db.commit()
    db.refresh(row)
    return _transaction_response(row)


@router.patch("/transactions/{transaction_id}", response_model=IncomeTransactionResponse)
def update_transaction(
    transaction_id: int,
    data: IncomeTransactionUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_income")),
):
    row = _load_transaction(db, transaction_id, current_user.school_id)
    payload = data.model_dump(exclude_unset=True)
    if payload.get("payment_method") is not None and payload["payment_method"] not in PAYMENT_METHODS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"payment_method must be one of {', '.join(PAYMENT_METHODS)}",
        )
    if payload.get("income_category_id") is not None:
        category = get_income_category(db, payload["income_category_id"])
        if not category or category.school_id != current_user.school_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Income category not found")
    row = update_income_transaction(db, row, data)
    audit(db, current_user.school_id, current_user.id, "income.updated", "income", row.id, None)
    db.commit()
    db.refresh(row)
    return _transaction_response(row)


@router.delete("/transactions/{transaction_id}", response_model=IncomeTransactionResponse)
def delete_transaction(
    transaction_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("delete_income")),
):
    row = _load_transaction(db, transaction_id, current_user.school_id)
    response = _transaction_response(row)
    audit(db, current_user.school_id, current_user.id, "income.deleted", "income", row.id, f"{row.amount}")
    delete_income_transaction(db, row)
    return response


@router.post("/transactions/{transaction_id}/attachment", response_model=IncomeTransactionResponse)
async def upload_attachment(
    transaction_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_income")),
):
    row = _load_transaction(db, transaction_id, current_user.school_id)
    content = await file.read()
    try:
        url = save_finance_attachment("income", current_user.school_id, file.filename, content)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    row.attachment = url
    db.commit()
    db.refresh(row)
    return _transaction_response(row)
