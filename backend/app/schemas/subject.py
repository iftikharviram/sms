from datetime import datetime

from pydantic import BaseModel


class SubjectBase(BaseModel):
    name: str
    code: str
    description: str | None = None
    weekly_periods: int | None = None
    requires_lab: bool = False


class SubjectCreate(SubjectBase):
    pass


class SubjectUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    weekly_periods: int | None = None
    requires_lab: bool | None = None


class SubjectResponse(SubjectBase):
    id: int
    school_id: int
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
