from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel


class SubjectResultDetail(BaseModel):
    subject_name: str
    total_marks: int
    marks_obtained: float
    grade: str | None = None
    passed: bool | None = None


class ResultOverrideResponse(BaseModel):
    id: int
    result_id: int
    student_id: int
    approved_by: int | None = None
    approved_by_name: str | None = None
    original_status: str
    new_status: str
    reason: str
    remarks: str | None = None
    approved_at: datetime


class OverrideCreate(BaseModel):
    reason: str
    remarks: str | None = None


class ResultResponse(BaseModel):
    id: int
    exam_id: int
    student_id: int
    student_name: str = ""
    total_marks: float
    marks_obtained: float
    percentage: float
    grade: str | None = None
    grade_point: float | None = None
    position: int | None = None
    section_rank: int | None = None
    section_name: str | None = None
    pass_status: str = "fail"
    grace_marks: float = 0
    is_overridden: bool = False
    override_reason: str | None = None
    override_remarks: str | None = None
    finalized_at: datetime | None = None
    subject_results: list[SubjectResultDetail] = []
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ExamResultSummary(BaseModel):
    exam_id: int
    exam_name: str
    total_students: int
    published: bool
    results: list[ResultResponse]


class MyExamResultItem(BaseModel):
    """One published exam's result as seen by a student or a parent."""

    exam_id: int
    exam_name: str
    exam_type: str
    start_date: date
    end_date: date
    student_id: int
    student_name: str
    student_no: str = ""
    roll_number: int | None = None
    class_name: str | None = None
    section_name: str | None = None
    published: bool = False
    result: ResultResponse | None = None
