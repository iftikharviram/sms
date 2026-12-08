from datetime import datetime

from pydantic import BaseModel, ConfigDict


class InvoiceSummary(BaseModel):
    id: int
    invoice_number: str
    amount: float
    base_amount: float = 0.0
    discount_amount: float = 0.0
    paid_amount: float
    balance: float
    status: str
    period: str | None
    due_date: datetime | None
    fee_head_name: str | None = None

    model_config = ConfigDict(from_attributes=True)


class FeeLedgerRow(BaseModel):
    fee_head_id: int
    fee_head_name: str
    frequency: str
    amount: float
    invoiced: float
    paid: float
    due: float
    invoices: list[InvoiceSummary] = []


class FeeLedgerResponse(BaseModel):
    student_id: int
    student_name: str
    student_no: str
    class_name: str | None = None
    session: str | None = None
    total_invoiced: float = 0.0
    total_paid: float = 0.0
    total_due: float = 0.0
    rows: list[FeeLedgerRow] = []


class GenerateMonthlyRequest(BaseModel):
    year_month: str | None = None  # YYYY-MM, defaults to current month
    academic_year_id: int | None = None


class GenerateResult(BaseModel):
    created: int
    skipped: int
    invoices: list[int] = []


class AssignFeesResult(BaseModel):
    student_id: int
    assigned: int
    invoices_generated: int
    assignments: list[int] = []
