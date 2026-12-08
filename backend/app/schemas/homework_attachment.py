from datetime import datetime

from pydantic import BaseModel


class HomeworkAttachmentResponse(BaseModel):
    id: int
    homework_id: int
    file_name: str
    file_path: str
    file_type: str | None = None
    created_at: datetime

    model_config = {"from_attributes": True}
