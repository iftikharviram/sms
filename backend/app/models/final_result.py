from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSON
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin


class FinalResult(Base, TimestampMixin):
    """Cross-exam final result for one student (average of selected exams).

    A school admin ticks any number of earlier published exams of a class;
    every active student of that class gets one row with the average of those
    exams, a class position, a section rank and a pass/fail decision. One
    calculation per (school, class) replaces the previous one.
    """

    __tablename__ = "final_results"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    school_id: Mapped[int] = mapped_column(
        ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True
    )
    class_id: Mapped[int] = mapped_column(
        ForeignKey("classes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    section_id: Mapped[int | None] = mapped_column(
        ForeignKey("sections.id", ondelete="SET NULL"), nullable=True, index=True
    )
    student_id: Mapped[int] = mapped_column(
        ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True
    )

    # The exam selection this row was computed from ([exam_id, ...]).
    exam_ids: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    exams_included: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    average_percentage: Mapped[float] = mapped_column(Float, nullable=False)
    grade: Mapped[str | None] = mapped_column(String(10), nullable=True)
    grade_point: Mapped[float | None] = mapped_column(Float, nullable=True)

    position: Mapped[int | None] = mapped_column(Integer, nullable=True)  # class-wise rank
    section_rank: Mapped[int | None] = mapped_column(Integer, nullable=True)  # section-wise rank

    pass_status: Mapped[str] = mapped_column(String(20), nullable=False, default="fail")
    pass_threshold: Mapped[float] = mapped_column(Float, nullable=False, default=33.0)
    calculated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    student = relationship("Student", lazy="joined")

    __table_args__ = (
        UniqueConstraint("school_id", "class_id", "student_id", name="uq_final_result_school_class_student"),
    )

    def __repr__(self) -> str:
        return f"<FinalResult student:{self.student_id} class:{self.class_id} avg:{self.average_percentage}%>"
