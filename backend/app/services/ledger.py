"""The double-entry ledger every Accountant Portal screen is built on.

Design notes
------------
* One `financial_transactions` row per account movement. A transfer writes two
  rows that share an `entry_group`, so cash book and bank book always reconcile.
* Posting is **idempotent per source**: `post()` refuses to write a second row
  for the same (source_type, source_id, account, direction). That lets fee
  collection, expense entry, payroll and transfers each call the ledger from
  their own code path without ever double-counting, and lets the startup
  backfill fill gaps safely.
* "Cash to bank" is a transfer, never income - only `post_transfer()` writes
  the pair, and nothing here feeds the income & expenditure report (that reads
  the source tables, exactly as it did before this ledger existed).
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import case, func
from sqlalchemy.orm import Session

from app.models.financial import FinancialAccount, FinancialTransaction

# payment method -> which pot of money it touched
BANK_METHODS = {"bank", "bank_transfer", "cheque", "online", "card", "mobile"}
CASH_METHODS = {"cash", "other"}

DEFAULT_CASH_NAME = "Cash in Hand"
DEFAULT_BANK_NAME = "Bank Account"


def is_approver(user) -> bool:
    """May this login decide approvals? Superusers, Admin and Principal."""
    if user is None:
        return False
    if getattr(user, "is_superuser", False):
        return True
    role = getattr(user, "role", None)
    return bool(role and role.name in ("Admin", "Principal"))


def bank_payment_details(db: Session, school_id: int | None) -> dict[str, str] | None:
    """The account a parent should deposit fee into, or None.

    Printed on the fee challan alongside the PSID so a parent can also pay by
    direct deposit / transfer into the school's own account. Selection mirrors
    `ensure_accounts` - the default bank account first, then any other - but
    this is deliberately **read-only**: downloading a challan must never
    create a row the way `ensure_accounts` does.

    Returns None when the school has no active bank account, or when every
    one it has was left without a number. An empty label would read as
    "details exist but are hidden"; printing nothing says plainly that this
    school collects by PSID only.
    """
    if not school_id:
        return None
    accounts = (
        db.query(FinancialAccount)
        .filter(FinancialAccount.school_id == school_id, FinancialAccount.is_active.is_(True))
        .order_by(FinancialAccount.id)
        .all()
    )
    # Only accounts that actually carry a number are candidates. The default
    # row is the one `ensure_accounts` auto-creates on first use and leaves
    # blank, so taking it first would mask a real account the school filled
    # in later on a non-default row - the number would never reach the sheet.
    numbered = [a for a in accounts if a.account_type == "bank" and (a.account_number or "").strip()]
    if not numbered:
        return None
    bank = next((a for a in numbered if a.is_default), None) or numbered[0]
    return {
        "bank_name": (bank.bank_name or "").strip(),
        "account_number": bank.account_number.strip(),
    }


def ensure_accounts(db: Session, school_id: int) -> tuple[FinancialAccount, FinancialAccount]:
    """Return (cash, bank), creating the school's default accounts on first use."""
    accounts = (
        db.query(FinancialAccount)
        .filter(FinancialAccount.school_id == school_id, FinancialAccount.is_active.is_(True))
        .all()
    )
    cash = next((a for a in accounts if a.account_type == "cash" and a.is_default), None)
    bank = next((a for a in accounts if a.account_type == "bank" and a.is_default), None)
    if cash is None:
        cash = next((a for a in accounts if a.account_type == "cash"), None)
    if bank is None:
        bank = next((a for a in accounts if a.account_type == "bank"), None)
    if cash is None:
        cash = FinancialAccount(
            school_id=school_id, name=DEFAULT_CASH_NAME, account_type="cash", is_default=True, opening_balance=0.0
        )
        db.add(cash)
        db.flush()
    if bank is None:
        bank = FinancialAccount(
            school_id=school_id, name=DEFAULT_BANK_NAME, account_type="bank", is_default=True, opening_balance=0.0
        )
        db.add(bank)
        db.flush()
    return cash, bank


def account_for_method(db: Session, school_id: int, method: str | None) -> FinancialAccount:
    """Map a payment method onto the account it belongs to."""
    cash, bank = ensure_accounts(db, school_id)
    if (method or "cash") in BANK_METHODS:
        return bank
    return cash


