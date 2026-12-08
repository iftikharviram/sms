from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, require_permission
from app.crud.user import (
    create_user,
    delete_user,
    get_user,
    get_user_by_email,
    get_user_by_username,
    get_users,
    update_user,
)
from app.models.role import Role
from app.models.user import User
from app.schemas.role import RoleResponse
from app.schemas.user import (
    AssignedRoleResponse,
    RoleAssignment,
    RoleAuditEntry,
    RoleChange,
    UserCreate,
    UserResponse,
    UserUpdate,
)
from app.services.audit import record as audit_record

router = APIRouter(prefix="/users", tags=["Users"])


@router.get("/", response_model=list[UserResponse])
def list_users(
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_user")),
):
    school_id = current_user.school_id if not current_user.is_superuser else None
    return get_users(db, skip=skip, limit=limit, school_id=school_id)


# Declared BEFORE /{user_id} so "role-audit" is never parsed as a user id.
@router.get("/role-audit/", response_model=list[RoleAuditEntry])
def role_audit_trail(
    limit: int = 50,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_user")),
):
    """Who changed which role, most recent first (this school only)."""
    from sqlalchemy import text as sa_text

    school_filter = "" if current_user.is_superuser else "AND al.school_id = :sid"
    rows = db.execute(
        sa_text(
            f"""
            SELECT al.id, al.action, al.user_id AS actor_id, al.school_id, al.created_at,
                   a.first_name || ' ' || a.last_name AS actor_name
            FROM audit_logs al
            LEFT JOIN users a ON a.id = al.user_id
            WHERE al.action LIKE 'ROLE\\_%' {school_filter}
            ORDER BY al.id DESC
            LIMIT :lim
            """
        ),
        {"sid": current_user.school_id, "lim": max(1, min(limit, 200))},
    ).mappings()
    return [dict(r) for r in rows]


@router.get("/{user_id}", response_model=UserResponse)
def read_user(
    user_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("view_user"))
):
    user = get_user(db, user_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    if not current_user.is_superuser and user.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
    return user


@router.post("/", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def create_new_user(
    data: UserCreate, db: Session = Depends(get_db), current_user: User = Depends(require_permission("create_user"))
):
    if current_user.is_superuser:
        # A school-scoped superuser (the School Admin) creates logins for his
        # OWN school unless he explicitly picks another one; only the platform
        # superadmin (no school) still creates school-less platform accounts.
        school_id = data.school_id if data.school_id is not None else current_user.school_id
    else:
        school_id = current_user.school_id
    if get_user_by_email(db, data.email, school_id=school_id):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Email already registered")
    # /auth/login matches username GLOBALLY (no school filter), so the ID must
    # be unique across all schools - otherwise login resolves to the wrong row.
    if get_user_by_username(db, data.username):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Username already taken")
    user = create_user(db, data, school_id=school_id)
    # Audit: the admin who created the login is who handed out its roles.
    from app.models.role import user_roles as user_roles_tbl
    from sqlalchemy import update

    db.execute(
        update(user_roles_tbl)
        .where(user_roles_tbl.c.user_id == user.id, user_roles_tbl.c.assigned_by.is_(None))
        .values(assigned_by=current_user.id)
    )
    db.commit()
    db.refresh(user)
    return user


@router.patch("/{user_id}", response_model=UserResponse)
def update_existing_user(
    user_id: int,
    data: UserUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_user")),
):
    user = get_user(db, user_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    if not current_user.is_superuser and user.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
    # ---- credential resets & activate/deactivate (Staff Accounts pane) ----
    # Admin logins are managed from their own modules (Schools / Platform),
    # never from the staff list - mirrors school_accounts.update_account.
    if data.username is not None or data.password is not None or data.is_active is not None:
        is_platform_admin = current_user.is_superuser and current_user.school_id is None
        if user.is_school_admin:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Admin accounts are managed from the Schools module",
            )
        if user.is_superuser and not is_platform_admin:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only the platform superadmin can change an admin login",
            )
    if data.username is not None and data.username != user.username:
        existing = get_user_by_username(db, data.username)
        if existing and existing.id != user.id:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"ID '{data.username}' is already taken")
    if data.password is not None and len(data.password) < 6:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Password must be at least 6 characters"
        )
    if data.is_active is False and user.id == current_user.id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot deactivate your own login")
    school_id = current_user.school_id if not current_user.is_superuser else None
    if data.email and data.email != user.email and get_user_by_email(db, data.email, school_id=school_id):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Email already registered")
    return update_user(db, user, data)


