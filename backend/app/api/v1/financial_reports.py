"""The Accountant Portal's financial report suite (spec section 7).

Every report answers to the same filters (today / yesterday / this week /
this month / this year / custom) and can be printed as PDF or downloaded as
Excel. Cash book and bank book read the ledger; the rest read their own
authoritative source tables, exactly like the Income & Expense dashboard.
"""

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_permission
from app.models.expense import Expense
from app.models.fee_invoice import FeeInvoice
from app.models.fee_payment import FeePayment
from app.models.income import IncomeTransaction
from app.models.payroll import SalaryPayment
from app.models.school_class import SchoolClass
from app.models.student import Student
from app.models.user import User
from app.services.finance_report import get_summary, resolve_period
from app.services.ledger import balance, book, ensure_accounts
from app.services.report_export import build_excel, build_pdf

router = APIRouter(prefix="/financial-reports", tags=["Financial Reports"])

REPORTS = (
    "daily-collection",
    "monthly-fee",
    "outstanding",
    "class-wise-collection",
    "expense-category",
    "salary",
    "cash-book",
    "bank-book",
    "income-expenditure",
    "annual",
)

NUMERIC_HINTS = {
    "amount",
    "total",
    "collected",
    "outstanding",
    "balance",
    "income",
    "expense",
    "net",
    "payments",
    "count",
    "receipts",
    "paid",
}


def _columns(rows: list[dict], labels: dict[str, str] | None = None) -> list[dict]:
    labels = labels or {}
    keys: list[str] = []
    for row in rows:
        for key in row:
            if key not in keys:
                keys.append(key)
    return [
        {
            "key": key,
            "label": labels.get(key, key.replace("_", " ").title()),
            "numeric": any(token in key for token in NUMERIC_HINTS),
        }
        for key in keys
    ]


def _resolve(period: str, from_date: date | None, to_date: date | None):
    try:
        return resolve_period(period, from_date, to_date)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


def _months_between(start: date, end: date) -> list[str]:
    months: list[str] = []
    year, month = start.year, start.month
    while (year, month) <= (end.year, end.month):
        months.append(f"{year:04d}-{month:02d}")
        month += 1
        if month > 12:
            month = 1
            year += 1
        if len(months) > 120:
            break
    return months


# ------------------------------ report builders ---------------------------- #


def _daily_collection(db: Session, school_id: int, start: date, end: date) -> tuple[str, list[dict], dict]:
    rows = (
        db.query(
            FeePayment.payment_date,
            func.count(FeePayment.id),
            func.coalesce(func.sum(FeePayment.amount_paid), 0),
        )
        .filter(
            FeePayment.school_id == school_id,
            FeePayment.payment_date >= start,
            FeePayment.payment_date <= end,
            FeePayment.payment_method != "wallet",
        )
        .group_by(FeePayment.payment_date)
        .order_by(FeePayment.payment_date)
        .all()
    )
    data = [
        {"date": day.isoformat(), "payments": count, "amount": round(float(amount), 2)} for day, count, amount in rows
    ]
    summary = {
        "Days with collection": len(data),
        "Total payments": sum(row["payments"] for row in data),
        "Total collected": round(sum(row["amount"] for row in data), 2),
    }
    return "Daily Fee Collection", data, summary


def _monthly_fee(db: Session, school_id: int, start: date, end: date) -> tuple[str, list[dict], dict]:
    bucket = func.to_char(FeePayment.payment_date, "YYYY-MM")
    rows = (
        db.query(bucket, func.count(FeePayment.id), func.coalesce(func.sum(FeePayment.amount_paid), 0))
        .filter(
            FeePayment.school_id == school_id,
            FeePayment.payment_date >= start,
            FeePayment.payment_date <= end,
            FeePayment.payment_method != "wallet",
        )
        .group_by(bucket)
        .all()
    )
    collected = {month: (count, float(amount)) for month, count, amount in rows}
    data = []
    for month in _months_between(start, end):
        count, amount = collected.get(month, (0, 0.0))
        data.append({"month": month, "payments": count, "amount": round(amount, 2)})
    summary = {
        "Months": len(data),
        "Total payments": sum(row["payments"] for row in data),
        "Total collected": round(sum(row["amount"] for row in data), 2),
    }
    return "Monthly Fee Collection", data, summary


