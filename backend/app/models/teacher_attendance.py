from datetime import date

from sqlalchemy import Date, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin


class TeacherAttendance(Base, TimestampMixin):
    __tablename__ = "teacher_attendance"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    teacher_id: Mapped[int] = mapped_column(ForeignKey("teachers.id", ondelete="CASCADE"), nullable=False)
    date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    remarks: Mapped[str | None] = mapped_column(Text, nullable=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False)

    teacher = relationship("Teacher")

    __table_args__ = (UniqueConstraint("teacher_id", "date", name="uq_teacher_attendance_date"),)

    def __repr__(self) -> str:
        return f"<TeacherAttendance Teacher:{self.teacher_id} {self.date} {self.status}>"
