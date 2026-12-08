from datetime import date, datetime, timedelta

from sqlalchemy import Date, cast, func
from sqlalchemy.orm import Session

from app.models.academic_year import AcademicYear
from app.models.attendance import Attendance, AttendanceDetail
from app.models.exam import Exam
from app.models.fee_invoice import FeeInvoice
from app.models.fee_payment import FeePayment
from app.models.school_class import SchoolClass
from app.models.section import Section
from app.models.student import Student
from app.models.subject import Subject
from app.models.teacher import Teacher
from app.schemas.dashboard import (
    AttendanceSummary,
    AttendanceTrendPoint,
    AttendanceTrendResponse,
    DashboardResponse,
    EnrollmentResponse,
    EnrollmentSlice,
    ExamSummary,
    FeeMonthPoint,
    FeeSummary,
    FeeTrendResponse,
    RecentItem,
)


def get_dashboard_summary(db: Session, school_id: int) -> DashboardResponse:
    academic_year = db.query(AcademicYear).filter(
        AcademicYear.school_id == school_id,
        AcademicYear.is_current.is_(True),
    ).first()
    academic_year_name = academic_year.name if academic_year else ""

    total_students = db.query(func.count(Student.id)).filter(
        Student.school_id == school_id,
        Student.enrollment_status == "active",
    ).scalar() or 0

    total_teachers = db.query(func.count(Teacher.id)).filter(
        Teacher.school_id == school_id,
        Teacher.employment_status == "active",
    ).scalar() or 0

    total_classes = db.query(func.count(SchoolClass.id)).filter(
        SchoolClass.school_id == school_id,
    ).scalar() or 0

    total_subjects = db.query(func.count(Subject.id)).filter(
        Subject.school_id == school_id,
    ).scalar() or 0

    today = date.today()
    today_stats = (
        db.query(
            AttendanceDetail.status,
            func.count(AttendanceDetail.id).label("cnt"),
        )
        .join(Attendance, Attendance.id == AttendanceDetail.attendance_id)
        .filter(
            Attendance.school_id == school_id,
            Attendance.date == today,
        )
        .group_by(AttendanceDetail.status)
        .all()
    )
    counts = {status: cnt for status, cnt in today_stats}
    present = counts.get("present", 0)
    absent = counts.get("absent", 0)
    late = counts.get("late", 0)
    leave = counts.get("leave", 0)
    total = present + absent + late + leave
    today_attendance_summary = AttendanceSummary(
        present=present,
        absent=absent,
        late=late,
        leave=leave,
        total=total,
    )

    first_of_month = today.replace(day=1)
    monthly_collection = db.query(func.coalesce(func.sum(FeePayment.amount_paid), 0)).filter(
        FeePayment.school_id == school_id,
        FeePayment.payment_date >= first_of_month,
        FeePayment.payment_date <= today,
    ).scalar() or 0.0

    outstanding = db.query(func.coalesce(func.sum(FeeInvoice.amount - FeeInvoice.paid_amount), 0)).filter(
        FeeInvoice.school_id == school_id,
        FeeInvoice.status.in_(["pending", "partially_paid"]),
    ).scalar() or 0.0

    total_invoices = db.query(func.count(FeeInvoice.id)).filter(
        FeeInvoice.school_id == school_id,
    ).scalar() or 0

    paid_invoices = db.query(func.count(FeeInvoice.id)).filter(
        FeeInvoice.school_id == school_id,
        FeeInvoice.status == "paid",
    ).scalar() or 0

    overdue = db.query(func.count(FeeInvoice.id)).filter(
        FeeInvoice.school_id == school_id,
        FeeInvoice.due_date < today,
        FeeInvoice.status.in_(["pending", "partially_paid"]),
    ).scalar() or 0

    total_exams = db.query(func.count(Exam.id)).filter(
        Exam.school_id == school_id,
    ).scalar() or 0

    published_exams = db.query(func.count(Exam.id)).filter(
        Exam.school_id == school_id,
        Exam.is_published.is_(True),
    ).scalar() or 0

    upcoming_exams = db.query(func.count(Exam.id)).filter(
        Exam.school_id == school_id,
        Exam.start_date >= today,
        Exam.is_published.is_(False),
    ).scalar() or 0

    recent_students_q = db.query(Student).filter(
        Student.school_id == school_id,
    ).order_by(Student.created_at.desc()).limit(5).all()

    recent_students = [
        RecentItem(id=s.id, title=f"{s.first_name} {s.last_name}", subtitle=s.student_id)
        for s in recent_students_q
    ]

    recent_payments_q = db.query(FeePayment).filter(
        FeePayment.school_id == school_id,
    ).order_by(FeePayment.created_at.desc()).limit(5).all()

    recent_payments = [
        RecentItem(
            id=p.id,
            title=f"Rs. {p.amount_paid:.0f}",
            subtitle=p.payment_date.isoformat() if p.payment_date else "",
        )
        for p in recent_payments_q
    ]

    return DashboardResponse(
        total_students=total_students,
        total_teachers=total_teachers,
        total_classes=total_classes,
        total_subjects=total_subjects,
        active_academic_year=academic_year_name,
        today_attendance=today_attendance_summary,
        fee_summary=FeeSummary(
            monthly_collection=monthly_collection,
            outstanding=outstanding,
            total_invoices=total_invoices,
            paid_invoices=paid_invoices,
            overdue_invoices=overdue,
        ),
        exam_summary=ExamSummary(
            total=total_exams,
            published=published_exams,
            upcoming=upcoming_exams,
        ),
        recent_students=recent_students,
        recent_payments=recent_payments,
    )


