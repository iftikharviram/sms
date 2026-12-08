from datetime import date, datetime

from sqlalchemy import Date, DateTime, Float, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import JSON
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin


class StudentRiskAlert(Base, TimestampMixin):
    """AI-generated attendance / academic risk warning for one student.

    Predictions are *warnings for human review* - never decisions. Every alert
    carries the actual records (``factors``) that produced the score, and staff
    move it through open -> acknowledged / resolved / dismissed.
    """

    __tablename__ = "student_risk_alerts"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    school_id: Mapped[int] = mapped_column(
        ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True
    )
    student_id: Mapped[int] = mapped_column(
        ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True
    )
    section_id: Mapped[int | None] = mapped_column(
        ForeignKey("sections.id", ondelete="SET NULL"), nullable=True, index=True
    )

    risk_level: Mapped[str] = mapped_column(String(10), nullable=False)  # "medium" | "high"
    risk_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    # [{code, label, detail, score, evidence: [{type, label, value, date, detail}]}]
    factors: Mapped[list] = mapped_column(JSON, nullable=False, default=list)

    # Grounded AI narrative (English). Null when AI is unavailable.
    ai_summary: Mapped[str | None] = mapped_column(Text, nullable=True)

    window_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    window_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    last_scan_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    status: Mapped[str] = mapped_column(String(20), nullable=False, default="open")
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    parents_notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    student = relationship("Student", lazy="joined")
    school = relationship("School")

    def __repr__(self) -> str:
        return f"<StudentRiskAlert #{self.id} student:{self.student_id} {self.risk_level} {self.status}>"
