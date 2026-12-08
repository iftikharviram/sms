from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, EmailStr


class UserBase(BaseModel):
    email: EmailStr
    username: str
    first_name: str
    last_name: str
    phone: str | None = None


class UserCreate(UserBase):
    password: str
    role_id: int | None = None
    # Optional extra roles granted at creation time (multi-role RBAC); the
    # active `role_id` is always included automatically.
    role_ids: list[int] | None = None
    school_id: int | None = None
    is_active: bool = True
    is_superuser: bool = False


class UserUpdate(BaseModel):
    email: EmailStr | None = None
    # Credential resets from the Staff Accounts pane (Reset ID / Reset
    # password). The password is hashed by the caller of `update_user`;
    # `username` must stay globally unique because /auth/login matches on it.
    username: str | None = None
    password: str | None = None
    first_name: str | None = None
    last_name: str | None = None
    phone: str | None = None
    is_active: bool | None = None
    role_id: int | None = None


class UserResponse(UserBase):
    id: int
    is_active: bool
    is_superuser: bool
    # School-admin logins are managed from the Schools module, never from the
    # Staff Accounts pane - the UI greys their credential actions out.
    is_school_admin: bool = False
    role_id: int | None = None
    role: RoleResponse | None = None
    # Every portal role this login holds (multi-role RBAC). `role_id`/`role`
    # above remain the ACTIVE role that picks the dashboard.
    roles: list[RoleResponse] = []
    school_id: int | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class RoleAssignment(BaseModel):
    """PUT /users/{id}/roles body: the full set of roles the login should hold."""

    role_ids: list[int]


class RoleChange(BaseModel):
    """POST/DELETE /users/{id}/roles body: one role to add or revoke."""

    role_id: int


class RoleAuditEntry(BaseModel):
    """One row of the role-change audit trail (audit_logs, ROLE_* actions)."""

    id: int
    action: str
    actor_id: int | None = None
    actor_name: str | None = None
    school_id: int | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


from app.schemas.role import RoleResponse

RoleResponse.model_rebuild()
UserResponse.model_rebuild()


class AssignedRoleResponse(RoleResponse):
    """A role as seen on ONE login, with its assignment audit trail."""

    assigned_by: int | None = None
    assigned_by_name: str | None = None
    assigned_at: datetime | None = None


AssignedRoleResponse.model_rebuild()
