from datetime import datetime

from pydantic import BaseModel


class SectionBase(BaseModel):
    name: str
    capacity: int | None = None
    class_id: int
    room_id: int | None = None


class SectionCreate(SectionBase):
    pass


class SectionUpdate(BaseModel):
    name: str | None = None
    capacity: int | None = None
    room_id: int | None = None


class SectionResponse(SectionBase):
    id: int
    school_id: int
    room_name: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
