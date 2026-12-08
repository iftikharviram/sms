from datetime import datetime

from pydantic import BaseModel, ConfigDict


class RoomBase(BaseModel):
    room_name: str
    code: str | None = None
    capacity: int | None = None
    room_type: str = "class"
    is_active: bool = True


class RoomCreate(RoomBase):
    pass


class RoomUpdate(BaseModel):
    room_name: str | None = None
    code: str | None = None
    capacity: int | None = None
    room_type: str | None = None
    is_active: bool | None = None


class RoomResponse(RoomBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    school_id: int
    created_at: datetime
    updated_at: datetime
