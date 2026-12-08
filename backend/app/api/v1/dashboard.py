from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import forbid_student, get_current_user, require_permission
from app.crud.academic_year import get_current_academic_year
from app.crud.dashboard import (
    get_attendance_trend,
    get_dashboard_summary,
    get_enrollment_breakdown,
    get_fee_trend,
)
from app.models.user import User
from app.schemas.dashboard import (
    AttendanceTrendResponse,
    DashboardResponse,
    EnrollmentResponse,
    FeeTrendResponse,
    NoticeItem,
    TeacherDashboardResponse,
    TeacherPeriod,
    UpcomingExam,
)

# Students only see their own profile, attendance, results, timetable and fees.
router = APIRouter(prefix="/dashboard", tags=["Dashboard"], dependencies=[Depends(forbid_student)])


def _school_dashboard_user(
    current_user: User = Depends(require_permission("view_dashboard")),
) -> User:
    """Who may read the school-wide dashboard AND its charts.

    A pure teacher gets their OWN board at /dashboard/teacher, which shows
    the classes they teach rather than the whole school's money and totals.
    Shared by every endpoint below so a chart can never be reached by a
    login the main dashboard would have turned away.
    """
    if not current_user.is_superuser and current_user.has_role("Teacher") and current_user.role_names <= {"Teacher"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Teachers use /dashboard/teacher - this is the school admin dashboard",
        )
    return current_user


@router.get("/", response_model=DashboardResponse)
def read_dashboard(
    db: Session = Depends(get_db),
    current_user: User = Depends(_school_dashboard_user),
):
    return get_dashboard_summary(db, school_id=current_user.school_id)


# ------------------------- interactive charts ------------------------- #
# Each series is its own endpoint so the dashboard's cards load
# independently: a slow aggregation never blocks the KPI tiles above it.


@router.get("/charts/attendance-trend", response_model=AttendanceTrendResponse)
def chart_attendance_trend(
    days: int = Query(30, ge=7, le=180, description="Calendar days in the window"),
    db: Session = Depends(get_db),
    current_user: User = Depends(_school_dashboard_user),
):
    """Present-rate per day. The window ends on the latest marked day, so a
    school that has stopped marking attendance still gets a real chart."""
    return get_attendance_trend(db, school_id=current_user.school_id, days=days)


@router.get("/charts/fee-collection", response_model=FeeTrendResponse)
def chart_fee_collection(
    months: int = Query(12, ge=3, le=24, description="Calendar months in the window"),
    db: Session = Depends(get_db),
    current_user: User = Depends(_school_dashboard_user),
):
    """Billed (invoices due) vs collected (payments received), per month."""
    return get_fee_trend(db, school_id=current_user.school_id, months=months)


@router.get("/charts/enrollment", response_model=EnrollmentResponse)
def chart_enrollment(
    db: Session = Depends(get_db),
    current_user: User = Depends(_school_dashboard_user),
):
    """Active students by class and by gender."""
    return get_enrollment_breakdown(db, school_id=current_user.school_id)


@router.get("/teacher", response_model=TeacherDashboardResponse)
def read_teacher_dashboard(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_dashboard")),
):
    """Everything a teacher wants to know at 8am: today's periods, whose
    attendance is still missing, homework waiting for review, upcoming exams
    and the latest school notice - scoped to the classes this teacher teaches.
    """
    from sqlalchemy import func

    from app.models.attendance import Attendance
    from app.models.homework import Homework
    from app.models.homework_submission import HomeworkSubmission
    from app.models.student import Student
    from app.models.teacher import Teacher

    teacher = db.query(Teacher).filter(Teacher.user_id == current_user.id).first()
    if not teacher or teacher.school_id != current_user.school_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="The school dashboard is for staff - this login has no teacher profile",
        )

    from app.services.leave import get_teacher_section_ids

    section_ids = get_teacher_section_ids(db, teacher.id)
    today = date.today()

    total_students = 0
    attendance_pending = 0
    if section_ids:
        total_students = (
            db.query(func.count(Student.id))
            .filter(Student.section_id.in_(section_ids), Student.enrollment_status == "active")
            .scalar()
            or 0
        )
        marked = {
            row[0]
            for row in db.query(Attendance.section_id)
            .filter(Attendance.section_id.in_(section_ids), Attendance.date == today)
            .all()
        }
        attendance_pending = len([sid for sid in section_ids if sid not in marked])

    homework_pending = (
        db.query(func.count(HomeworkSubmission.id))
        .join(Homework, Homework.id == HomeworkSubmission.homework_id)
        .filter(Homework.teacher_id == teacher.id, HomeworkSubmission.status == "submitted")
        .scalar()
        or 0
    )

    return _teacher_payload(
        db,
        current_user,
        teacher,
        section_ids=section_ids,
        total_students=total_students,
        attendance_pending=attendance_pending,
        homework_pending=homework_pending,
        today=today,
    )


