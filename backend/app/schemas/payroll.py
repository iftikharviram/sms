"""Schemas for the Accountant Portal's payroll module."""

from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel, Field


class PayrollRunCreate(BaseModel):
    month: int = Field(ge=1, le=12)
    year: int = Field(ge=2000, le=2100)
    notes: str | None = None


class PayrollRunResponse(BaseModel):
    id: int
    school_id: int
    month: int
    year: int
    status: str = "draft"
    total_gross: float = 0.0
    total_deductions: float = 0.0
    total_net: float = 0.0
    total_paid: float = 0.0
    notes: str | None = None
    prepared_by: int | None = None
    prepared_by_name: str | None = None
    approved_by: int | None = None
    approved_by_name: str | None = None
    approved_at: datetime | None = None
    employee_count: int = 0
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class PayrollSheetRow(BaseModel):
    """One employee's line on the monthly salary sheet."""

    salary_id: int
    teacher_id: int
    teacher_name: str | None = None
    base_salary: float = 0.0
    allowances: list = []
    total_allowances: float = 0.0
    gross_salary: float = 0.0
    deductions: list = []
    total_deductions: float = 0.0
    attendance_deduction: float = 0.0
    net_salary: float = 0.0
    is_finalized: bool = False
    paid_amount: float = 0.0
    payment_id: int | None = None
    payment_date: date | None = None
    payment_method: str | None = None
    payment_status: str | None = None


class SalaryPaymentCreate(BaseModel):
    """Pay some (or all unpaid) lines of an approved run."""

    salary_ids: list[int] | None = None
    payment_date: date
    payment_method: str = "cash"
    reference: str | None = Field(default=None, max_length=120)
    remarks: str | None = None


class SalaryPaymentResponse(BaseModel):
    id: int
    school_id: int
    payroll_run_id: int | None = None
    salary_id: int | None = None
    teacher_id: int | None = None
    teacher_name: str | None = None
    payment_date: date
    amount: float
    payment_method: str
    reference: str | None = None
    remarks: str | None = None
    status: str = "paid"
    paid_by: int | None = None
    paid_by_name: str | None = None
    financial_transaction_id: int | None = None
    reversed_at: date | None = None
    reversal_reason: str | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class PayrollRunDetail(PayrollRunResponse):
    rows: list[PayrollSheetRow] = []
    payments: list[SalaryPaymentResponse] = []


class SalaryPaymentReverse(BaseModel):
    reason: str = Field(min_length=1)


class PayslipResponse(BaseModel):
    """Salary slip payload (also rendered as PDF)."""

    salary_id: int
    teacher_id: int
    teacher_name: str | None = None
    designation: str | None = None
    month: int
    year: int
    school_name: str | None = None
    base_salary: float = 0.0
    allowances: list = []
    total_allowances: float = 0.0
    gross_salary: float = 0.0
    deductions: list = []
    total_deductions: float = 0.0
    attendance_deduction: float = 0.0
    net_salary: float = 0.0
    paid_amount: float = 0.0
    payment_date: date | None = None
    payment_method: str | None = None
    payment_status: str | None = None
    is_finalized: bool = False
