from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_permission
from app.crud.fee_head import (
    create_fee_head,
    delete_fee_head,
    get_fee_head,
    get_fee_head_by_name,
    get_fee_heads,
    update_fee_head,
)
from app.models.user import User
from app.schemas.fee_head import FeeHeadCreate, FeeHeadResponse, FeeHeadUpdate

router = APIRouter(prefix="/fee-heads", tags=["Fee Heads"])


@router.get("/", response_model=list[FeeHeadResponse])
def list_fee_heads(db: Session = Depends(get_db), current_user: User = Depends(require_permission("view_feehead"))):
    return get_fee_heads(db, school_id=current_user.school_id)


@router.get("/{fee_head_id}", response_model=FeeHeadResponse)
def read_fee_head(
    fee_head_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("view_feehead"))
):
    fee_head = get_fee_head(db, fee_head_id)
    if not fee_head or fee_head.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Fee head not found")
    return fee_head


@router.post("/", response_model=FeeHeadResponse, status_code=status.HTTP_201_CREATED)
def create_new_fee_head(
    data: FeeHeadCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_feehead")),
):
    if get_fee_head_by_name(db, data.name, current_user.school_id):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Fee head with this name already exists")
    return create_fee_head(db, data, school_id=current_user.school_id)


@router.patch("/{fee_head_id}", response_model=FeeHeadResponse)
def update_existing_fee_head(
    fee_head_id: int,
    data: FeeHeadUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_feehead")),
):
    fee_head = get_fee_head(db, fee_head_id)
    if not fee_head or fee_head.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Fee head not found")
    return update_fee_head(db, fee_head, data)


@router.delete("/{fee_head_id}", response_model=FeeHeadResponse)
def delete_existing_fee_head(
    fee_head_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("delete_feehead"))
):
    fee_head = get_fee_head(db, fee_head_id)
    if not fee_head or fee_head.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Fee head not found")
    delete_fee_head(db, fee_head)
    return fee_head
