from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel, Field, model_validator


class ExamScheduleItem(BaseModel):
    subject_id: int
    exam_date: date
    start_time: str | None = None
    end_time: str | None = None
    venue: str | None = None
    notes: str | None = None


class ExamScheduleCreate(BaseModel):
    """Save a whole date sheet in one call (upsert per subject)."""

    exam_id: int
    items: list[ExamScheduleItem] = Field(min_length=1)

    @model_validator(mode="after")
    def _one_subject_each(self) -> "ExamScheduleCreate":
        ids = [item.subject_id for item in self.items]
        if len(ids) != len(set(ids)):
            raise ValueError("each subject may appear only once in a date sheet")
        return self


class ExamScheduleUpdate(BaseModel):
    exam_date: date | None = None
    start_time: str | None = None
    end_time: str | None = None
    venue: str | None = None
    notes: str | None = None


class ExamSchedulePublish(BaseModel):
    exam_id: int
    publish: bool = True


class ExamScheduleResponse(BaseModel):
    id: int
    school_id: int
    exam_id: int
    subject_id: int
    exam_date: date
    start_time: str | None = None
    end_time: str | None = None
    venue: str | None = None
    notes: str | None = None
    status: str
    subject_name: str | None = None
    exam_name: str | None = None
    class_name: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ExamApproveResponse(BaseModel):
    id: int
    approved_by: int | None = None
    approved_by_name: str | None = None
    approved_at: datetime | None = None
    is_published: bool = False
