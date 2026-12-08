from datetime import datetime

from pydantic import BaseModel, ConfigDict


class FeeConcessionBase(BaseModel):
    student_id: int
    fee_head_id: int | None = None
    concession_type: str  # percent / fixed
    value: float
    is_active: bool = True


class FeeConcessionCreate(FeeConcessionBase):
    pass


class FeeConcessionUpdate(BaseModel):
    fee_head_id: int | None = None
    concession_type: str | None = None
    value: float | None = None
    is_active: bool | None = None


class FeeConcessionResponse(FeeConcessionBase):
    id: int
    school_id: int
    fee_head_name: str | None = None
    approval_status: str = "none"
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
