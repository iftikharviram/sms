"""Registrar Portal: the admission lifecycle tables.

`students` keeps permanent identity, `student_admissions` keeps the
application and its workflow (draft -> submitted -> under review ->
approved/rejected -> enrolled), and `admission_number_sequences` hands out
per-school, per-year human-readable admission numbers. Transfers,
withdrawals and certificates record every way a student can leave, and
nothing a student did (academically or financially) is ever deleted here.
"""

from datetime import date, datetime

from sqlalchemy import JSON, Boolean, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin


class AdmissionInquiry(Base, TimestampMixin):
    """A prospective parent's first contact - before any application exists."""

    __tablename__ = "admission_inquiries"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    school_id: Mapped[int] = mapped_column(
        ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True
    )

    student_name: Mapped[str] = mapped_column(String(200), nullable=False)
    guardian_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    contact_number: Mapped[str | None] = mapped_column(String(50), nullable=True)
    interested_class_id: Mapped[int | None] = mapped_column(
        ForeignKey("classes.id", ondelete="SET NULL"), nullable=True
    )
    interested_class_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    previous_school: Mapped[str | None] = mapped_column(String(255), nullable=True)
    inquiry_date: Mapped[date] = mapped_column(Date, nullable=False)
    # phone | website | whatsapp | visit | referral | other
    source: Mapped[str | None] = mapped_column(String(50), nullable=True)
    remarks: Mapped[str | None] = mapped_column(Text, nullable=True)
    # new | contacted | visit_scheduled | application_submitted |
    # admission_approved | rejected | converted
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="new", index=True)
    # Set when the inquiry is converted: the application it produced.
    admission_id: Mapped[int | None] = mapped_column(
        ForeignKey("student_admissions.id", ondelete="SET NULL"), nullable=True
    )

    interested_class = relationship("SchoolClass")

    def __repr__(self) -> str:
        return f"<AdmissionInquiry {self.student_name} ({self.status})>"


