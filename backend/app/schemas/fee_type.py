from datetime import datetime

from pydantic import BaseModel


class FeeTypeBase(BaseModel):
    name: str
    description: str | None = None
    amount: float
    frequency: str
    is_optional: bool = False
    is_recurring: bool = True


class FeeTypeCreate(FeeTypeBase):
    pass


class FeeTypeUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    amount: float | None = None
    frequency: str | None = None
    is_optional: bool | None = None
    is_recurring: bool | None = None


class FeeTypeResponse(FeeTypeBase):
    id: int
    school_id: int
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