def _teacher_payload(
    db: Session,
    current_user: User,
    teacher,
    *,
    section_ids: list[int],
    total_students: int,
    attendance_pending: int,
    homework_pending: int,
    today: date,
) -> TeacherDashboardResponse:
    from app.models.exam import Exam
    from app.models.notice import Notice
    from app.models.period import Period
    from app.models.school_day import SchoolDay
    from app.models.timetable_entry import TimetableEntry

    exam_rows = (
        db.query(Exam)
        .filter(
            Exam.school_id == current_user.school_id,
            Exam.end_date.isnot(None),
            Exam.end_date >= today,
        )
        .order_by(Exam.start_date.asc())
        .all()
    )
    upcoming_exams = [
        UpcomingExam(
            id=e.id,
            name=e.name,
            exam_type=e.exam_type,
            start_date=e.start_date,
            end_date=e.end_date,
            is_published=bool(e.is_published),
        )
        for e in exam_rows[:5]
    ]

    notice_rows = (
        db.query(Notice).filter(Notice.school_id == current_user.school_id).order_by(Notice.created_at.desc()).all()
    )
    notices = [NoticeItem(id=n.id, title=n.title, created_at=n.created_at) for n in notice_rows[:3]]

    today_timetable: list[TeacherPeriod] = []
    day = (
        db.query(SchoolDay)
        .filter(SchoolDay.school_id == current_user.school_id, SchoolDay.day_name == today.strftime("%A"))
        .first()
    )
    academic_year = get_current_academic_year(db, current_user.school_id or 0)
    if day is not None and day.is_working and academic_year is not None:
        from app.crud.timetable_advanced import resolve_version_id

        version_id = resolve_version_id(db, academic_year.id, current_user.school_id, None, prefer_published=True)
        entries = (
            db.query(TimetableEntry)
            .filter(
                TimetableEntry.school_id == current_user.school_id,
                TimetableEntry.teacher_id == teacher.id,
                TimetableEntry.day_id == day.id,
            )
            .order_by(TimetableEntry.period_id)
            .all()
        )
        if version_id is not None:
            entries = [e for e in entries if e.version_id == version_id]
        for entry in entries:
            period = entry.period
            today_timetable.append(
                TeacherPeriod(
                    period_name=period.name if period else "",
                    start_time=period.start_time.strftime("%H:%M") if period else "",
                    end_time=period.end_time.strftime("%H:%M") if period else "",
                    subject=entry.subject.name if entry.subject else "",
                    class_name=entry.school_class.name if entry.school_class else "",
                    section_name=entry.section.name if entry.section else "",
                    room=entry.room.name if entry.room else "",
                )
            )

    return TeacherDashboardResponse(
        full_name=f"{teacher.first_name} {teacher.last_name}",
        employee_id=teacher.employee_id,
        assigned_sections=len(section_ids),
        today_classes=len(today_timetable),
        attendance_pending=attendance_pending,
        total_students=total_students,
        homework_pending=homework_pending,
        upcoming_exams=upcoming_exams,
        upcoming_exams_count=len(exam_rows),
        notices=notices,
        notices_count=len(notice_rows),
        today_timetable=today_timetable,
    )
