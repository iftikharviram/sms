"""Accountant Dashboard: the financial overview shown right after login."""

from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_permission
from app.models.employee import EmployeeSalary
from app.models.expense import Expense
from app.models.fee_invoice import FeeInvoice
from app.models.fee_payment import FeePayment
from app.models.financial import FinancialApproval, FinancialTransaction
from app.models.payroll import SalaryPayment
from app.models.user import User
from app.services.finance_report import get_summary, resolve_period
from app.services.ledger import balance, ensure_accounts

router = APIRouter(prefix="/accountant", tags=["Accountant"])

QUICK_ACTIONS = [
    {"key": "collect_fee", "label": "Collect student fee", "href": "/fees", "perm": "create_feepayment"},
    {"key": "generate_voucher", "label": "Generate fee voucher", "href": "/vouchers", "perm": "view_feeinvoice"},
    {"key": "record_expense", "label": "Record expense", "href": "/expenses", "perm": "create_expense"},
    {"key": "pay_salary", "label": "Pay staff salary", "href": "/payroll", "perm": "pay_salary"},
    {"key": "bank_transaction", "label": "Record bank transaction", "href": "/bank", "perm": "manage_finance"},
    {"key": "view_reports", "label": "View financial reports", "href": "/financial-reports", "perm": "view_report"},
]


def _fee_total(db: Session, school_id: int, from_date: date, to_date: date) -> float:
    value = (
        db.query(func.coalesce(func.sum(FeePayment.amount_paid), 0))
        .filter(
            FeePayment.school_id == school_id,
            FeePayment.payment_date >= from_date,
            FeePayment.payment_date <= to_date,
            FeePayment.payment_method != "wallet",
        )
        .scalar()
        or 0
    )
    return round(float(value), 2)


def _expense_total(db: Session, school_id: int, from_date: date, to_date: date) -> float:
    value = (
        db.query(func.coalesce(func.sum(Expense.amount), 0))
        .filter(
            Expense.school_id == school_id,
            Expense.status == "active",
            Expense.approval_status.notin_(("pending", "rejected")),
            Expense.expense_date >= from_date,
            Expense.expense_date <= to_date,
        )
        .scalar()
        or 0
    )
    return round(float(value), 2)


def _salary_payable(db: Session, school_id: int) -> float:
    """Every calculated salary line minus what has already been paid out."""
    salaries = db.query(EmployeeSalary).filter(EmployeeSalary.school_id == school_id).all()
    if not salaries:
        return 0.0
    paid: dict[int, float] = {}
    for payment in (
        db.query(SalaryPayment)
        .filter(
            SalaryPayment.school_id == school_id, SalaryPayment.status == "paid", SalaryPayment.salary_id.isnot(None)
        )
        .all()
    ):
        paid[payment.salary_id] = paid.get(payment.salary_id, 0.0) + float(payment.amount)
    return round(sum(max(float(s.net_salary) - paid.get(s.id, 0.0), 0.0) for s in salaries), 2)


@router.get("/dashboard")
def accountant_dashboard(
    period: str = Query("this_month"),
    from_date: date | None = None,
    to_date: date | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_finance")),
):
    school_id = current_user.school_id
    today = date.today()
    month_start = today.replace(day=1)

    try:
        info = resolve_period(period, from_date, to_date)
    except ValueError:
        info = resolve_period("this_month", None, None)

    cash, bank = ensure_accounts(db, school_id)
    db.commit()
    cash_balance = balance(db, school_id, cash)
    bank_balance = balance(db, school_id, bank)

    outstanding = (
        db.query(func.coalesce(func.sum(FeeInvoice.amount - FeeInvoice.paid_amount), 0))
        .filter(FeeInvoice.school_id == school_id, FeeInvoice.status != "paid")
        .scalar()
        or 0
    )
    pending_approvals = (
        db.query(func.count(FinancialApproval.id))
        .filter(FinancialApproval.school_id == school_id, FinancialApproval.status == "pending")
        .scalar()
        or 0
    )

    summary = get_summary(db, school_id, info.period, info.from_date, info.to_date)
    period_income = summary.income.total_income
    period_expense = summary.expenses.total

    recent = (
        db.query(FinancialTransaction)
        .filter(FinancialTransaction.school_id == school_id, FinancialTransaction.status == "posted")
        .order_by(FinancialTransaction.txn_date.desc(), FinancialTransaction.id.desc())
        .limit(8)
        .all()
    )

    return {
        "today_fee_collection": _fee_total(db, school_id, today, today),
        "monthly_fee_collection": _fee_total(db, school_id, month_start, today),
        "outstanding_fees": round(float(outstanding), 2),
        "today_expenses": _expense_total(db, school_id, today, today),
        "monthly_expenses": _expense_total(db, school_id, month_start, today),
        "salary_payable": _salary_payable(db, school_id),
        "cash_in_hand": cash_balance,
        "bank_balance": bank_balance,
        "net_income": round(period_income - period_expense, 2),
        "pending_approvals": int(pending_approvals),
        "period": {
            "period": info.period,
            "label": info.label,
            "from_date": info.from_date.isoformat(),
            "to_date": info.to_date.isoformat(),
            "income": period_income,
            "expenses": period_expense,
            "net": round(period_income - period_expense, 2),
        },
        "income_breakdown": [
            {"label": "Fee collection", "amount": summary.income.fee_collected},
            {"label": "Store sales", "amount": summary.income.store_sales},
            {"label": "Penalties", "amount": summary.income.penalty_income},
        ],
        "expense_breakdown": [
            {"label": row.category, "amount": row.amount, "kind": row.kind} for row in summary.expenses.by_category
        ],
        "quick_actions": QUICK_ACTIONS,
        "recent_transactions": [
            {
                "id": row.id,
                "txn_date": row.txn_date.isoformat(),
                "direction": row.direction,
                "amount": row.amount,
                "category": row.category,
                "description": row.description,
                "account_name": row.account.name if row.account else None,
            }
            for row in recent
        ],
    }