def post(
    db: Session,
    *,
    school_id: int,
    account_id: int,
    direction: str,
    amount: float,
    txn_date: date,
    category: str,
    description: str = "",
    payment_method: str | None = None,
    reference: str | None = None,
    source_type: str | None = None,
    source_id: int | None = None,
    entered_by: int | None = None,
    entry_group: str | None = None,
) -> FinancialTransaction | None:
    """Write one ledger row. Idempotent: an existing row for the same source,
    account and direction is returned untouched instead of duplicated."""
    if amount is None or amount <= 0:
        return None
    if source_type is not None and source_id is not None:
        existing = (
            db.query(FinancialTransaction)
            .filter(
                FinancialTransaction.school_id == school_id,
                FinancialTransaction.source_type == source_type,
                FinancialTransaction.source_id == source_id,
                FinancialTransaction.account_id == account_id,
                FinancialTransaction.direction == direction,
            )
            .first()
        )
        if existing is not None:
            return existing

    row = FinancialTransaction(
        school_id=school_id,
        account_id=account_id,
        entry_group=entry_group or uuid.uuid4().hex,
        direction=direction,
        amount=round(float(amount), 2),
        txn_date=txn_date,
        category=category,
        description=(description or "")[:255],
        payment_method=payment_method,
        reference=reference,
        source_type=source_type,
        source_id=source_id,
        status="posted",
        entered_by=entered_by,
    )
    db.add(row)
    db.flush()
    return row


def post_transfer(
    db: Session,
    *,
    school_id: int,
    from_account_id: int,
    to_account_id: int,
    amount: float,
    txn_date: date,
    source_id: int,
    payment_method: str | None = None,
    reference: str | None = None,
    entered_by: int | None = None,
    description: str = "Account transfer",
) -> str:
    """Credit the source and debit the target under one `entry_group`."""
    group = uuid.uuid4().hex
    post(
        db,
        school_id=school_id,
        account_id=from_account_id,
        direction="credit",
        amount=amount,
        txn_date=txn_date,
        category="transfer",
        description=description,
        payment_method=payment_method,
        reference=reference,
        source_type="transfer",
        source_id=source_id,
        entered_by=entered_by,
        entry_group=group,
    )
    post(
        db,
        school_id=school_id,
        account_id=to_account_id,
        direction="debit",
        amount=amount,
        txn_date=txn_date,
        category="transfer",
        description=description,
        payment_method=payment_method,
        reference=reference,
        source_type="transfer",
        source_id=source_id,
        entered_by=entered_by,
        entry_group=group,
    )
    return group


def balance(db: Session, school_id: int, account: FinancialAccount, as_of: date | None = None) -> float:
    """opening balance +/- every posted movement (debits add, credits remove)."""
    query = db.query(
        func.coalesce(
            func.sum(
                case(
                    (FinancialTransaction.direction == "debit", FinancialTransaction.amount),
                    else_=-FinancialTransaction.amount,
                )
            ),
            0.0,
        )
    ).filter(
        FinancialTransaction.school_id == school_id,
        FinancialTransaction.account_id == account.id,
        FinancialTransaction.status == "posted",
    )
    if as_of is not None:
        query = query.filter(FinancialTransaction.txn_date <= as_of)
    return round(float(account.opening_balance or 0.0) + float(query.scalar() or 0.0), 2)


def reverse_source(
    db: Session,
    school_id: int,
    source_type: str,
    source_id: int,
    reason: str,
    actor_id: int | None = None,
) -> int:
    """Void every posted row that came from a source record. Keeps the audit
    trail (rows stay, marked `reversed`) instead of deleting history."""
    rows = (
        db.query(FinancialTransaction)
        .filter(
            FinancialTransaction.school_id == school_id,
            FinancialTransaction.source_type == source_type,
            FinancialTransaction.source_id == source_id,
            FinancialTransaction.status == "posted",
        )
        .all()
    )
    for row in rows:
        row.status = "reversed"
        row.reversed_at = datetime.now(UTC)
        row.reversal_reason = (reason or "")[:500]
        if actor_id is not None:
            row.entered_by = actor_id
    if rows:
        db.flush()
    return len(rows)


def sync_source_amount(
    db: Session,
    school_id: int,
    source_type: str,
    source_id: int,
    *,
    amount: float,
    account_id: int,
    txn_date: date,
    description: str = "",
    payment_method: str | None = None,
) -> None:
    """Keep the ledger row in step when the source record is edited."""
    rows = (
        db.query(FinancialTransaction)
        .filter(
            FinancialTransaction.school_id == school_id,
            FinancialTransaction.source_type == source_type,
            FinancialTransaction.source_id == source_id,
            FinancialTransaction.status == "posted",
        )
        .all()
    )
    if not rows:
        return
    row = rows[0]
    row.amount = round(float(amount), 2)
    row.account_id = account_id
    row.txn_date = txn_date
    row.description = (description or row.description or "")[:255]
    row.payment_method = payment_method or row.payment_method
    for extra in rows[1:]:
        extra.status = "reversed"
        extra.reversed_at = datetime.now(UTC)
        extra.reversal_reason = "Superseded by edit"
    db.flush()


