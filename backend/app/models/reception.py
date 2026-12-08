"""Front-desk records: who came in, who called, what was promised, what parents asked.

These four tables are the Receptionist's own domain. They are deliberately
separate from the admission pipeline (`admission_inquiries`) and from the
finance desk's recovery log (`fee_followups`): a front desk logs contact as
it happens, and every row is school-owned like everything else here.
"""

from datetime import date, datetime

from sqlalchemy import Date, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin


class VisitorLog(Base, TimestampMixin):
    """One person who walked through the gate: in and (eventually) out."""

    __tablename__ = "visitor_logs"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False)
    visitor_name: Mapped[str] = mapped_column(String(120), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(50), nullable=True)
    purpose: Mapped[str] = mapped_column(String(150), nullable=False)
    person_to_meet: Mapped[str | None] = mapped_column(String(120), nullable=True)
    student_id: Mapped[int | None] = mapped_column(
        ForeignKey("students.id", ondelete="SET NULL"), nullable=True, index=True
    )
    checked_in_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # NULL = still on site; the front desk stamps it on the way out.
    checked_out_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    recorded_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    student = relationship("Student")
    recorder = relationship("User", foreign_keys=[recorded_by])

    @property
    def student_name(self) -> str | None:
        if not self.student:
            return None
        return f"{self.student.first_name} {self.student.last_name}".strip()

    @property
    def recorded_by_name(self) -> str | None:
        if not self.recorder:
            return None
        return f"{self.recorder.first_name} {self.recorder.last_name}".strip() or self.recorder.username

    def __repr__(self) -> str:
        return f"<VisitorLog {self.visitor_name} in:{self.checked_in_at}>"


class PhoneCall(Base, TimestampMixin):
    """One call taken or made at the desk."""

    __tablename__ = "phone_calls"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False)
    direction: Mapped[str] = mapped_column(String(10), nullable=False)  # incoming | outgoing
    caller_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    phone: Mapped[str] = mapped_column(String(50), nullable=False)
    topic: Mapped[str | None] = mapped_column(String(150), nullable=True)
    duration_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    called_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Optional links: this call was about an admission inquiry or a student.
    inquiry_id: Mapped[int | None] = mapped_column(
        ForeignKey("admission_inquiries.id", ondelete="SET NULL"), nullable=True, index=True
    )
    student_id: Mapped[int | None] = mapped_column(
        ForeignKey("students.id", ondelete="SET NULL"), nullable=True, index=True
    )
    recorded_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    inquiry = relationship("AdmissionInquiry")
    student = relationship("Student")
    recorder = relationship("User", foreign_keys=[recorded_by])

    @property
    def student_name(self) -> str | None:
        if not self.student:
            return None
        return f"{self.student.first_name} {self.student.last_name}".strip()

    @property
    def inquiry_student_name(self) -> str | None:
        return self.inquiry.student_name if self.inquiry else None

    @property
    def recorded_by_name(self) -> str | None:
        if not self.recorder:
            return None
        return f"{self.recorder.first_name} {self.recorder.last_name}".strip() or self.recorder.username

    def __repr__(self) -> str:
        return f"<PhoneCall {self.direction} {self.phone}>"


class Appointment(Base, TimestampMixin):
    """A promise to meet: parent consultations, visits, interviews."""

    __tablename__ = "appointments"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False)
    title: Mapped[str] = mapped_column(String(150), nullable=False)
    person_name: Mapped[str] = mapped_column(String(120), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(50), nullable=True)
    appointment_date: Mapped[date] = mapped_column(Date, nullable=False)
    start_time: Mapped[str | None] = mapped_column(String(8), nullable=True)
    end_time: Mapped[str | None] = mapped_column(String(8), nullable=True)
    # scheduled | completed | cancelled | no_show
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="scheduled")
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    inquiry_id: Mapped[int | None] = mapped_column(
        ForeignKey("admission_inquiries.id", ondelete="SET NULL"), nullable=True, index=True
    )
    student_id: Mapped[int | None] = mapped_column(
        ForeignKey("students.id", ondelete="SET NULL"), nullable=True, index=True
    )
    recorded_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    inquiry = relationship("AdmissionInquiry")
    student = relationship("Student")
    recorder = relationship("User", foreign_keys=[recorded_by])

    @property
    def student_name(self) -> str | None:
        if not self.student:
            return None
        return f"{self.student.first_name} {self.student.last_name}".strip()

    @property
    def recorded_by_name(self) -> str | None:
        if not self.recorder:
            return None
        return f"{self.recorder.first_name} {self.recorder.last_name}".strip() or self.recorder.username

    def __repr__(self) -> str:
        return f"<Appointment {self.title} {self.appointment_date} {self.status}>"


class ParentInquiry(Base, TimestampMixin):
    """A question from an enrolled student's family - not a pre-admission one.

    Admission leads live in `admission_inquiries`; this is the desk's log of
    everything a CURRENT parent phones or walks in about (fees timing, uniform,
    absence, a sibling, a document) with how it was answered.
    """

    __tablename__ = "parent_inquiries"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False)
    subject: Mapped[str] = mapped_column(String(150), nullable=False)
    channel: Mapped[str] = mapped_column(
        String(20), nullable=False, default="phone"
    )  # phone|walk_in|email|whatsapp|other
    detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    # open | follow_up | resolved
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="open")
    resolution: Mapped[str | None] = mapped_column(Text, nullable=True)
    phone: Mapped[str | None] = mapped_column(String(50), nullable=True)
    student_id: Mapped[int | None] = mapped_column(
        ForeignKey("students.id", ondelete="SET NULL"), nullable=True, index=True
    )
    parent_id: Mapped[int | None] = mapped_column(
        ForeignKey("parents.id", ondelete="SET NULL"), nullable=True, index=True
    )
    recorded_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    student = relationship("Student")
    parent = relationship("Parent")
    recorder = relationship("User", foreign_keys=[recorded_by])

    @property
    def student_name(self) -> str | None:
        if not self.student:
            return None
        return f"{self.student.first_name} {self.student.last_name}".strip()

    @property
    def parent_name(self) -> str | None:
        if not self.parent:
            return None
        return f"{self.parent.first_name} {self.parent.last_name}".strip()

    @property
    def recorded_by_name(self) -> str | None:
        if not self.recorder:
            return None
        return f"{self.recorder.first_name} {self.recorder.last_name}".strip() or self.recorder.username

    def __repr__(self) -> str:
        return f"<ParentInquiry {self.subject} {self.status}>"
