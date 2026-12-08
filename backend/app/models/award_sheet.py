from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin


class AwardSheet(Base, TimestampMixin):
    """One sheet = one subject for one section inside one exam. Teacher fills marks."""

    __tablename__ = "award_sheets"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    exam_id: Mapped[int] = mapped_column(ForeignKey("exams.id", ondelete="CASCADE"), nullable=False)
    exam_subject_id: Mapped[int] = mapped_column(ForeignKey("exam_subjects.id", ondelete="CASCADE"), nullable=False)
    class_id: Mapped[int] = mapped_column(ForeignKey("classes.id", ondelete="CASCADE"), nullable=False)
    section_id: Mapped[int] = mapped_column(ForeignKey("sections.id", ondelete="CASCADE"), nullable=False)
    teacher_id: Mapped[int | None] = mapped_column(ForeignKey("teachers.id", ondelete="SET NULL"), nullable=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False)

    # draft -> submitted -> verified | (submitted -> correction requested -> draft)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft")
    submitted_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    verified_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    correction_req_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    correction_req_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    correction_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_excel: Mapped[bool] = mapped_column(Boolean, default=False)

    exam = relationship("Exam")
    exam_subject = relationship("ExamSubject")
    school_class = relationship("SchoolClass")
    section = relationship("Section")
    teacher = relationship("Teacher")
    submitted_by_user = relationship("User", foreign_keys=[submitted_by])
    verified_by_user = relationship("User", foreign_keys=[verified_by])
    correction_req_user = relationship("User", foreign_keys=[correction_req_by])
    marks = relationship(
        "AwardSheetMark", back_populates="award_sheet", cascade="all, delete-orphan"
    )

    __table_args__ = (
        UniqueConstraint("exam_id", "exam_subject_id", "section_id", name="uq_award_sheet_exam_subject_section"),
    )

    def __repr__(self) -> str:
        return f"<AwardSheet #{self.id} {self.exam_id}/{self.exam_subject_id}/{self.section_id} {self.status}>"


class AwardSheetMark(Base, TimestampMixin):
    """One student's marks on one award sheet. Original marks are never overwritten."""

    __tablename__ = "award_sheet_marks"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    award_sheet_id: Mapped[int] = mapped_column(ForeignKey("award_sheets.id", ondelete="CASCADE"), nullable=False)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), nullable=False)
    marks_obtained: Mapped[float] = mapped_column(Float, nullable=False, default=0)
    remarks: Mapped[str | None] = mapped_column(Text, nullable=True)

    award_sheet = relationship("AwardSheet", back_populates="marks")
    student = relationship("Student")

    __table_args__ = (UniqueConstraint("award_sheet_id", "student_id", name="uq_award_sheet_mark_student"),)

    def __repr__(self) -> str:
        return f"<AwardMark {self.student_id} -> {self.marks_obtained}>"


class ResultOverride(Base, TimestampMixin):
    """Audit trail for principal pass-overrides. Original marks/results are preserved."""

    __tablename__ = "result_overrides"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    result_id: Mapped[int] = mapped_column(ForeignKey("results.id", ondelete="CASCADE"), nullable=False)
    exam_id: Mapped[int] = mapped_column(ForeignKey("exams.id", ondelete="CASCADE"), nullable=False)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), nullable=False)
    approved_by: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=False)
    original_status: Mapped[str] = mapped_column(String(20), nullable=False)
    new_status: Mapped[str] = mapped_column(String(20), nullable=False)
    reason: Mapped[str] = mapped_column(String(50), nullable=False)
    remarks: Mapped[str | None] = mapped_column(Text, nullable=True)
    approved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    result = relationship("Result")
    exam = relationship("Exam")
    student = relationship("Student")

    def __repr__(self) -> str:
        return f"<Override {self.student_id}: {self.original_status} -> {self.new_status} by {self.approved_by}>"