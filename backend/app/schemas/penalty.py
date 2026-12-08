from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel


class StudentPenaltyCreate(BaseModel):
    student_id: int
    penalty_type: str = "unauthorized_absence"  # unauthorized_absence / late / other
    reason: str | None = None
    amount: float = 0
    attendance_id: int | None = None
    leave_application_id: int | None = None


class StudentPenaltyUpdate(BaseModel):
    amount: float | None = None
    reason: str | None = None
    penalty_type: str | None = None
    status: str | None = None  # unpaid / paid / waived


class StudentPenaltyResponse(BaseModel):
    id: int
    student_id: int
    attendance_id: int | None = None
    leave_application_id: int | None = None
    penalty_type: str
    reason: str | None = None
    amount: float
    status: str
    created_by: int | None = None
    school_id: int
    created_at: datetime
    updated_at: datetime

    student_name: str | None = None
    student_no: str | None = None
    class_name: str | None = None
    section_name: str | None = None
    creator_name: str | None = None

    model_config = {"from_attributes": True}