def _outstanding(db: Session, school_id: int, start: date, end: date) -> tuple[str, list[dict], dict]:
    invoices = (
        db.query(FeeInvoice)
        .join(Student, Student.id == FeeInvoice.student_id)
        .filter(FeeInvoice.school_id == school_id, FeeInvoice.status != "paid")
        .all()
    )
    class_names = {c.id: c.name for c in db.query(SchoolClass).filter(SchoolClass.school_id == school_id).all()}
    grouped: dict[str, dict] = {}
    for invoice in invoices:
        student = invoice.student
        if student is None:
            continue
        key = invoice.period or invoice.due_date.strftime("%Y-%m")
        row = grouped.setdefault(
            key,
            {"period": key, "students": set(), "invoices": 0, "amount": 0.0, "collected": 0.0, "outstanding": 0.0},
        )
        row["students"].add(student.id)
        row["invoices"] += 1
        row["amount"] = round(row["amount"] + float(invoice.amount or 0), 2)
        row["collected"] = round(row["collected"] + float(invoice.paid_amount or 0), 2)
        row["outstanding"] = round(row["outstanding"] + float(invoice.amount or 0) - float(invoice.paid_amount or 0), 2)

    data = [
        {
            "period": row["period"],
            "students": len(row["students"]),
            "invoices": row["invoices"],
            "amount": row["amount"],
            "collected": row["collected"],
            "outstanding": row["outstanding"],
        }
        for row in sorted(grouped.values(), key=lambda item: item["period"])
    ]
    summary = {
        "Students with dues": len({inv.student_id for inv in invoices}),
        "Open invoices": len(invoices),
        "Total invoiced": round(sum(row["amount"] for row in data), 2),
        "Total collected": round(sum(row["collected"] for row in data), 2),
        "Total outstanding": round(sum(row["outstanding"] for row in data), 2),
        "Class context": ", ".join(sorted(set(class_names.values()))) or "-",
    }
    return "Outstanding Fee Report", data, summary


def _class_wise_collection(db: Session, school_id: int, start: date, end: date) -> tuple[str, list[dict], dict]:
    class_names = {c.id: c.name for c in db.query(SchoolClass).filter(SchoolClass.school_id == school_id).all()}
    rows = (
        db.query(
            Student.class_id,
            func.count(FeePayment.id),
            func.coalesce(func.sum(FeePayment.amount_paid), 0),
        )
        .join(FeeInvoice, FeeInvoice.id == FeePayment.invoice_id)
        .join(Student, Student.id == FeeInvoice.student_id)
        .filter(
            FeePayment.school_id == school_id,
            FeePayment.payment_date >= start,
            FeePayment.payment_date <= end,
            FeePayment.payment_method != "wallet",
        )
        .group_by(Student.class_id)
        .order_by(func.sum(FeePayment.amount_paid).desc())
        .all()
    )
    data = [
        {
            "class": class_names.get(class_id, "Unassigned"),
            "payments": count,
            "amount": round(float(amount), 2),
        }
        for class_id, count, amount in rows
    ]
    summary = {"Classes": len(data), "Total collected": round(sum(row["amount"] for row in data), 2)}
    return "Class-wise Fee Collection", data, summary


def _expense_category(db: Session, school_id: int, start: date, end: date) -> tuple[str, list[dict], dict]:
    from app.models.expense_category import ExpenseCategory

    rows = (
        db.query(
            ExpenseCategory.name,
            func.count(Expense.id),
            func.coalesce(func.sum(Expense.amount), 0),
        )
        .join(ExpenseCategory, ExpenseCategory.id == Expense.expense_category_id)
        .filter(
            Expense.school_id == school_id,
            Expense.status == "active",
            Expense.approval_status.notin_(("pending", "rejected")),
            Expense.expense_date >= start,
            Expense.expense_date <= end,
        )
        .group_by(ExpenseCategory.name)
        .order_by(func.sum(Expense.amount).desc())
        .all()
    )
    data = [{"category": name, "count": count, "amount": round(float(amount), 2)} for name, count, amount in rows]
    summary = {"Categories": len(data), "Total expenses": round(sum(row["amount"] for row in data), 2)}
    return "Expense Report by Category", data, summary


def _salary_report(db: Session, school_id: int, start: date, end: date) -> tuple[str, list[dict], dict]:
    from app.models.teacher import Teacher

    teachers = {
        t.id: f"{t.first_name} {t.last_name}".strip()
        for t in db.query(Teacher).filter(Teacher.school_id == school_id).all()
    }
    rows = (
        db.query(SalaryPayment)
        .filter(
            SalaryPayment.school_id == school_id,
            SalaryPayment.payment_date >= start,
            SalaryPayment.payment_date <= end,
        )
        .order_by(SalaryPayment.payment_date, SalaryPayment.id)
        .all()
    )
    data = [
        {
            "date": row.payment_date.isoformat(),
            "employee": teachers.get(row.teacher_id, "-"),
            "method": row.payment_method,
            "status": row.status,
            "amount": round(float(row.amount), 2),
        }
        for row in rows
    ]
    paid = [row for row in data if row["status"] == "paid"]
    summary = {
        "Payments": len(paid),
        "Total paid": round(sum(row["amount"] for row in paid), 2),
        "Reversed": round(sum(row["amount"] for row in data if row["status"] == "reversed"), 2),
    }
    return "Staff Salary Payments", data, summary


