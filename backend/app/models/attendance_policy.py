from sqlalchemy import Boolean, ForeignKey, Integer, Numeric
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin


class AttendancePolicy(Base, TimestampMixin):
    """Configurable attendance rules for the school (fines, absence limits)."""

    __tablename__ = "attendance_policies"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    name: Mapped[str] = mapped_column(nullable=False)
    unauthorized_absence_fine: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    late_fine: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    max_absences: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    warning_after_days: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False)
    academic_year_id: Mapped[int | None] = mapped_column(ForeignKey("academic_years.id", ondelete="CASCADE"), nullable=True)

    school = relationship("School")
    academic_year = relationship("AcademicYear")

    def __repr__(self) -> str:
        return f"<AttendancePolicy {self.id} {self.name}>"