def audit(
    db: Session,
    school_id: int,
    actor_id: int | None,
    action: str,
    subject_type: str | None = None,
    subject_id: int | None = None,
    detail: str | None = None,
) -> None:
    from app.models.financial import FinancialAuditLog

    db.add(
        FinancialAuditLog(
            school_id=school_id,
            actor_id=actor_id,
            action=action,
            subject_type=subject_type,
            subject_id=subject_id,
            detail=(detail or "")[:2000] or None,
        )
    )
    db.flush()


# --------------------------------------------------------------------------- #
# Source-record helpers - one call from each money-writing code path
# --------------------------------------------------------------------------- #


def post_fee_collection(db: Session, payment) -> FinancialTransaction | None:
    """Fee collection auto-creates its financial transaction (spec 3).

    Wallet applications are skipped: that money was already posted when the
    original payment arrived, so posting again would double-count.
    """
    if payment is None or (payment.payment_method or "") == "wallet":
        return None
    invoice = payment.invoice
    description = f"Fee collection {invoice.invoice_number if invoice else ''}".strip()
    return post(
        db,
        school_id=payment.school_id,
        account_id=account_for_method(db, payment.school_id, payment.payment_method).id,
        direction="debit",
        amount=payment.amount_paid,
        txn_date=payment.payment_date,
        category="fee",
        description=description,
        payment_method=payment.payment_method,
        reference=payment.receipt_number,
        source_type="fee_payment",
        source_id=payment.id,
        entered_by=payment.received_by,
    )


def post_expense(db: Session, expense, entered_by: int | None = None) -> FinancialTransaction | None:
    if expense is None or expense.status != "active" or expense.approval_status == "pending":
        return None
    return post(
        db,
        school_id=expense.school_id,
        account_id=account_for_method(db, expense.school_id, expense.payment_method).id,
        direction="credit",
        amount=expense.amount,
        txn_date=expense.expense_date,
        category="expense",
        description=expense.description,
        payment_method=expense.payment_method,
        reference=expense.reference,
        source_type="expense",
        source_id=expense.id,
        entered_by=entered_by if entered_by is not None else expense.created_by,
    )


def post_income(db: Session, income, entered_by: int | None = None) -> FinancialTransaction | None:
    if income is None:
        return None
    category_name = income.category.name if income.category else "Other income"
    return post(
        db,
        school_id=income.school_id,
        account_id=account_for_method(db, income.school_id, income.payment_method).id,
        direction="debit",
        amount=income.amount,
        txn_date=income.income_date,
        category="income",
        description=f"{category_name}: {income.description}",
        payment_method=income.payment_method,
        reference=income.reference,
        source_type="income",
        source_id=income.id,
        entered_by=entered_by if entered_by is not None else income.received_by,
    )


def post_salary_payment(db: Session, payment, entered_by: int | None = None) -> FinancialTransaction | None:
    if payment is None or payment.status != "paid":
        return None
    teacher = payment.teacher
    name = f"{teacher.first_name} {teacher.last_name}".strip() if teacher else "Staff"
    return post(
        db,
        school_id=payment.school_id,
        account_id=account_for_method(db, payment.school_id, payment.payment_method).id,
        direction="credit",
        amount=payment.amount,
        txn_date=payment.payment_date,
        category="salary",
        description=f"Salary payment - {name}",
        payment_method=payment.payment_method,
        reference=payment.reference,
        source_type="salary_payment",
        source_id=payment.id,
        entered_by=entered_by if entered_by is not None else payment.paid_by,
    )


def book(
    db: Session,
    school_id: int,
    accounts: list[FinancialAccount],
    from_date: date,
    to_date: date,
) -> dict:
    """Cash book / bank book for a date range: opening, rows, closing."""
    account_ids = [a.id for a in accounts]
    opening = 0.0
    for account in accounts:
        opening += balance(db, school_id, account, as_of=from_date - timedelta(days=1))

    rows: list[FinancialTransaction] = []
    if account_ids:
        rows = (
            db.query(FinancialTransaction)
            .filter(
                FinancialTransaction.school_id == school_id,
                FinancialTransaction.account_id.in_(account_ids),
                FinancialTransaction.txn_date >= from_date,
                FinancialTransaction.txn_date <= to_date,
                FinancialTransaction.status == "posted",
            )
            .order_by(FinancialTransaction.txn_date, FinancialTransaction.id)
            .all()
        )

    receipts = sum(r.amount for r in rows if r.direction == "debit")
    payments = sum(r.amount for r in rows if r.direction == "credit")
    return {
        "opening_balance": round(opening, 2),
        "receipts": round(receipts, 2),
        "payments": round(payments, 2),
        "closing_balance": round(opening + receipts - payments, 2),
        "rows": rows,
    }
