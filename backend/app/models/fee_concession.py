from sqlalchemy import Boolean, ForeignKey, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin


class FeeConcession(Base, TimestampMixin):
    __tablename__ = "fee_concessions"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    concession_type: Mapped[str] = mapped_column(String(10), nullable=False)  # percent / fixed
    value: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    # none | pending | approved | rejected - large concessions are held
    # inactive until a principal/admin approves them (Accountant Portal).
    approval_status: Mapped[str] = mapped_column(String(20), nullable=False, default="none")

    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), nullable=False)
    fee_head_id: Mapped[int | None] = mapped_column(ForeignKey("fee_heads.id", ondelete="CASCADE"), nullable=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False)

    student = relationship("Student", back_populates="fee_concessions")
    fee_head = relationship("FeeHead", back_populates="concessions")

    def __repr__(self) -> str:
        return f"<FeeConcession Student:{self.student_id} {self.concession_type}:{self.value}>"
