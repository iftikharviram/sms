from sqlalchemy import Boolean, ForeignKey, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin


class StudentFeeAssignment(Base, TimestampMixin):
    __tablename__ = "student_fee_assignments"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    frequency: Mapped[str] = mapped_column(String(20), nullable=False)  # once, monthly, annual, term
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), nullable=False)
    fee_head_id: Mapped[int] = mapped_column(ForeignKey("fee_heads.id", ondelete="CASCADE"), nullable=False)
    academic_year_id: Mapped[int] = mapped_column(ForeignKey("academic_years.id", ondelete="CASCADE"), nullable=False)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False)

    student = relationship("Student", back_populates="fee_assignments")
    fee_head = relationship("FeeHead", back_populates="assignments")
    academic_year = relationship("AcademicYear")

    __table_args__ = (
        UniqueConstraint("student_id", "fee_head_id", "academic_year_id", name="uq_student_fee_assignment"),
    )

    def __repr__(self) -> str:
        return f"<StudentFeeAssignment Student:{self.student_id} {self.fee_head_id}: {self.amount}>"