class StudentAdmission(Base, TimestampMixin):
    """One admission application and everything the registrar typed into it.

    The row carries the five form steps as columns so a draft survives
    page reloads; on approval the data is materialised into `students`,
    `student_enrollments` and the family module exactly once.
    """

    __tablename__ = "student_admissions"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    school_id: Mapped[int] = mapped_column(
        ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True
    )
    academic_year_id: Mapped[int | None] = mapped_column(
        ForeignKey("academic_years.id", ondelete="SET NULL"), nullable=True
    )
    # Human-readable admission number, e.g. GVHS001-2026-00001 (generated on
    # approval, unique within the school).
    admission_number: Mapped[str | None] = mapped_column(String(30), nullable=True)
    # draft | submitted | under_review | approved | rejected | enrolled
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft", index=True)
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    review_notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    enrolled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    approved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    enrolled_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    # The student record produced on approval (null while still an application).
    student_id: Mapped[int | None] = mapped_column(
        ForeignKey("students.id", ondelete="SET NULL"), nullable=True, index=True
    )
    inquiry_id: Mapped[int | None] = mapped_column(
        ForeignKey("admission_inquiries.id", ondelete="SET NULL"), nullable=True
    )

    # ---- step 1: personal ------------------------------------------------
    first_name: Mapped[str] = mapped_column(String(100), nullable=False)
    last_name: Mapped[str] = mapped_column(String(100), nullable=False)
    date_of_birth: Mapped[date | None] = mapped_column(Date, nullable=True)
    gender: Mapped[str | None] = mapped_column(String(10), nullable=True)
    cnic: Mapped[str | None] = mapped_column(String(20), nullable=True)  # B-Form / CNIC
    blood_group: Mapped[str | None] = mapped_column(String(10), nullable=True)
    religion: Mapped[str | None] = mapped_column(String(50), nullable=True)
    photo: Mapped[str | None] = mapped_column(String(500), nullable=True)
    previous_school: Mapped[str | None] = mapped_column(String(255), nullable=True)
    previous_class: Mapped[str | None] = mapped_column(String(100), nullable=True)

    # ---- step 2: parent / guardian --------------------------------------
    father_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    father_phone: Mapped[str | None] = mapped_column(String(50), nullable=True)
    mother_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    mother_phone: Mapped[str | None] = mapped_column(String(50), nullable=True)
    guardian_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    guardian_relationship: Mapped[str | None] = mapped_column(String(50), nullable=True)
    guardian_phone: Mapped[str | None] = mapped_column(String(50), nullable=True)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    emergency_contact: Mapped[str | None] = mapped_column(String(100), nullable=True)
    primary_contact_person: Mapped[str | None] = mapped_column(String(200), nullable=True)
    authorized_pickup: Mapped[str | None] = mapped_column(String(200), nullable=True)
    # Reuse of existing family-module records (never duplicate a parent).
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("parents.id", ondelete="SET NULL"), nullable=True)
    family_id: Mapped[int | None] = mapped_column(ForeignKey("families.id", ondelete="SET NULL"), nullable=True)

    # ---- step 3: academic ------------------------------------------------
    admission_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    class_id: Mapped[int | None] = mapped_column(ForeignKey("classes.id", ondelete="SET NULL"), nullable=True)
    section_id: Mapped[int | None] = mapped_column(ForeignKey("sections.id", ondelete="SET NULL"), nullable=True)
    previous_record: Mapped[str | None] = mapped_column(Text, nullable=True)
    previous_result: Mapped[str | None] = mapped_column(Text, nullable=True)
    class_teacher: Mapped[str | None] = mapped_column(String(100), nullable=True)
    # regular | scholarship
    student_category: Mapped[str] = mapped_column(String(20), nullable=False, default="regular")

    school = relationship("School")
    academic_year = relationship("AcademicYear")
    student = relationship("Student")
    inquiry = relationship("AdmissionInquiry", foreign_keys=[inquiry_id])
    family = relationship("Family")
    parent = relationship("Parent")
    school_class = relationship("SchoolClass", foreign_keys=[class_id])
    section = relationship("Section")
    documents = relationship("StudentDocument", foreign_keys="StudentDocument.admission_id")

    __table_args__ = (
        UniqueConstraint("admission_number", "school_id", name="uq_admissions_admission_number_school"),
    )

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}".strip()

    @property
    def is_final(self) -> bool:
        return self.status in ("approved", "rejected", "enrolled")

    def __repr__(self) -> str:
        return f"<StudentAdmission {self.full_name} ({self.status})>"


class AdmissionNumberSequence(Base, TimestampMixin):
    """Per-school, per-year counter that makes admission numbers unique per tenant."""

    __tablename__ = "admission_number_sequences"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    school_id: Mapped[int] = mapped_column(
        ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True
    )
    year: Mapped[int] = mapped_column(Integer, nullable=False)
    # admission | certificate
    kind: Mapped[str] = mapped_column(String(20), nullable=False, default="admission")
    last_number: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    __table_args__ = (
        UniqueConstraint("school_id", "year", "kind", name="uq_admission_seq_school_year_kind"),
    )

    def __repr__(self) -> str:
        return f"<AdmissionNumberSequence {self.school_id}/{self.year}/{self.kind}={self.last_number}>"


