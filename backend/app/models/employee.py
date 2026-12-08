from datetime import date, datetime

from sqlalchemy import Date, DateTime, ForeignKey, String, Text, Float, Integer, Boolean, JSON, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin


class EmployeeSalaryPolicy(Base, TimestampMixin):
    """Per-school configurable salary policy with allowances, deductions, and increment settings."""
    __tablename__ = "employee_salary_policies"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, unique=True)

    # Leave policy
    allowed_leaves: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    lates_per_leave: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    working_days_per_month: Mapped[int] = mapped_column(Integer, nullable=False, default=26)

    # Annual increment
    annual_increment_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    annual_increment_percentage: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    increment_effective_month: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    increment_effective_day: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    # Allowances (JSON array of {name, type: "fixed"|"percentage", amount?, percentage?})
    allowances: Mapped[list | None] = mapped_column(JSON, nullable=True, default=list)

    # Deductions (JSON array of {name, type: "fixed"|"percentage", amount?, percentage?})
    deductions: Mapped[list | None] = mapped_column(JSON, nullable=True, default=list)

    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    school = relationship("School")

    def __repr__(self) -> str:
        return f"<EmployeeSalaryPolicy School:{self.school_id}>"


class EmployeeLeave(Base, TimestampMixin):
    """Employee (teacher/staff) leave application."""
    __tablename__ = "employee_leaves"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    teacher_id: Mapped[int] = mapped_column(ForeignKey("teachers.id", ondelete="CASCADE"), nullable=False, index=True)
    from_date: Mapped[date] = mapped_column(Date, nullable=False)
    to_date: Mapped[date] = mapped_column(Date, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending", index=True)
    applied_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    reviewed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_remarks: Mapped[str | None] = mapped_column(Text, nullable=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False)

    teacher = relationship("Teacher")
    reviewer = relationship("User", foreign_keys=[reviewed_by])

    __table_args__ = (UniqueConstraint("teacher_id", "from_date", name="uq_employee_leave_date"),)

    def __repr__(self) -> str:
        return f"<EmployeeLeave Teacher:{self.teacher_id} {self.from_date}->{self.to_date} {self.status}>"


class EmployeeSalary(Base, TimestampMixin):
    """Monthly salary record with full breakdown."""
    __tablename__ = "employee_salaries"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    teacher_id: Mapped[int] = mapped_column(ForeignKey("teachers.id", ondelete="CASCADE"), nullable=False, index=True)
    month: Mapped[int] = mapped_column(Integer, nullable=False)
    year: Mapped[int] = mapped_column(Integer, nullable=False)

    # Base
    base_salary: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)

    # Allowances breakdown (JSON array of {name, amount})
    allowances: Mapped[list | None] = mapped_column(JSON, nullable=True, default=list)
    total_allowances: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)

    # Gross = base + allowances
    gross_salary: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)

    # Deductions breakdown (JSON array of {name, amount})
    deductions: Mapped[list | None] = mapped_column(JSON, nullable=True, default=list)
    total_deductions: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)

    # Attendance
    total_working_days: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    present_days: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    absent_days: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    late_days: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    leaves_taken: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    leaves_allowed: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    attendance_deducted_days: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    attendance_deduction: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)

    # Annual increment applied this month
    increment_applied: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)

    # Net = gross - deductions - attendance_deduction
    net_salary: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)

    is_finalized: Mapped[bool] = mapped_column(Boolean, default=False)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False)

    teacher = relationship("Teacher")

    __table_args__ = (UniqueConstraint("teacher_id", "month", "year", name="uq_employee_salary_month"),)

    def __repr__(self) -> str:
        return f"<EmployeeSalary Teacher:{self.teacher_id} {self.month}/{self.year}>"
