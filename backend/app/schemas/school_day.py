from datetime import datetime

from pydantic import BaseModel, ConfigDict


class SchoolDayBase(BaseModel):
    day_name: str
    order: int = 1
    is_working: bool = True


class SchoolDayCreate(SchoolDayBase):
    pass


class SchoolDayUpdate(BaseModel):
    day_name: str | None = None
    order: int | None = None
    is_working: bool | None = None


class SchoolDayResponse(SchoolDayBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    school_id: int
    created_at: datetime
    updated_at: datetime
