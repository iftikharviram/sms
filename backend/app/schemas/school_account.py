from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

EntityType = Literal["student", "family", "teacher", "employee"]


class SchoolAccountBase(BaseModel):
    entity_type: EntityType
    entity_id: int
    code: str
    name: str


class SchoolAccountCreate(BaseModel):
    """Admin types a password (or leaves it blank for a generated one)."""

    username: str | None = Field(default=None, min_length=3, max_length=100, pattern=r"^[A-Za-z0-9._-]+$")
    password: str | None = Field(default=None, min_length=6, max_length=128)


class SchoolAccountUpdate(BaseModel):
    """Reset the ID, reset the password, or deactivate/activate an account."""

    username: str | None = Field(default=None, min_length=3, max_length=100, pattern=r"^[A-Za-z0-9._-]+$")
    password: str | None = Field(default=None, min_length=6, max_length=128)
    is_active: bool | None = None


class SchoolAccountResponse(SchoolAccountBase):
    user_id: int | None = None
    username: str | None = None
    email: str | None = None
    is_active: bool = False
    has_account: bool = False
    suggested_username: str
    children_count: int = 0
    created_at: datetime | None = None

    model_config = {"from_attributes": True}


class SchoolAccountListResponse(BaseModel):
    entity_type: EntityType
    accounts: list[SchoolAccountResponse]


class SchoolAccountCreated(BaseModel):
    """Creation result - `password` is the ONLY time it is ever returned."""

    account: SchoolAccountResponse
    password: str
