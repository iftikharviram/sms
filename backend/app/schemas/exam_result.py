from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel


class ExamResultCreate(BaseModel):
    student_id: int
    marks_obtained: float
    remarks: str | None = None


class ExamResultUpdate(BaseModel):
    marks_obtained: float | None = None
    remarks: str | None = None


class ExamResultResponse(BaseModel):
    id: int
    exam_subject_id: int
    student_id: int
    marks_obtained: float
    grade: str | None = None
    remarks: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ExamSubjectMarksCreate(BaseModel):
    marks: list[ExamResultCreate]
