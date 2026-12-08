from datetime import datetime, time

from pydantic import BaseModel, ConfigDict


class TimetableEntryBase(BaseModel):
    academic_year_id: int
    class_id: int
    section_id: int
    day_id: int
    period_id: int
    subject_id: int
    teacher_id: int
    room_id: int
    version_id: int | None = None


class TimetableEntryCreate(TimetableEntryBase):
    pass


class TimetableEntryUpdate(BaseModel):
    day_id: int | None = None
    period_id: int | None = None
    subject_id: int | None = None
    teacher_id: int | None = None
    room_id: int | None = None


class TimetableEntryResponse(TimetableEntryBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    is_fixed: bool = False
    school_id: int
    created_at: datetime
    updated_at: datetime
    day_name: str | None = None
    period_name: str | None = None
    period_start: time | None = None
    period_end: time | None = None
    is_break: bool | None = None
    subject_name: str | None = None
    subject_code: str | None = None
    teacher_name: str | None = None
    room_name: str | None = None
    class_name: str | None = None
    section_name: str | None = None


class ConflictCheckRequest(BaseModel):
    section_id: int
    day_id: int
    period_id: int
    teacher_id: int
    room_id: int
    exclude_entry_id: int | None = None
    version_id: int | None = None
    academic_year_id: int | None = None


class TimetableGenerateRequest(BaseModel):
    academic_year_id: int | None = None
    class_id: int | None = None
    section_id: int | None = None
    version_id: int | None = None


class TimetableGenerateResult(BaseModel):
    section_id: int | None = None
    requested: int = 0
    placed: int = 0
    skipped: int = 0
    unplaced_subjects: list[str] = []
    existing_deleted: int = 0
    version_id: int | None = None


# --- Validation / Reports ---


class TimetableValidateRequest(BaseModel):
    academic_year_id: int | None = None
    version_id: int | None = None


class PreflightRequest(BaseModel):
    academic_year_id: int | None = None
    class_id: int | None = None
    section_id: int | None = None


class PreflightIssue(BaseModel):
    severity: str  # error | warning
    code: str
    message: str
    section_name: str | None = None
    class_name: str | None = None
    subject_name: str | None = None
    detail_id: int | None = None


class PreflightResult(BaseModel):
    ready: bool
    sections: int = 0
    slots_per_section: int = 0
    demand: int = 0
    capacity: int = 0
    errors: list[PreflightIssue] = []
    warnings: list[PreflightIssue] = []


class SwapRequest(BaseModel):
    entry_a_id: int
    entry_b_id: int


class SwapResult(BaseModel):
    ok: bool
    conflicts: list[str] = []
    details: list[str] = []
    entry_a: TimetableEntryResponse | None = None
    entry_b: TimetableEntryResponse | None = None


class TimetableIssue(BaseModel):
    severity: str  # conflict | warning
    code: str
    message: str
    entry_id: int | None = None
    day_name: str | None = None
    period_name: str | None = None
    section_name: str | None = None
    teacher_name: str | None = None
    subject_name: str | None = None
    room_name: str | None = None


class TimetableValidateResult(BaseModel):
    version_id: int | None = None
    checked: int = 0
    conflicts: list[TimetableIssue] = []
    warnings: list[TimetableIssue] = []
    is_valid: bool = True


class FreeRoomReport(BaseModel):
    room_id: int
    room_name: str
    room_type: str
    capacity: int | None = None


class FreeTeacherReport(BaseModel):
    teacher_id: int
    teacher_name: str
    available: bool = True


# --- Teacher Availability ---


class TeacherAvailabilityBase(BaseModel):
    teacher_id: int
    day_id: int
    period_id: int
    is_available: bool = True


class TeacherAvailabilityCreate(TeacherAvailabilityBase):
    pass


class TeacherAvailabilityUpdate(BaseModel):
    is_available: bool | None = None


class TeacherAvailabilityResponse(TeacherAvailabilityBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    school_id: int
    teacher_name: str | None = None
    day_name: str | None = None
    period_name: str | None = None


# --- Timetable Constraints ---


class TimetableConstraintBase(BaseModel):
    constraint_type: str
    target_type: str = "global"
    target_id: int | None = None
    value: str = "{}"
    priority: str = "soft"
    is_active: bool = True


class TimetableConstraintCreate(TimetableConstraintBase):
    pass


class TimetableConstraintUpdate(BaseModel):
    constraint_type: str | None = None
    target_type: str | None = None
    target_id: int | None = None
    value: str | None = None
    priority: str | None = None
    is_active: bool | None = None


class TimetableConstraintResponse(TimetableConstraintBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    school_id: int


# --- Timetable Versions ---


class TimetableVersionCreate(BaseModel):
    label: str | None = None
    notes: str | None = None


class TimetableVersionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    version_number: int
    status: str
    label: str | None = None
    notes: str | None = None
    published_at: datetime | None = None
    academic_year_id: int
    school_id: int
    created_at: datetime
    entry_count: int = 0


# --- Fixed / preferred period locks ---


class FixedTimetableSlotBase(BaseModel):
    academic_year_id: int
    section_id: int
    subject_id: int
    teacher_id: int
    day_id: int
    period_id: int
    room_id: int | None = None
    status: str = "fixed"  # fixed | preferred


class FixedTimetableSlotCreate(FixedTimetableSlotBase):
    pass


class FixedTimetableSlotUpdate(BaseModel):
    academic_year_id: int | None = None
    section_id: int | None = None
    subject_id: int | None = None
    teacher_id: int | None = None
    day_id: int | None = None
    period_id: int | None = None
    room_id: int | None = None
    status: str | None = None


class FixedTimetableSlotResponse(FixedTimetableSlotBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    school_id: int
    created_at: datetime
    updated_at: datetime
    section_name: str | None = None
    class_name: str | None = None
    subject_name: str | None = None
    teacher_name: str | None = None
    day_name: str | None = None
    period_name: str | None = None
    room_name: str | None = None


# --- Bulk Availability ---


class BulkAvailabilityCreate(BaseModel):
    teacher_id: int
    day_ids: list[int]
    period_ids: list[int]
    is_available: bool = True


class BulkRoomAvailabilityCreate(BaseModel):
    room_id: int
    day_ids: list[int]
    period_ids: list[int]
    is_available: bool = True


class BulkSectionAvailabilityCreate(BaseModel):
    section_id: int
    day_ids: list[int]
    period_ids: list[int]
    is_available: bool = True


# --- Room / Section Availability ---


class RoomAvailabilityBase(BaseModel):
    room_id: int
    day_id: int
    period_id: int
    is_available: bool = True


class RoomAvailabilityCreate(RoomAvailabilityBase):
    pass


class RoomAvailabilityResponse(RoomAvailabilityBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    school_id: int
    room_name: str | None = None
    day_name: str | None = None
    period_name: str | None = None


class SectionAvailabilityBase(BaseModel):
    section_id: int
    day_id: int
    period_id: int
    is_available: bool = True


class SectionAvailabilityCreate(SectionAvailabilityBase):
    pass


class SectionAvailabilityResponse(SectionAvailabilityBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    school_id: int
    section_name: str | None = None
    day_name: str | None = None
    period_name: str | None = None
