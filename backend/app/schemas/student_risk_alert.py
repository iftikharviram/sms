"""Schemas for the AI attendance & student risk prediction feature."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field


class RiskEvidence(BaseModel):
    """One actual record behind a risk factor (a date, count or result)."""

    type: str  # "absence" | "late" | "attendance" | "exam"
    label: str
    value: float | None = None
    occurred_on: date | None = None
    detail: str | None = None


class RiskFactor(BaseModel):
    code: str
    label: str
    detail: str
    score: float = 0.0
    evidence: list[RiskEvidence] = Field(default_factory=list)


class GradePoint(BaseModel):
    exam: str
    exam_date: date | None = None
    percentage: float
    grade: str | None = None
    pass_status: str | None = None


class RiskAlertResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: int
    student_id: int
    student_no: str | None = None
    student_name: str
    class_name: str | None = None
    section_name: str | None = None
    section_id: int | None = None
    risk_level: str
    risk_score: float
    factors: list[RiskFactor] = Field(default_factory=list)
    ai_summary: str | None = None
    window_from: date | None = None
    window_to: date | None = None
    last_scan_at: datetime | None = None
    status: str
    review_note: str | None = None
    reviewed_by: int | None = None
    reviewed_at: datetime | None = None
    notified_at: datetime | None = None
    parents_notified_at: datetime | None = None


class RiskAlertDetail(RiskAlertResponse):
    grade_history: list[GradePoint] = Field(default_factory=list)
    attendance_percentage: float | None = None
    disclaimer: str = "This is an AI-assisted warning for human review, not a final decision about the student."


class RiskScanRequest(BaseModel):
    """Scan options. Narratives are always generated in English."""

    pass


class RiskScanResponse(BaseModel):
    scanned: int = 0
    flagged: int = 0
    created: int = 0
    updated: int = 0
    escalated: int = 0
    notified: int = 0
    ai_summaries: int = 0
    ai_used: bool = False
    window_from: date | None = None
    window_to: date | None = None
    alerts: list[RiskAlertResponse] = Field(default_factory=list)


class RiskSummaryResponse(BaseModel):
    high: int = 0
    medium: int = 0
    open: int = 0
    acknowledged: int = 0
    resolved: int = 0
    dismissed: int = 0
    total: int = 0
    last_scan_at: datetime | None = None


class RiskReviewRequest(BaseModel):
    status: Literal["acknowledged", "resolved", "dismissed"]
    note: str | None = Field(default=None, max_length=2000)
    notify_parents: bool = False
