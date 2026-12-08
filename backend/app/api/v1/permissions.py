from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, require_permission
from app.crud.permission import (
    create_permission,
    delete_permission,
    get_permission,
    get_permission_by_codename,
    get_permissions,
    update_permission,
)
from app.models.user import User
from app.schemas.permission import PermissionCreate, PermissionResponse, PermissionUpdate

router = APIRouter(prefix="/permissions", tags=["Permissions"])


@router.get("/", response_model=list[PermissionResponse])
def list_permissions(
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_permission")),
):
    return get_permissions(db, skip=skip, limit=limit)


@router.get("/{permission_id}", response_model=PermissionResponse)
def read_permission(
    permission_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_permission")),
):
    permission = get_permission(db, permission_id)
    if not permission:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Permission not found")
    return permission


@router.post("/", response_model=PermissionResponse, status_code=status.HTTP_201_CREATED)
def create_new_permission(
    data: PermissionCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_permission")),
):
    if get_permission_by_codename(db, data.codename):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Permission codename already exists")
    return create_permission(db, data)


@router.patch("/{permission_id}", response_model=PermissionResponse)
def update_existing_permission(
    permission_id: int,
    data: PermissionUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_permission")),
):
    permission = get_permission(db, permission_id)
    if not permission:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Permission not found")
    return update_permission(db, permission, data)


@router.delete("/{permission_id}", response_model=PermissionResponse)
def delete_existing_permission(
    permission_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("delete_permission")),
):
    permission = get_permission(db, permission_id)
    if not permission:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Permission not found")
    grants = db.execute(
        text("SELECT count(*) FROM role_permissions WHERE permission_id = :pid"), {"pid": permission_id}
    ).scalar()
    if grants:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot delete: this permission is granted to {grants} role(s).",
        )
    delete_permission(db, permission)
    return permission
