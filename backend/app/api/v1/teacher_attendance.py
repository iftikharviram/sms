from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, require_permission
from app.crud.teacher import get_teacher
from app.crud.teacher_attendance import (
    create_teacher_attendance,
    delete_teacher_attendance,
    get_teacher_attendance,
    get_teacher_attendance_by_date,
    get_teacher_attendance_records,
    update_teacher_attendance,
)
from app.models.user import User
from app.schemas.teacher_attendance import TeacherAttendanceCreate, TeacherAttendanceResponse, TeacherAttendanceUpdate

router = APIRouter(prefix="/teacher-attendance", tags=["Teacher Attendance"])


@router.get("/", response_model=list[TeacherAttendanceResponse])
def list_teacher_attendance(
    teacher_id: int | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_attendance")),
):
    return get_teacher_attendance_records(
        db,
        school_id=current_user.school_id,
        teacher_id=teacher_id,
        from_date=from_date,
        to_date=to_date,
        skip=skip,
        limit=limit,
    )


@router.get("/{attendance_id}", response_model=TeacherAttendanceResponse)
def read_teacher_attendance(
    attendance_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_attendance")),
):
    attendance = get_teacher_attendance(db, attendance_id)
    if not attendance or attendance.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Attendance record not found")
    return attendance


@router.post("/", response_model=TeacherAttendanceResponse, status_code=status.HTTP_201_CREATED)
def create_new_teacher_attendance(
    data: TeacherAttendanceCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_attendance")),
):
    teacher = get_teacher(db, data.teacher_id)
    if not teacher or teacher.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Teacher not found")

    existing = get_teacher_attendance_by_date(db, data.teacher_id, data.date, school_id=current_user.school_id)
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Attendance already recorded for this teacher on this date"
        )

    return create_teacher_attendance(db, data, school_id=current_user.school_id)


@router.patch("/{attendance_id}", response_model=TeacherAttendanceResponse)
def update_existing_teacher_attendance(
    attendance_id: int,
    data: TeacherAttendanceUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_attendance")),
):
    attendance = get_teacher_attendance(db, attendance_id)
    if not attendance or attendance.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Attendance record not found")
    return update_teacher_attendance(db, attendance, data)


@router.delete("/{attendance_id}", response_model=TeacherAttendanceResponse)
def delete_existing_teacher_attendance(
    attendance_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("delete_attendance")),
):
    attendance = get_teacher_attendance(db, attendance_id)
    if not attendance or attendance.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Attendance record not found")
    delete_teacher_attendance(db, attendance)
    return attendance
