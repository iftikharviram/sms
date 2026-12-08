from datetime import datetime

from pydantic import BaseModel


class AnnouncementBase(BaseModel):
    class_id: int
    section_id: int
    subject_id: int | None = None
    title: str
    message: str
    audience: str = "both"  # students | parents | both


class AnnouncementCreate(AnnouncementBase):
    pass


class AnnouncementUpdate(BaseModel):
    title: str | None = None
    message: str | None = None
    audience: str | None = None
    subject_id: int | None = None


class AnnouncementResponse(AnnouncementBase):
    id: int
    school_id: int
    teacher_id: int | None = None
    created_by: int | None = None
    class_name: str | None = None
    section_name: str | None = None
    subject_name: str | None = None
    teacher_name: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
