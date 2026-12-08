from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin


class StudentPromotion(Base, TimestampMixin):
    """Audit record of a student's academic-year closing decision.

    One row per (student, destination academic year): the previous placement,
    the destination placement, the decision taken, whether it overrode the
    system suggestion, and who confirmed it. Rows are never edited by the
    promotion run itself, so the history stays intact.
    """

    __tablename__ = "student_promotions"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    school_id: Mapped[int] = mapped_column(
        ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True
    )
    student_id: Mapped[int] = mapped_column(
        ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True
    )
    from_academic_year_id: Mapped[int] = mapped_column(
        ForeignKey("academic_years.id", ondelete="CASCADE"), nullable=False, index=True
    )
    to_academic_year_id: Mapped[int] = mapped_column(
        ForeignKey("academic_years.id", ondelete="CASCADE"), nullable=False, index=True
    )

    from_class_id: Mapped[int | None] = mapped_column(
        ForeignKey("classes.id", ondelete="SET NULL"), nullable=True
    )
    from_section_id: Mapped[int | None] = mapped_column(
        ForeignKey("sections.id", ondelete="SET NULL"), nullable=True
    )
    to_class_id: Mapped[int | None] = mapped_column(
        ForeignKey("classes.id", ondelete="SET NULL"), nullable=True
    )
    to_section_id: Mapped[int | None] = mapped_column(
        ForeignKey("sections.id", ondelete="SET NULL"), nullable=True
    )

    # promoted | repeated | graduated | withdrawn
    decision: Mapped[str] = mapped_column(String(20), nullable=False)
    suggested_decision: Mapped[str | None] = mapped_column(String(20), nullable=True)
    is_overridden: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    remarks: Mapped[str | None] = mapped_column(Text, nullable=True)

    from_enrollment_id: Mapped[int | None] = mapped_column(
        ForeignKey("student_enrollments.id", ondelete="SET NULL"), nullable=True
    )
    to_enrollment_id: Mapped[int | None] = mapped_column(
        ForeignKey("student_enrollments.id", ondelete="SET NULL"), nullable=True
    )

    # Snapshot of the result the decision was based on (null when no final
    # result existed for the student).
    average_percentage: Mapped[float | None] = mapped_column(Float, nullable=True)
    pass_status: Mapped[str | None] = mapped_column(String(20), nullable=True)

    promoted_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    processed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    student = relationship("Student", back_populates="promotions", lazy="joined")
    promoted_by_user = relationship("User")
    from_class = relationship("SchoolClass", foreign_keys=[from_class_id])
    to_class = relationship("SchoolClass", foreign_keys=[to_class_id])
    from_enrollment = relationship("StudentEnrollment", foreign_keys=[from_enrollment_id])
    to_enrollment = relationship("StudentEnrollment", foreign_keys=[to_enrollment_id])

    __table_args__ = (
        UniqueConstraint(
            "student_id", "to_academic_year_id", name="uq_student_promotion_target_year"
        ),
    )

    @property
    def decision_label(self) -> str:
        return self.decision.replace("_", " ").title()

    def __repr__(self) -> str:
        return f"<StudentPromotion student:{self.student_id} {self.decision}>"


class PromotionRequest(Base, TimestampMixin):
    """A promotion batch submitted for Principal/School-Admin approval.

    The Registrar prepares the exact confirm payload (after checking the
    preview) but cannot apply it: the approver replays it through
    `confirm_promotion`, so nothing is promoted without a second pair of
    eyes.
    """

    __tablename__ = "promotion_requests"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    school_id: Mapped[int] = mapped_column(
        ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True
    )
    from_academic_year_id: Mapped[int | None] = mapped_column(
        ForeignKey("academic_years.id", ondelete="SET NULL"), nullable=True
    )
    to_academic_year_id: Mapped[int | None] = mapped_column(
        ForeignKey("academic_years.id", ondelete="SET NULL"), nullable=True
    )
    # The PromotionConfirmRequest body, replayed verbatim on approval.
    payload: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    # pending | approved | rejected
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending", index=True)
    requested_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    decided_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decision_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    result: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    requested_by_user = relationship("User", foreign_keys=[requested_by])
    decided_by_user = relationship("User", foreign_keys=[decided_by])

    def __repr__(self) -> str:
        return f"<PromotionRequest {self.id} ({self.status})>"
