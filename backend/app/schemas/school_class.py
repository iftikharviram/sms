from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel


class SchoolClassBase(BaseModel):
    name: str
    code: str
    description: str | None = None
    academic_year_id: int | None = None


class SchoolClassCreate(SchoolClassBase):
    subject_ids: list[int] = []


class SchoolClassUpdate(BaseModel):
    name: str | None = None
    code: str | None = None
    description: str | None = None
    academic_year_id: int | None = None
    subject_ids: list[int] | None = None


class SchoolClassResponse(SchoolClassBase):
    id: int
    school_id: int
    created_at: datetime
    updated_at: datetime
    sections: list[SectionResponse] = []
    subjects: list[SubjectResponse] = []

    model_config = {"from_attributes": True}


from app.schemas.section import SectionResponse
from app.schemas.subject import SubjectResponse

SchoolClassResponse.model_rebuild()
