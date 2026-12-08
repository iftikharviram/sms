from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel


class FamilyBase(BaseModel):
    family_name: str
    primary_contact: str | None = None
    address: str | None = None


class FamilyCreate(FamilyBase):
    pass


class FamilyUpdate(BaseModel):
    family_name: str | None = None
    primary_contact: str | None = None
    address: str | None = None


class GuardianRef(BaseModel):
    id: int
    first_name: str
    last_name: str
    phone: str | None = None
    email: str | None = None
    cnic: str | None = None
    guardian_relationship: str | None = None
    is_primary: bool = False

    # Built straight from the Parent ORM row (family.list / detail / delete).
    model_config = {"from_attributes": True}


class FamilyRef(BaseModel):
    id: int
    family_code: str
    family_name: str
    primary_contact: str | None = None


class StudentRef(BaseModel):
    id: int
    student_id: str
    first_name: str
    last_name: str
    roll_number: int | None = None
    class_name: str | None = None
    section_name: str | None = None
    enrollment_status: str = "active"


class FamilyResponse(FamilyBase):
    id: int
    family_code: str
    school_id: int
    children_count: int = 0
    guardians: list[GuardianRef] = []
    students: list[StudentRef] = []
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class FamilyAccountChildRow(BaseModel):
    student_id: int
    student_name: str
    student_no: str
    class_name: str | None = None
    section_name: str | None = None
    sibling_position: int
    total_invoiced: float
    total_paid: float
    outstanding: float


class FamilyAccountResponse(BaseModel):
    family_id: int
    family_code: str
    family_name: str
    primary_contact: str | None = None
    address: str | None = None
    children_count: int
    total_outstanding: float
    total_invoiced: float
    total_paid: float
    children: list[FamilyAccountChildRow] = []


class FamilyPaymentAllocation(BaseModel):
    invoice_id: int
    amount: float


class FamilyPaymentCreate(BaseModel):
    amount: float
    payment_method: str = "cash"
    payment_date: date | None = None
    transaction_id: str | None = None
    reference_number: str | None = None
    notes: str | None = None
    allocations: list[FamilyPaymentAllocation] | None = None


class FamilyPaymentResult(BaseModel):
    amount_received: float
    amount_allocated: float
    wallet_credit: float
    payments: list[dict] = []


class WalletTransactionResponse(BaseModel):
    id: int
    amount: float
    transaction_type: str
    method: str | None = None
    notes: str | None = None
    created_at: datetime


class FamilyWalletResponse(BaseModel):
    family_id: int
    balance: float
    transactions: list[WalletTransactionResponse] = []


class WalletApplyCreate(BaseModel):
    amount: float | None = None
    invoice_ids: list[int] | None = None


class ConcessionPolicyBase(BaseModel):
    name: str
    concession_type: str = "percent"  # percent / fixed
    value: float
    min_child_position: int = 2
    applies_to_fee_head_id: int | None = None
    academic_year_id: int | None = None
    is_active: bool = True


class ConcessionPolicyCreate(ConcessionPolicyBase):
    pass


class ConcessionPolicyUpdate(BaseModel):
    name: str | None = None
    concession_type: str | None = None
    value: float | None = None
    min_child_position: int | None = None
    applies_to_fee_head_id: int | None = None
    academic_year_id: int | None = None
    is_active: bool | None = None


class ConcessionPolicyResponse(ConcessionPolicyBase):
    id: int
    school_id: int
    fee_head_name: str | None = None
    academic_year_name: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class FamilyFeeProfileBase(BaseModel):
    sibling_discount_enabled: bool = True
    effective_from: date | None = None
    effective_to: date | None = None


class FamilyFeeProfileCreate(FamilyFeeProfileBase):
    family_id: int
    academic_year_id: int


class FamilyFeeProfileUpdate(BaseModel):
    sibling_discount_enabled: bool | None = None
    effective_from: date | None = None
    effective_to: date | None = None


class FamilyFeeProfileResponse(FamilyFeeProfileBase):
    id: int
    family_id: int
    family_name: str | None = None
    family_code: str | None = None
    academic_year_id: int
    academic_year_name: str | None = None
    school_id: int
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
