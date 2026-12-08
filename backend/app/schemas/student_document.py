from datetime import datetime

from pydantic import BaseModel


class StudentDocumentBase(BaseModel):
    document_type: str
    document_url: str
    file_name: str | None = None


class StudentDocumentCreate(StudentDocumentBase):
    pass


class StudentDocumentUpdate(BaseModel):
    document_type: str | None = None
    document_url: str | None = None
    file_name: str | None = None


class StudentDocumentResponse(StudentDocumentBase):
    id: int
    student_id: int
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
