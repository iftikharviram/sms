from datetime import date, datetime

from pydantic import BaseModel


class TeacherAttendanceBase(BaseModel):
    teacher_id: int
    date: date
    status: str
    remarks: str | None = None


class TeacherAttendanceCreate(TeacherAttendanceBase):
    pass


class TeacherAttendanceUpdate(BaseModel):
    status: str | None = None
    remarks: str | None = None


class TeacherAttendanceResponse(TeacherAttendanceBase):
    id: int
    school_id: int
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
