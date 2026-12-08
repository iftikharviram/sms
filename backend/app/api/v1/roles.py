from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, require_permission
from app.crud.role import create_role, delete_role, get_role, get_role_by_name, get_roles, update_role
from app.models.user import User
from app.schemas.role import RoleCreate, RoleResponse, RoleUpdate

router = APIRouter(prefix="/roles", tags=["Roles"])


@router.get("/", response_model=list[RoleResponse])
def list_roles(
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_role")),
):
    return get_roles(db, skip=skip, limit=limit)


@router.get("/{role_id}", response_model=RoleResponse)
def read_role(
    role_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("view_role"))
):
    role = get_role(db, role_id)
    if not role:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Role not found")
    return role


@router.post("/", response_model=RoleResponse, status_code=status.HTTP_201_CREATED)
def create_new_role(
    data: RoleCreate, db: Session = Depends(get_db), current_user: User = Depends(require_permission("create_role"))
):
    if get_role_by_name(db, data.name):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Role name already exists")
    return create_role(db, data)


@router.patch("/{role_id}", response_model=RoleResponse)
def update_existing_role(
    role_id: int,
    data: RoleUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_role")),
):
    role = get_role(db, role_id)
    if not role:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Role not found")
    return update_role(db, role, data)


@router.delete("/{role_id}", response_model=RoleResponse)
def delete_existing_role(
    role_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("delete_role"))
):
    role = get_role(db, role_id)
    if not role:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Role not found")
    holders = db.query(User.id).filter(User.role_id == role_id).count()
    if holders:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot delete: {holders} user(s) are still assigned this role.",
        )
    delete_role(db, role)
    return role