def _ledger_report(
    db: Session, school_id: int, start: date, end: date, account_type: str
) -> tuple[str, list[dict], dict]:
    from app.models.financial import FinancialAccount

    ensure_accounts(db, school_id)
    db.commit()
    accounts = (
        db.query(FinancialAccount)
        .filter(
            FinancialAccount.school_id == school_id,
            FinancialAccount.account_type == account_type,
            FinancialAccount.is_active.is_(True),
        )
        .all()
    )
    data_book = book(db, school_id, accounts, start, end)
    data = [
        {
            "date": row.txn_date.isoformat(),
            "account": row.account.name if row.account else "-",
            "particulars": row.description,
            "category": row.category,
            "method": row.payment_method or "-",
            "receipts": round(float(row.amount), 2) if row.direction == "debit" else 0.0,
            "payments": round(float(row.amount), 2) if row.direction == "credit" else 0.0,
            "reference": row.reference or "-",
        }
        for row in data_book["rows"]
    ]
    title = "Cash Book" if account_type == "cash" else "Bank Book"
    summary = {
        "Opening balance": data_book["opening_balance"],
        "Receipts": data_book["receipts"],
        "Payments": data_book["payments"],
        "Closing balance": data_book["closing_balance"],
    }
    return title, data, summary


def _income_expenditure(db: Session, school_id: int, start: date, end: date) -> tuple[str, list[dict], dict]:
    summary_obj = get_summary(db, school_id, "custom", start, end)
    other_income, _ = _other_income_row(db, school_id, start, end)
    income = round(summary_obj.income.total_income + other_income, 2)
    expense = round(summary_obj.expenses.total, 2)
    data = [
        {"head": "Fee collection", "type": "Income", "amount": summary_obj.income.fee_collected},
        {"head": "Store sales", "type": "Income", "amount": summary_obj.income.store_sales},
        {"head": "Penalty collections", "type": "Income", "amount": summary_obj.income.penalty_income},
        {"head": "Other income", "type": "Income", "amount": other_income},
        {"head": "Operational expenses", "type": "Expense", "amount": summary_obj.expenses.operational},
        {"head": "Payroll", "type": "Expense", "amount": summary_obj.expenses.payroll},
        {"head": "Net income", "type": "Net", "amount": round(income - expense, 2)},
    ]
    summary = {"Total income": income, "Total expenditure": expense, "Net income": round(income - expense, 2)}
    return "Income and Expenditure", data, summary


def _other_income_row(db: Session, school_id: int, start: date, end: date) -> tuple[float, int]:
    total, count = (
        db.query(func.coalesce(func.sum(IncomeTransaction.amount), 0), func.count(IncomeTransaction.id))
        .filter(
            IncomeTransaction.school_id == school_id,
            IncomeTransaction.income_date >= start,
            IncomeTransaction.income_date <= end,
        )
        .one()
    )
    return round(float(total or 0), 2), int(count or 0)


