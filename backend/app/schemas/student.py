from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel

from app.schemas.family import FamilyRef
from app.schemas.transport import StudentTransportInput


class MyChildResponse(BaseModel):
    """Lightweight student profile for parent/student portals (avoids cyclic parent refs)."""

    id: int
    student_id: str
    first_name: str
    last_name: str
    roll_number: int | None = None
    photo: str | None = None
    class_id: int | None = None
    section_id: int | None = None
    enrollment_status: str
    class_name: str | None = None
    section_name: str | None = None

    model_config = {"from_attributes": True}


class StudentBase(BaseModel):
    first_name: str
    last_name: str
    date_of_birth: date | None = None
    gender: str | None = None
    cnic: str | None = None
    admission_date: date | None = None
    address: str | None = None
    phone: str | None = None
    email: str | None = None
    religion: str | None = None
    urdu_name: str | None = None
    enrollment_status: str = "active"
    father_name: str | None = None
    father_cnic: str | None = None
    father_phone: str | None = None
    father_whatsapp: str | None = None
    father_workplace: str | None = None
    mother_name: str | None = None
    mother_cnic: str | None = None
    mother_phone: str | None = None
    mother_whatsapp: str | None = None
    mother_workplace: str | None = None
    # Registrar Portal personal extras (admission step 1 / records editing)
    blood_group: str | None = None
    previous_school: str | None = None
    previous_class: str | None = None
    previous_record: str | None = None
    emergency_contact: str | None = None
    authorized_pickup: str | None = None
    student_category: str | None = None


class StudentCreate(StudentBase):
    class_id: int | None = None
    section_id: int | None = None
    parent_ids: list[int] = []
    family_id: int | None = None
    transport: StudentTransportInput | None = None


class StudentUpdate(BaseModel):
    first_name: str | None = None
    last_name: str | None = None
    date_of_birth: date | None = None
    gender: str | None = None
    cnic: str | None = None
    admission_date: date | None = None
    address: str | None = None
    phone: str | None = None
    email: str | None = None
    religion: str | None = None
    urdu_name: str | None = None
    enrollment_status: str | None = None
    father_name: str | None = None
    father_cnic: str | None = None
    father_phone: str | None = None
    father_whatsapp: str | None = None
    father_workplace: str | None = None
    mother_name: str | None = None
    mother_cnic: str | None = None
    mother_phone: str | None = None
    mother_whatsapp: str | None = None
    mother_workplace: str | None = None
    class_id: int | None = None
    section_id: int | None = None
    parent_ids: list[int] | None = None
    family_id: int | None = None
    blood_group: str | None = None
    previous_school: str | None = None
    previous_class: str | None = None
    previous_record: str | None = None
    emergency_contact: str | None = None
    authorized_pickup: str | None = None
    student_category: str | None = None


class ClassRef(BaseModel):
    id: int
    name: str


class SectionRef(BaseModel):
    id: int
    name: str


class StudentBrief(BaseModel):
    id: int
    student_id: str
    first_name: str
    last_name: str
    roll_number: int | None = None
    class_id: int | None = None
    section_id: int | None = None
    enrollment_status: str | None = None

    model_config = {"from_attributes": True}


class StudentResponse(StudentBase):
    id: int
    student_id: str
    admission_number: str | None = None
    roll_number: int | None = None
    photo: str | None = None
    school_id: int
    class_id: int | None = None
    section_id: int | None = None
    family_id: int | None = None
    family: FamilyRef | None = None
    school_class: ClassRef | None = None
    section: SectionRef | None = None
    parents: list[ParentResponse] = []
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class StudentPerformanceItem(BaseModel):
    """One row of the teacher's Student Performance watchlist."""

    id: int
    student_no: str
    first_name: str
    last_name: str
    roll_number: int | None = None
    photo: str | None = None
    class_id: int | None = None
    class_name: str | None = None
    section_id: int | None = None
    section_name: str | None = None
    attendance_total: int = 0
    attendance_absent: int = 0
    attendance_percentage: float | None = None
    average_percentage: float | None = None
    results_count: int = 0
    homework_assigned: int = 0
    homework_submitted: int = 0
    penalties: int = 0
    open_risk_alerts: int = 0


from app.schemas.parent import ParentResponse

StudentResponse.model_rebuild()
