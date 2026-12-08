from datetime import datetime

from pydantic import BaseModel, Field


class NoticeCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    message: str | None = Field(default=None, max_length=5000)


class NoticeUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    message: str | None = Field(default=None, max_length=5000)


class NoticeResponse(BaseModel):
    id: int
    school_id: int
    title: str
    message: str | None = None
    attachment: str | None = None
    attachment_name: str | None = None
    attachment_type: str | None = None
    created_by: int | None = None
    created_by_name: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
