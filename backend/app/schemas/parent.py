from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel

from app.schemas.family import FamilyRef


class ParentBase(BaseModel):
    first_name: str
    last_name: str
    phone: str
    email: str | None = None
    address: str | None = None
    occupation: str | None = None
    cnic: str | None = None
    guardian_relationship: str | None = None
    is_primary: bool = False


class ParentCreate(ParentBase):
    family_id: int | None = None
    student_ids: list[int] = []


class ParentUpdate(BaseModel):
    first_name: str | None = None
    last_name: str | None = None
    phone: str | None = None
    email: str | None = None
    address: str | None = None
    occupation: str | None = None
    cnic: str | None = None
    guardian_relationship: str | None = None
    is_primary: bool | None = None
    family_id: int | None = None
    student_ids: list[int] | None = None


class ParentResponse(ParentBase):
    id: int
    school_id: int
    family_id: int | None = None
    family: FamilyRef | None = None
    students: list[StudentBrief] = []
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


from app.schemas.student import StudentBrief

ParentResponse.model_rebuild()
