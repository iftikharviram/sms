"""Pydantic shapes for the Registrar Portal endpoints."""

from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel, Field, computed_field


# ------------------------------------------------------------ inquiries


class AdmissionInquiryBase(BaseModel):
    student_name: str
    guardian_name: str | None = None
    contact_number: str | None = None
    interested_class_id: int | None = None
    interested_class_name: str | None = None
    previous_school: str | None = None
    inquiry_date: date
    source: str | None = None
    remarks: str | None = None
    status: str = "new"


class AdmissionInquiryCreate(AdmissionInquiryBase):
    pass


class AdmissionInquiryUpdate(BaseModel):
    student_name: str | None = None
    guardian_name: str | None = None
    contact_number: str | None = None
    interested_class_id: int | None = None
    interested_class_name: str | None = None
    previous_school: str | None = None
    inquiry_date: date | None = None
    source: str | None = None
    remarks: str | None = None
    status: str | None = None


class AdmissionInquiryResponse(AdmissionInquiryBase):
    id: int
    school_id: int
    admission_id: int | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# ------------------------------------------------------------- admissions


class AdmissionBase(BaseModel):
    academic_year_id: int | None = None
    # step 1
    first_name: str
    last_name: str
    date_of_birth: date | None = None
    gender: str | None = None
    cnic: str | None = None
    blood_group: str | None = None
    religion: str | None = None
    photo: str | None = None
    previous_school: str | None = None
    previous_class: str | None = None
    # step 2
    father_name: str | None = None
    father_phone: str | None = None
    mother_name: str | None = None
    mother_phone: str | None = None
    guardian_name: str | None = None
    guardian_relationship: str | None = None
    guardian_phone: str | None = None
    email: str | None = None
    address: str | None = None
    emergency_contact: str | None = None
    primary_contact_person: str | None = None
    authorized_pickup: str | None = None
    parent_id: int | None = None
    family_id: int | None = None
    # step 3
    admission_date: date | None = None
    class_id: int | None = None
    section_id: int | None = None
    previous_record: str | None = None
    previous_result: str | None = None
    class_teacher: str | None = None
    student_category: str = "regular"


class AdmissionCreate(AdmissionBase):
    inquiry_id: int | None = None


class AdmissionUpdate(BaseModel):
    """Any field of steps 1-3 while the application is still open."""

    model_config = {"extra": "ignore"}

    academic_year_id: int | None = None
    first_name: str | None = None
    last_name: str | None = None
    date_of_birth: date | None = None
    gender: str | None = None
    cnic: str | None = None
    blood_group: str | None = None
    religion: str | None = None
    photo: str | None = None
    previous_school: str | None = None
    previous_class: str | None = None
    father_name: str | None = None
    father_phone: str | None = None
    mother_name: str | None = None
    mother_phone: str | None = None
    guardian_name: str | None = None
    guardian_relationship: str | None = None
    guardian_phone: str | None = None
    email: str | None = None
    address: str | None = None
    emergency_contact: str | None = None
    primary_contact_person: str | None = None
    authorized_pickup: str | None = None
    parent_id: int | None = None
    family_id: int | None = None
    admission_date: date | None = None
    class_id: int | None = None
    section_id: int | None = None
    previous_record: str | None = None
    previous_result: str | None = None
    class_teacher: str | None = None
    student_category: str | None = None


class AdmissionDocumentResponse(BaseModel):
    id: int
    student_id: int | None = None
    admission_id: int | None = None
    document_type: str
    document_url: str
    file_name: str | None = None
    status: str = "pending"
    verified_by: int | None = None
    verified_at: datetime | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class AdmissionResponse(AdmissionBase):
    id: int
    school_id: int
    admission_number: str | None = None
    status: str = "draft"
    rejection_reason: str | None = None
    review_notes: str | None = None
    submitted_at: datetime | None = None
    reviewed_at: datetime | None = None
    approved_at: datetime | None = None
    enrolled_at: datetime | None = None
    created_by: int | None = None
    approved_by: int | None = None
    enrolled_by: int | None = None
    student_id: int | None = None
    inquiry_id: int | None = None
    created_at: datetime
    updated_at: datetime
    documents: list[AdmissionDocumentResponse] = []

    @computed_field  # type: ignore[prop-decorator]
    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}".strip()

    model_config = {"from_attributes": True}


class AdmissionActionRequest(BaseModel):
    note: str | None = None
    reason: str | None = None


class SectionSeatOption(BaseModel):
    id: int
    name: str
    capacity: int | None = None
    occupied: int = 0
    free: int | None = None
    is_full: bool = False


# ------------------------------------------------------------ documents


class DocumentStatusUpdate(BaseModel):
    status: str = Field(pattern="^(pending|verified|rejected)$")
    note: str | None = None


# -------------------------------------------------------------- transfers


