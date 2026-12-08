from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, require_permission
from app.crud.fee_type import create_fee_type, delete_fee_type, get_fee_type, get_fee_types, update_fee_type
from app.models.user import User
from app.schemas.fee_type import FeeTypeCreate, FeeTypeResponse, FeeTypeUpdate

router = APIRouter(prefix="/fee-types", tags=["Fee Types"])


@router.get("/", response_model=list[FeeTypeResponse])
def list_fee_types(db: Session = Depends(get_db), current_user: User = Depends(require_permission("view_feetype"))):
    return get_fee_types(db, school_id=current_user.school_id)


@router.get("/{fee_type_id}", response_model=FeeTypeResponse)
def read_fee_type(
    fee_type_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("view_feetype"))
):
    fee_type = get_fee_type(db, fee_type_id)
    if not fee_type or fee_type.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Fee type not found")
    return fee_type


@router.post("/", response_model=FeeTypeResponse, status_code=status.HTTP_201_CREATED)
def create_new_fee_type(
    data: FeeTypeCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_feetype")),
):
    return create_fee_type(db, data, school_id=current_user.school_id)


@router.patch("/{fee_type_id}", response_model=FeeTypeResponse)
def update_existing_fee_type(
    fee_type_id: int,
    data: FeeTypeUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_feetype")),
):
    fee_type = get_fee_type(db, fee_type_id)
    if not fee_type or fee_type.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Fee type not found")
    return update_fee_type(db, fee_type, data)


@router.delete("/{fee_type_id}", response_model=FeeTypeResponse)
def delete_existing_fee_type(
    fee_type_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("delete_feetype"))
):
    fee_type = get_fee_type(db, fee_type_id)
    if not fee_type or fee_type.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Fee type not found")
    delete_fee_type(db, fee_type)
    return fee_type
