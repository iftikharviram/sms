from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel


class RoleBase(BaseModel):
    name: str
    description: str | None = None


class RoleCreate(RoleBase):
    permission_ids: list[int] = []


class RoleUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    permission_ids: list[int] | None = None


class RoleResponse(RoleBase):
    id: int
    created_at: datetime
    updated_at: datetime
    permissions: list[PermissionResponse] = []

    model_config = {"from_attributes": True}


from app.schemas.permission import PermissionResponse

PermissionResponse.model_rebuild()
RoleResponse.model_rebuild()
