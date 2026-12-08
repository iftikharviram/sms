from datetime import date, datetime

from pydantic import BaseModel


class FeePaymentBase(BaseModel):
    amount_paid: float
    payment_date: date
    payment_method: str
    transaction_id: str | None = None
    reference_number: str | None = None
    receipt_number: str | None = None


class FeePaymentCreate(FeePaymentBase):
    invoice_id: int


class FeePaymentUpdate(BaseModel):
    amount_paid: float | None = None
    payment_date: date | None = None
    payment_method: str | None = None
    transaction_id: str | None = None
    reference_number: str | None = None
    receipt_number: str | None = None


class FeePaymentResponse(FeePaymentBase):
    id: int
    invoice_id: int
    received_by: int | None = None
    school_id: int
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
