from sqlalchemy import Boolean, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin


class FeeHead(Base, TimestampMixin):
    __tablename__ = "fee_heads"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_recurring: Mapped[bool] = mapped_column(Boolean, default=False)
    is_optional: Mapped[bool] = mapped_column(Boolean, default=False)

    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False)

    school = relationship("School", back_populates="fee_heads")
    structures = relationship("FeeStructure", back_populates="fee_head", cascade="all, delete-orphan")
    assignments = relationship("StudentFeeAssignment", back_populates="fee_head", cascade="all, delete-orphan")
    concessions = relationship("FeeConcession", back_populates="fee_head", cascade="all, delete-orphan")

    __table_args__ = (UniqueConstraint("name", "school_id", name="uq_fee_head_name_school"),)

    def __repr__(self) -> str:
        return f"<FeeHead {self.name}>"
