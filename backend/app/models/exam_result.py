from sqlalchemy import Float, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin


class ExamResult(Base, TimestampMixin):
    __tablename__ = "exam_results"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    exam_subject_id: Mapped[int] = mapped_column(ForeignKey("exam_subjects.id", ondelete="CASCADE"), nullable=False)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), nullable=False)
    marks_obtained: Mapped[float] = mapped_column(Float, nullable=False)
    grade: Mapped[str | None] = mapped_column(String(10), nullable=True)
    remarks: Mapped[str | None] = mapped_column(Text, nullable=True)

    exam_subject = relationship("ExamSubject", back_populates="results")
    student = relationship("Student")

    __table_args__ = (UniqueConstraint("exam_subject_id", "student_id", name="uq_exam_result_student"),)

    def __repr__(self) -> str:
        return f"<ExamResult Student:{self.student_id} Marks:{self.marks_obtained}>"
