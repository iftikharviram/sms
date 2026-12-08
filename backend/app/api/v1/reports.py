from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, require_permission
from app.crud.exam import get_exam
from app.crud.reports import (
    get_attendance_report,
    get_exam_report,
    get_fee_report,
    get_student_report,
    get_teacher_report,
)
from app.models.user import User
from app.schemas.reports import (
    AttendanceReportResponse,
    ExamReportResponse,
    FeeReportResponse,
    StudentReportResponse,
    TeacherReportResponse,
)

router = APIRouter(prefix="/reports", tags=["Reports"])


@router.get("/attendance", response_model=AttendanceReportResponse)
def read_attendance_report(
    class_id: int | None = None,
    section_id: int | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_report")),
):
    return get_attendance_report(
        db,
        school_id=current_user.school_id,
        class_id=class_id,
        section_id=section_id,
        from_date=from_date,
        to_date=to_date,
    )


@router.get("/fee", response_model=FeeReportResponse)
def read_fee_report(
    from_date: date | None = None,
    to_date: date | None = None,
    group_by: str = Query("month", pattern="^(month|status|fee_type)$"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_report")),
):
    return get_fee_report(
        db,
        school_id=current_user.school_id,
        from_date=from_date,
        to_date=to_date,
        group_by=group_by,
    )


@router.get("/students", response_model=StudentReportResponse)
def read_student_report(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_report")),
):
    return get_student_report(db, school_id=current_user.school_id)


@router.get("/exams/{exam_id}", response_model=ExamReportResponse)
def read_exam_report(
    exam_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_report")),
):
    exam = get_exam(db, exam_id)
    if not exam or exam.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Exam not found")
    report = get_exam_report(db, exam_id, school_id=current_user.school_id)
    if not report:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Exam report not found")
    return report


@router.get("/teachers", response_model=TeacherReportResponse)
def read_teacher_report(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_report")),
):
    return get_teacher_report(db, school_id=current_user.school_id)
