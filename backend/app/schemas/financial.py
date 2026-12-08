"""Schemas for the Accountant Portal's financial foundation."""

from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel, Field

PAYMENT_METHODS = ("cash", "bank", "bank_transfer", "cheque", "online", "other")


# ----------------------------- accounts ----------------------------------- #


class FinancialAccountBase(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    account_type: str = "cash"  # cash | bank | wallet | other
    bank_name: str | None = None
    account_number: str | None = None
    opening_balance: float = 0.0
    is_default: bool = False
    is_active: bool = True


class FinancialAccountCreate(FinancialAccountBase):
    pass


class FinancialAccountUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    bank_name: str | None = None
    account_number: str | None = None
    opening_balance: float | None = None
    is_default: bool | None = None
    is_active: bool | None = None


class FinancialAccountResponse(FinancialAccountBase):
    id: int
    school_id: int
    balance: float = 0.0
    created_at: datetime

    model_config = {"from_attributes": True}


# --------------------------- transactions --------------------------------- #


class FinancialTransactionResponse(BaseModel):
    id: int
    school_id: int
    account_id: int
    account_name: str | None = None
    entry_group: str
    direction: str
    amount: float
    txn_date: date
    category: str
    description: str = ""
    payment_method: str | None = None
    reference: str | None = None
    source_type: str | None = None
    source_id: int | None = None
    status: str = "posted"
    entered_by: int | None = None
    entered_by_name: str | None = None
    reversed_at: datetime | None = None
    reversal_reason: str | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


# ---------------------------- transfers ----------------------------------- #


class FinancialTransferCreate(BaseModel):
    from_account_id: int
    to_account_id: int
    amount: float = Field(gt=0)
    transfer_date: date
    method: str = "cash"
    reference: str | None = None
    notes: str | None = None


class FinancialTransferResponse(BaseModel):
    id: int
    school_id: int
    from_account_id: int
    to_account_id: int
    from_account_name: str | None = None
    to_account_name: str | None = None
    amount: float
    transfer_date: date
    method: str
    reference: str | None = None
    notes: str | None = None
    entry_group: str
    created_by: int | None = None
    created_by_name: str | None = None
    status: str = "completed"
    created_at: datetime

    model_config = {"from_attributes": True}


# ---------------------------- approvals ----------------------------------- #


class FinancialApprovalResponse(BaseModel):
    id: int
    school_id: int
    subject_type: str
    subject_id: int | None = None
    title: str = ""
    requested_amount: float = 0.0
    threshold: float | None = None
    requested_by: int | None = None
    requested_by_name: str | None = None
    status: str = "pending"
    decided_by: int | None = None
    decided_by_name: str | None = None
    decided_at: datetime | None = None
    note: str | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class FinancialApprovalDecision(BaseModel):
    note: str | None = None


# --------------------------- fee recovery --------------------------------- #


class FeeFollowupCreate(BaseModel):
    student_id: int
    followup_date: date
    contact_mode: str = "call"  # call | sms | visit | reminder | other
    contact_name: str | None = Field(default=None, max_length=120)
    note: str | None = None
    commitment_amount: float | None = Field(default=None, ge=0)
    commitment_date: date | None = None
    status: str = "open"  # open | kept | broken | resolved


class FeeFollowupUpdate(BaseModel):
    note: str | None = None
    commitment_amount: float | None = Field(default=None, ge=0)
    commitment_date: date | None = None
    status: str | None = None


class FeeFollowupResponse(BaseModel):
    id: int
    school_id: int
    student_id: int
    student_name: str | None = None
    admission_no: str | None = None
    followup_date: date
    contact_mode: str
    contact_name: str | None = None
    note: str | None = None
    commitment_amount: float | None = None
    commitment_date: date | None = None
    status: str = "open"
    created_by: int | None = None
    created_by_name: str | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


# ------------------------------ settings ---------------------------------- #


class FinanceSettings(BaseModel):
    """School-configurable approval thresholds (School Admin edits these)."""

    expense_approval_threshold: float
    concession_approval_threshold: float
    payroll_requires_approval: bool


class FinanceSettingsUpdate(BaseModel):
    expense_approval_threshold: float | None = Field(default=None, ge=0)
    concession_approval_threshold: float | None = Field(default=None, ge=0)
    payroll_requires_approval: bool | None = None
