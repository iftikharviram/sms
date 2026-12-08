from sqlalchemy import Boolean, ForeignKey, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin


class FeeStructure(Base, TimestampMixin):
    __tablename__ = "fee_structures"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    frequency: Mapped[str] = mapped_column(String(20), nullable=False)  # once, monthly, annual, term
    is_optional: Mapped[bool] = mapped_column(Boolean, default=False)

    fee_group_id: Mapped[int] = mapped_column(ForeignKey("fee_groups.id", ondelete="CASCADE"), nullable=False)
    fee_head_id: Mapped[int] = mapped_column(ForeignKey("fee_heads.id", ondelete="CASCADE"), nullable=False)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False)

    fee_group = relationship("FeeGroup", back_populates="structures")
    fee_head = relationship("FeeHead", back_populates="structures")

    __table_args__ = (
        UniqueConstraint("fee_group_id", "fee_head_id", name="uq_fee_structure_group_head"),
    )

    def __repr__(self) -> str:
        return f"<FeeStructure {self.fee_group_id}-{self.fee_head_id}: {self.amount}>"
