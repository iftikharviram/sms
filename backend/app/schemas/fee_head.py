from datetime import datetime

from pydantic import BaseModel


class FeeHeadBase(BaseModel):
    name: str
    description: str | None = None
    is_recurring: bool = False
    is_optional: bool = False


class FeeHeadCreate(FeeHeadBase):
    pass


class FeeHeadUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    is_recurring: bool | None = None
    is_optional: bool | None = None


class FeeHeadResponse(FeeHeadBase):
    id: int
    school_id: int
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
