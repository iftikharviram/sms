from datetime import datetime

from pydantic import BaseModel


class HomeworkSubmissionCreate(BaseModel):
    remarks: str | None = None


class HomeworkSubmissionUpdate(BaseModel):
    marks: float | None = None
    status: str | None = None
    remarks: str | None = None


class HomeworkSubmissionResponse(BaseModel):
    id: int
    homework_id: int
    student_id: int
    submitted_at: datetime
    attachment: str | None = None
    remarks: str | None = None
    marks: float | None = None
    status: str
    created_at: datetime
    updated_at: datetime
    student_name: str | None = None

    model_config = {"from_attributes": True}
