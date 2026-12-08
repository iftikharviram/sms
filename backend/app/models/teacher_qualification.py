from sqlalchemy import ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin


class TeacherQualification(Base, TimestampMixin):
    __tablename__ = "teacher_qualifications"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    teacher_id: Mapped[int] = mapped_column(ForeignKey("teachers.id", ondelete="CASCADE"), nullable=False)
    degree: Mapped[str] = mapped_column(String(100), nullable=False)
    institution: Mapped[str] = mapped_column(String(255), nullable=False)
    year_completed: Mapped[int | None] = mapped_column(Integer, nullable=True)
    grade: Mapped[str | None] = mapped_column(String(20), nullable=True)

    teacher = relationship("Teacher", back_populates="qualifications")

    def __repr__(self) -> str:
        return f"<TeacherQualification {self.degree}>"
