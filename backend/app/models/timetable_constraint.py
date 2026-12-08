from sqlalchemy import Boolean, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin


class TimetableConstraint(Base, TimestampMixin):
    """Flexible constraint system for timetable scheduling.

    constraint_type: teacher_max_periods_day, teacher_max_periods_week,
                     teacher_max_consecutive, subject_max_per_day,
                     avoid_same_subject_day, teacher_preferred_period,
                     room_required_type, etc.
    target_type: teacher, subject, room, global
    target_id: the ID of the target entity (or NULL for global)
    value: JSON-encoded value (e.g., "6", "{\"period_ids\": [1,2,3]}", "true")
    priority: hard, soft, optional
    """
    __tablename__ = "timetable_constraints"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    constraint_type: Mapped[str] = mapped_column(String(50), nullable=False)
    target_type: Mapped[str] = mapped_column(String(20), nullable=False, default="global")
    target_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    value: Mapped[str] = mapped_column(Text, default="{}")
    priority: Mapped[str] = mapped_column(String(10), default="soft")  # hard, soft, optional
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False)

    __table_args__ = {"extend_existing": True}

    def __repr__(self) -> str:
        return f"<TimetableConstraint {self.constraint_type} {self.priority}>"