@router.delete("/{user_id}", response_model=UserResponse)
def delete_existing_user(
    user_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("delete_user"))
):
    user = get_user(db, user_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    if user.id == current_user.id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot delete yourself")
    if not current_user.is_superuser and user.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
    delete_user(db, user)
    return user


# --------------------------------------------------------------------------- #
# Multi-role assignment: one login, SEVERAL portal roles.
#
# The School Admin module assigns/revokes roles here; every write records
# `user_roles.assigned_by` (who handed the role out) and appends an audit row.
# `users.role_id` stays the ACTIVE role that picks the dashboard - changing it
# is still done through PATCH /users/{id} (role_id), which keeps the two in
# step (see crud.user.update_user).
# --------------------------------------------------------------------------- #


def _role_target(db: Session, user_id: int, current_user: User) -> User:
    """The user a role write may touch, with tenant isolation applied.

    A School Admin only ever manages logins of their OWN school and can never
    touch a platform (superuser) account - that is the platform's job.
    """
    user = get_user(db, user_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    if current_user.is_superuser:
        return user
    if user.is_superuser:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
    if user.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
    return user


def _get_role(role_id: int, db: Session) -> Role:
    role = db.get(Role, role_id)
    if not role:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Role not found")
    return role


def _stamp_assigner(db: Session, user_id: int, actor_id: int, role_ids: set[int]) -> None:
    """Record WHO handed out the newly added role(s).

    Only the rows this call just inserted are stamped; assignments made
    earlier (by another admin or by the startup backfill) keep their own
    `assigned_by` value - the audit trail must not be rewritten.
    """
    if not role_ids:
        return
    from sqlalchemy import update

    from app.models.role import user_roles

    db.flush()  # make the pending user_roles inserts visible to the UPDATE
    db.execute(
        update(user_roles)
        .where(
            user_roles.c.user_id == user_id,
            user_roles.c.role_id.in_(role_ids),
            user_roles.c.assigned_by.is_(None),
        )
        .values(assigned_by=actor_id)
    )


@router.get("/{user_id}/roles", response_model=list[AssignedRoleResponse])
def list_user_roles(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_user")),
):
    """This login's assigned roles plus who handed each one out (audit)."""
    user = _role_target(db, user_id, current_user)
    from sqlalchemy import text as sa_text

    # assigned_by / assigned_at per role (the audit columns on user_roles)
    audit_rows = db.execute(
        sa_text(
            """
            SELECT ur.role_id, ur.assigned_by, ur.created_at AS assigned_at,
                   a.first_name || ' ' || a.last_name AS actor_name
            FROM user_roles ur
            LEFT JOIN users a ON a.id = ur.assigned_by
            WHERE ur.user_id = :uid
            """
        ),
        {"uid": user.id},
    ).mappings()
    audit = {r["role_id"]: r for r in audit_rows}

    out: list[AssignedRoleResponse] = []
    for role in user.roles:  # selectin-loaded, permissions included
        entry = audit.get(role.id)
        resp = AssignedRoleResponse.model_validate(role)
        resp.assigned_by = entry["assigned_by"] if entry else None
        resp.assigned_by_name = entry["actor_name"] if entry else None
        resp.assigned_at = entry["assigned_at"] if entry else None
        out.append(resp)
    return out


@router.post("/{user_id}/roles", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def assign_user_role(
    user_id: int,
    data: RoleChange,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_user")),
):
    """Grant ONE more portal role to an existing login (idempotent)."""
    user = _role_target(db, user_id, current_user)
    role = _get_role(data.role_id, db)
    if role in user.roles:
        return user  # already held - assigning again is a no-op
    user.roles.append(role)
    if user.role_id is None:
        # No active dashboard role yet: the first granted role becomes active.
        user.role_id = role.id
    _stamp_assigner(db, user.id, current_user.id, {role.id})
    audit_record(
        db,
        action=f"ROLE_ASSIGN:{role.name}",
        user_id=current_user.id,
        school_id=user.school_id,
        request=request,
        status_code=201,
    )
    db.commit()
    db.refresh(user)
    return user


@router.delete("/{user_id}/roles/{role_id}", response_model=UserResponse)
def revoke_user_role(
    user_id: int,
    role_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_user")),
):
    """Revoke ONE portal role; the person keeps every other role."""
    user = _role_target(db, user_id, current_user)
    role = _get_role(role_id, db)
    if role not in user.roles:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Role not assigned")
    if len(user.roles) == 1:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A login must keep at least one role",
        )
    user.roles.remove(role)
    if user.role_id == role.id:
        # The revoked role was driving the dashboard: fall back to a remaining one.
        user.role_id = user.roles[0].id
    audit_record(
        db,
        action=f"ROLE_REVOKE:{role.name}",
        user_id=current_user.id,
        school_id=user.school_id,
        request=request,
    )
    db.commit()
    db.refresh(user)
    return user


@router.put("/{user_id}/roles", response_model=UserResponse)
def replace_user_roles(
    user_id: int,
    data: RoleAssignment,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_user")),
):
    """Set the login's role list to exactly `role_ids` (the edit-roles form)."""
    user = _role_target(db, user_id, current_user)
    wanted_ids = list(dict.fromkeys(data.role_ids))  # de-dupe, keep order
    if not wanted_ids:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A login must keep at least one role",
        )
    wanted = [db.get(Role, rid) for rid in wanted_ids]
    missing = [rid for rid, role in zip(wanted_ids, wanted) if role is None]
    if missing:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Role(s) not found: {', '.join(str(m) for m in missing)}",
        )
    before = {r.id for r in user.roles}
    after = {r.id for r in wanted}
    user.roles = wanted
    _stamp_assigner(db, user.id, current_user.id, after - before)
    if user.role_id not in after:
        # The active dashboard role was removed: keep the first remaining one.
        user.role_id = wanted[0].id
    added = [r.name for r in wanted if r.id not in before]
    removed_ids = before - after
    if removed_ids:
        gone = db.query(Role).filter(Role.id.in_(removed_ids)).all()
        for r in gone:
            audit_record(
                db,
                action=f"ROLE_REVOKE:{r.name}",
                user_id=current_user.id,
                school_id=user.school_id,
                request=request,
            )
    for name in added:
        audit_record(
            db,
            action=f"ROLE_ASSIGN:{name}",
            user_id=current_user.id,
            school_id=user.school_id,
            request=request,
        )
    db.commit()
    db.refresh(user)
    return user
