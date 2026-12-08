from datetime import datetime

from pydantic import BaseModel


class GradeBase(BaseModel):
    name: str
    min_percentage: float
    max_percentage: float
    grade_point: float


class GradeCreate(GradeBase):
    pass


class GradeUpdate(BaseModel):
    name: str | None = None
    min_percentage: float | None = None
    max_percentage: float | None = None
    grade_point: float | None = None


class GradeResponse(GradeBase):
    id: int
    school_id: int
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
