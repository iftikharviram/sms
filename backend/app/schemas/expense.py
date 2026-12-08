from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel, Field

PAYMENT_METHODS = ("cash", "bank", "bank_transfer", "cheque", "online", "card", "mobile", "other")


class ExpenseBase(BaseModel):
    expense_date: date
    description: str = Field(min_length=1, max_length=255)
    amount: float = Field(gt=0)
    payment_method: str = "cash"
    vendor_name: str | None = None
    reference: str | None = None
    notes: str | None = None


class ExpenseCreate(ExpenseBase):
    expense_category_id: int
    attachment: str | None = None


class ExpenseUpdate(BaseModel):
    expense_date: date | None = None
    expense_category_id: int | None = None
    description: str | None = None
    amount: float | None = Field(default=None, gt=0)
    payment_method: str | None = None
    vendor_name: str | None = None
    reference: str | None = None
    notes: str | None = None
    attachment: str | None = None


class ExpenseReverse(BaseModel):
    reason: str = Field(min_length=1)


class ExpenseResponse(ExpenseBase):
    id: int
    school_id: int
    expense_category_id: int
    status: str = "active"
    reversed_at: datetime | None = None
    reversed_by: int | None = None
    reversal_reason: str | None = None
    created_by: int | None = None
    created_at: datetime
    updated_at: datetime

    category_name: str | None = None
    category_color: str | None = None
    creator_name: str | None = None
    attachment: str | None = None
    approval_status: str = "none"
    submitted_by: int | None = None
    approved_by: int | None = None
    approved_by_name: str | None = None
    approved_at: datetime | None = None
    approval_note: str | None = None

    model_config = {"from_attributes": True}
