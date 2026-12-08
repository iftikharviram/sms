from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, require_permission
from app.crud.parent import create_parent, delete_parent, get_parent, get_parents, update_parent
from app.models.user import User
from app.schemas.parent import ParentCreate, ParentResponse, ParentUpdate

router = APIRouter(prefix="/parents", tags=["Parents"])


@router.get("/", response_model=list[ParentResponse])
def list_parents(
    skip: int = 0,
    limit: int = 100,
    family_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_parent")),
):
    return get_parents(db, skip=skip, limit=limit, school_id=current_user.school_id, family_id=family_id)


@router.get("/{parent_id}", response_model=ParentResponse)
def read_parent(
    parent_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("view_parent"))
):
    parent = get_parent(db, parent_id)
    if not parent or parent.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parent not found")
    return parent


@router.post("/", response_model=ParentResponse, status_code=status.HTTP_201_CREATED)
def create_new_parent(
    data: ParentCreate, db: Session = Depends(get_db), current_user: User = Depends(require_permission("create_parent"))
):
    return create_parent(db, data, school_id=current_user.school_id)


@router.patch("/{parent_id}", response_model=ParentResponse)
def update_existing_parent(
    parent_id: int,
    data: ParentUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_parent")),
):
    parent = get_parent(db, parent_id)
    if not parent or parent.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parent not found")
    return update_parent(db, parent, data)


@router.delete("/{parent_id}", response_model=ParentResponse)
def delete_existing_parent(
    parent_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("delete_parent"))
):
    parent = get_parent(db, parent_id)
    if not parent or parent.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parent not found")
    delete_parent(db, parent)
    return parent
