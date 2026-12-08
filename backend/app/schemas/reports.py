from pydantic import BaseModel


class AttendanceReportRow(BaseModel):
    date: str = ""
    present: int = 0
    absent: int = 0
    late: int = 0
    leave: int = 0
    total: int = 0


class StudentAttendanceReportItem(BaseModel):
    student_id: int
    student_name: str
    total_days: int = 0
    present: int = 0
    absent: int = 0
    percentage: float = 0.0


class AttendanceReportResponse(BaseModel):
    section_id: int | None = None
    class_id: int | None = None
    from_date: str = ""
    to_date: str = ""
    summary: AttendanceReportRow = AttendanceReportRow()
    daily_breakdown: list[AttendanceReportRow] = []
    student_breakdown: list[StudentAttendanceReportItem] = []


class FeeReportRow(BaseModel):
    label: str = ""
    total_invoices: int = 0
    total_amount: float = 0.0
    collected: float = 0.0
    outstanding: float = 0.0


class FeeReportResponse(BaseModel):
    from_date: str = ""
    to_date: str = ""
    summary: FeeReportRow = FeeReportRow()
    breakdown: list[FeeReportRow] = []


class StudentReportResponse(BaseModel):
    total_active: int = 0
    total_inactive: int = 0
    by_class: list[dict] = []
    by_gender: list[dict] = []
    new_admissions: int = 0


class ExamReportRow(BaseModel):
    subject_name: str = ""
    total_students: int = 0
    average_marks: float = 0.0
    pass_count: int = 0
    fail_count: int = 0
    pass_percentage: float = 0.0
    highest_marks: float = 0.0
    lowest_marks: float = 0.0


class ExamReportResponse(BaseModel):
    exam_name: str = ""
    class_name: str = ""
    total_students: int = 0
    subject_breakdown: list[ExamReportRow] = []


class TeacherReportResponse(BaseModel):
    total_active: int = 0
    total_inactive: int = 0
    by_status: list[dict] = []
    subject_distribution: list[dict] = []
