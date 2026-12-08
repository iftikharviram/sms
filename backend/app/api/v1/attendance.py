from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, require_permission
from app.crud.academic_year import get_current_academic_year
from app.crud.attendance import (
    create_attendance_bulk,
    delete_attendance,
    get_attendance,
    get_attendance_by_section_date,
    get_attendance_mark_sheet,
    get_attendance_monthly_summary,
    get_attendance_records,
    get_student_attendance_report,
    update_attendance_records,
    upsert_attendance_records,
)
from app.crud.section import get_section
from app.crud.student import get_student
from app.models.student import Student
from app.models.user import User
from app.schemas.attendance import AttendanceCreate, AttendanceMarkSheet, AttendanceResponse, StudentAttendanceReport
from app.services.leave import (
    get_family_for_user,
    get_parent_for_user,
    get_student_for_user,
    get_teacher_for_user,
    get_teacher_section_ids,
)

router = APIRouter(prefix="/attendance", tags=["Attendance"])


ALLOWED_STATUSES = {"present", "absent", "leave", "late", "excused"}


def _assert_section_access(db: Session, section_id: int, user: User) -> None:
    section = get_section(db, section_id)
    if not section or section.school_id != user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Section not found")
    if user.is_superuser:
        return
    if user.has_role("Admin", "Principal"):
        # Oversight reads every section's sheet; marking one still needs
        # create/update_attendance, which the Principal role does not hold.
        return
    teacher = get_teacher_for_user(db, user.id)
    if not teacher:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Only teachers can access their assigned sections"
        )
    if section_id not in get_teacher_section_ids(db, teacher.id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You are not assigned to this section")


def _validate_statuses(records) -> None:
    for record in records:
        if record.status not in ALLOWED_STATUSES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid status '{record.status}'. Allowed: {', '.join(sorted(ALLOWED_STATUSES))}",
            )


def _validate_records(db: Session, school_id: int, section_id: int, records) -> None:
    student_ids = [r.student_id for r in records]
    if not student_ids:
        return
    students = db.query(Student).filter(Student.id.in_(student_ids), Student.school_id == school_id).all()
    by_id = {s.id: s for s in students}
    missing = [sid for sid in student_ids if sid not in by_id]
    if missing:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Unknown student id(s): {missing}")
    wrong_section = [sid for sid, s in by_id.items() if s.section_id != section_id]
    if wrong_section:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Students not in this section: {', '.join(map(str, wrong_section))}",
        )


def _assert_date_in_year(db: Session, attendance_date, school_id: int) -> None:
    academic_year = get_current_academic_year(db, school_id=school_id)
    if not academic_year:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No current academic year set")
    if not (academic_year.start_date <= attendance_date <= academic_year.end_date):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Attendance date must fall within the current academic year ({academic_year.start_date} to {academic_year.end_date})",
        )
    return academic_year


def _visible_student_ids(db: Session, user: User) -> set[int] | None:
    """Student IDs this user may see. None means unrestricted (staff)."""
    if user.is_superuser:
        return None
    student = get_student_for_user(db, user.id)
    if student:
        return {student.id}
    if get_parent_for_user(db, user.id) or get_family_for_user(db, user.id):
        from app.services.leave import get_children_for_user

        return {s.id for s in get_children_for_user(db, user.id)}
    if user.has_role("Teacher") and not user.has_role("Admin", "Principal"):
        # Teachers read attendance for the sections they teach - not the school.
        # An Admin/Principal who also teaches keeps the oversight read.
        from app.models.student import Student
        from app.services.visibility import teacher_section_scope

        sections = teacher_section_scope(db, user)
        if not sections:
            return set()
        rows = db.query(Student.id).filter(Student.section_id.in_(sorted(sections))).all()
        return {r[0] for r in rows}
    if get_teacher_for_user(db, user.id):
        return None
    return None


def _scoped_response(attendance, visible_ids: set[int] | None):
    resp = AttendanceResponse.model_validate(attendance)
    if visible_ids is not None:
        resp.details = [d for d in resp.details if d.student_id in visible_ids]
    return resp


@router.get("/", response_model=list[AttendanceResponse])
def list_attendance(
    section_id: int | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_attendance")),
):
    visible_ids = _visible_student_ids(db, current_user)
    allowed_sections: set[int] | None = None
    if not current_user.is_superuser and get_teacher_for_user(db, current_user.id):
        allowed_sections = set(get_teacher_section_ids(db, get_teacher_for_user(db, current_user.id).id))
        if section_id is not None and section_id not in allowed_sections:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You are not assigned to this section")
    records = get_attendance_records(
        db,
        school_id=current_user.school_id,
        section_id=section_id,
        from_date=from_date,
        to_date=to_date,
        skip=skip,
        limit=limit,
    )
    if allowed_sections is not None:
        records = [a for a in records if a.section_id in allowed_sections]
    return [_scoped_response(a, visible_ids) for a in records]


