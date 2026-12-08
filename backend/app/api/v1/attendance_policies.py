from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, require_permission
from app.crud.attendance_policy import create_policy, delete_policy, get_policies, get_policy, update_policy
from app.models.user import User
from app.schemas.attendance_policy import AttendancePolicyCreate, AttendancePolicyResponse, AttendancePolicyUpdate

router = APIRouter(prefix="/attendance-policies", tags=["Attendance Policies"])


def _to_response(policy) -> AttendancePolicyResponse:
    response = AttendancePolicyResponse.model_validate(policy)
    response.academic_year_name = policy.academic_year.name if policy.academic_year else None
    return response


@router.get("/", response_model=list[AttendancePolicyResponse])
def list_policies(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_attendancepolicy")),
):
    return [_to_response(p) for p in get_policies(db, current_user.school_id)]


@router.post("/", response_model=AttendancePolicyResponse, status_code=status.HTTP_201_CREATED)
def create_new_policy(
    data: AttendancePolicyCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_attendancepolicy")),
):
    return _to_response(create_policy(db, data, school_id=current_user.school_id))


@router.patch("/{policy_id}", response_model=AttendancePolicyResponse)
def update_existing_policy(
    policy_id: int,
    data: AttendancePolicyUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_attendancepolicy")),
):
    policy = get_policy(db, policy_id)
    if not policy or policy.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Policy not found")
    return _to_response(update_policy(db, policy, data))


@router.delete("/{policy_id}", response_model=AttendancePolicyResponse)
def delete_existing_policy(
    policy_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("delete_attendancepolicy")),
):
    policy = get_policy(db, policy_id)
    if not policy or policy.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Policy not found")
    response = _to_response(policy)
    delete_policy(db, policy)
    return response
