"""Principal Portal dashboard: school performance at a glance.

One board that answers the seven questions a principal opens the system with
- how is the school performing academically, is the staff all here, where do
the results stand, was attendance taken, what did the month cost, what is
waiting for my signature, and what is happening in the classrooms.

Read-only by design: every number is tenant-scoped by `current_user.school_id`
and comes from the same tables the individual portals write to. The
Principal's own writes (staff leave, financial approvals, admissions,
transfers, promotions) live on their portal pages and stay behind their own
permissions - this endpoint only reports. The School Admin reaches it too;
no other role does.
"""

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_permission
from app.models.admission import StudentAdmission, StudentTransfer, StudentWithdrawal
from app.models.attendance import Attendance, AttendanceDetail
from app.models.employee import EmployeeLeave
from app.models.exam import Exam
from app.models.fee_invoice import FeeInvoice
from app.models.financial import FinancialApproval
from app.models.final_result import FinalResult
from app.models.leave_application import LeaveApplication
from app.models.payroll import PayrollRun
from app.models.result import Result
from app.models.homework import Homework
from app.models.lesson_plan import LessonPlan
from app.models.school_class import SchoolClass
from app.models.section import Section
from app.models.student import Student
from app.models.student_promotion import PromotionRequest
from app.models.student_risk_alert import StudentRiskAlert
from app.models.subject import Subject
from app.models.teacher import Teacher
from app.models.user import User
from app.services.finance_report import get_summary, resolve_period

router = APIRouter(prefix="/principal", tags=["Principal"])

# The buttons a principal starts work from. Each one is filtered by the same
# permission the page behind it is gated on, so the board never offers a door
# that returns 403.
QUICK_ACTIONS = [
    {"key": "attendance", "label": "Attendance overview", "href": "/attendance-overview", "perm": "view_attendance"},
    {"key": "staff", "label": "Staff & payroll", "href": "/employees", "perm": "view_employee"},
    {"key": "staff_leave", "label": "Staff leave queue", "href": "/employees", "perm": "review_leaveapplication"},
    {"key": "results", "label": "Exam results", "href": "/final-results", "perm": "view_finalresult"},
    {"key": "performance", "label": "Student performance", "href": "/performance", "perm": "view_student"},
    {"key": "plans", "label": "Lesson plans", "href": "/lesson-plans", "perm": "view_lessonplan"},
    {"key": "approvals", "label": "Financial approvals", "href": "/approvals", "perm": "approve_financialapproval"},
    {"key": "reports", "label": "Financial reports", "href": "/financial-reports", "perm": "view_report"},
    {"key": "risk", "label": "Risk alerts", "href": "/risk-alerts", "perm": "view_riskalert"},
]


def _require_school(user: User) -> int:
    if not user.school_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Your account is not linked to a school",
        )
    return user.school_id


def _require_leadership(user: User) -> None:
    """Only the Principal and the School Admin read this board.

    Everyone else holds `view_dashboard` for their own portal, so the
    permission alone cannot keep them out of the school's money numbers.
    """
    if user.is_superuser:
        return
    if not user.has_role("Admin", "Principal"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the Principal or School Admin can read the principal dashboard",
        )


