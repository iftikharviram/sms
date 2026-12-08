from datetime import datetime

from pydantic import BaseModel


class TeacherDocumentBase(BaseModel):
    document_type: str
    document_url: str
    file_name: str | None = None


class TeacherDocumentCreate(TeacherDocumentBase):
    pass


class TeacherDocumentUpdate(BaseModel):
    document_type: str | None = None
    document_url: str | None = None
    file_name: str | None = None


class TeacherDocumentResponse(TeacherDocumentBase):
    id: int
    teacher_id: int
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
