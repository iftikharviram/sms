from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel


class ExamSubjectBase(BaseModel):
    subject_id: int
    total_marks: int
    pass_marks: int


class ExamSubjectCreate(ExamSubjectBase):
    pass


class ExamSubjectResponse(ExamSubjectBase):
    id: int
    exam_id: int
    subject_name: str = ""
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ExamBase(BaseModel):
    name: str
    exam_type: str
    start_date: date
    end_date: date
    description: str | None = None
    is_published: bool = False
    status: str = "open"
    overall_pass_percentage: float = 33.0


class ExamCreate(ExamBase):
    class_id: int
    section_ids: list[int] | None = None
    subjects: list[ExamSubjectCreate]


class ExamUpdate(BaseModel):
    name: str | None = None
    exam_type: str | None = None
    start_date: date | None = None
    end_date: date | None = None
    description: str | None = None
    is_published: bool | None = None
    status: str | None = None
    overall_pass_percentage: float | None = None


class ExamResponse(ExamBase):
    id: int
    class_id: int
    class_name: str | None = None
    section_ids: list[int] | None = None
    academic_year_id: int
    school_id: int
    subjects: list[ExamSubjectResponse] = []
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
