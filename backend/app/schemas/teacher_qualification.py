from datetime import datetime

from pydantic import BaseModel


class TeacherQualificationBase(BaseModel):
    degree: str
    institution: str
    year_completed: int | None = None
    grade: str | None = None


class TeacherQualificationCreate(TeacherQualificationBase):
    pass


class TeacherQualificationUpdate(BaseModel):
    degree: str | None = None
    institution: str | None = None
    year_completed: int | None = None
    grade: str | None = None


class TeacherQualificationResponse(TeacherQualificationBase):
    id: int
    teacher_id: int
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
