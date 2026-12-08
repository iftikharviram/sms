"""Income & Expense reporting.

Read-only aggregation over the existing source tables - there is deliberately
no separate `income_expense` ledger:

    income    <- fee_payments           (what the school actually collected)
                + inventory cash sales  (store counter - payment-method aware)
                + paid penalties        (fines collected, stamped paid_at)
    expenses  <- expenses               (manual entries + auto store purchases)
    payroll   <- employee_salaries      (finalized salaries, bucketed by month/year)

Wallet payments are excluded from income on purpose: wallet money was already
counted as income when the original payment arrived (it only ever holds the
excess of a recorded payment), so counting it again at apply-time would
double-count. Credit store sales are likewise excluded until the parent
settles the khata through a fee payment.

Every query is tenant-filtered by school_id.
"""

from __future__ import annotations

from calendar import monthrange
from datetime import date, timedelta

from sqlalchemy import Date, cast, func
from sqlalchemy.orm import Session

from app.core.formatting import display_date
from app.models.employee import EmployeeSalary
from app.models.expense import Expense
from app.models.expense_category import ExpenseCategory
from app.models.fee_invoice import FeeInvoice
from app.models.fee_payment import FeePayment
from app.models.inventory import InventorySale
from app.models.student_penalty import StudentPenalty
from app.schemas.finance import (
    BreakdownRow,
    ExpenseCategoryRow,
    ExpenseSummary,
    FinanceSummary,
    FinanceTrend,
    IncomeMethodRow,
    IncomeSummary,
    PeriodInfo,
    TrendRow,
)

MONTH_LABELS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def _month_bounds(year: int, month: int) -> tuple[date, date]:
    return date(year, month, 1), date(year, month, monthrange(year, month)[1])


