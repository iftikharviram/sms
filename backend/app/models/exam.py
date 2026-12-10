from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSON
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin


class Exam(Base, TimestampMixin):
    __tablename__ = "exams"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    exam_type: Mapped[str] = mapped_column(String(20), nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_published: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="open")
    overall_pass_percentage: Mapped[float] = mapped_column(Float, nullable=False, default=33.0)
    section_ids: Mapped[list | None] = mapped_column(JSON, nullable=True)
    # Examination Controller's sign-off: recorded once results are compiled,
    # before (or with) publication. Nullable so pre-approval installs keep working.
    approved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    class_id: Mapped[int] = mapped_column(ForeignKey("classes.id", ondelete="CASCADE"), nullable=False)
    academic_year_id: Mapped[int] = mapped_column(ForeignKey("academic_years.id", ondelete="CASCADE"), nullable=False)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False)

    school_class = relationship("SchoolClass")
    academic_year = relationship("AcademicYear")
    subjects = relationship("ExamSubject", back_populates="exam", cascade="all, delete-orphan")
    results = relationship("Result", back_populates="exam", cascade="all, delete-orphan")
    schedules = relationship("ExamSchedule", cascade="all, delete-orphan")
    roll_numbers = relationship("ExamRollNumber", back_populates="exam", cascade="all, delete-orphan")

    @property
    def class_name(self) -> str | None:
        return self.school_class.name if self.school_class else None

    def __repr__(self) -> str:
        return f"<Exam {self.name}>"


class ExamSubject(Base, TimestampMixin):
    __tablename__ = "exam_subjects"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    exam_id: Mapped[int] = mapped_column(ForeignKey("exams.id", ondelete="CASCADE"), nullable=False)
    subject_id: Mapped[int] = mapped_column(ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False)
    total_marks: Mapped[int] = mapped_column(Integer, nullable=False)
    pass_marks: Mapped[int] = mapped_column(Integer, nullable=False)

    exam = relationship("Exam", back_populates="subjects")
    subject = relationship("Subject")
    results = relationship("ExamResult", back_populates="exam_subject", cascade="all, delete-orphan")

    @property
    def subject_name(self) -> str | None:
        return self.subject.name if self.subject else None

    __table_args__ = (UniqueConstraint("exam_id", "subject_id", name="uq_exam_subject"),)

    def __repr__(self) -> str:
        return f"<ExamSubject Exam:{self.exam_id} Subject:{self.subject_id}>"
