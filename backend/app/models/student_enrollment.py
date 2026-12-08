from sqlalchemy import ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin


class StudentEnrollment(Base, TimestampMixin):
    """One academic-year placement of a student (class + section).

    Promotions never overwrite a previous placement: they close this row and
    open a new one for the next academic year, so attendance, exam results,
    fee invoices and reports keep pointing at the placement they were made
    under.
    """

    __tablename__ = "student_enrollments"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    school_id: Mapped[int] = mapped_column(
        ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True
    )
    student_id: Mapped[int] = mapped_column(
        ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True
    )
    academic_year_id: Mapped[int] = mapped_column(
        ForeignKey("academic_years.id", ondelete="CASCADE"), nullable=False, index=True
    )
    class_id: Mapped[int | None] = mapped_column(
        ForeignKey("classes.id", ondelete="SET NULL"), nullable=True
    )
    section_id: Mapped[int | None] = mapped_column(
        ForeignKey("sections.id", ondelete="SET NULL"), nullable=True
    )
    roll_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # active | completed | graduated | withdrawn
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active")

    student = relationship("Student", back_populates="enrollments")
    academic_year = relationship("AcademicYear")
    school_class = relationship("SchoolClass")
    section = relationship("Section")

    __table_args__ = (
        UniqueConstraint("student_id", "academic_year_id", name="uq_student_academic_year"),
    )

    @property
    def class_name(self) -> str | None:
        return self.school_class.name if self.school_class else None

    @property
    def section_name(self) -> str | None:
        return self.section.name if self.section else None

    @property
    def academic_year_name(self) -> str | None:
        return self.academic_year.name if self.academic_year else None

    def __repr__(self) -> str:
        return f"<StudentEnrollment student:{self.student_id} year:{self.academic_year_id}>"
