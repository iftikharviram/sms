from datetime import datetime

from pydantic import BaseModel, ConfigDict


class FeeStructureBase(BaseModel):
    fee_group_id: int
    fee_head_id: int
    amount: float
    frequency: str  # once, monthly, annual, term
    is_optional: bool = False


class FeeStructureCreate(FeeStructureBase):
    pass


class FeeStructureUpdate(BaseModel):
    amount: float | None = None
    frequency: str | None = None
    is_optional: bool | None = None


class FeeStructureResponse(FeeStructureBase):
    id: int
    school_id: int
    fee_head_name: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
