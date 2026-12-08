from datetime import date, datetime

from pydantic import BaseModel

# --- Allowance / Deduction item (shared) ---


class AllowanceDeductionItem(BaseModel):
    name: str
    type: str  # "fixed" or "percentage"
    amount: float | None = None
    percentage: float | None = None


# --- Policy ---


class EmployeeSalaryPolicyBase(BaseModel):
    allowed_leaves: int = 1
    lates_per_leave: int = 3
    working_days_per_month: int = 26
    annual_increment_enabled: bool = False
    annual_increment_percentage: float = 0.0
    increment_effective_month: int = 1
    increment_effective_day: int = 1
    allowances: list[AllowanceDeductionItem] = []
    deductions: list[AllowanceDeductionItem] = []
    is_active: bool = True


class EmployeeSalaryPolicyCreate(EmployeeSalaryPolicyBase):
    school_id: int | None = None


class EmployeeSalaryPolicyUpdate(BaseModel):
    allowed_leaves: int | None = None
    lates_per_leave: int | None = None
    working_days_per_month: int | None = None
    annual_increment_enabled: bool | None = None
    annual_increment_percentage: float | None = None
    increment_effective_month: int | None = None
    increment_effective_day: int | None = None
    allowances: list[AllowanceDeductionItem] | None = None
    deductions: list[AllowanceDeductionItem] | None = None
    is_active: bool | None = None


class EmployeeSalaryPolicyResponse(EmployeeSalaryPolicyBase):
    id: int
    school_id: int
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# --- Leave ---


class EmployeeLeaveBase(BaseModel):
    teacher_id: int
    from_date: date
    to_date: date
    reason: str


class EmployeeLeaveCreate(EmployeeLeaveBase):
    pass


class EmployeeLeaveUpdate(BaseModel):
    status: str
    review_remarks: str | None = None


class EmployeeLeaveResponse(EmployeeLeaveBase):
    id: int
    status: str
    applied_by: int | None = None
    reviewed_by: int | None = None
    reviewed_at: datetime | None = None
    review_remarks: str | None = None
    school_id: int
    teacher_name: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# --- Salary ---


class SalaryAllowanceDeduction(BaseModel):
    name: str
    amount: float


class AttendanceBreakdown(BaseModel):
    total_working_days: int
    present_days: int
    absent_days: int
    late_days: int
    leaves_taken: int
    leaves_allowed: int
    attendance_deducted_days: float


class EmployeeSalaryResponse(BaseModel):
    id: int
    teacher_id: int
    month: int
    year: int
    base_salary: float
    allowances: list[SalaryAllowanceDeduction]
    total_allowances: float
    gross_salary: float
    deductions: list[SalaryAllowanceDeduction]
    total_deductions: float
    total_working_days: int
    present_days: int
    absent_days: int
    late_days: int
    leaves_taken: int
    leaves_allowed: int
    attendance_deducted_days: float
    attendance_deduction: float
    increment_applied: float
    net_salary: float
    is_finalized: bool
    school_id: int
    teacher_name: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class EmployeeSalaryCalculateRequest(BaseModel):
    month: int
    year: int
    teacher_ids: list[int] | None = None