class StudentTransfer(Base, TimestampMixin):
    """A placement move: another section, another class, or another school.

    Within-school moves keep the previous placement untouched in history
    (`student_enrollments` per session); school moves close the student out.
    """

    __tablename__ = "student_transfers"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    school_id: Mapped[int] = mapped_column(
        ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True
    )
    student_id: Mapped[int] = mapped_column(
        ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # section | class | school
    transfer_type: Mapped[str] = mapped_column(String(20), nullable=False, default="school")
    academic_year_id: Mapped[int | None] = mapped_column(
        ForeignKey("academic_years.id", ondelete="SET NULL"), nullable=True
    )
    from_class_id: Mapped[int | None] = mapped_column(ForeignKey("classes.id", ondelete="SET NULL"), nullable=True)
    from_section_id: Mapped[int | None] = mapped_column(
        ForeignKey("sections.id", ondelete="SET NULL"), nullable=True
    )
    to_class_id: Mapped[int | None] = mapped_column(ForeignKey("classes.id", ondelete="SET NULL"), nullable=True)
    to_section_id: Mapped[int | None] = mapped_column(
        ForeignKey("sections.id", ondelete="SET NULL"), nullable=True
    )
    to_school_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    effective_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    # submitted | approved | rejected
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="submitted", index=True)
    requested_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    decided_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decision_note: Mapped[str | None] = mapped_column(Text, nullable=True)

    student = relationship("Student")
    from_class = relationship("SchoolClass", foreign_keys=[from_class_id])
    to_class = relationship("SchoolClass", foreign_keys=[to_class_id])
    from_section = relationship("Section", foreign_keys=[from_section_id])
    to_section = relationship("Section", foreign_keys=[to_section_id])

    def __repr__(self) -> str:
        return f"<StudentTransfer student:{self.student_id} ({self.transfer_type}/{self.status})>"


class StudentWithdrawal(Base, TimestampMixin):
    """A student leaving: request, dues clearance, property return, approval."""

    __tablename__ = "student_withdrawals"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    school_id: Mapped[int] = mapped_column(
        ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True
    )
    student_id: Mapped[int] = mapped_column(
        ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True
    )
    leaving_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_class_id: Mapped[int | None] = mapped_column(
        ForeignKey("classes.id", ondelete="SET NULL"), nullable=True
    )
    transfer_to_school: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # pending | cleared | waived - a RECORD of the accountant's clearance,
    # never a financial transaction itself.
    dues_status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    dues_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    property_returned: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    property_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    # submitted | approved | rejected
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="submitted", index=True)
    requested_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    decided_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decision_note: Mapped[str | None] = mapped_column(Text, nullable=True)

    student = relationship("Student")
    last_class = relationship("SchoolClass")
    certificates = relationship("StudentCertificate", back_populates="withdrawal")

    def __repr__(self) -> str:
        return f"<StudentWithdrawal student:{self.student_id} ({self.status})>"


class StudentCertificate(Base, TimestampMixin):
    """Leaving / transfer certificate issued after an approved withdrawal."""

    __tablename__ = "student_certificates"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    school_id: Mapped[int] = mapped_column(
        ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True
    )
    student_id: Mapped[int] = mapped_column(
        ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True
    )
    withdrawal_id: Mapped[int | None] = mapped_column(
        ForeignKey("student_withdrawals.id", ondelete="SET NULL"), nullable=True
    )
    # leaving | transfer
    certificate_type: Mapped[str] = mapped_column(String(20), nullable=False, default="leaving")
    certificate_number: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    issued_date: Mapped[date] = mapped_column(Date, nullable=False)
    # issued | void
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="issued")
    content: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    issued_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    student = relationship("Student")
    withdrawal = relationship("StudentWithdrawal", back_populates="certificates")

    __table_args__ = (
        UniqueConstraint("certificate_number", "school_id", name="uq_certificate_number_school"),
    )

    def __repr__(self) -> str:
        return f"<StudentCertificate {self.certificate_number}>"


class StudentChange(Base, TimestampMixin):
    """Who changed what on a student record, and when (append-only)."""

    __tablename__ = "student_changes"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    school_id: Mapped[int] = mapped_column(
        ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True
    )
    student_id: Mapped[int] = mapped_column(
        ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True
    )
    changed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    # personal | guardian | address | allocation | admission | document | status
    section: Mapped[str] = mapped_column(String(30), nullable=False, default="personal")
    changes: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)

    student = relationship("Student")
    changed_by_user = relationship("User")

    def __repr__(self) -> str:
        return f"<StudentChange student:{self.student_id} ({self.section})>"
