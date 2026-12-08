from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_permission
from app.crud.family import create_policy, delete_policy, get_policies, get_policy, update_policy
from app.models.family import ConcessionPolicy
from app.models.user import User
from app.schemas.family import ConcessionPolicyCreate, ConcessionPolicyResponse, ConcessionPolicyUpdate

router = APIRouter(prefix="/concession-policies", tags=["Concession Policies"])


def _to_response(policy: ConcessionPolicy) -> ConcessionPolicyResponse:
    resp = ConcessionPolicyResponse.model_validate(policy)
    resp.fee_head_name = policy.fee_head.name if policy.fee_head else None
    resp.academic_year_name = policy.academic_year.name if policy.academic_year else None
    return resp


@router.get("/", response_model=list[ConcessionPolicyResponse])
def list_concession_policies(
    db: Session = Depends(get_db), current_user: User = Depends(require_permission("view_family"))
):
    return [_to_response(p) for p in get_policies(db, school_id=current_user.school_id)]


@router.get("/{policy_id}", response_model=ConcessionPolicyResponse)
def read_concession_policy(
    policy_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("view_family"))
):
    policy = get_policy(db, policy_id)
    if not policy or policy.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Policy not found")
    return _to_response(policy)


@router.post("/", response_model=ConcessionPolicyResponse, status_code=status.HTTP_201_CREATED)
def create_new_concession_policy(
    data: ConcessionPolicyCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_family")),
):
    try:
        return _to_response(create_policy(db, data, school_id=current_user.school_id))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(e))


@router.patch("/{policy_id}", response_model=ConcessionPolicyResponse)
def update_existing_concession_policy(
    policy_id: int,
    data: ConcessionPolicyUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_family")),
):
    policy = get_policy(db, policy_id)
    if not policy or policy.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Policy not found")
    return _to_response(update_policy(db, policy, data))


@router.delete("/{policy_id}", response_model=ConcessionPolicyResponse)
def delete_existing_concession_policy(
    policy_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("delete_family"))
):
    policy = get_policy(db, policy_id)
    if not policy or policy.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Policy not found")
    resp = _to_response(policy)
    delete_policy(db, policy)
    return resp