@router.get("/{attendance_id}", response_model=AttendanceResponse)
def read_attendance(
    attendance_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_attendance")),
):
    attendance = get_attendance(db, attendance_id)
    if not attendance or attendance.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Attendance not found")
    return _scoped_response(attendance, _visible_student_ids(db, current_user))


@router.post("/", response_model=AttendanceResponse, status_code=status.HTTP_201_CREATED)
def create_new_attendance(
    data: AttendanceCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_attendance")),
):
    _assert_section_access(db, data.section_id, current_user)
    _validate_statuses(data.records)
    _validate_records(db, current_user.school_id, data.section_id, data.records)
    academic_year = _assert_date_in_year(db, data.date, current_user.school_id)

    existing = get_attendance_by_section_date(db, data.section_id, data.date, school_id=current_user.school_id)
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Attendance already recorded for this section on this date"
        )

    attendance = create_attendance_bulk(
        db, data, school_id=current_user.school_id, academic_year_id=academic_year.id, created_by=current_user.id
    )
    from app.services.attendance_policy import enforce_policy_after_marking

    enforce_policy_after_marking(
        db,
        school_id=current_user.school_id,
        attendance_id=attendance.id,
        attendance_date=data.date,
        statuses={r.student_id: r.status for r in data.records},
        marked_by=current_user.id,
    )
    return attendance


@router.put("/{attendance_id}", response_model=AttendanceResponse)
def update_existing_attendance(
    attendance_id: int,
    data: AttendanceCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_attendance")),
):
    attendance = get_attendance(db, attendance_id)
    if not attendance or attendance.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Attendance not found")
    _assert_section_access(db, attendance.section_id, current_user)
    _validate_statuses(data.records)
    _validate_records(db, current_user.school_id, attendance.section_id, data.records)
    return update_attendance_records(db, attendance, data.records, marked_by=current_user.id)


@router.delete("/{attendance_id}", response_model=AttendanceResponse)
def delete_existing_attendance(
    attendance_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("delete_attendance")),
):
    attendance = get_attendance(db, attendance_id)
    if not attendance or attendance.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Attendance not found")
    _assert_section_access(db, attendance.section_id, current_user)
    delete_attendance(db, attendance)
    return attendance


@router.get("/section/{section_id}/marks", response_model=AttendanceMarkSheet)
def get_section_mark_sheet(
    section_id: int,
    date: date = Query(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_attendance")),
):
    _assert_section_access(db, section_id, current_user)
    academic_year = get_current_academic_year(db, school_id=current_user.school_id)
    if not academic_year:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No current academic year set")
    sheet = get_attendance_mark_sheet(
        db,
        school_id=current_user.school_id,
        section_id=section_id,
        attendance_date=date,
        academic_year_id=academic_year.id,
    )
    if sheet is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Section not found")
    return sheet


@router.post("/mark", response_model=AttendanceResponse)
def mark_or_update_attendance(
    data: AttendanceCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_attendance")),
):
    _validate_statuses(data.records)
    _assert_section_access(db, data.section_id, current_user)
    _validate_records(db, current_user.school_id, data.section_id, data.records)
    academic_year = _assert_date_in_year(db, data.date, current_user.school_id)
    attendance = upsert_attendance_records(
        db,
        date=data.date,
        section_id=data.section_id,
        records=data.records,
        school_id=current_user.school_id,
        academic_year_id=academic_year.id,
        marked_by=current_user.id,
    )
    from app.services.attendance_policy import enforce_policy_after_marking

    enforce_policy_after_marking(
        db,
        school_id=current_user.school_id,
        attendance_id=attendance.id,
        attendance_date=data.date,
        statuses={r.student_id: r.status for r in data.records},
        marked_by=current_user.id,
    )
    return attendance


@router.get("/section/{section_id}/monthly", response_model=dict)
def section_monthly_summary(
    section_id: int,
    year: int = Query(..., ge=2000, le=2100),
    month: int = Query(..., ge=1, le=12),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_attendance")),
):
    _assert_section_access(db, section_id, current_user)
    return get_attendance_monthly_summary(db, current_user.school_id, section_id, year, month)


@router.get("/reports/student/{student_id}", response_model=StudentAttendanceReport)
def read_student_attendance_report(
    student_id: int,
    from_date: date | None = Query(None),
    to_date: date | None = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_attendance")),
):
    student = get_student(db, student_id)
    if not student or student.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Student not found")
    visible_ids = _visible_student_ids(db, current_user)
    if visible_ids is not None and student_id not in visible_ids:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You can only view your own attendance")
    report = get_student_attendance_report(
        db, student_id, school_id=current_user.school_id, from_date=from_date, to_date=to_date
    )
    if not report:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No attendance records found")
    return report
