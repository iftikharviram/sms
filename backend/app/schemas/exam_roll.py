from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel, Field, model_validator


# --------------------------------------------------------------------------- #
# Date-sheet rules (what the generator is told to obey)
# --------------------------------------------------------------------------- #
class DateSheetRulesIn(BaseModel):
    """The controller's scheduling policy for one exam."""

    exam_days: list[int] = Field(default_factory=list, description="0=Monday .. 6=Sunday")
    sessions: list[dict] = Field(default_factory=list, description="[{'label','start','end'}]")
    papers_per_day: int = Field(default=1, ge=1, le=6)
    gap_days: int = Field(default=1, ge=0, le=30)
    hard_subject_ids: list[int] = Field(default_factory=list)
    hard_gap_days: int = Field(default=2, ge=0, le=30)
    blackout_dates: list[str] = Field(default_factory=list)
    skip_holidays: bool = True
    venue: str | None = None

    @model_validator(mode="after")
    def _sane(self) -> "DateSheetRulesIn":
        for day in self.exam_days:
            if day < 0 or day > 6:
                raise ValueError("exam_days must hold weekdays 0 (Monday) .. 6 (Sunday)")
        for session in self.sessions:
            if not isinstance(session, dict) or "start" not in session:
                raise ValueError("each session needs at least a 'start' time (HH:MM)")
        if self.sessions and self.papers_per_day > len(self.sessions):
            raise ValueError(
                f"papers_per_day ({self.papers_per_day}) cannot exceed the number of "
                f"sessions ({len(self.sessions)})"
            )
        return self


class DateSheetRulesOut(DateSheetRulesIn):
    id: int | None = None
    exam_id: int
    school_id: int
    created_at: datetime | None = None
    updated_at: datetime | None = None

    model_config = {"from_attributes": True}


class DateSheetGenerateIn(BaseModel):
    """Build (and save, as draft) a whole date sheet in one call."""

    exam_id: int
    # When present, these rules are used AND persisted; otherwise the stored
    # rules (or sensible defaults) apply.
    rules: DateSheetRulesIn | None = None


class ScheduledPaper(BaseModel):
    """One placement the generator proposes - shaped like the save payload."""

    subject_id: int
    subject_name: str | None = None
    exam_date: date
    day_name: str
    start_time: str | None = None
    end_time: str | None = None
    venue: str | None = None
    notes: str | None = None


class DateSheetGenerateOut(BaseModel):
    exam_id: int
    entries: list[ScheduledPaper]
    # Anything the controller should know before publishing: unused here, the
    # conflicts endpoint reports on a saved sheet.
    warnings: list[str] = Field(default_factory=list)
    window_days: int = 0
    exam_days_used: int = 0


class ScheduleConflict(BaseModel):
    """A problem in a saved date sheet - blocking or merely advisory."""

    severity: str  # "error" | "warning"
    subject_id: int | None = None
    message: str


# --------------------------------------------------------------------------- #
# Roll numbers
# --------------------------------------------------------------------------- #
class RollSettingsIn(BaseModel):
    """How roll numbers are formed for one examination."""

    # class_code -> 06001 (class prefix), custom -> <prefix>001, none -> 001
    prefix_mode: str = Field(default="class_code", pattern="^(class_code|custom|none)$")
    prefix: str = Field(default="", max_length=12)
    class_prefix_len: int = Field(default=2, ge=1, le=6)
    start: int = Field(default=1, ge=0, le=999999)
    padding: int = Field(default=3, ge=1, le=8)
    # Keep rolls already issued for this exam (the default: a printed slip
    # must not be invalidated by a later regeneration).
    preserve: bool = True
    # Optional subset; empty/None means every eligible student.
    student_ids: list[int] = Field(default_factory=list)


class RollNumberOut(BaseModel):
    id: int
    exam_id: int
    student_id: int
    roll_number: str
    student_name: str
    father_name: str | None = None
    admission_number: str | None = None
    student_no: str | None = None
    class_id: int | None = None
    section_id: int | None = None
    class_name: str | None = None
    section_name: str | None = None
    assigned_at: datetime | None = None

    model_config = {"from_attributes": True}


class RollAssignOut(BaseModel):
    exam_id: int
    assigned: int
    preserved: int
    skipped: int
    entries: list[RollNumberOut] = Field(default_factory=list)


class RollNumberUpdate(BaseModel):
    roll_number: str = Field(min_length=1, max_length=40)


# --------------------------------------------------------------------------- #
# Holidays
# --------------------------------------------------------------------------- #
class HolidayIn(BaseModel):
    holiday_date: date
    name: str = Field(min_length=1, max_length=120)
    reason: str | None = None


class HolidayOut(HolidayIn):
    id: int
    school_id: int
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
