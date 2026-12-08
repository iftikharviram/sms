from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel


class TeacherBase(BaseModel):
    first_name: str
    last_name: str
    date_of_birth: date | None = None
    gender: str | None = None
    phone: str | None = None
    whatsapp: str | None = None
    email: str | None = None
    address: str | None = None
    qualification: str | None = None
    experience: str | None = None
    joining_date: date | None = None
    employment_status: str = "active"
    base_salary: float = 0.0


class TeacherCreate(TeacherBase):
    employee_id: str
    user_id: int | None = None
    subject_ids: list[int] = []


class TeacherUpdate(BaseModel):
    first_name: str | None = None
    last_name: str | None = None
    date_of_birth: date | None = None
    gender: str | None = None
    phone: str | None = None
    whatsapp: str | None = None
    email: str | None = None
    address: str | None = None
    qualification: str | None = None
    experience: str | None = None
    joining_date: date | None = None
    employment_status: str | None = None
    base_salary: float | None = None
    user_id: int | None = None
    subject_ids: list[int] | None = None


class TeacherResponse(TeacherBase):
    id: int
    employee_id: str
    school_id: int
    user_id: int | None = None
    subjects: list[SubjectResponse] = []
    qualifications: list[TeacherQualificationResponse] = []
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# --- Teacher portal: "My Classes & Students" ---


class TeacherSectionSubject(BaseModel):
    subject_id: int
    subject_name: str
    periods_per_week: int | None = None


class TeacherSectionClass(BaseModel):
    """One class/section the logged-in teacher actually teaches in."""

    class_id: int
    class_name: str
    section_id: int
    section_name: str
    student_count: int
    subjects: list[TeacherSectionSubject] = []


class TeacherMyClassesResponse(BaseModel):
    teacher_id: int
    employee_id: str
    full_name: str
    total_sections: int
    total_students: int
    sections: list[TeacherSectionClass] = []


from app.schemas.subject import SubjectResponse
from app.schemas.teacher_qualification import TeacherQualificationResponse

TeacherResponse.model_rebuild()
