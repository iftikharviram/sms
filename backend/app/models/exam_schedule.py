from datetime import date

from sqlalchemy import Date, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin


class ExamSchedule(Base, TimestampMixin):
    """One subject's slot in an exam's date sheet.

    The date sheet lives apart from `exams` (which only knows a date RANGE)
    because every subject is sat on its own day and time. Rows are drafted by
    the Examination Controller and become visible to students only once the
    whole sheet for that exam is published.
    """

    __tablename__ = "exam_schedules"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False)
    exam_id: Mapped[int] = mapped_column(ForeignKey("exams.id", ondelete="CASCADE"), nullable=False)
    subject_id: Mapped[int] = mapped_column(ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False)
    exam_date: Mapped[date] = mapped_column(Date, nullable=False)
    start_time: Mapped[str | None] = mapped_column(String(8), nullable=True)
    end_time: Mapped[str | None] = mapped_column(String(8), nullable=True)
    venue: Mapped[str | None] = mapped_column(String(120), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    # draft -> published (published = students and parents may read it)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft")
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    exam = relationship("Exam", back_populates="schedules")
    subject = relationship("Subject")

    @property
    def subject_name(self) -> str | None:
        return self.subject.name if self.subject else None

    @property
    def exam_name(self) -> str | None:
        return self.exam.name if self.exam else None

    @property
    def class_name(self) -> str | None:
        return self.exam.class_name if self.exam else None

    __table_args__ = (UniqueConstraint("exam_id", "subject_id", name="uq_exam_schedule_subject"),)

    def __repr__(self) -> str:
        return f"<ExamSchedule Exam:{self.exam_id} Subject:{self.subject_id} {self.exam_date}>"
