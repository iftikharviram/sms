from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel


class ExpenseCategoryBase(BaseModel):
    name: str
    color: str | None = None
    is_active: bool = True


class ExpenseCategoryCreate(ExpenseCategoryBase):
    pass


class ExpenseCategoryUpdate(BaseModel):
    name: str | None = None
    color: str | None = None
    is_active: bool | None = None


class ExpenseCategoryResponse(ExpenseCategoryBase):
    id: int
    school_id: int
    is_default: bool
    expense_count: int = 0
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
