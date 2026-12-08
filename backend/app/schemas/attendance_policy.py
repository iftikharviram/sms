from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel


class AttendancePolicyBase(BaseModel):
    name: str
    unauthorized_absence_fine: float = 0
    late_fine: float = 0
    max_absences: int = 10
    warning_after_days: int = 3
    is_active: bool = True
    academic_year_id: int | None = None


class AttendancePolicyCreate(AttendancePolicyBase):
    pass


class AttendancePolicyUpdate(BaseModel):
    name: str | None = None
    unauthorized_absence_fine: float | None = None
    late_fine: float | None = None
    max_absences: int | None = None
    warning_after_days: int | None = None
    is_active: bool | None = None
    academic_year_id: int | None = None


class AttendancePolicyResponse(AttendancePolicyBase):
    id: int
    school_id: int
    created_at: datetime
    updated_at: datetime

    academic_year_name: str | None = None

    model_config = {"from_attributes": True}