# --------------------------- dashboard charts --------------------------- #

#: Legend order for the attendance trend.
_ATTENDANCE_STATUSES = ("present", "absent", "late", "leave")


def _month_start(d: date) -> date:
    return d.replace(day=1)


def _add_months(d: date, months: int) -> date:
    """Shift a first-of-month date by whole months, rolling the year over."""
    total = (d.year * 12 + (d.month - 1)) + months
    return date(total // 12, total % 12 + 1, 1)


def get_attendance_trend(db: Session, school_id: int, days: int) -> AttendanceTrendResponse:
    """Attendance day by day, over the window ENDING ON THE LATEST MARKED DAY.

    Anchoring on `max(attendance.date)` instead of on today means a school
    that has fallen behind still gets a usable chart rather than an empty
    grid - and the returned window lets the UI label the real dates, so the
    chart never pretends the data is more recent than it is.
    """
    latest = (
        db.query(func.max(Attendance.date))
        .filter(Attendance.school_id == school_id)
        .scalar()
    )
    if latest is None:
        today = date.today()
        return AttendanceTrendResponse(window_start=today, window_end=today, marked_days=0)

    window_end = latest
    window_start = window_end - timedelta(days=days - 1)

    rows = (
        db.query(Attendance.date, AttendanceDetail.status, func.count(AttendanceDetail.id))
        .join(Attendance, Attendance.id == AttendanceDetail.attendance_id)
        .filter(
            Attendance.school_id == school_id,
            Attendance.date >= window_start,
            Attendance.date <= window_end,
        )
        .group_by(Attendance.date, AttendanceDetail.status)
        .all()
    )

    by_day: dict[date, dict[str, int]] = {}
    for day, status, count in rows:
        bucket = by_day.setdefault(day, {s: 0 for s in _ATTENDANCE_STATUSES})
        if status in bucket:
            bucket[status] = count

    points: list[AttendanceTrendPoint] = []
    marked_days = 0
    day = window_start
    while day <= window_end:
        counts = by_day.get(day, {s: 0 for s in _ATTENDANCE_STATUSES})
        total = sum(counts.values())
        if total:
            marked_days += 1
        points.append(
            AttendanceTrendPoint(
                date=day,
                present=counts["present"],
                absent=counts["absent"],
                late=counts["late"],
                leave=counts["leave"],
                total=total,
                # Days with nothing marked report None, not 0.0.
                present_rate=round(counts["present"] / total, 4) if total else None,
            )
        )
        day += timedelta(days=1)

    return AttendanceTrendResponse(
        points=points,
        window_start=window_start,
        window_end=window_end,
        marked_days=marked_days,
    )


def get_fee_trend(db: Session, school_id: int, months: int) -> FeeTrendResponse:
    """Billed vs collected per month over the last `months` calendar months.

    Each series is bucketed on its own natural date: invoices on `due_date`
    (what the school asked for) and payments on `payment_date` (what
    actually arrived). Months with neither come back as zeros so the bar
    chart's x-axis stays stable instead of collapsing to two categories.
    """
    window_end = _month_start(date.today())
    window_start = _add_months(window_end, -(months - 1))
    after_window = _add_months(window_end, 1)

    collected_rows = (
        db.query(
            cast(func.date_trunc("month", FeePayment.payment_date), Date).label("month"),
            func.coalesce(func.sum(FeePayment.amount_paid), 0.0),
        )
        .filter(
            FeePayment.school_id == school_id,
            FeePayment.payment_date >= window_start,
            FeePayment.payment_date < after_window,
        )
        .group_by("month")
        .all()
    )
    billed_rows = (
        db.query(
            cast(func.date_trunc("month", FeeInvoice.due_date), Date).label("month"),
            func.coalesce(func.sum(FeeInvoice.amount), 0.0),
        )
        .filter(
            FeeInvoice.school_id == school_id,
            FeeInvoice.due_date >= window_start,
            FeeInvoice.due_date < after_window,
        )
        .group_by("month")
        .all()
    )

    buckets: dict[date, dict[str, float]] = {}
    cursor = window_start
    while cursor <= window_end:
        buckets[cursor] = {"billed": 0.0, "collected": 0.0}
        cursor = _add_months(cursor, 1)

    for month, amount in collected_rows:
        key = month if isinstance(month, date) else month.date()
        if key in buckets:
            buckets[key]["collected"] = float(amount or 0)
    for month, amount in billed_rows:
        key = month if isinstance(month, date) else month.date()
        if key in buckets:
            buckets[key]["billed"] = float(amount or 0)

    points = [
        FeeMonthPoint(
            month=f"{m.year:04d}-{m.month:02d}",
            billed=values["billed"],
            collected=values["collected"],
        )
        for m, values in sorted(buckets.items())
    ]
    return FeeTrendResponse(points=points, window_start=window_start, window_end=window_end)


def _gender_label(raw: str | None) -> str:
    return {"male": "Male", "female": "Female"}.get((raw or "").strip().lower(), "Not recorded")


def get_enrollment_breakdown(db: Session, school_id: int) -> EnrollmentResponse:
    """Active students by class (largest first) and by gender.

    Students with no section yet are reported under "Unassigned" rather than
    dropped, so the bars always add up to `total_active`.
    """
    by_class_rows = (
        db.query(SchoolClass.name, func.count(Student.id))
        .select_from(Student)
        .outerjoin(Section, Section.id == Student.section_id)
        .outerjoin(SchoolClass, SchoolClass.id == Section.class_id)
        .filter(Student.school_id == school_id, Student.enrollment_status == "active")
        # Group by the bare column, not a coalesce() wrapping it: Postgres
        # sees the parameter markers in GROUP BY and ORDER BY as distinct
        # expressions and rejects the query. NULL is mapped in Python below.
        .group_by(SchoolClass.name)
        .order_by(func.count(Student.id).desc(), SchoolClass.name)
        .all()
    )

    by_gender_rows = (
        db.query(Student.gender, func.count(Student.id))
        .filter(Student.school_id == school_id, Student.enrollment_status == "active")
        .group_by(Student.gender)
        .order_by(func.count(Student.id).desc())
        .all()
    )

    total_active = (
        db.query(func.count(Student.id))
        .filter(Student.school_id == school_id, Student.enrollment_status == "active")
        .scalar()
        or 0
    )

    return EnrollmentResponse(
        by_class=[
            EnrollmentSlice(label=label or "Unassigned", count=count)
            for label, count in by_class_rows
        ],
        by_gender=[
            EnrollmentSlice(label=_gender_label(gender), count=count)
            for gender, count in by_gender_rows
        ],
        total_active=total_active,
    )
