from __future__ import annotations

from datetime import date

from pydantic import BaseModel

PERIODS = (
    "today",
    "yesterday",
    "this_week",
    "last_week",
    "this_month",
    "last_month",
    "this_quarter",
    "this_year",
    "last_year",
    "custom",
)


class PeriodInfo(BaseModel):
    period: str
    from_date: date
    to_date: date
    label: str


class IncomeMethodRow(BaseModel):
    payment_method: str
    amount: float
    count: int


class IncomeSummary(BaseModel):
    fee_collected: float = 0
    payment_count: int = 0
    by_method: list[IncomeMethodRow] = []
    outstanding_fees: float = 0  # cumulative across all invoices
    fees_invoiced: float = 0  # invoices issued within the period
    # Cash inventory (store) sales - money taken at the counter. Credit store
    # sales are excluded: they become income later via fee_payments (khata).
    store_sales: float = 0
    store_sale_count: int = 0
    # Fines collected (penalties marked paid) - stamped automatically.
    penalty_income: float = 0
    penalty_count: int = 0
    # Other Income module (admission/transport/donation receipts recorded
    # outside the fee system).
    other_income: float = 0
    other_income_count: int = 0
    total_income: float = 0  # fee_collected + store_sales + penalty_income + other_income


class ExpenseCategoryRow(BaseModel):
    expense_category_id: int | None = None
    category: str
    color: str | None = None
    amount: float
    count: int
    kind: str = "expense"  # expense / payroll


class ExpenseSummary(BaseModel):
    operational: float = 0  # sum of expense rows (excludes payroll)
    payroll: float = 0
    total: float = 0
    by_category: list[ExpenseCategoryRow] = []


class FinanceSummary(BaseModel):
    period: PeriodInfo
    income: IncomeSummary
    expenses: ExpenseSummary
    net: float
    payment_method: str | None = None


class BreakdownRow(BaseModel):
    key: str
    label: str
    amount: float
    count: int


class TrendRow(BaseModel):
    month: str  # YYYY-MM
    label: str  # Oct 2026
    income: float
    expense: float
    net: float


class FinanceTrend(BaseModel):
    from_date: date
    to_date: date
    rows: list[TrendRow]
    total_income: float
    total_expense: float
    total_net: float
