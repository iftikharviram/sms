from datetime import datetime, time

from pydantic import BaseModel, ConfigDict


class PeriodBase(BaseModel):
    name: str
    start_time: time
    end_time: time
    order: int = 1
    is_break: bool = False


class PeriodCreate(PeriodBase):
    pass


class PeriodUpdate(BaseModel):
    name: str | None = None
    start_time: time | None = None
    end_time: time | None = None
    order: int | None = None
    is_break: bool | None = None


class PeriodResponse(PeriodBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    school_id: int
    created_at: datetime
    updated_at: datetime
