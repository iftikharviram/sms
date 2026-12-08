"""Pydantic shapes for the Receptionist Portal (front desk) endpoints."""

from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel

from app.schemas.admission import AdmissionInquiryResponse

# --------------------------------------------------------------- visitors


class VisitorBase(BaseModel):
    visitor_name: str
    phone: str | None = None
    purpose: str
    person_to_meet: str | None = None
    student_id: int | None = None
    notes: str | None = None


class VisitorCreate(VisitorBase):
    # Defaults to "now" in the handler when omitted.
    checked_in_at: datetime | None = None


class VisitorUpdate(BaseModel):
    visitor_name: str | None = None
    phone: str | None = None
    purpose: str | None = None
    person_to_meet: str | None = None
    student_id: int | None = None
    notes: str | None = None
    # Stamped by the desk on the way out; null re-opens the visit.
    checked_out_at: datetime | None = None


class VisitorResponse(VisitorBase):
    id: int
    school_id: int
    checked_in_at: datetime
    checked_out_at: datetime | None
    student_name: str | None = None
    recorded_by_name: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# ------------------------------------------------------------ phone calls


class PhoneCallBase(BaseModel):
    direction: str  # incoming | outgoing (validated in the handler)
    caller_name: str | None = None
    phone: str
    topic: str | None = None
    duration_minutes: int | None = None
    notes: str | None = None
    inquiry_id: int | None = None
    student_id: int | None = None


class PhoneCallCreate(PhoneCallBase):
    # Defaults to "now" in the handler when omitted.
    called_at: datetime | None = None


class PhoneCallUpdate(BaseModel):
    direction: str | None = None
    caller_name: str | None = None
    phone: str | None = None
    topic: str | None = None
    duration_minutes: int | None = None
    notes: str | None = None
    inquiry_id: int | None = None
    student_id: int | None = None
    called_at: datetime | None = None


class PhoneCallResponse(PhoneCallBase):
    id: int
    school_id: int
    called_at: datetime
    student_name: str | None = None
    inquiry_student_name: str | None = None
    recorded_by_name: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# ------------------------------------------------------------ appointments


class AppointmentBase(BaseModel):
    title: str
    person_name: str
    phone: str | None = None
    appointment_date: date
    start_time: str | None = None
    end_time: str | None = None
    status: str = "scheduled"  # scheduled | completed | cancelled | no_show
    notes: str | None = None
    inquiry_id: int | None = None
    student_id: int | None = None


class AppointmentCreate(AppointmentBase):
    pass


class AppointmentUpdate(BaseModel):
    title: str | None = None
    person_name: str | None = None
    phone: str | None = None
    appointment_date: date | None = None
    start_time: str | None = None
    end_time: str | None = None
    status: str | None = None
    notes: str | None = None
    inquiry_id: int | None = None
    student_id: int | None = None


class AppointmentResponse(AppointmentBase):
    id: int
    school_id: int
    student_name: str | None = None
    recorded_by_name: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# -------------------------------------------------------- parent inquiries


class ParentInquiryBase(BaseModel):
    subject: str
    channel: str = "phone"  # phone | walk_in | email | whatsapp | other
    detail: str | None = None
    status: str = "open"  # open | follow_up | resolved
    resolution: str | None = None
    phone: str | None = None
    student_id: int | None = None
    parent_id: int | None = None


class ParentInquiryCreate(ParentInquiryBase):
    pass


class ParentInquiryUpdate(BaseModel):
    subject: str | None = None
    channel: str | None = None
    detail: str | None = None
    status: str | None = None
    resolution: str | None = None
    phone: str | None = None
    student_id: int | None = None
    parent_id: int | None = None


class ParentInquiryResponse(ParentInquiryBase):
    id: int
    school_id: int
    student_name: str | None = None
    parent_name: str | None = None
    recorded_by_name: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# --------------------------------------------------------- student lookup


class ReceptionStudentRow(BaseModel):
    """One compact row of the desk's student lookup."""

    id: int
    student_no: str
    admission_number: str | None = None
    name: str
    class_name: str | None = None
    section_name: str | None = None
    roll_number: int | None = None
    gender: str | None = None
    father_name: str | None = None
    father_phone: str | None = None
    mother_name: str | None = None
    mother_phone: str | None = None


# -------------------------------------------------------------- dashboard


class ReceptionDashboard(BaseModel):
    kpis: dict[str, int]
    recent_visitors: list[VisitorResponse]
    recent_calls: list[PhoneCallResponse]
    upcoming_appointments: list[AppointmentResponse]
    open_parent_inquiries: list[ParentInquiryResponse]
    open_admission_inquiries: list[AdmissionInquiryResponse]
    quick_actions: list[dict]
