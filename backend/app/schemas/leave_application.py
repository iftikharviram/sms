from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel


class LeaveApplicationCreate(BaseModel):
    student_id: int
    from_date: date
    to_date: date
    reason: str
    attachment: str | None = None


class LeaveReview(BaseModel):
    remarks: str | None = None


class LeaveApplicationResponse(BaseModel):
    id: int
    student_id: int
    academic_year_id: int
    class_id: int | None = None
    section_id: int | None = None
    applied_by: int | None = None
    applicant_type: str
    from_date: date
    to_date: date
    reason: str
    attachment: str | None = None
    status: str
    reviewed_by: int | None = None
    reviewed_at: datetime | None = None
    review_remarks: str | None = None
    school_id: int
    created_at: datetime
    updated_at: datetime

    student_name: str | None = None
    student_no: str | None = None
    class_name: str | None = None
    section_name: str | None = None
    applied_by_name: str | None = None
    reviewer_name: str | None = None

    model_config = {"from_attributes": True}


class LeaveSectionCount(BaseModel):
    section_id: int
    section_name: str
    class_name: str
    pending_count: int
