from datetime import date

from sqlalchemy import Date, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin


class LessonPlan(Base, TimestampMixin):
    """One planned lesson: which chapter/topic the teacher will teach, when,
    and whether it was actually covered - so the syllabus can be tracked.

    Teachers keep their own plans; the principal/academic coordinator reads
    them school-wide through the same endpoint (admin sees every teacher).
    """

    __tablename__ = "lesson_plans"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True)
    academic_year_id: Mapped[int] = mapped_column(ForeignKey("academic_years.id", ondelete="CASCADE"), nullable=False)
    teacher_id: Mapped[int] = mapped_column(ForeignKey("teachers.id", ondelete="CASCADE"), nullable=False, index=True)
    # Sequence number inside this class/section/subject for the year - "Lesson 3".
    # Nullable so the API can auto-assign max+1 when the teacher leaves it blank.
    lesson_no: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # What the students should do once this lesson is covered, e.g. "Questions 1-5".
    # Publishing it is what turns a ticked checkbox into homework on the portal.
    planned_homework: Mapped[str | None] = mapped_column(Text, nullable=True)

    class_id: Mapped[int] = mapped_column(ForeignKey("classes.id", ondelete="CASCADE"), nullable=False)
    section_id: Mapped[int | None] = mapped_column(ForeignKey("sections.id", ondelete="CASCADE"), nullable=True)
    subject_id: Mapped[int] = mapped_column(ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False)

    chapter: Mapped[str] = mapped_column(String(150), nullable=False)
    topic: Mapped[str | None] = mapped_column(String(200), nullable=True)
    learning_objectives: Mapped[str | None] = mapped_column(Text, nullable=True)
    planned_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="planned")  # planned | completed
    completed_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    school = relationship("School")
    academic_year = relationship("AcademicYear")
    teacher = relationship("Teacher")
    school_class = relationship("SchoolClass")
    section = relationship("Section")
    subject = relationship("Subject")

    def __repr__(self) -> str:
        return f"<LessonPlan {self.chapter} ({self.status})>"
