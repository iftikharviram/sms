from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, require_permission
from app.crud.attendance_policy import get_active_policy
from app.crud.penalty import create_penalty, delete_penalty, get_penalties, get_penalty, update_penalty
from app.crud.student import get_student
from app.models.student_penalty import StudentPenalty
from app.models.user import User
from app.schemas.penalty import StudentPenaltyCreate, StudentPenaltyResponse, StudentPenaltyUpdate

router = APIRouter(prefix="/penalties", tags=["Penalties"])


def _to_response(db: Session, penalty: StudentPenalty) -> StudentPenaltyResponse:
    response = StudentPenaltyResponse.model_validate(penalty)
    if penalty.student:
        response.student_name = f"{penalty.student.first_name} {penalty.student.last_name}"
        response.student_no = penalty.student.student_id
        if penalty.student.school_class:
            response.class_name = penalty.student.school_class.name
        if penalty.student.section:
            response.section_name = penalty.student.section.name
    if penalty.created_by:
        creator = db.query(User).filter(User.id == penalty.created_by).first()
        if creator:
            response.creator_name = f"{creator.first_name} {creator.last_name}"
    return response


@router.get("/", response_model=list[StudentPenaltyResponse])
def list_penalties(
    student_id: int | None = None,
    status_filter: str | None = Query(default=None, alias="status"),
    skip: int = 0,
    limit: int = 200,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_penalty")),
):
    penalties = get_penalties(
        db,
        current_user.school_id,
        student_id=student_id,
        status_filter=status_filter,
        skip=skip,
        limit=limit,
    )
    return [_to_response(db, p) for p in penalties]


@router.get("/settings", response_model=dict)
def penalty_settings(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_penalty")),
):
    policy = get_active_policy(db, current_user.school_id)
    return {
        "policy": (
            {
                "unauthorized_absence_fine": float(policy.unauthorized_absence_fine) if policy else 0,
                "late_fine": float(policy.late_fine) if policy else 0,
            }
            if policy
            else None
        )
    }


@router.post("/", response_model=StudentPenaltyResponse, status_code=status.HTTP_201_CREATED)
def create_new_penalty(
    data: StudentPenaltyCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_penalty")),
):
    student = get_student(db, data.student_id)
    if not student or student.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Student not found")
    if student.enrollment_status != "active":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Student is not active")
    if data.amount is not None and data.amount < 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Penalty amount cannot be negative")
    if not current_user.is_superuser:
        from app.services.leave import get_teacher_for_user, get_teacher_section_ids

        teacher = get_teacher_for_user(db, current_user.id)
        if teacher and student.section_id not in get_teacher_section_ids(db, teacher.id):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="You can only fine students in your assigned sections"
            )
    if data.attendance_id is not None:
        from app.crud.penalty import get_penalties

        existing = get_penalties(
            db,
            current_user.school_id,
            student_id=data.student_id,
        )
        if any(p.attendance_id == data.attendance_id for p in existing):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="A penalty for this attendance record already exists"
            )
    penalty = create_penalty(db, data, school_id=current_user.school_id, created_by=current_user.id)
    return _to_response(db, penalty)


@router.patch("/{penalty_id}", response_model=StudentPenaltyResponse)
def update_existing_penalty(
    penalty_id: int,
    data: StudentPenaltyUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_penalty")),
):
    penalty = get_penalty(db, penalty_id)
    if not penalty or penalty.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Penalty not found")
    if data.status is not None and data.status not in ("unpaid", "paid", "waived"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid penalty status")
    # Stamp/clear the collection moment so Income & Expenses can count the
    # fine automatically on the day it was actually marked paid.
    was_paid = penalty.status == "paid"
    if data.status == "paid" and not was_paid:
        penalty.paid_at = datetime.now(UTC)
    elif data.status is not None and data.status != "paid":
        penalty.paid_at = None
    penalty = update_penalty(db, penalty, data)
    return _to_response(db, penalty)


@router.delete("/{penalty_id}", response_model=StudentPenaltyResponse)
def delete_existing_penalty(
    penalty_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("delete_penalty")),
):
    penalty = get_penalty(db, penalty_id)
    if not penalty or penalty.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Penalty not found")
    response = _to_response(db, penalty)
    delete_penalty(db, penalty)
    return response
