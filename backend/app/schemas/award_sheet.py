from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

# ---------------------------------------------------------------------------
# Award sheet (one subject x one section inside one exam)
# ---------------------------------------------------------------------------


class AwardSheetMarkEntry(BaseModel):
    student_id: int
    marks_obtained: float = Field(default=0, ge=0)


class AwardSheetMarkResponse(BaseModel):
    student_id: int
    marks_obtained: float
    remarks: str | None = None


class AwardSheetResponse(BaseModel):
    id: int
    exam_id: int
    exam_subject_id: int
    class_id: int
    section_id: int
    teacher_id: int | None = None
    school_id: int
    status: str
    submitted_by: int | None = None
    submitted_at: datetime | None = None
    verified_by: int | None = None
    verified_at: datetime | None = None
    correction_req_by: int | None = None
    correction_req_at: datetime | None = None
    correction_reason: str | None = None
    is_excel: bool = False
    created_at: datetime
    updated_at: datetime

    subject_name: str | None = None
    subject_total_marks: float = 0
    subject_pass_marks: float = 0
    class_name: str | None = None
    section_name: str | None = None
    teacher_name: str | None = None
    submitted_name: str | None = None
    verified_name: str | None = None
    marks_count: int = 0
    students_count: int = 0

    model_config = {"from_attributes": True}


class AwardSheetDetail(AwardSheetResponse):
    """Sheet plus its students with already-entered marks."""

    students: list[dict] = []  # {id, student_no, roll_number, name, marks_obtained, remarks}


class ImportRow(BaseModel):
    student_id: int
    marks_obtained: float = Field(ge=0)


class ImportPreview(BaseModel):
    sheet_id: int
    rows: int
    valid: int
    errors: int
    missing: int
    error_rows: list[dict]
    rows_payload: list[ImportRow]


class GenerateResult(BaseModel):
    created: int
    skipped: int


class BulkVerifyResult(BaseModel):
    verified: int
    skipped: int


class SheetProgress(BaseModel):
    """Per-section progress of one exam."""

    section_id: int
    class_id: int
    section_name: str
    total_sheets: int
    draft: int
    submitted: int
    verified: int
    under_review: int
