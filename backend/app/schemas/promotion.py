"""Schemas for the student promotion / academic-year closing module."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, model_validator

from app.schemas.academic_year import AcademicYearResponse

Decision = Literal["promoted", "repeated", "graduated", "withdrawn"]
# What the system suggested before an admin touched it. "review" means the
# criteria could not decide (no final result / missing marks / no mapping).
Suggestion = Literal["promoted", "repeated", "graduated", "review"]


# --------------------------------------------------------------------- mapping
class PromotionMappingItem(BaseModel):
    from_class_id: int
    to_class_id: int | None = None


class PromotionMappingRequest(BaseModel):
    from_academic_year_id: int
    to_academic_year_id: int
    mappings: list[PromotionMappingItem]


class PromotionClassOption(BaseModel):
    id: int
    name: str
    code: str
    sections: list["SectionOption"] = []


class SectionOption(BaseModel):
    id: int
    name: str
    capacity: int | None = None
    occupied: int = 0
    is_full: bool = False


class PromotionMappingRow(BaseModel):
    from_class_id: int
    from_class_name: str
    from_class_code: str
    student_count: int = 0
    sections: list[SectionOption] = []
    # Explicit mapping (null => graduating class), plus the code/name based
    # suggestion shown before the admin saves anything.
    to_class_id: int | None = None
    suggested_to_class_id: int | None = None
    to_class_name: str | None = None
    is_graduating: bool = False


class PromotionMappingResponse(BaseModel):
    from_academic_year: AcademicYearResponse
    to_academic_year: AcademicYearResponse
    rows: list[PromotionMappingRow]
    destination_classes: list[PromotionClassOption]


# -------------------------------------------------------------------- preview
class PromotionCandidate(BaseModel):
    student_id: int
    student_no: str | None = None
    student_name: str
    roll_number: int | None = None
    from_section_id: int | None = None
    from_section_name: str | None = None

    final_result_id: int | None = None
    average_percentage: float | None = None
    pass_status: str | None = None
    pass_threshold: float | None = None
    grade: str | None = None
    position: int | None = None
    subject_fails: list[str] = []
    missing_subjects: list[str] = []

    suggestion: Suggestion
    # Null while the criteria say "review": the admin must choose.
    decision: Decision | None = None
    reason: str = ""
    is_overridden: bool = False

    to_class_id: int | None = None
    to_class_name: str | None = None
    # The class the mapping points at (next class), used when the admin flips
    # a student back to Promoted.
    next_class_id: int | None = None
    to_section_id: int | None = None
    to_section_name: str | None = None

    already_processed: bool = False
    existing_decision: str | None = None


class PromotionPreviewResponse(BaseModel):
    from_academic_year: AcademicYearResponse
    to_academic_year: AcademicYearResponse
    rows: list[PromotionCandidate]
    destination_classes: list[PromotionClassOption]
    summary: dict[str, int]


# -------------------------------------------------------------------- confirm
class PromotionItem(BaseModel):
    student_id: int
    decision: Decision
    to_class_id: int | None = None
    to_section_id: int | None = None
    remarks: str | None = None

    @model_validator(mode="after")
    def _normalise_destination(self) -> "PromotionItem":
        # Graduated / withdrawn students keep no placement in the new year.
        if self.decision in ("graduated", "withdrawn"):
            self.to_class_id = None
            self.to_section_id = None
        return self


class PromotionConfirmRequest(BaseModel):
    from_academic_year_id: int
    to_academic_year_id: int
    items: list[PromotionItem]
    set_current_academic_year: bool = False


class PromotionConfirmResponse(BaseModel):
    processed: int
    promoted: int
    repeated: int
    graduated: int
    withdrawn: int
    from_academic_year_id: int
    to_academic_year_id: int
    current_academic_year_set: bool = False


# ------------------------------------------------------- next-year preparation
class SetupNextYearRequest(BaseModel):
    from_academic_year_id: int
    name: str
    start_date: date
    end_date: date
    set_current: bool = False


class SetupNextYearResponse(BaseModel):
    academic_year: AcademicYearResponse
    classes_created: int = 0
    sections_created: int = 0
    mappings: list[PromotionMappingItem]


# ------------------------------------------------------------------- history
class PromotionHistoryRow(BaseModel):
    id: int
    student_id: int
    student_no: str | None = None
    student_name: str = ""
    from_academic_year: str | None = None
    to_academic_year: str | None = None
    from_class: str | None = None
    from_section: str | None = None
    to_class: str | None = None
    to_section: str | None = None
    decision: str
    decision_label: str
    suggested_decision: str | None = None
    is_overridden: bool = False
    remarks: str | None = None
    average_percentage: float | None = None
    pass_status: str | None = None
    promoted_by: str | None = None
    processed_at: datetime | None = None


class EnrollmentHistoryRow(BaseModel):
    id: int
    academic_year_id: int
    academic_year: str | None = None
    class_id: int | None = None
    class_name: str | None = None
    section_id: int | None = None
    section_name: str | None = None
    roll_number: int | None = None
    status: str


class StudentHistoryResponse(BaseModel):
    student_id: int
    student_no: str | None = None
    student_name: str = ""
    enrollments: list[EnrollmentHistoryRow]
    promotions: list[PromotionHistoryRow]


PromotionClassOption.model_rebuild()
