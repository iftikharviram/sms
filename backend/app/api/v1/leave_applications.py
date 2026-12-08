from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import forbid_student, get_current_user, require_permission
from app.crud.academic_year import get_current_academic_year
from app.crud.leave_application import (
    cancel_leave_application,
    create_leave_application,
    get_leave_application,
    get_leave_applications,
    has_overlapping_application,
    review_leave_application,
)
from app.crud.student import get_student
from app.models.leave_application import LeaveApplication
from app.models.user import User
from app.schemas.leave_application import LeaveApplicationCreate, LeaveApplicationResponse, LeaveReview
from app.services.leave import (
    apply_leave_to_attendance,
    get_children_for_user,
    get_parent_for_user,
    get_student_for_user,
    get_teacher_for_user,
    get_teacher_section_ids,
    notify_leave_applied,
    notify_leave_reviewed,
    to_leave_response,
)

# Students may apply for their own leave and read/cancel it via /my; the
# school-wide list and the review queue stay staff-only (see forbid_student).
router = APIRouter(prefix="/leave-applications", tags=["Leave Applications"])


def _resolve_actor(db: Session, user: User):
    teacher = get_teacher_for_user(db, user.id)
    if teacher:
        return "teacher", teacher
    student = get_student_for_user(db, user.id)
    if student:
        return "student", student
    parent = get_parent_for_user(db, user.id)
    if parent:
        return "parent", parent
    return "staff", None


def _is_admin_user(db: Session, user: User) -> bool:
    """Superusers and administrative accounts (no student/teacher/parent profile).

    School admins hold ``review_leaveapplication`` but are not superusers, so
    checks that only test ``is_superuser`` wrongly lock them out of approvals.
    """
    if user.is_superuser:
        return True
    return _resolve_actor(db, user)[0] == "staff"


def _can_review(db: Session, application: LeaveApplication, user: User) -> bool:
    if _is_admin_user(db, user):
        return True
    teacher = get_teacher_for_user(db, user.id)
    if not teacher or application.section_id is None:
        return False
    return application.section_id in get_teacher_section_ids(db, teacher.id)


def _check_student_access(db: Session, student_id: int, user: User) -> bool:
    if _is_admin_user(db, user):
        return True
    actor, obj = _resolve_actor(db, user)
    if actor == "student":
        return obj.id == student_id
    if actor == "parent":
        return any(s.id == student_id for s in get_children_for_user(db, user.id))
    return False


@router.post("/", response_model=LeaveApplicationResponse, status_code=status.HTTP_201_CREATED)
def apply_leave(
    data: LeaveApplicationCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_leaveapplication")),
):
    if data.from_date > data.to_date:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="from_date must be before or equal to to_date"
        )
    actor, obj = _resolve_actor(db, current_user)
    if actor not in ("student", "parent"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Only students and parents can apply for leave"
        )
    if not _check_student_access(db, data.student_id, current_user) and not current_user.is_superuser:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="You can only apply leave for yourself or your children"
        )

    student = get_student(db, data.student_id)
    if not student or student.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Student not found")
    if student.enrollment_status != "active":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Student is not active")

    academic_year = get_current_academic_year(db, current_user.school_id)
    if not academic_year:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No current academic session set")
    if data.from_date < academic_year.start_date or data.to_date > academic_year.end_date:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Leave must be within the academic year ({academic_year.start_date} to {academic_year.end_date})",
        )

    if has_overlapping_application(db, data.student_id, data.from_date, data.to_date):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An overlapping leave application already exists for this student",
        )

    application = create_leave_application(
        db,
        data,
        school_id=current_user.school_id,
        academic_year_id=academic_year.id,
        applied_by=current_user.id,
        applicant_type="student" if actor == "student" else "parent",
    )
    notify_leave_applied(db, application)
    return to_leave_response(db, application)


@router.get("/my", response_model=list[LeaveApplicationResponse])
def my_leave_applications(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_leaveapplication")),
):
    actor, obj = _resolve_actor(db, current_user)
    if actor == "student":
        applications = get_leave_applications(db, current_user.school_id, student_id=obj.id)
        return [to_leave_response(db, a) for a in applications]
    if actor == "parent":
        results: list[LeaveApplication] = []
        for child in get_children_for_user(db, current_user.id):
            if child.enrollment_status != "active":
                continue
            results.extend(get_leave_applications(db, current_user.school_id, student_id=child.id))
        results.sort(key=lambda a: a.created_at, reverse=True)
        return [to_leave_response(db, a) for a in results]
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only students and parents can view their leaves")