class TransferCreate(BaseModel):
    student_id: int
    transfer_type: str = Field(default="school", pattern="^(section|class|school)$")
    academic_year_id: int | None = None
    to_class_id: int | None = None
    to_section_id: int | None = None
    to_school_name: str | None = None
    effective_date: date | None = None
    reason: str | None = None


class TransferResponse(BaseModel):
    id: int
    school_id: int
    student_id: int
    transfer_type: str
    academic_year_id: int | None = None
    from_class_id: int | None = None
    from_section_id: int | None = None
    to_class_id: int | None = None
    to_section_id: int | None = None
    to_school_name: str | None = None
    effective_date: date | None = None
    reason: str | None = None
    status: str = "submitted"
    requested_by: int | None = None
    decided_by: int | None = None
    decided_at: datetime | None = None
    decision_note: str | None = None
    created_at: datetime
    updated_at: datetime
    # denormalised for the list screen
    student_name: str | None = None
    student_number: str | None = None
    from_class_name: str | None = None
    from_section_name: str | None = None
    to_class_name: str | None = None
    to_section_name: str | None = None

    model_config = {"from_attributes": True}


class DecisionRequest(BaseModel):
    action: str = Field(pattern="^(approve|reject)$")
    note: str | None = None


# ----------------------------------------------------------- withdrawals


class WithdrawalCreate(BaseModel):
    student_id: int
    leaving_date: date | None = None
    reason: str | None = None
    last_class_id: int | None = None
    transfer_to_school: str | None = None
    dues_status: str = Field(default="pending", pattern="^(pending|cleared|waived)$")
    dues_note: str | None = None
    property_returned: bool = False
    property_note: str | None = None


class WithdrawalUpdate(BaseModel):
    leaving_date: date | None = None
    reason: str | None = None
    last_class_id: int | None = None
    transfer_to_school: str | None = None
    dues_status: str | None = Field(default=None, pattern="^(pending|cleared|waived)$")
    dues_note: str | None = None
    property_returned: bool | None = None
    property_note: str | None = None


class CertificateResponse(BaseModel):
    id: int
    school_id: int
    student_id: int
    withdrawal_id: int | None = None
    certificate_type: str
    certificate_number: str
    issued_date: date
    status: str = "issued"
    content: dict = {}
    issued_by: int | None = None
    created_at: datetime
    updated_at: datetime
    student_name: str | None = None
    student_number: str | None = None

    model_config = {"from_attributes": True}


class WithdrawalResponse(BaseModel):
    id: int
    school_id: int
    student_id: int
    leaving_date: date | None = None
    reason: str | None = None
    last_class_id: int | None = None
    transfer_to_school: str | None = None
    dues_status: str = "pending"
    dues_note: str | None = None
    property_returned: bool = False
    property_note: str | None = None
    status: str = "submitted"
    requested_by: int | None = None
    decided_by: int | None = None
    decided_at: datetime | None = None
    decision_note: str | None = None
    created_at: datetime
    updated_at: datetime
    student_name: str | None = None
    student_number: str | None = None
    last_class_name: str | None = None
    outstanding_dues: float = 0.0
    certificates: list[CertificateResponse] = []

    model_config = {"from_attributes": True}


# ------------------------------------------------------------- dashboard


class RegistrarDashboard(BaseModel):
    total_students: int = 0
    new_admissions_this_month: int = 0
    pending_inquiries: int = 0
    applications_pending: int = 0
    documents_pending: int = 0
    awaiting_allocation: int = 0
    withdrawn_students: int = 0
    recent_students: list[dict] = []
    pending_applications: list[dict] = []
    recent_inquiries: list[dict] = []


# ------------------------------------------------------------- allocation


class AllocationRequest(BaseModel):
    student_id: int
    section_id: int
    academic_year_id: int | None = None


# -------------------------------------------------------- promotion queue


class PromotionRequestCreate(BaseModel):
    payload: dict
    note: str | None = None


class PromotionRequestResponse(BaseModel):
    id: int
    school_id: int
    from_academic_year_id: int | None = None
    to_academic_year_id: int | None = None
    payload: dict = {}
    note: str | None = None
    status: str = "pending"
    requested_by: int | None = None
    decided_by: int | None = None
    decided_at: datetime | None = None
    decision_note: str | None = None
    result: dict | None = None
    created_at: datetime
    updated_at: datetime
    requested_by_name: str | None = None

    model_config = {"from_attributes": True}


# --------------------------------------------------------- parent portal


class ParentPortalRequest(BaseModel):
    username: str
    password: str


class ParentLinkRequest(BaseModel):
    student_ids: list[int] = []
    family_id: int | None = None


# ------------------------------------------------------------ change log


class StudentChangeResponse(BaseModel):
    id: int
    student_id: int
    changed_by: int | None = None
    changed_by_name: str | None = None
    section: str
    changes: dict = {}
    note: str | None = None
    created_at: datetime

    model_config = {"from_attributes": True}
