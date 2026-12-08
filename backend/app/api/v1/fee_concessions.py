from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_permission
from app.crud.fee_concession import (
    create_fee_concession,
    delete_fee_concession,
    get_fee_concession,
    get_fee_concessions,
    update_fee_concession,
)
from app.crud.student import get_student
from app.models.school import School
from app.models.user import User
from app.schemas.fee_concession import FeeConcessionCreate, FeeConcessionResponse, FeeConcessionUpdate

router = APIRouter(prefix="/fee-concessions", tags=["Fee Concessions"])


def _to_response(concession) -> FeeConcessionResponse:
    resp = FeeConcessionResponse.model_validate(concession)
    resp.fee_head_name = concession.fee_head.name if concession.fee_head else None
    return resp


@router.get("/", response_model=list[FeeConcessionResponse])
def list_fee_concessions(
    student_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_feeconcession")),
):
    concessions = get_fee_concessions(db, school_id=current_user.school_id, student_id=student_id)
    return [_to_response(c) for c in concessions]


@router.get("/{concession_id}", response_model=FeeConcessionResponse)
def read_fee_concession(
    concession_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_feeconcession")),
):
    concession = get_fee_concession(db, concession_id)
    if not concession or concession.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Concession not found")
    return _to_response(concession)


@router.post("/", response_model=FeeConcessionResponse, status_code=status.HTTP_201_CREATED)
def create_new_fee_concession(
    data: FeeConcessionCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_feeconcession")),
):
    student = get_student(db, data.student_id)
    if not student or student.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Student not found")
    if data.concession_type not in ("percent", "fixed"):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="concession_type must be 'percent' or 'fixed'"
        )
    if data.concession_type == "percent" and not 0 <= data.value <= 100:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Percent concession must be between 0 and 100"
        )
    school = db.get(School, current_user.school_id)
    from app.services.approvals import submit_concession_for_approval
    from app.services.ledger import is_approver

    threshold = float(school.concession_approval_threshold or 0.0) if school else 0.0
    concession = create_fee_concession(db, data, school_id=current_user.school_id)
    # A large concession applied by a non-approver waits in the approvals queue
    # instead of discounting invoices straight away.
    if not is_approver(current_user):
        submit_concession_for_approval(
            db,
            school_id=current_user.school_id,
            concession=concession,
            threshold=threshold,
            requested_by=current_user.id,
        )
        db.commit()
        db.refresh(concession)
    return _to_response(concession)


@router.patch("/{concession_id}", response_model=FeeConcessionResponse)
def update_existing_fee_concession(
    concession_id: int,
    data: FeeConcessionUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_feeconcession")),
):
    concession = get_fee_concession(db, concession_id)
    if not concession or concession.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Concession not found")
    return _to_response(update_fee_concession(db, concession, data))


@router.delete("/{concession_id}", response_model=FeeConcessionResponse)
def delete_existing_fee_concession(
    concession_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("delete_feeconcession")),
):
    concession = get_fee_concession(db, concession_id)
    if not concession or concession.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Concession not found")
    delete_fee_concession(db, concession)
    return _to_response(concession)