@router.get("/pending", response_model=list[LeaveApplicationResponse])
def pending_leave_applications(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("review_leaveapplication")),
):
    # Review queue: staff only. Students read their own work via /my.
    forbid_student(current_user)
    section_ids: list[int] | None = None
    if not _is_admin_user(db, current_user):
        teacher = get_teacher_for_user(db, current_user.id)
        if not teacher:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="Only teachers or admins can view pending applications"
            )
        section_ids = list(get_teacher_section_ids(db, teacher.id))
    applications = get_leave_applications(db, current_user.school_id, status_filter="pending", section_ids=section_ids)
    return [to_leave_response(db, a) for a in applications]


@router.get("/", response_model=list[LeaveApplicationResponse])
def list_leave_applications(
    student_id: int | None = None,
    section_id: int | None = None,
    status_filter: str | None = Query(default=None, alias="status"),
    from_date: date | None = None,
    to_date: date | None = None,
    skip: int = 0,
    limit: int = 200,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_leaveapplication")),
):
    # School-wide list: staff (and parents, scoped below). Students read their
    # own applications via /my - same contract as the homework module.
    if _resolve_actor(db, current_user)[0] == "student":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Use /leave-applications/my")
    section_ids: list[int] | None = None
    if not _is_admin_user(db, current_user):
        actor, obj = _resolve_actor(db, current_user)
        if actor == "teacher":
            section_ids = list(get_teacher_section_ids(db, obj.id))
    if section_ids is not None and section_id is not None and section_id not in section_ids:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="You can only view leaves for your own sections"
        )
    applications = get_leave_applications(
        db,
        current_user.school_id,
        student_id=student_id,
        section_id=section_id,
        section_ids=section_ids,
        status_filter=status_filter,
        from_date=from_date,
        to_date=to_date,
        skip=skip,
        limit=limit,
    )
    if not _is_admin_user(db, current_user):
        actor, obj = _resolve_actor(db, current_user)
        if actor == "parent":
            allowed = {s.id for s in get_children_for_user(db, current_user.id) if s.enrollment_status == "active"}
            applications = [a for a in applications if a.student_id in allowed]
        elif actor == "teacher":
            pass  # already scoped in SQL
        else:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
    return [to_leave_response(db, a) for a in applications]


@router.put("/{application_id}/approve", response_model=LeaveApplicationResponse)
def approve_leave(
    application_id: int,
    data: LeaveReview,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("review_leaveapplication")),
):
    application = get_leave_application(db, application_id)
    if not application or application.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Leave application not found")
    if not _can_review(db, application, current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="You can only review leaves for your own sections"
        )
    if application.status != "pending":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Only pending applications can be approved")

    from app.crud.academic_year import get_academic_year

    academic_year = get_academic_year(db, application.academic_year_id) or get_current_academic_year(
        db, current_user.school_id
    )
    review_leave_application(db, application, "approved", current_user.id, remarks=data.remarks)
    apply_leave_to_attendance(
        db,
        application,
        school_id=current_user.school_id,
        academic_year_id=academic_year.id if academic_year else application.academic_year_id,
        marked_by=current_user.id,
    )
    notify_leave_reviewed(db, application)
    return to_leave_response(db, application)


@router.put("/{application_id}/reject", response_model=LeaveApplicationResponse)
def reject_leave_application(
    application_id: int,
    data: LeaveReview,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("review_leaveapplication")),
):
    application = get_leave_application(db, application_id)
    if not application or application.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Leave application not found")
    if not _can_review(db, application, current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="You can only review leave for your own sections"
        )
    if application.status != "pending":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Only pending applications can be rejected")
    if not data.remarks:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Rejection remarks are required")

    review_leave_application(db, application, "rejected", current_user.id, remarks=data.remarks)
    notify_leave_reviewed(db, application)
    return to_leave_response(db, application)


@router.post("/{application_id}/cancel", response_model=LeaveApplicationResponse)
def cancel_my_leave_application(
    application_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_leaveapplication")),
):
    application = get_leave_application(db, application_id)
    if not application or application.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Leave application not found")
    if application.status != "pending":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Only pending applications can be cancelled"
        )
    if not _check_student_access(db, application.student_id, current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only cancel your own (or your children's) applications",
        )
    application = cancel_leave_application(db, application)
    return to_leave_response(db, application)
