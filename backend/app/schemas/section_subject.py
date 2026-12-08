from datetime import datetime

from pydantic import BaseModel, ConfigDict


class SectionSubjectBase(BaseModel):
    section_id: int
    subject_id: int
    periods_per_week: int | None = None


class SectionSubjectCreate(SectionSubjectBase):
    pass


class SectionSubjectUpdate(BaseModel):
    periods_per_week: int | None = None


class SectionSubjectResponse(SectionSubjectBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    school_id: int
    section_name: str | None = None
    class_name: str | None = None
    subject_name: str | None = None
    subject_code: str | None = None
    subject_weekly_periods: int | None = None
    requires_lab: bool | None = None
    created_at: datetime
    updated_at: datetime
