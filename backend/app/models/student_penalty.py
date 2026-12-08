from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin


class StudentPenalty(Base, TimestampMixin):
    """A disciplinary/financial penalty. Kept separate from attendance and fees."""

    __tablename__ = "student_penalties"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True)
    attendance_id: Mapped[int | None] = mapped_column(ForeignKey("attendance.id", ondelete="SET NULL"), nullable=True)
    leave_application_id: Mapped[int | None] = mapped_column(ForeignKey("leave_applications.id", ondelete="SET NULL"), nullable=True)

    penalty_type: Mapped[str] = mapped_column(String(30), nullable=False)  # unauthorized_absence / late / other
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="unpaid", index=True)  # unpaid / paid / waived
    # Stamped when the fine is collected; Income & Expenses counts it on this date.
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False)

    student = relationship("Student")
    attendance = relationship("Attendance")
    leave_application = relationship("LeaveApplication")
    creator = relationship("User", foreign_keys=[created_by])

    def __repr__(self) -> str:
        return f"<StudentPenalty {self.id} Student:{self.student_id} {self.penalty_type} {self.amount} {self.status}>"