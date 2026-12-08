from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel


class AttendanceDetailBase(BaseModel):
    student_id: int
    status: str
    remarks: str | None = None


class AttendanceDetailCreate(AttendanceDetailBase):
    pass


class AttendanceDetailResponse(AttendanceDetailBase):
    id: int
    attendance_id: int
    marked_by: int | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class AttendanceCreate(BaseModel):
    date: date
    section_id: int
    records: list[AttendanceDetailCreate]


class AttendanceUpdate(BaseModel):
    records: list[AttendanceDetailCreate] | None = None


class AttendanceResponse(BaseModel):
    id: int
    date: date
    section_id: int
    academic_year_id: int
    school_id: int
    created_by: int | None = None
    details: list[AttendanceDetailResponse] = []
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class StudentAttendanceReport(BaseModel):
    student_id: int
    student_name: str
    total_days: int
    present: int
    absent: int
    late: int
    leave: int
    percentage: float


class AttendanceMarkRow(BaseModel):
    student_id: int
    student_no: str
    roll_number: int | None = None
    student_name: str
    status: str = "present"
    remarks: str | None = None
    approved_leave: bool = False


class AttendanceMarkSheet(BaseModel):
    attendance_id: int | None = None
    date: date
    section_id: int
    class_name: str | None = None
    section_name: str | None = None
    already_marked: bool
    rows: list[AttendanceMarkRow]


class MonthlyStat(BaseModel):
    status: str
    count: int


class AttendanceMonthlySummary(BaseModel):
    section_id: int
    year: int
    month: int
    total_school_days: int
    stats: list[MonthlyStat]
    daily: list[dict]
