from datetime import datetime

from pydantic import BaseModel, ConfigDict


class StudentFeeAssignmentBase(BaseModel):
    fee_head_id: int
    amount: float
    frequency: str  # once, monthly, annual, term
    is_active: bool = True


class StudentFeeAssignmentCreate(StudentFeeAssignmentBase):
    student_id: int
    academic_year_id: int


class StudentFeeAssignmentUpdate(BaseModel):
    amount: float | None = None
    frequency: str | None = None
    is_active: bool | None = None


class StudentFeeAssignmentResponse(StudentFeeAssignmentBase):
    id: int
    student_id: int
    academic_year_id: int
    school_id: int
    fee_head_name: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class AssignFeesRequest(BaseModel):
    academic_year_id: int
    generate_initial: bool = True