def resolve_period(period: str, from_date: date | None, to_date: date | None) -> PeriodInfo:
    """Turn a preset (or explicit range) into concrete from/to dates. Weeks start Monday."""
    today = date.today()

    if period == "custom":
        if not from_date or not to_date:
            raise ValueError("Custom period requires both from_date and to_date")
        if from_date > to_date:
            raise ValueError("from_date must be on or before to_date")
        return PeriodInfo(
            period="custom",
            from_date=from_date,
            to_date=to_date,
            label=f"{display_date(from_date)} to {display_date(to_date)}",
        )

    if period == "today":
        start, end = today, today
    elif period == "yesterday":
        start = end = today - timedelta(days=1)
    elif period == "this_week":
        start = today - timedelta(days=today.weekday())
        end = start + timedelta(days=6)
    elif period == "last_week":
        this_monday = today - timedelta(days=today.weekday())
        start = this_monday - timedelta(days=7)
        end = start + timedelta(days=6)
    elif period == "this_month":
        start, end = _month_bounds(today.year, today.month)
    elif period == "last_month":
        year, month = (today.year - 1, 12) if today.month == 1 else (today.year, today.month - 1)
        start, end = _month_bounds(year, month)
    elif period == "this_quarter":
        quarter_start_month = 3 * ((today.month - 1) // 3) + 1
        start, end = _month_bounds(today.year, quarter_start_month)
        end = date(today.year, quarter_start_month + 2, monthrange(today.year, quarter_start_month + 2)[1])
    elif period == "this_year":
        start, end = date(today.year, 1, 1), date(today.year, 12, 31)
    elif period == "last_year":
        start, end = date(today.year - 1, 1, 1), date(today.year - 1, 12, 31)
    else:
        raise ValueError(f"Unknown period: {period}")

    if start == end:
        label = display_date(start)
    else:
        label = f"{display_date(start)} to {display_date(end)}"
    return PeriodInfo(period=period, from_date=start, to_date=end, label=label)


def _salary_rows(
    db: Session, school_id: int, from_date: date, to_date: date, payment_method: str | None
) -> list[ExpenseCategoryRow]:
    """Finalized salaries whose pay-month intersects the reporting range.

    Salaries carry only (year, month), so we use the last day of that month as
    the effective payout date. A payment_method filter hides payroll because
    employee_salaries does not record how the salary was paid.
    """
    if payment_method:
        return []
    rows = (
        db.query(
            EmployeeSalary.year,
            EmployeeSalary.month,
            func.sum(EmployeeSalary.net_salary),
            func.count(EmployeeSalary.id),
        )
        .filter(
            EmployeeSalary.school_id == school_id,
            EmployeeSalary.is_finalized.is_(True),
            EmployeeSalary.net_salary > 0,
        )
        .group_by(EmployeeSalary.year, EmployeeSalary.month)
        .all()
    )
    total = 0.0
    count = 0
    for year, month, amount, row_count in rows:
        month_start, month_end = _month_bounds(year, month)
        if month_end >= from_date and month_start <= to_date:
            total += float(amount or 0)
            count += row_count
    if not total:
        return []
    return [
        ExpenseCategoryRow(
            expense_category_id=None,
            category="Salaries",
            color="#3b82f6",
            amount=round(total, 2),
            count=count,
            kind="payroll",
        )
    ]


def _store_income(
    db: Session, school_id: int, from_date: date, to_date: date, payment_method: str | None
) -> tuple[float, int]:
    """Cash inventory (store) sales - money taken at the counter in the period.

    Credit sales are excluded: the money has not arrived yet, and when the
    parent later settles the khata it lands in fee_payments and is counted
    there (no double counting).
    """
    query = db.query(
        func.coalesce(func.sum(InventorySale.total_amount), 0),
        func.count(InventorySale.id),
    ).filter(
        InventorySale.school_id == school_id,
        InventorySale.payment_type == "cash",
        InventorySale.sale_date >= from_date,
        InventorySale.sale_date <= to_date,
    )
    if payment_method:
        query = query.filter(InventorySale.payment_method == payment_method)
    total, count = query.one()
    return round(float(total or 0), 2), int(count or 0)


def _penalty_income(
    db: Session, school_id: int, from_date: date, to_date: date, payment_method: str | None
) -> tuple[float, int]:
    """Fines collected in the period (penalties stamped paid via paid_at).

    Penalties are collected at the counter, so they are treated as cash: a
    non-cash payment-account filter hides them.
    """
    if payment_method and payment_method != "cash":
        return 0.0, 0
    total, count = (
        db.query(
            func.coalesce(func.sum(StudentPenalty.amount), 0),
            func.count(StudentPenalty.id),
        )
        .filter(
            StudentPenalty.school_id == school_id,
            StudentPenalty.status == "paid",
            StudentPenalty.paid_at.isnot(None),
            cast(StudentPenalty.paid_at, Date) >= from_date,
            cast(StudentPenalty.paid_at, Date) <= to_date,
        )
        .one()
    )
    return round(float(total or 0), 2), int(count or 0)


def _other_income(
    db: Session, school_id: int, from_date: date, to_date: date, payment_method: str | None
) -> tuple[float, int]:
    """Receipts recorded in the Other Income module (never fee money)."""
    from app.models.income import IncomeTransaction

    query = db.query(
        func.coalesce(func.sum(IncomeTransaction.amount), 0),
        func.count(IncomeTransaction.id),
    ).filter(
        IncomeTransaction.school_id == school_id,
        IncomeTransaction.income_date >= from_date,
        IncomeTransaction.income_date <= to_date,
    )
    if payment_method:
        query = query.filter(IncomeTransaction.payment_method == payment_method)
    total, count = query.one()
    return round(float(total or 0), 2), int(count or 0)


def _income(db: Session, school_id: int, from_date: date, to_date: date, payment_method: str | None) -> IncomeSummary:
    query = db.query(
        func.coalesce(func.sum(FeePayment.amount_paid), 0),
        func.count(FeePayment.id),
    ).filter(
        FeePayment.school_id == school_id,
        FeePayment.payment_date >= from_date,
        FeePayment.payment_date <= to_date,
        # wallet money was counted when it first arrived (see module docstring)
        FeePayment.payment_method != "wallet",
    )
    if payment_method:
        query = query.filter(FeePayment.payment_method == payment_method)
    total, count = query.one()

    method_rows = (
        db.query(
            FeePayment.payment_method,
            func.coalesce(func.sum(FeePayment.amount_paid), 0),
            func.count(FeePayment.id),
        )
        .filter(
            FeePayment.school_id == school_id,
            FeePayment.payment_date >= from_date,
            FeePayment.payment_date <= to_date,
            FeePayment.payment_method != "wallet",
        )
        .group_by(FeePayment.payment_method)
        .order_by(func.sum(FeePayment.amount_paid).desc())
        .all()
    )

    invoiced = (
        db.query(func.coalesce(func.sum(FeeInvoice.amount), 0))
        .filter(
            FeeInvoice.school_id == school_id,
            cast(FeeInvoice.created_at, Date) >= from_date,
            cast(FeeInvoice.created_at, Date) <= to_date,
        )
        .scalar()
        or 0
    )
    outstanding = (
        db.query(func.coalesce(func.sum(FeeInvoice.amount - FeeInvoice.paid_amount), 0))
        .filter(FeeInvoice.school_id == school_id, FeeInvoice.status != "paid")
        .scalar()
        or 0
    )

    store_total, store_count = _store_income(db, school_id, from_date, to_date, payment_method)
    penalty_total, penalty_count = _penalty_income(db, school_id, from_date, to_date, payment_method)
    other_total, other_count = _other_income(db, school_id, from_date, to_date, payment_method)

    return IncomeSummary(
        fee_collected=round(float(total), 2),
        payment_count=int(count),
        by_method=[IncomeMethodRow(payment_method=m, amount=round(float(a), 2), count=c) for m, a, c in method_rows],
        outstanding_fees=round(float(outstanding), 2),
        fees_invoiced=round(float(invoiced), 2),
        store_sales=store_total,
        store_sale_count=store_count,
        penalty_income=penalty_total,
        penalty_count=penalty_count,
        other_income=other_total,
        other_income_count=other_count,
        total_income=round(float(total) + store_total + penalty_total + other_total, 2),
    )


def _expenses(
    db: Session, school_id: int, from_date: date, to_date: date, payment_method: str | None
) -> ExpenseSummary:
    query = (
        db.query(
            ExpenseCategory.id,
            ExpenseCategory.name,
            ExpenseCategory.color,
            func.coalesce(func.sum(Expense.amount), 0),
            func.count(Expense.id),
        )
        .join(ExpenseCategory, ExpenseCategory.id == Expense.expense_category_id)
        .filter(
            Expense.school_id == school_id,
            Expense.status == "active",
            Expense.approval_status.notin_(("pending", "rejected")),
            Expense.expense_date >= from_date,
            Expense.expense_date <= to_date,
        )
    )
    if payment_method:
        query = query.filter(Expense.payment_method == payment_method)
    rows = (
        query.group_by(ExpenseCategory.id, ExpenseCategory.name, ExpenseCategory.color)
        .order_by(func.sum(Expense.amount).desc())
        .all()
    )

    category_rows = [
        ExpenseCategoryRow(
            expense_category_id=cid,
            category=name,
            color=color,
            amount=round(float(amount), 2),
            count=count,
            kind="expense",
        )
        for cid, name, color, amount, count in rows
    ]
    category_rows.extend(_salary_rows(db, school_id, from_date, to_date, payment_method))

    operational = sum(r.amount for r in category_rows if r.kind == "expense")
    payroll = sum(r.amount for r in category_rows if r.kind == "payroll")
    return ExpenseSummary(
        operational=round(operational, 2),
        payroll=round(payroll, 2),
        total=round(operational + payroll, 2),
        by_category=category_rows,
    )


def get_summary(
    db: Session,
    school_id: int,
    period: str,
    from_date: date | None,
    to_date: date | None,
    payment_method: str | None = None,
) -> FinanceSummary:
    info = resolve_period(period, from_date, to_date)
    income = _income(db, school_id, info.from_date, info.to_date, payment_method)
    expenses = _expenses(db, school_id, info.from_date, info.to_date, payment_method)
    return FinanceSummary(
        period=info,
        income=income,
        expenses=expenses,
        net=round(income.total_income - expenses.total, 2),
        payment_method=payment_method,
    )


def get_trend(
    db: Session,
    school_id: int,
    from_date: date,
    to_date: date,
    payment_method: str | None = None,
) -> FinanceTrend:
    """Month-by-month income vs expense for the principal's trend chart."""
    income_map: dict[str, float] = {}
    income_bucket = func.to_char(FeePayment.payment_date, "YYYY-MM").label("bucket")
    income_query = db.query(
        income_bucket,
        func.coalesce(func.sum(FeePayment.amount_paid), 0),
    ).filter(
        FeePayment.school_id == school_id,
        FeePayment.payment_date >= from_date,
        FeePayment.payment_date <= to_date,
        # wallet money was counted when it first arrived (see module docstring)
        FeePayment.payment_method != "wallet",
    )
    if payment_method:
        income_query = income_query.filter(FeePayment.payment_method == payment_method)
    for bucket, amount in income_query.group_by(income_bucket).all():
        income_map[bucket] = round(float(amount), 2)

    # Cash store sales join the income side month by month (credit sales wait
    # for their fee payment; collected penalties are cash at the counter).
    store_bucket = func.to_char(InventorySale.sale_date, "YYYY-MM").label("bucket")
    store_query = db.query(store_bucket, func.coalesce(func.sum(InventorySale.total_amount), 0)).filter(
        InventorySale.school_id == school_id,
        InventorySale.payment_type == "cash",
        InventorySale.sale_date >= from_date,
        InventorySale.sale_date <= to_date,
    )
    if payment_method:
        store_query = store_query.filter(InventorySale.payment_method == payment_method)
    for bucket, amount in store_query.group_by(store_bucket).all():
        income_map[bucket] = round(income_map.get(bucket, 0.0) + float(amount), 2)

    if not payment_method or payment_method == "cash":
        penalty_bucket = func.to_char(StudentPenalty.paid_at, "YYYY-MM").label("bucket")
        penalty_query = db.query(penalty_bucket, func.coalesce(func.sum(StudentPenalty.amount), 0)).filter(
            StudentPenalty.school_id == school_id,
            StudentPenalty.status == "paid",
            StudentPenalty.paid_at.isnot(None),
            cast(StudentPenalty.paid_at, Date) >= from_date,
            cast(StudentPenalty.paid_at, Date) <= to_date,
        )
        for bucket, amount in penalty_query.group_by(penalty_bucket).all():
            income_map[bucket] = round(income_map.get(bucket, 0.0) + float(amount), 2)

    expense_map: dict[str, float] = {}
    expense_bucket = func.to_char(Expense.expense_date, "YYYY-MM").label("bucket")
    expense_query = db.query(
        expense_bucket,
        func.coalesce(func.sum(Expense.amount), 0),
    ).filter(
        Expense.school_id == school_id,
        Expense.status == "active",
        Expense.approval_status.notin_(("pending", "rejected")),
        Expense.expense_date >= from_date,
        Expense.expense_date <= to_date,
    )
    if payment_method:
        expense_query = expense_query.filter(Expense.payment_method == payment_method)
    for bucket, amount in expense_query.group_by(expense_bucket).all():
        expense_map[bucket] = round(float(amount), 2)

    if not payment_method:
        salary_rows = (
            db.query(EmployeeSalary.year, EmployeeSalary.month, func.sum(EmployeeSalary.net_salary))
            .filter(
                EmployeeSalary.school_id == school_id,
                EmployeeSalary.is_finalized.is_(True),
                EmployeeSalary.net_salary > 0,
            )
            .group_by(EmployeeSalary.year, EmployeeSalary.month)
            .all()
        )
        for year, month, amount in salary_rows:
            month_start, month_end = _month_bounds(year, month)
            if month_end >= from_date and month_start <= to_date:
                bucket = f"{year:04d}-{month:02d}"
                expense_map[bucket] = round(expense_map.get(bucket, 0.0) + float(amount or 0), 2)

    buckets: set[str] = set(income_map) | set(expense_map)
    cursor = date(from_date.year, from_date.month, 1)
    while cursor <= to_date:
        buckets.add(f"{cursor.year:04d}-{cursor.month:02d}")
        cursor = date(cursor.year + (1 if cursor.month == 12 else 0), 1 if cursor.month == 12 else cursor.month + 1, 1)

    rows: list[TrendRow] = []
    for bucket in sorted(buckets):
        year, month = int(bucket[:4]), int(bucket[5:7])
        income = income_map.get(bucket, 0.0)
        expense = expense_map.get(bucket, 0.0)
        rows.append(
            TrendRow(
                month=bucket,
                label=f"{MONTH_LABELS[month - 1]} {year}",
                income=income,
                expense=expense,
                net=round(income - expense, 2),
            )
        )

    total_income = round(sum(r.income for r in rows), 2)
    total_expense = round(sum(r.expense for r in rows), 2)
    return FinanceTrend(
        from_date=from_date,
        to_date=to_date,
        rows=rows,
        total_income=total_income,
        total_expense=total_expense,
        total_net=round(total_income - total_expense, 2),
    )


def get_income_breakdown(
    db: Session,
    school_id: int,
    from_date: date,
    to_date: date,
    group_by: str = "method",
    payment_method: str | None = None,
) -> list[BreakdownRow]:
    if group_by == "fee_head":
        from app.models.fee_head import FeeHead

        query = (
            db.query(
                FeeHead.id,
                FeeHead.name,
                func.coalesce(func.sum(FeePayment.amount_paid), 0),
                func.count(FeePayment.id),
            )
            .join(FeeInvoice, FeeInvoice.id == FeePayment.invoice_id)
            .outerjoin(FeeHead, FeeHead.id == FeeInvoice.fee_head_id)
            .filter(
                FeePayment.school_id == school_id,
                FeePayment.payment_date >= from_date,
                FeePayment.payment_date <= to_date,
                FeePayment.payment_method != "wallet",
            )
        )
        if payment_method:
            query = query.filter(FeePayment.payment_method == payment_method)
        rows = query.group_by(FeeHead.id, FeeHead.name).order_by(func.sum(FeePayment.amount_paid).desc()).all()
        base = [
            BreakdownRow(key=str(fid or 0), label=name or "Uncategorized", amount=round(float(amount), 2), count=count)
            for fid, name, amount, count in rows
        ]
    else:
        query = db.query(
            FeePayment.payment_method,
            func.coalesce(func.sum(FeePayment.amount_paid), 0),
            func.count(FeePayment.id),
        ).filter(
            FeePayment.school_id == school_id,
            FeePayment.payment_date >= from_date,
            FeePayment.payment_date <= to_date,
            FeePayment.payment_method != "wallet",
        )
        if payment_method:
            query = query.filter(FeePayment.payment_method == payment_method)
        rows = query.group_by(FeePayment.payment_method).order_by(func.sum(FeePayment.amount_paid).desc()).all()
        base = [
            BreakdownRow(key=method, label=method.title(), amount=round(float(amount), 2), count=count)
            for method, amount, count in rows
        ]

    # Automatically-recorded income that is not a fee payment, appended as its
    # own source rows so the table sums to total_income.
    extra: list[BreakdownRow] = []
    store_total, store_count = _store_income(db, school_id, from_date, to_date, payment_method)
    if store_count:
        extra.append(BreakdownRow(key="store_sales", label="Store Sales", amount=store_total, count=store_count))
    penalty_total, penalty_count = _penalty_income(db, school_id, from_date, to_date, payment_method)
    if penalty_count:
        extra.append(
            BreakdownRow(key="penalties", label="Penalty Collections", amount=penalty_total, count=penalty_count)
        )
    other_total, other_count = _other_income(db, school_id, from_date, to_date, payment_method)
    if other_count:
        extra.append(BreakdownRow(key="other_income", label="Other Income", amount=other_total, count=other_count))
    return base + extra


def get_expense_breakdown(
    db: Session,
    school_id: int,
    from_date: date,
    to_date: date,
    payment_method: str | None = None,
) -> list[BreakdownRow]:
    rows = _expenses(db, school_id, from_date, to_date, payment_method)
    return [
        BreakdownRow(key=str(r.expense_category_id or 0), label=r.category, amount=r.amount, count=r.count)
        for r in rows.by_category
    ]
