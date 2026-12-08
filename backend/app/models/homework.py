from datetime import date

from sqlalchemy import Date, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin


class Homework(Base, TimestampMixin):
    __tablename__ = "homeworks"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    assigned_date: Mapped[date] = mapped_column(Date, nullable=False, default=date.today)
    due_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="active")

    academic_year_id: Mapped[int] = mapped_column(ForeignKey("academic_years.id", ondelete="CASCADE"), nullable=False)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False)
    teacher_id: Mapped[int] = mapped_column(ForeignKey("teachers.id", ondelete="CASCADE"), nullable=False)
    class_id: Mapped[int] = mapped_column(ForeignKey("classes.id", ondelete="CASCADE"), nullable=False)
    section_id: Mapped[int] = mapped_column(ForeignKey("sections.id", ondelete="CASCADE"), nullable=False)
    subject_id: Mapped[int] = mapped_column(ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False)
    # Set only when this homework was published by ticking a lesson plan. The
    # partial unique index on (lesson_plan_id, section_id) is what makes that
    # publish idempotent: ticking twice cannot hand a student two copies.
    # ON DELETE SET NULL keeps the homework if the plan row ever goes away.
    lesson_plan_id: Mapped[int | None] = mapped_column(
        ForeignKey("lesson_plans.id", ondelete="SET NULL"), nullable=True, index=True
    )

    academic_year = relationship("AcademicYear")
    school = relationship("School")
    teacher = relationship("Teacher")
    school_class = relationship("SchoolClass")
    section = relationship("Section")
    subject = relationship("Subject")
    lesson_plan = relationship("LessonPlan")
    attachments = relationship(
        "HomeworkAttachment", back_populates="homework",
        cascade="all, delete-orphan", order_by="HomeworkAttachment.id",
    )
    submissions = relationship(
        "HomeworkSubmission", back_populates="homework",
        cascade="all, delete-orphan", order_by="HomeworkSubmission.id",
    )

    def __repr__(self) -> str:
        return f"<Homework {self.title}>"