@router.get("/dashboard")
def principal_dashboard(
    period: str = Query("this_month"),
    from_date: date | None = None,
    to_date: date | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_dashboard")),
):
    _require_leadership(current_user)
    school_id = _require_school(current_user)
    today = date.today()

    # --- School performance -------------------------------------------- #
    students_active = (
        db.query(func.count(Student.id))
        .filter(Student.school_id == school_id, Student.enrollment_status == "active")
        .scalar()
        or 0
    )
    teachers_total = db.query(func.count(Teacher.id)).filter(Teacher.school_id == school_id).scalar() or 0
    classes_total = db.query(func.count(SchoolClass.id)).filter(SchoolClass.school_id == school_id).scalar() or 0
    subjects_total = db.query(func.count(Subject.id)).filter(Subject.school_id == school_id).scalar() or 0

    # --- Attendance taken today ---------------------------------------- #
    attendance_today = {"present": 0, "absent": 0, "late": 0, "leave": 0, "excused": 0}
    rows = (
        db.query(AttendanceDetail.status, func.count(AttendanceDetail.id))
        .join(Attendance, Attendance.id == AttendanceDetail.attendance_id)
        .filter(Attendance.school_id == school_id, Attendance.date == today)
        .group_by(AttendanceDetail.status)
        .all()
    )
    for row_status, count in rows:
        if row_status in attendance_today:
            attendance_today[row_status] = int(count)
    marked = sum(attendance_today.values())
    attendance_today["total"] = marked
    attendance_pct = round(100.0 * attendance_today["present"] / marked, 1) if marked else 0.0

    # --- Student results ------------------------------------------------ #
    exams = db.query(Exam).filter(Exam.school_id == school_id).all()
    calculated_exam_ids = {
        row[0] for row in db.query(Result.exam_id).filter(Result.school_id == school_id).distinct()
    }
    awaiting_approval = [
        e for e in exams if e.id in calculated_exam_ids and not e.approved_at and not e.is_published
    ]
    exams_total = len(exams)
    exams_published = sum(1 for e in exams if e.is_published)
    final_results = db.query(func.count(FinalResult.id)).filter(FinalResult.school_id == school_id).scalar() or 0

    # --- What is happening in the classrooms ---------------------------- #
    sections_total = db.query(func.count(Section.id)).filter(Section.school_id == school_id).scalar() or 0
    lesson_plans_total = (
        db.query(func.count(LessonPlan.id)).filter(LessonPlan.school_id == school_id).scalar() or 0
    )
    lesson_plans_completed = (
        db.query(func.count(LessonPlan.id))
        .filter(LessonPlan.school_id == school_id, LessonPlan.status == "completed")
        .scalar()
        or 0
    )
    homework_total = db.query(func.count(Homework.id)).filter(Homework.school_id == school_id).scalar() or 0
    homework_active = (
        db.query(func.count(Homework.id))
        .filter(Homework.school_id == school_id, Homework.status == "active")
        .scalar()
        or 0
    )
    # Sections that have a sheet for today, against the sections that exist -
    # the fastest way to see whether the day's attendance was taken at all.
    sections_marked_today = (
        db.query(func.count(func.distinct(Attendance.section_id)))
        .filter(Attendance.school_id == school_id, Attendance.date == today)
        .scalar()
        or 0
    )
    risk_alerts_open = (
        db.query(func.count(StudentRiskAlert.id))
        .filter(StudentRiskAlert.school_id == school_id, StudentRiskAlert.status == "open")
        .scalar()
        or 0
    )

    # --- Staff monitoring ---------------------------------------------- #
    staff_leaves_pending = (
        db.query(func.count(EmployeeLeave.id))
        .filter(EmployeeLeave.school_id == school_id, EmployeeLeave.status == "pending")
        .scalar()
        or 0
    )
    student_leaves_pending = (
        db.query(func.count(LeaveApplication.id))
        .filter(LeaveApplication.school_id == school_id, LeaveApplication.status == "pending")
        .scalar()
        or 0
    )

    # --- Financial summary --------------------------------------------- #
    try:
        info = resolve_period(period, from_date, to_date)
    except ValueError:
        info = resolve_period("this_month", None, None)
    summary = get_summary(db, school_id, info.period, info.from_date, info.to_date)
    income_month = round(float(summary.income.total_income), 2)
    expenses_month = round(float(summary.expenses.total), 2)
    outstanding_fees = (
        db.query(func.coalesce(func.sum(FeeInvoice.amount - FeeInvoice.paid_amount), 0))
        .filter(FeeInvoice.school_id == school_id, FeeInvoice.status != "paid")
        .scalar()
        or 0
    )
    approvals_pending = (
        db.query(func.count(FinancialApproval.id))
        .filter(FinancialApproval.school_id == school_id, FinancialApproval.status == "pending")
        .scalar()
        or 0
    )
    payroll_pending = (
        db.query(func.count(PayrollRun.id))
        .filter(PayrollRun.school_id == school_id, PayrollRun.status == "submitted")
        .scalar()
        or 0
    )

    # --- What is waiting for a signature -------------------------------- #
    admissions_pending = (
        db.query(func.count(StudentAdmission.id))
        .filter(
            StudentAdmission.school_id == school_id,
            StudentAdmission.status.in_(("draft", "submitted", "under_review")),
        )
        .scalar()
        or 0
    )
    transfers_pending = (
        db.query(func.count(StudentTransfer.id))
        .filter(StudentTransfer.school_id == school_id, StudentTransfer.status == "submitted")
        .scalar()
        or 0
    )
    withdrawals_pending = (
        db.query(func.count(StudentWithdrawal.id))
        .filter(StudentWithdrawal.school_id == school_id, StudentWithdrawal.status == "submitted")
        .scalar()
        or 0
    )
    promotions_pending = (
        db.query(func.count(PromotionRequest.id))
        .filter(PromotionRequest.school_id == school_id, PromotionRequest.status == "pending")
        .scalar()
        or 0
    )

    queues = [
        {
            "key": "financial",
            "label": "Financial approvals",
            "count": int(approvals_pending),
            "href": "/approvals",
            "perm": "approve_financialapproval",
        },
        {
            "key": "payroll",
            "label": "Payroll runs to approve",
            "count": int(payroll_pending),
            "href": "/payroll",
            "perm": "approve_payroll",
        },
        {
            "key": "staff_leave",
            "label": "Staff leave to review",
            "count": int(staff_leaves_pending),
            "href": "/employees",
            "perm": "review_leaveapplication",
        },
        {
            "key": "student_leave",
            "label": "Student leave to review",
            "count": int(student_leaves_pending),
            "href": "/leave-management",
            "perm": "review_leaveapplication",
        },
        {
            "key": "admissions",
            "label": "Admissions in progress",
            "count": int(admissions_pending),
            "href": "/admissions",
            "perm": "view_admission",
        },
        {
            "key": "transfers",
            "label": "Transfers awaiting sign-off",
            "count": int(transfers_pending) + int(withdrawals_pending),
            "href": "/transfers",
            "perm": "view_studenttransfer",
        },
        {
            "key": "promotions",
            "label": "Promotions to confirm",
            "count": int(promotions_pending),
            "href": "/promotions",
            "perm": "view_promotion",
        },
    ]

    return {
        "kpis": {
            "students_active": int(students_active),
            "teachers_total": int(teachers_total),
            "classes_total": int(classes_total),
            "subjects_total": int(subjects_total),
            "attendance_pct": attendance_pct,
            "attendance_marked": marked,
            "exams_total": exams_total,
            "exams_published": exams_published,
            "exams_awaiting_approval": len(awaiting_approval),
            "final_results": int(final_results),
            "staff_leaves_pending": int(staff_leaves_pending),
            "student_leaves_pending": int(student_leaves_pending),
            "income_month": income_month,
            "expenses_month": expenses_month,
            "net_month": round(income_month - expenses_month, 2),
            "outstanding_fees": round(float(outstanding_fees), 2),
            "approvals_pending": int(approvals_pending),
            "payroll_pending": int(payroll_pending),
        },
        "academics": {
            "sections_total": int(sections_total),
            "sections_marked_today": int(sections_marked_today),
            "lesson_plans_total": int(lesson_plans_total),
            "lesson_plans_completed": int(lesson_plans_completed),
            "homework_total": int(homework_total),
            "homework_active": int(homework_active),
            "risk_alerts_open": int(risk_alerts_open),
        },
        "attendance_today": attendance_today,
        "queues": queues,
        "quick_actions": QUICK_ACTIONS,
        "period": {
            "period": info.period,
            "label": info.label,
            "from_date": info.from_date.isoformat(),
            "to_date": info.to_date.isoformat(),
        },
    }
