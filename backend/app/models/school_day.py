from sqlalchemy import Boolean, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin


class SchoolDay(Base, TimestampMixin):
    __tablename__ = "school_days"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    day_name: Mapped[str] = mapped_column(String(20), nullable=False)  # Monday ...
    order: Mapped[int] = mapped_column(Integer, default=1)
    is_working: Mapped[bool] = mapped_column(Boolean, default=True)

    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False)

    school = relationship("School", back_populates="school_days")

    __table_args__ = (UniqueConstraint("day_name", "school_id", name="uq_school_day_name_school"),)

    def __repr__(self) -> str:
        return f"<SchoolDay {self.day_name}>"