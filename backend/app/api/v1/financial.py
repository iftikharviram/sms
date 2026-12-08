"""Cash book, bank book, account ledger and internal transfers.

A cash-to-bank deposit is a TRANSFER: `post_transfer()` writes one credit and
one debit under the same entry_group, so the two books always reconcile and
nothing here is ever counted as income.
"""

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_permission
from app.crud.finance_settings import get_finance_settings, update_finance_settings
from app.models.financial import FinancialAccount, FinancialAuditLog, FinancialTransaction, FinancialTransfer
from app.models.user import User
from app.schemas.financial import (
    FinanceSettings,
    FinanceSettingsUpdate,
    FinancialAccountCreate,
    FinancialAccountResponse,
    FinancialAccountUpdate,
    FinancialTransactionResponse,
    FinancialTransferCreate,
    FinancialTransferResponse,
)
from app.services.finance_report import resolve_period
from app.services.ledger import audit, balance, book, ensure_accounts, post_transfer

router = APIRouter(prefix="/financial", tags=["Financial"])


# ------------------------------- helpers ---------------------------------- #


def _account_response(db: Session, account: FinancialAccount) -> FinancialAccountResponse:
    response = FinancialAccountResponse.model_validate(account)
    response.balance = balance(db, account.school_id, account)
    return response


def _transaction_response(row: FinancialTransaction) -> FinancialTransactionResponse:
    response = FinancialTransactionResponse.model_validate(row)
    if row.account:
        response.account_name = row.account.name
    if row.entered_by_user:
        response.entered_by_name = f"{row.entered_by_user.first_name} {row.entered_by_user.last_name}".strip()
    return response


def _transfer_response(row: FinancialTransfer) -> FinancialTransferResponse:
    response = FinancialTransferResponse.model_validate(row)
    if row.from_account:
        response.from_account_name = row.from_account.name
    if row.to_account:
        response.to_account_name = row.to_account.name
    if row.creator:
        response.created_by_name = f"{row.creator.first_name} {row.creator.last_name}".strip()
    return response


def _load_account(db: Session, account_id: int, school_id: int) -> FinancialAccount:
    account = db.get(FinancialAccount, account_id)
    if not account or account.school_id != school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Account not found")
    return account


def _resolve_range(period: str, from_date: date | None, to_date: date | None) -> tuple[date, date]:
    try:
        info = resolve_period(period, from_date, to_date)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return info.from_date, info.to_date


# ------------------------------- accounts --------------------------------- #


@router.get("/accounts", response_model=list[FinancialAccountResponse])
def list_accounts(
    include_inactive: bool = False,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_finance")),
):
    ensure_accounts(db, current_user.school_id)
    query = db.query(FinancialAccount).filter(FinancialAccount.school_id == current_user.school_id)
    if not include_inactive:
        query = query.filter(FinancialAccount.is_active.is_(True))
    accounts = query.order_by(FinancialAccount.account_type, FinancialAccount.id).all()
    db.commit()
    return [_account_response(db, account) for account in accounts]


@router.post("/accounts", response_model=FinancialAccountResponse, status_code=status.HTTP_201_CREATED)
def create_account(
    data: FinancialAccountCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("manage_finance")),
):
    if data.account_type not in ("cash", "bank", "wallet", "other"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid account type")
    if (
        db.query(FinancialAccount)
        .filter(FinancialAccount.school_id == current_user.school_id, FinancialAccount.name == data.name)
        .first()
    ):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="An account with this name already exists")
    account = FinancialAccount(school_id=current_user.school_id, created_by=current_user.id, **data.model_dump())
    db.add(account)
    audit(db, current_user.school_id, current_user.id, "account.created", "financial_account", account.id, account.name)
    db.commit()
    db.refresh(account)
    return _account_response(db, account)


@router.patch("/accounts/{account_id}", response_model=FinancialAccountResponse)
def update_account(
    account_id: int,
    data: FinancialAccountUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("manage_finance")),
):
    account = _load_account(db, account_id, current_user.school_id)
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(account, field, value)
    audit(db, current_user.school_id, current_user.id, "account.updated", "financial_account", account.id, account.name)
    db.commit()
    db.refresh(account)
    return _account_response(db, account)


@router.get("/balances")
def balances(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_finance")),
):
    cash, bank = ensure_accounts(db, current_user.school_id)
    db.commit()
    rows = db.query(FinancialAccount).filter(FinancialAccount.school_id == current_user.school_id).all()
    per_account = [_account_response(db, account) for account in rows]
    cash_balance = balance(db, current_user.school_id, cash)
    bank_balance = balance(db, current_user.school_id, bank)
    return {
        "cash_in_hand": cash_balance,
        "bank_balance": bank_balance,
        "total": round(cash_balance + bank_balance, 2),
        "accounts": per_account,
    }


