from datetime import datetime

from pydantic import BaseModel, ConfigDict


class FeeGroupBase(BaseModel):
    name: str
    academic_year_id: int


class FeeGroupCreate(FeeGroupBase):
    class_ids: list[int] = []


class FeeGroupUpdate(BaseModel):
    name: str | None = None
    academic_year_id: int | None = None
    class_ids: list[int] | None = None


class FeeGroupClassResponse(BaseModel):
    id: int
    name: str
    code: str

    model_config = ConfigDict(from_attributes=True)


class FeeGroupResponse(FeeGroupBase):
    id: int
    school_id: int
    academic_year_name: str | None = None
    classes: list[FeeGroupClassResponse] = []
    structure_count: int = 0
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class FeeGroupClassAdd(BaseModel):
    class_ids: list[int]
