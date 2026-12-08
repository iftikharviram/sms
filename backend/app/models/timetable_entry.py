from sqlalchemy import Boolean, ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin


class TimetableEntry(Base, TimestampMixin):
    __tablename__ = "timetable_entries"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    is_fixed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")

    academic_year_id: Mapped[int] = mapped_column(
        ForeignKey("academic_years.id", ondelete="CASCADE"), nullable=False
    )
    class_id: Mapped[int] = mapped_column(ForeignKey("classes.id", ondelete="CASCADE"), nullable=False)
    section_id: Mapped[int] = mapped_column(ForeignKey("sections.id", ondelete="CASCADE"), nullable=False)
    day_id: Mapped[int] = mapped_column(ForeignKey("school_days.id", ondelete="CASCADE"), nullable=False)
    period_id: Mapped[int] = mapped_column(ForeignKey("periods.id", ondelete="CASCADE"), nullable=False)
    subject_id: Mapped[int] = mapped_column(ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False)
    teacher_id: Mapped[int] = mapped_column(ForeignKey("teachers.id", ondelete="CASCADE"), nullable=False)
    room_id: Mapped[int] = mapped_column(ForeignKey("rooms.id", ondelete="CASCADE"), nullable=False)
    version_id: Mapped[int | None] = mapped_column(ForeignKey("timetable_versions.id", ondelete="SET NULL"), nullable=True)

    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False)

    academic_year = relationship("AcademicYear")
    school_class = relationship("SchoolClass")
    section = relationship("Section")
    day = relationship("SchoolDay")
    period = relationship("Period")
    subject = relationship("Subject")
    teacher = relationship("Teacher")
    room = relationship("Room")
    school = relationship("School")
    version = relationship("TimetableVersion")

    __table_args__ = (
        UniqueConstraint("academic_year_id", "version_id", "section_id", "day_id", "period_id", name="uq_timetable_section_slot"),
        UniqueConstraint("academic_year_id", "version_id", "teacher_id", "day_id", "period_id", name="uq_timetable_teacher_slot"),
        UniqueConstraint("academic_year_id", "version_id", "room_id", "day_id", "period_id", name="uq_timetable_room_slot"),
    )

    def __repr__(self) -> str:
        return f"<TimetableEntry s:{self.section_id} d:{self.day_id} p:{self.period_id}>"