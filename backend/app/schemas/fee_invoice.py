from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel


class FeeInvoiceBase(BaseModel):
    amount: float
    base_amount: float = 0.0
    discount_amount: float = 0.0
    due_date: date
    notes: str | None = None


class FeeInvoiceCreate(FeeInvoiceBase):
    invoice_number: str | None = None
    student_id: int
    fee_type_id: int | None = None
    fee_head_id: int | None = None
    period: str | None = None


class FeeInvoiceUpdate(BaseModel):
    amount: float | None = None
    due_date: date | None = None
    status: str | None = None
    fine_amount: float | None = None
    notes: str | None = None


class FeeInvoiceResponse(FeeInvoiceBase):
    id: int
    invoice_number: str
    paid_amount: float
    status: str
    fine_amount: float
    balance: float = 0.0
    student_id: int
    fee_type_id: int | None = None
    fee_head_id: int | None = None
    period: str | None = None
    fee_head_name: str | None = None
    student_name: str | None = None
    student_no: str | None = None
    fee_type_name: str | None = None
    academic_year_id: int
    school_id: int
    payments: list[FeePaymentResponse] = []
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class BulkInvoiceCreate(BaseModel):
    fee_type_id: int | None = None
    fee_head_id: int | None = None
    amount: float
    due_date: date
    notes: str | None = None
    student_ids: list[int]


from app.schemas.fee_payment import FeePaymentResponse

FeeInvoiceResponse.model_rebuild()
