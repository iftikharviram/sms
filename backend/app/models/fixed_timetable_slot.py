from sqlalchemy import ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin


class FixedTimetableSlot(Base, TimestampMixin):
    """Pre-generation lock on a lesson slot.

    status:
    - fixed:    must occupy this day/period (hard lock for the generator)
    - preferred: strong soft preference for this day/period
    (flexible = no row; unavailable = Teacher/Room/SectionAvailability)
    room_id null → auto-pick room; set → fixed room for this lock.
    """

    __tablename__ = "fixed_timetable_slots"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    academic_year_id: Mapped[int] = mapped_column(
        ForeignKey("academic_years.id", ondelete="CASCADE"), nullable=False
    )
    section_id: Mapped[int] = mapped_column(ForeignKey("sections.id", ondelete="CASCADE"), nullable=False)
    subject_id: Mapped[int] = mapped_column(ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False)
    teacher_id: Mapped[int] = mapped_column(ForeignKey("teachers.id", ondelete="CASCADE"), nullable=False)
    day_id: Mapped[int] = mapped_column(ForeignKey("school_days.id", ondelete="CASCADE"), nullable=False)
    period_id: Mapped[int] = mapped_column(ForeignKey("periods.id", ondelete="CASCADE"), nullable=False)
    room_id: Mapped[int | None] = mapped_column(ForeignKey("rooms.id", ondelete="SET NULL"), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="fixed")

    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False)

    academic_year = relationship("AcademicYear")
    section = relationship("Section")
    subject = relationship("Subject")
    teacher = relationship("Teacher")
    day = relationship("SchoolDay")
    period = relationship("Period")
    room = relationship("Room")
    school = relationship("School")

    __table_args__ = (
        UniqueConstraint(
            "school_id", "academic_year_id", "section_id", "day_id", "period_id",
            name="uq_fixed_section_slot",
        ),
    )

    def __repr__(self) -> str:
        return f"<FixedTimetableSlot s:{self.section_id} d:{self.day_id} p:{self.period_id} {self.status}>"
