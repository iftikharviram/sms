from sqlalchemy import ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin


class TeacherSubjectAssignment(Base, TimestampMixin):
    """Teaching assignment: which teacher teaches which subject to which class/section.

    periods_per_week: overrides Subject.weekly_periods for this assignment (null = use subject default)
    preferred_room_id: soft preference for the scheduling engine
    required_room_type: hard requirement (e.g. lab, library, hall) — room must match
    """
    __tablename__ = "teacher_subject_assignments"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    teacher_id: Mapped[int] = mapped_column(ForeignKey("teachers.id", ondelete="CASCADE"), nullable=False)
    subject_id: Mapped[int] = mapped_column(ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False)
    class_id: Mapped[int | None] = mapped_column(ForeignKey("classes.id", ondelete="CASCADE"), nullable=True)
    section_id: Mapped[int | None] = mapped_column(ForeignKey("sections.id", ondelete="CASCADE"), nullable=True)
    periods_per_week: Mapped[int | None] = mapped_column(Integer, nullable=True)
    preferred_room_id: Mapped[int | None] = mapped_column(ForeignKey("rooms.id", ondelete="SET NULL"), nullable=True)
    required_room_type: Mapped[str | None] = mapped_column(String(30), nullable=True)

    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False)

    teacher = relationship("Teacher")
    subject = relationship("Subject")
    school_class = relationship("SchoolClass")
    section = relationship("Section")
    preferred_room = relationship("Room")

    def __repr__(self) -> str:
        return f"<TeacherSubjectAssignment T:{self.teacher_id} S:{self.subject_id}>"