from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel, Field


class FeeChallanInvoiceLink(BaseModel):
    invoice_id: int
    invoice_number: str
    amount: float
    paid_amount: float
    balance: float
    fee_head_name: str | None = None
    status: str
    due_date: date | None = None

    model_config = {"from_attributes": True}


class FeeChallanBase(BaseModel):
    period: str = Field(pattern=r"^\d{4}-\d{2}$")
    notes: str | None = None


class FeeChallanCreate(FeeChallanBase):
    student_id: int  # students.id (integer PK)


class FeeChallanBulkCreate(BaseModel):
    period: str = Field(pattern=r"^\d{4}-\d{2}$")
    class_id: int | None = None
    section_id: int | None = None
    academic_year_id: int | None = None


class FeeChallanSettle(BaseModel):
    amount: float = Field(gt=0)
    payment_method: str = "cash"
    payment_date: date | None = None
    reference_number: str | None = None
    transaction_id: str | None = None
    notes: str | None = None


class FeeChallanCancel(BaseModel):
    reason: str = Field(min_length=1)


class FeeChallanResponse(BaseModel):
    id: int
    school_id: int
    student_id: int
    academic_year_id: int
    period: str
    psid: str
    challan_number: str
    amount: float
    paid_amount: float
    balance: float
    due_date: date
    status: str
    payment_method: str | None = None
    paid_at: datetime | None = None
    gateway_status: str = "none"
    gateway_ref: str | None = None
    gateway_checked_at: datetime | None = None
    notes: str | None = None
    created_by: int | None = None
    created_at: datetime
    updated_at: datetime

    student_name: str | None = None
    student_no: str | None = None
    class_name: str | None = None
    section_name: str | None = None
    invoice_count: int = 0

    model_config = {"from_attributes": True}


class FeeChallanDetail(FeeChallanResponse):
    invoices: list[FeeChallanInvoiceLink] = []


class FeeChallanBulkResult(BaseModel):
    created: int
    updated: int
    skipped: int
    period: str
    challans: list[int] = []


class FeeChallanStatusResponse(BaseModel):
    """Public (parent-facing) status lookup by PSID."""

    psid: str
    challan_number: str | None = None
    status: str
    amount: float
    paid_amount: float
    balance: float
    due_date: date | None = None
    student_name: str | None = None
    school_name: str | None = None
    updated_at: datetime | None = None


class GatewayInquiryResponse(BaseModel):
    psid: str
    gateway_status: str
    settled: bool
    status: str
    paid_amount: float
    balance: float
    detail: str | None = None
