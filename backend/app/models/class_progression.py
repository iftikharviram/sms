from sqlalchemy import ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin


class ClassProgression(Base, TimestampMixin):
    """Configured class mapping between two academic years.

    Class 5 (2025-2026) -> Class 6 (2026-2027). A NULL ``to_class_id`` means
    the source class is the last one the school offers, so its students are
    suggested as Graduated.
    """

    __tablename__ = "class_progressions"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    school_id: Mapped[int] = mapped_column(
        ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True
    )
    from_academic_year_id: Mapped[int] = mapped_column(
        ForeignKey("academic_years.id", ondelete="CASCADE"), nullable=False, index=True
    )
    to_academic_year_id: Mapped[int] = mapped_column(
        ForeignKey("academic_years.id", ondelete="CASCADE"), nullable=False, index=True
    )
    from_class_id: Mapped[int] = mapped_column(
        ForeignKey("classes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    to_class_id: Mapped[int | None] = mapped_column(
        ForeignKey("classes.id", ondelete="SET NULL"), nullable=True
    )

    from_class = relationship("SchoolClass", foreign_keys=[from_class_id])
    to_class = relationship("SchoolClass", foreign_keys=[to_class_id])
    from_academic_year = relationship("AcademicYear", foreign_keys=[from_academic_year_id])
    to_academic_year = relationship("AcademicYear", foreign_keys=[to_academic_year_id])

    __table_args__ = (
        UniqueConstraint("from_class_id", name="uq_class_progression_from_class"),
    )

    def __repr__(self) -> str:
        return f"<ClassProgression {self.from_class_id}->{self.to_class_id}>"
