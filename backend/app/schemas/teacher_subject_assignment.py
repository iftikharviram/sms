from datetime import datetime

from pydantic import BaseModel, ConfigDict


class TeacherSubjectAssignmentBase(BaseModel):
    teacher_id: int
    subject_id: int
    class_id: int | None = None
    section_id: int | None = None
    periods_per_week: int | None = None
    preferred_room_id: int | None = None
    required_room_type: str | None = None


class TeacherSubjectAssignmentCreate(TeacherSubjectAssignmentBase):
    pass


class TeacherSubjectAssignmentUpdate(BaseModel):
    teacher_id: int | None = None
    subject_id: int | None = None
    class_id: int | None = None
    section_id: int | None = None
    periods_per_week: int | None = None
    preferred_room_id: int | None = None
    required_room_type: str | None = None


class TeacherSubjectAssignmentResponse(TeacherSubjectAssignmentBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    school_id: int
    created_at: datetime
    updated_at: datetime
    teacher_name: str | None = None
    subject_name: str | None = None
    class_name: str | None = None
    section_name: str | None = None
    preferred_room_name: str | None = None