def _annual(db: Session, school_id: int, year: int) -> tuple[str, list[dict], dict]:
    start, end = date(year, 1, 1), date(year, 12, 31)
    fee_bucket = func.to_char(FeePayment.payment_date, "YYYY-MM")
    fee_rows = (
        db.query(fee_bucket, func.coalesce(func.sum(FeePayment.amount_paid), 0))
        .filter(
            FeePayment.school_id == school_id,
            FeePayment.payment_date >= start,
            FeePayment.payment_date <= end,
            FeePayment.payment_method != "wallet",
        )
        .group_by(fee_bucket)
        .all()
    )
    fee_map = {month: float(amount) for month, amount in fee_rows}

    expense_bucket = func.to_char(Expense.expense_date, "YYYY-MM")
    expense_rows = (
        db.query(expense_bucket, func.coalesce(func.sum(Expense.amount), 0))
        .filter(
            Expense.school_id == school_id,
            Expense.status == "active",
            Expense.approval_status.notin_(("pending", "rejected")),
            Expense.expense_date >= start,
            Expense.expense_date <= end,
        )
        .group_by(expense_bucket)
        .all()
    )
    expense_map = {month: float(amount) for month, amount in expense_rows}

    other_bucket = func.to_char(IncomeTransaction.income_date, "YYYY-MM")
    other_rows = (
        db.query(other_bucket, func.coalesce(func.sum(IncomeTransaction.amount), 0))
        .filter(
            IncomeTransaction.school_id == school_id,
            IncomeTransaction.income_date >= start,
            IncomeTransaction.income_date <= end,
        )
        .group_by(other_bucket)
        .all()
    )
    other_map = {month: float(amount) for month, amount in other_rows}

    salary_bucket = func.to_char(SalaryPayment.payment_date, "YYYY-MM")
    salary_rows = (
        db.query(salary_bucket, func.coalesce(func.sum(SalaryPayment.amount), 0))
        .filter(
            SalaryPayment.school_id == school_id,
            SalaryPayment.status == "paid",
            SalaryPayment.payment_date >= start,
            SalaryPayment.payment_date <= end,
        )
        .group_by(salary_bucket)
        .all()
    )
    salary_map = {month: float(amount) for month, amount in salary_rows}

    data = []
    for month in _months_between(start, end):
        income = round(fee_map.get(month, 0.0) + other_map.get(month, 0.0), 2)
        expense_total = round(expense_map.get(month, 0.0) + salary_map.get(month, 0.0), 2)
        data.append(
            {
                "month": month,
                "income": income,
                "expense": expense_total,
                "net": round(income - expense_total, 2),
            }
        )
    summary = {
        "Total income": round(sum(row["income"] for row in data), 2),
        "Total expenditure": round(sum(row["expense"] for row in data), 2),
        "Net": round(sum(row["net"] for row in data), 2),
    }
    return f"Annual Financial Report {year}", data, summary


# --------------------------------- router --------------------------------- #


@router.get("/{report}")
def run_report(
    report: str,
    period: str = Query("this_month"),
    from_date: date | None = None,
    to_date: date | None = None,
    year: int | None = Query(default=None, ge=2000, le=2100),
    format: str = Query("json", pattern="^(json|excel|pdf)$"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_report")),
):
    if report not in REPORTS:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Unknown report: {report}")
    school_id = current_user.school_id
    school = current_user.school

    if report == "annual":
        target_year = year or date.today().year
        title, rows, summary = _annual(db, school_id, target_year)
        subtitle = f"Calendar year {target_year}"
        from_label, to_label = f"{target_year}-01-01", f"{target_year}-12-31"
    else:
        info = _resolve(period, from_date, to_date)
        start, end = info.from_date, info.to_date
        subtitle = info.label
        from_label, to_label = start.isoformat(), end.isoformat()
        if report == "daily-collection":
            title, rows, summary = _daily_collection(db, school_id, start, end)
        elif report == "monthly-fee":
            title, rows, summary = _monthly_fee(db, school_id, start, end)
        elif report == "outstanding":
            title, rows, summary = _outstanding(db, school_id, start, end)
        elif report == "class-wise-collection":
            title, rows, summary = _class_wise_collection(db, school_id, start, end)
        elif report == "expense-category":
            title, rows, summary = _expense_category(db, school_id, start, end)
        elif report == "salary":
            title, rows, summary = _salary_report(db, school_id, start, end)
        elif report == "cash-book":
            title, rows, summary = _ledger_report(db, school_id, start, end, "cash")
        elif report == "bank-book":
            title, rows, summary = _ledger_report(db, school_id, start, end, "bank")
        elif report == "income-expenditure":
            title, rows, summary = _income_expenditure(db, school_id, start, end)
        else:  # pragma: no cover - REPORTS is exhaustive
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unknown report")

    columns = _columns(rows)
    school_name = school.name if school else "School"
    filename = f"{report}-{from_label}-{to_label}"

    if format == "excel":
        content = build_excel(f"{school_name} - {title}", columns, rows, summary)
        return Response(
            content=content,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{filename}.xlsx"'},
        )
    if format == "pdf":
        content = build_pdf(
            f"{school_name} - {title}", columns, rows, summary, subtitle=f"{subtitle}  |  {from_label} to {to_label}"
        )
        return Response(
            content=content,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{filename}.pdf"'},
        )

    return {
        "report": report,
        "title": title,
        "school": school_name,
        "subtitle": subtitle,
        "from_date": from_label,
        "to_date": to_label,
        "columns": columns,
        "rows": rows,
        "summary": summary,
    }
