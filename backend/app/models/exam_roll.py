"""Examination preparation: roll numbers, date-sheet rules and holidays.

Three tables the Examination Controller's preparation desk owns:

``exam_roll_numbers``
    One row per student per examination. Roll numbers are issued **per
    examination** (Option B): a monthly test and the annual exam get their own
    sequences, so admitting or withdrawing a student mid-year never renumbers a
    paper that has already been printed. The permanent identity stays on
    ``students.roll_number`` / ``students.admission_number``.

    Every row carries a *snapshot* of the student's examination identity
    (name, father, class, section) taken at registration time, so a slip
    printed for last year's exam still reads correctly after the student is
    promoted into another section.

``exam_datesheet_rules``
    The controller's scheduling policy for one exam: which weekdays may hold a
    paper, the daily sessions, how many papers may share a day, the minimum
    gap between papers and which subjects need extra breathing room. The
    generator reads this; it never guesses.

``school_holidays``
    Named closures the generator must not schedule into. School-wide, so the
    same list serves every exam in the year.
"""

from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSON
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin


class ExamRollNumber(Base, TimestampMixin):
    """One student's roll number in one examination, with an identity snapshot."""

    __tablename__ = "exam_roll_numbers"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False)
    exam_id: Mapped[int] = mapped_column(ForeignKey("exams.id", ondelete="CASCADE"), nullable=False)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), nullable=False)

    # Issued for THIS exam only - regenerated freely, never renumbered by a
    # later admission or withdrawal (see the module docstring).
    roll_number: Mapped[str] = mapped_column(String(40), nullable=False)

    # ---- snapshot of the student at registration time --------------------- #
    student_name: Mapped[str] = mapped_column(String(201), nullable=False)
    father_name: Mapped[str | None] = mapped_column(String(201), nullable=True)
    admission_number: Mapped[str | None] = mapped_column(String(100), nullable=True)
    student_no: Mapped[str | None] = mapped_column(String(30), nullable=True)
    class_id: Mapped[int | None] = mapped_column(ForeignKey("classes.id", ondelete="SET NULL"), nullable=True)
    section_id: Mapped[int | None] = mapped_column(ForeignKey("sections.id", ondelete="SET NULL"), nullable=True)
    class_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    section_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    photo: Mapped[str | None] = mapped_column(String(500), nullable=True)

    assigned_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    assigned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    exam = relationship("Exam", back_populates="roll_numbers")
    student = relationship("Student")

    __table_args__ = (
        # Two students can never share a roll in the same examination.
        UniqueConstraint("exam_id", "roll_number", name="uq_exam_roll_number"),
        # ... and a student is registered for an exam exactly once.
        UniqueConstraint("exam_id", "student_id", name="uq_exam_roll_student"),
    )

    def __repr__(self) -> str:
        return f"<ExamRollNumber Exam:{self.exam_id} Roll {self.roll_number}>"


class ExamDateSheetRule(Base, TimestampMixin):
    """The scheduling policy the date-sheet generator obeys for one exam."""

    __tablename__ = "exam_datesheet_rules"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False)
    exam_id: Mapped[int] = mapped_column(ForeignKey("exams.id", ondelete="CASCADE"), nullable=False)

    # Weekdays that may hold a paper, 0=Monday .. 6=Sunday. Defaults to the
    # school's own working days (school_days) when first read.
    exam_days: Mapped[list | None] = mapped_column(JSON, nullable=True)

    # [{"label": "Morning", "start": "09:00", "end": "11:00"}, ...]
    sessions: Mapped[list | None] = mapped_column(JSON, nullable=True)

    # How many papers may be sat on a single date (<= len(sessions)).
    papers_per_day: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    # Minimum calendar days between papers held on *different* dates. Same-day
    # papers are governed by papers_per_day instead.
    gap_days: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    # Subjects the controller marks as difficult: the gap around them is
    # raised to hard_gap_days so no one sits two hard papers back to back.
    hard_subject_ids: Mapped[list | None] = mapped_column(JSON, nullable=True)
    hard_gap_days: Mapped[int] = mapped_column(Integer, nullable=False, default=2)

    # Exam-specific closures (ISO date strings) on top of school_holidays.
    blackout_dates: Mapped[list | None] = mapped_column(JSON, nullable=True)
    skip_holidays: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    # Stamped onto every row the generator writes, so the sheet is printable
    # without the controller retyping the hall for each paper.
    venue: Mapped[str | None] = mapped_column(String(120), nullable=True)

    exam = relationship("Exam")

    __table_args__ = (UniqueConstraint("exam_id", name="uq_exam_datesheet_rule"),)

    def __repr__(self) -> str:
        return f"<ExamDateSheetRule Exam:{self.exam_id}>"


class SchoolHoliday(Base, TimestampMixin):
    """A named closure the date-sheet generator must not schedule into."""

    __tablename__ = "school_holidays"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False)
    holiday_date: Mapped[date] = mapped_column(Date, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    __table_args__ = (UniqueConstraint("holiday_date", "school_id", name="uq_school_holiday_date"),)

    def __repr__(self) -> str:
        return f"<SchoolHoliday {self.holiday_date} {self.name}>"
