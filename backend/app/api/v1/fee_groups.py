from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_permission
from app.crud.fee_group import (
    create_fee_group,
    delete_fee_group,
    get_fee_group,
    get_fee_groups,
    set_fee_group_classes,
    update_fee_group,
)
from app.crud.fee_structure import create_fee_structure, get_fee_structures
from app.models.user import User
from app.schemas.fee_group import FeeGroupClassAdd, FeeGroupCreate, FeeGroupResponse, FeeGroupUpdate
from app.schemas.fee_structure import FeeStructureCreate, FeeStructureResponse

router = APIRouter(prefix="/fee-groups", tags=["Fee Groups"])


def _to_response(fee_group) -> FeeGroupResponse:
    resp = FeeGroupResponse.model_validate(fee_group)
    resp.academic_year_name = fee_group.academic_year.name if fee_group.academic_year else None
    resp.structure_count = len(fee_group.structures) if fee_group.structures else 0
    return resp


@router.get("/", response_model=list[FeeGroupResponse])
def list_fee_groups(
    academic_year_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_feegroup")),
):
    return [
        _to_response(g) for g in get_fee_groups(db, school_id=current_user.school_id, academic_year_id=academic_year_id)
    ]


@router.get("/{fee_group_id}", response_model=FeeGroupResponse)
def read_fee_group(
    fee_group_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("view_feegroup"))
):
    fee_group = get_fee_group(db, fee_group_id)
    if not fee_group or fee_group.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Fee group not found")
    return _to_response(fee_group)


@router.get("/{fee_group_id}/structures", response_model=list[FeeStructureResponse])
def list_group_structures(
    fee_group_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_feestructure")),
):
    fee_group = get_fee_group(db, fee_group_id)
    if not fee_group or fee_group.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Fee group not found")
    result = []
    for structure in get_fee_structures(db, fee_group_id=fee_group_id):
        resp = FeeStructureResponse.model_validate(structure)
        resp.fee_head_name = structure.fee_head.name if structure.fee_head else None
        result.append(resp)
    return result


@router.post("/{fee_group_id}/structures", response_model=FeeStructureResponse, status_code=status.HTTP_201_CREATED)
def add_group_structure(
    fee_group_id: int,
    data: FeeStructureCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_feestructure")),
):
    fee_group = get_fee_group(db, fee_group_id)
    if not fee_group or fee_group.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Fee group not found")
    data.fee_group_id = fee_group_id
    return create_fee_structure(db, data, school_id=current_user.school_id)


@router.post("/", response_model=FeeGroupResponse, status_code=status.HTTP_201_CREATED)
def create_new_fee_group(
    data: FeeGroupCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_feegroup")),
):
    fee_group = create_fee_group(db, data, school_id=current_user.school_id)
    return _to_response(fee_group)


@router.patch("/{fee_group_id}", response_model=FeeGroupResponse)
def update_existing_fee_group(
    fee_group_id: int,
    data: FeeGroupUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_feegroup")),
):
    fee_group = get_fee_group(db, fee_group_id)
    if not fee_group or fee_group.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Fee group not found")
    return _to_response(update_fee_group(db, fee_group, data))


@router.post("/{fee_group_id}/classes", response_model=FeeGroupResponse)
def add_classes_to_group(
    fee_group_id: int,
    data: FeeGroupClassAdd,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_feegroup")),
):
    fee_group = get_fee_group(db, fee_group_id)
    if not fee_group or fee_group.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Fee group not found")
    return _to_response(set_fee_group_classes(db, fee_group, data.class_ids))


@router.delete("/{fee_group_id}", response_model=FeeGroupResponse)
def delete_existing_fee_group(
    fee_group_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("delete_feegroup")),
):
    fee_group = get_fee_group(db, fee_group_id)
    if not fee_group or fee_group.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Fee group not found")
    delete_fee_group(db, fee_group)
    return _to_response(fee_group)
