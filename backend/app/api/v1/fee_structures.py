from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_permission
from app.crud.fee_group import get_fee_group
from app.crud.fee_head import get_fee_head
from app.crud.fee_structure import (
    create_fee_structure,
    delete_fee_structure,
    get_fee_structure,
    get_fee_structures,
    update_fee_structure,
)
from app.models.user import User
from app.schemas.fee_structure import FeeStructureCreate, FeeStructureResponse, FeeStructureUpdate

router = APIRouter(prefix="/fee-structures", tags=["Fee Structures"])


def _to_response(structure) -> FeeStructureResponse:
    resp = FeeStructureResponse.model_validate(structure)
    resp.fee_head_name = structure.fee_head.name if structure.fee_head else None
    return resp


@router.get("/", response_model=list[FeeStructureResponse])
def list_fee_structures(
    fee_group_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_feestructure")),
):
    return [
        _to_response(s) for s in get_fee_structures(db, fee_group_id=fee_group_id, school_id=current_user.school_id)
    ]


@router.get("/{structure_id}", response_model=FeeStructureResponse)
def read_fee_structure(
    structure_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_feestructure")),
):
    structure = get_fee_structure(db, structure_id)
    if not structure or structure.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Fee structure not found")
    return _to_response(structure)


@router.post("/", response_model=FeeStructureResponse, status_code=status.HTTP_201_CREATED)
def create_new_fee_structure(
    data: FeeStructureCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_feestructure")),
):
    fee_group = get_fee_group(db, data.fee_group_id)
    if not fee_group or fee_group.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Fee group not found")
    if not get_fee_head(db, data.fee_head_id) or get_fee_head(db, data.fee_head_id).school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Fee head not found")
    structure = create_fee_structure(db, data, school_id=current_user.school_id)
    return _to_response(get_fee_structure(db, structure.id))


@router.patch("/{structure_id}", response_model=FeeStructureResponse)
def update_existing_fee_structure(
    structure_id: int,
    data: FeeStructureUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_feestructure")),
):
    structure = get_fee_structure(db, structure_id)
    if not structure or structure.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Fee structure not found")
    return _to_response(update_fee_structure(db, structure, data))


@router.delete("/{structure_id}", response_model=FeeStructureResponse)
def delete_existing_fee_structure(
    structure_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("delete_feestructure")),
):
    structure = get_fee_structure(db, structure_id)
    if not structure or structure.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Fee structure not found")
    delete_fee_structure(db, structure)
    return _to_response(structure)
