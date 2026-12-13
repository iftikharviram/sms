"""Schemas for the multi-exam final result (average of selected exams)."""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel, Field


class FinalResultExamOption(BaseModel):
    """One exam the admin can tick in the checklist (published = conducted)."""

    exam_id: int
    name: str
    exam_type: str
    start_date: date | None = None
    end_date: date | None = None
    is_published: bool = False
    results_count: int = 0


class FinalResultBreakdownItem(BaseModel):
    """One selected exam's contribution to a student's average."""

    exam_id: int
    exam_name: str
    percentage: float
    marks_obtained: float
    total_marks: float


class FinalResultRow(BaseModel):
    id: int
    student_id: int
    student_no: str | None = None
    student_name: str
    section_id: int | None = None
    section_name: str | None = None
    average_percentage: float
    exams_included: int
    grade: str | None = None
    grade_point: float | None = None
    position: int | None = None
    section_rank: int | None = None
    pass_status: str
    pass_threshold: float
    breakdown: list[FinalResultBreakdownItem] = Field(default_factory=list)


class FinalResultResponse(BaseModel):
    class_id: int
    class_name: str | None = None
    exam_ids: list[int] = Field(default_factory=list)
    pass_threshold: float = 33.0
    calculated: int = 0
    passed: int = 0
    failed: int = 0
    rows: list[FinalResultRow] = Field(default_factory=list)


class FinalResultCalculateRequest(BaseModel):
    class_id: int
    exam_ids: list[int] = Field(min_length=1, description="Tick any number of earlier published exams")
    pass_threshold: float = Field(default=33.0, ge=0, le=100)


class ByPaperMark(BaseModel):
    """One ticked exam's mark for one paper."""

    exam_id: int
    marks_obtained: float
    total_marks: float
    percentage: float


class ByPaperSubjectCell(BaseModel):
    """One paper's marks across the ticked exams, with the student's average."""

    subject_id: int
    subject_name: str
    marks: list[ByPaperMark] = Field(default_factory=list)
    average_marks: float = 0.0
    average_percentage: float = 0.0
    exams_included: int = 0


class ByPaperRow(BaseModel):
    """One student's per-paper averages plus their overall average."""

    student_id: int
    student_no: str | None = None
    student_name: str
    section_id: int | None = None
    section_name: str | None = None
    average_percentage: float
    exams_included: int
    subjects: list[ByPaperSubjectCell] = Field(default_factory=list)


class ByPaperExamRef(BaseModel):
    exam_id: int
    name: str
    start_date: date | None = None


class ByPaperSubjectRef(BaseModel):
    subject_id: int
    subject_name: str


class ByPaperResponse(BaseModel):
    """Read-only per-paper view over the ticked exams (nothing is stored)."""

    class_id: int
    class_name: str | None = None
    exam_ids: list[int] = Field(default_factory=list)
    exams: list[ByPaperExamRef] = Field(default_factory=list)
    subjects: list[ByPaperSubjectRef] = Field(default_factory=list)
    students: int = 0
    rows: list[ByPaperRow] = Field(default_factory=list)
