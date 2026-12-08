from datetime import date, datetime

from pydantic import BaseModel


class AttendanceSummary(BaseModel):
    present: int = 0
    absent: int = 0
    late: int = 0
    leave: int = 0
    total: int = 0


class FeeSummary(BaseModel):
    monthly_collection: float = 0.0
    outstanding: float = 0.0
    total_invoices: int = 0
    paid_invoices: int = 0
    overdue_invoices: int = 0


class ExamSummary(BaseModel):
    total: int = 0
    published: int = 0
    upcoming: int = 0


class RecentItem(BaseModel):
    id: int
    title: str
    subtitle: str


class DashboardResponse(BaseModel):
    total_students: int = 0
    total_teachers: int = 0
    total_classes: int = 0
    total_subjects: int = 0
    active_academic_year: str = ""
    today_attendance: AttendanceSummary = AttendanceSummary()
    fee_summary: FeeSummary = FeeSummary()
    exam_summary: ExamSummary = ExamSummary()
    recent_students: list[RecentItem] = []
    recent_payments: list[RecentItem] = []


# --- Teacher portal dashboard (scoped to what THIS teacher teaches) ---


class TeacherPeriod(BaseModel):
    period_name: str
    start_time: str
    end_time: str
    subject: str
    class_name: str
    section_name: str
    room: str


class UpcomingExam(BaseModel):
    id: int
    name: str
    exam_type: str
    start_date: date | None = None
    end_date: date | None = None
    is_published: bool = False


class NoticeItem(BaseModel):
    id: int
    title: str
    created_at: datetime


# --- Interactive dashboard charts (recharts renders these on the client) ---


class AttendanceTrendPoint(BaseModel):
    """One calendar day of the attendance trend.

    `present_rate` is the share of marked students recorded PRESENT (late
    students are deliberately not counted as present - the tooltip shows
    every count, so nothing is hidden). It is null when nothing was marked
    that day (weekend, holiday, or attendance not taken) - the chart draws
    a gap rather than pretending the school had 0% attendance.
    """

    date: date
    present: int = 0
    absent: int = 0
    late: int = 0
    leave: int = 0
    total: int = 0
    present_rate: float | None = None


class AttendanceTrendResponse(BaseModel):
    """The window actually returned - it is anchored on the latest marked
    day, not on today, so a school that has fallen behind still gets a
    usable chart instead of an empty one."""

    points: list[AttendanceTrendPoint] = []
    window_start: date
    window_end: date
    marked_days: int = 0


class FeeMonthPoint(BaseModel):
    """One month: what was BILLED (invoices due that month) vs what was
    COLLECTED (payments received that month)."""

    month: str  # "2026-09" - the client formats it, no date parsing
    billed: float = 0.0
    collected: float = 0.0


class FeeTrendResponse(BaseModel):
    points: list[FeeMonthPoint] = []
    window_start: date
    window_end: date


class EnrollmentSlice(BaseModel):
    label: str
    count: int = 0


class EnrollmentResponse(BaseModel):
    by_class: list[EnrollmentSlice] = []
    by_gender: list[EnrollmentSlice] = []
    total_active: int = 0


class TeacherDashboardResponse(BaseModel):
    full_name: str = ""
    employee_id: str = ""
    assigned_sections: int = 0
    today_classes: int = 0
    attendance_pending: int = 0
    total_students: int = 0
    homework_pending: int = 0
    upcoming_exams: list[UpcomingExam] = []
    upcoming_exams_count: int = 0
    notices: list[NoticeItem] = []
    notices_count: int = 0
    today_timetable: list[TeacherPeriod] = []
