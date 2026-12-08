from sqlalchemy.orm import Session

from app.models.permission import Permission
from app.schemas.permission import PermissionCreate, PermissionUpdate


def get_permission(db: Session, permission_id: int) -> Permission | None:
    return db.query(Permission).filter(Permission.id == permission_id).first()


def get_permission_by_codename(db: Session, codename: str) -> Permission | None:
    return db.query(Permission).filter(Permission.codename == codename).first()


def get_permissions(db: Session, skip: int = 0, limit: int = 100) -> list[Permission]:
    return db.query(Permission).offset(skip).limit(limit).all()


def create_permission(db: Session, data: PermissionCreate) -> Permission:
    permission = Permission(name=data.name, codename=data.codename, description=data.description)
    db.add(permission)
    db.commit()
    db.refresh(permission)
    return permission


def update_permission(db: Session, permission: Permission, data: PermissionUpdate) -> Permission:
    update_data = data.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(permission, field, value)
    db.commit()
    db.refresh(permission)
    return permission


def delete_permission(db: Session, permission: Permission) -> None:
    db.delete(permission)
    db.commit()
