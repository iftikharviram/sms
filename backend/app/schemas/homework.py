from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel, model_validator

from app.schemas.homework_attachment import HomeworkAttachmentResponse
from app.schemas.homework_submission import HomeworkSubmissionResponse


class HomeworkCreate(BaseModel):
    academic_year_id: int | None = None
    class_id: int
    section_id: int
    subject_id: int
    teacher_id: int | None = None
    title: str
    description: str | None = None
    assigned_date: date | None = None
    due_date: date
    status: str = "active"

    @model_validator(mode="after")
    def validate_dates(self) -> "HomeworkCreate":
        if self.due_date < (self.assigned_date or date.today()):
            raise ValueError("due_date must not be before assigned_date")
        return self


class HomeworkUpdate(BaseModel):
    academic_year_id: int | None = None
    class_id: int | None = None
    section_id: int | None = None
    subject_id: int | None = None
    teacher_id: int | None = None
    title: str | None = None
    description: str | None = None
    assigned_date: date | None = None
    due_date: date | None = None
    status: str | None = None


class HomeworkResponse(BaseModel):
    id: int
    academic_year_id: int
    school_id: int
    teacher_id: int
    class_id: int
    section_id: int
    subject_id: int
    title: str
    description: str | None = None
    assigned_date: date
    due_date: date
    status: str
    # Set when a ticked lesson plan published this homework - lets the UI
    # badge it as lesson work rather than hand-set work.
    lesson_plan_id: int | None = None
    academic_year_name: str | None = None
    class_name: str | None = None
    section_name: str | None = None
    subject_name: str | None = None
    teacher_name: str | None = None
    attachments: list[HomeworkAttachmentResponse] = []
    submission_count: int = 0
    my_status: str | None = None
    my_submission: HomeworkSubmissionResponse | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class HomeworkAssignmentResponse(BaseModel):
    class_id: int
    section_id: int
    subject_id: int
    class_name: str | None = None
    section_name: str | None = None
    subject_name: str | None = None


class ChildHomeworkResponse(BaseModel):
    student_id: int
    student_name: str
    student_no: str | None = None
    class_name: str | None = None
    section_name: str | None = None
    items: list[HomeworkResponse] = []


class HomeworkStatsResponse(BaseModel):
    total: int
    today: int
    pending_review: int
    late_submissions: int
    completed: int


class HomeworkSummaryResponse(BaseModel):
    items: list[HomeworkResponse]
    total: int
