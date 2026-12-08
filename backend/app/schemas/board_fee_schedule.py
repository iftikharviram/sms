from datetime import date, datetime

from pydantic import BaseModel, ConfigDict


class BoardFeeScheduleBase(BaseModel):
    class_id: int
    amount: float
    effective_date: date
    is_active: bool = True


class BoardFeeScheduleCreate(BoardFeeScheduleBase):
    pass


class BoardFeeScheduleUpdate(BaseModel):
    amount: float | None = None
    effective_date: date | None = None
    is_active: bool | None = None


class BoardFeeScheduleResponse(BoardFeeScheduleBase):
    id: int
    school_id: int
    class_name: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
