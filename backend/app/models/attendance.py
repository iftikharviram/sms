from datetime import date

from sqlalchemy import Date, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin


class Attendance(Base, TimestampMixin):
    __tablename__ = "attendance"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    section_id: Mapped[int] = mapped_column(ForeignKey("sections.id", ondelete="CASCADE"), nullable=False)
    academic_year_id: Mapped[int] = mapped_column(ForeignKey("academic_years.id", ondelete="CASCADE"), nullable=False)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    section = relationship("Section")
    academic_year = relationship("AcademicYear")
    details = relationship("AttendanceDetail", back_populates="attendance", cascade="all, delete-orphan")

    def __repr__(self) -> str:
        return f"<Attendance {self.date} Section:{self.section_id}>"


class AttendanceDetail(Base, TimestampMixin):
    __tablename__ = "attendance_details"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    attendance_id: Mapped[int] = mapped_column(ForeignKey("attendance.id", ondelete="CASCADE"), nullable=False)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    remarks: Mapped[str | None] = mapped_column(Text, nullable=True)
    marked_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    attendance = relationship("Attendance", back_populates="details")
    student = relationship("Student")

    __table_args__ = (UniqueConstraint("attendance_id", "student_id", name="uq_attendance_detail_student"),)

    def __repr__(self) -> str:
        return f"<AttendanceDetail Student:{self.student_id} {self.status}>"
