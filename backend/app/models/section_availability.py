from sqlalchemy import Boolean, ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin


class SectionAvailability(Base, TimestampMixin):
    __tablename__ = "section_availability"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    section_id: Mapped[int] = mapped_column(ForeignKey("sections.id", ondelete="CASCADE"), nullable=False)
    day_id: Mapped[int] = mapped_column(ForeignKey("school_days.id", ondelete="CASCADE"), nullable=False)
    period_id: Mapped[int] = mapped_column(ForeignKey("periods.id", ondelete="CASCADE"), nullable=False)
    is_available: Mapped[bool] = mapped_column(Boolean, default=True)

    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False)

    section = relationship("Section")
    day = relationship("SchoolDay")
    period = relationship("Period")

    __table_args__ = (
        UniqueConstraint("section_id", "day_id", "period_id", "school_id", name="uq_section_availability_slot"),
    )

    def __repr__(self) -> str:
        return f"<SectionAvailability S:{self.section_id} D:{self.day_id} P:{self.period_id}>"