# ----------------------------- transactions -------------------------------- #


@router.get("/transactions", response_model=list[FinancialTransactionResponse])
def list_transactions(
    account_id: int | None = None,
    category: str | None = None,
    source_type: str | None = None,
    status_filter: str | None = Query(default=None, alias="status", pattern="^(posted|reversed)$"),
    from_date: date | None = None,
    to_date: date | None = None,
    search: str | None = None,
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_finance")),
):
    query = db.query(FinancialTransaction).filter(FinancialTransaction.school_id == current_user.school_id)
    if account_id is not None:
        query = query.filter(FinancialTransaction.account_id == account_id)
    if category:
        query = query.filter(FinancialTransaction.category == category)
    if source_type:
        query = query.filter(FinancialTransaction.source_type == source_type)
    if status_filter:
        query = query.filter(FinancialTransaction.status == status_filter)
    if from_date is not None:
        query = query.filter(FinancialTransaction.txn_date >= from_date)
    if to_date is not None:
        query = query.filter(FinancialTransaction.txn_date <= to_date)
    if search:
        query = query.filter(FinancialTransaction.description.ilike(f"%{search}%"))
    rows = (
        query.order_by(FinancialTransaction.txn_date.desc(), FinancialTransaction.id.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )
    return [_transaction_response(row) for row in rows]


def _book_payload(db: Session, school_id: int, account_ids: list[int], from_date: date, to_date: date) -> dict:
    accounts = [db.get(FinancialAccount, aid) for aid in account_ids]
    accounts = [a for a in accounts if a is not None]
    data = book(db, school_id, accounts, from_date, to_date)
    rows = [
        {
            "id": row.id,
            "txn_date": row.txn_date.isoformat(),
            "account_id": row.account_id,
            "account_name": row.account.name if row.account else None,
            "direction": row.direction,
            "amount": row.amount,
            "category": row.category,
            "description": row.description,
            "payment_method": row.payment_method,
            "reference": row.reference,
            "source_type": row.source_type,
            "source_id": row.source_id,
            "entry_group": row.entry_group,
        }
        for row in data["rows"]
    ]
    return {
        "from_date": from_date.isoformat(),
        "to_date": to_date.isoformat(),
        "opening_balance": data["opening_balance"],
        "receipts": data["receipts"],
        "payments": data["payments"],
        "closing_balance": data["closing_balance"],
        "rows": rows,
    }


@router.get("/cash-book")
def cash_book(
    period: str = Query("this_month"),
    from_date: date | None = None,
    to_date: date | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_finance")),
):
    start, end = _resolve_range(period, from_date, to_date)
    cash, _ = ensure_accounts(db, current_user.school_id)
    db.commit()
    payload = _book_payload(db, current_user.school_id, [cash.id], start, end)
    payload["account"] = {"id": cash.id, "name": cash.name}
    return payload


@router.get("/bank-book")
def bank_book(
    period: str = Query("this_month"),
    from_date: date | None = None,
    to_date: date | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_finance")),
):
    start, end = _resolve_range(period, from_date, to_date)
    _, bank = ensure_accounts(db, current_user.school_id)
    db.commit()
    accounts = (
        db.query(FinancialAccount)
        .filter(
            FinancialAccount.school_id == current_user.school_id,
            FinancialAccount.account_type == "bank",
            FinancialAccount.is_active.is_(True),
        )
        .all()
    )
    if not accounts:
        accounts = [bank]
    payload = _book_payload(db, current_user.school_id, [a.id for a in accounts], start, end)
    payload["accounts"] = [{"id": a.id, "name": a.name} for a in accounts]
    return payload


# ------------------------------ transfers ---------------------------------- #


@router.get("/transfers", response_model=list[FinancialTransferResponse])
def list_transfers(
    from_date: date | None = None,
    to_date: date | None = None,
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_finance")),
):
    query = db.query(FinancialTransfer).filter(FinancialTransfer.school_id == current_user.school_id)
    if from_date is not None:
        query = query.filter(FinancialTransfer.transfer_date >= from_date)
    if to_date is not None:
        query = query.filter(FinancialTransfer.transfer_date <= to_date)
    rows = (
        query.order_by(FinancialTransfer.transfer_date.desc(), FinancialTransfer.id.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )
    return [_transfer_response(row) for row in rows]


@router.post("/transfers", response_model=FinancialTransferResponse, status_code=status.HTTP_201_CREATED)
def create_transfer(
    data: FinancialTransferCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("manage_finance")),
):
    if data.method not in ("cash", "bank_transfer", "cheque", "online", "other"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid payment method")
    source = _load_account(db, data.from_account_id, current_user.school_id)
    target = _load_account(db, data.to_account_id, current_user.school_id)
    if source.id == target.id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Choose two different accounts")
    available = balance(db, current_user.school_id, source, as_of=data.transfer_date)
    if data.amount > available + 1e-9:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Not enough balance in {source.name}: {available:.2f} available",
        )

    transfer = FinancialTransfer(
        school_id=current_user.school_id,
        from_account_id=source.id,
        to_account_id=target.id,
        amount=round(float(data.amount), 2),
        transfer_date=data.transfer_date,
        method=data.method,
        reference=data.reference,
        notes=data.notes,
        entry_group="",
        created_by=current_user.id,
        status="completed",
    )
    db.add(transfer)
    db.flush()
    transfer.entry_group = post_transfer(
        db,
        school_id=current_user.school_id,
        from_account_id=source.id,
        to_account_id=target.id,
        amount=transfer.amount,
        txn_date=transfer.transfer_date,
        source_id=transfer.id,
        payment_method=data.method,
        reference=data.reference,
        entered_by=current_user.id,
        description=f"Transfer {source.name} -> {target.name}",
    )
    audit(
        db,
        current_user.school_id,
        current_user.id,
        "transfer.created",
        "transfer",
        transfer.id,
        f"{transfer.amount} {source.name} -> {target.name}",
    )
    db.commit()
    db.refresh(transfer)
    return _transfer_response(transfer)


# ------------------------------- audit log --------------------------------- #


@router.get("/audit-logs")
def list_audit_logs(
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_audit_log")),
):
    rows = (
        db.query(FinancialAuditLog)
        .filter(FinancialAuditLog.school_id == current_user.school_id)
        .order_by(FinancialAuditLog.id.desc())
        .limit(min(limit, 500))
        .all()
    )
    return [
        {
            "id": row.id,
            "action": row.action,
            "subject_type": row.subject_type,
            "subject_id": row.subject_id,
            "detail": row.detail,
            "actor_id": row.actor_id,
            "actor_name": (f"{row.actor.first_name} {row.actor.last_name}".strip() if row.actor else None),
            "created_at": row.created_at.isoformat() if row.created_at else None,
        }
        for row in rows
    ]


# ----------------------------- documents ---------------------------------- #


@router.get("/documents")
def list_documents(
    limit: int = 200,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_finance")),
):
    """Every stored finance attachment (expense receipts + income slips)."""
    from app.models.expense import Expense
    from app.models.income import IncomeTransaction

    documents: list[dict] = []
    for expense in (
        db.query(Expense)
        .filter(
            Expense.school_id == current_user.school_id,
            Expense.attachment.isnot(None),
            Expense.attachment != "",
        )
        .order_by(Expense.id.desc())
        .limit(limit)
        .all()
    ):
        documents.append(
            {
                "id": expense.id,
                "kind": "expense",
                "title": expense.description,
                "amount": expense.amount,
                "doc_date": expense.expense_date.isoformat(),
                "file_name": expense.attachment.split("/")[-1],
                "url": expense.attachment,
                "category": expense.category.name if expense.category else None,
                "created_by": _user_display(db, expense.created_by),
            }
        )
    for income in (
        db.query(IncomeTransaction)
        .filter(
            IncomeTransaction.school_id == current_user.school_id,
            IncomeTransaction.attachment.isnot(None),
            IncomeTransaction.attachment != "",
        )
        .order_by(IncomeTransaction.id.desc())
        .limit(limit)
        .all()
    ):
        documents.append(
            {
                "id": income.id,
                "kind": "income",
                "title": income.description,
                "amount": income.amount,
                "doc_date": income.income_date.isoformat(),
                "file_name": income.attachment.split("/")[-1],
                "url": income.attachment,
                "category": income.category.name if income.category else None,
                "created_by": _user_display(db, income.received_by),
            }
        )
    documents.sort(key=lambda item: item["doc_date"], reverse=True)
    return {"count": len(documents), "documents": documents[:limit]}


def _user_display(db: Session, user_id: int | None) -> str | None:
    if not user_id:
        return None
    user = db.get(User, user_id)
    if not user:
        return None
    return f"{user.first_name} {user.last_name}".strip()


# --------------------------- approval thresholds ---------------------------- #


@router.get("/settings", response_model=FinanceSettings)
def read_settings(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_finance")),
):
    return get_finance_settings(db, current_user.school_id)


@router.patch("/settings", response_model=FinanceSettings)
def write_settings(
    data: FinanceSettingsUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_school")),
):
    """Approval thresholds are configured by the School Admin only."""
    school = update_finance_settings(db, current_user.school_id, data)
    audit(
        db,
        current_user.school_id,
        current_user.id,
        "settings.updated",
        "school",
        current_user.school_id,
        str(data.model_dump(exclude_unset=True)),
    )
    db.commit()
    return get_finance_settings(db, school.id)
