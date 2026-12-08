"""Payroll runs and salary payments (the Accountant Portal's payroll layer).

`employee_salaries` stays the calculation sheet (base + allowances - deductions
- attendance, then finalized). A `PayrollRun` groups one month's sheet through
the approval workflow (draft -> submitted -> approved -> paid), and each
`SalaryPayment` records money actually leaving the cash/bank account and posts
to the ledger.

`salary_payments` is a pre-existing table that no code ever wrote to; it is
re-pointed from the unused `employee_payroll` table onto `employee_salaries`
by a migration in app/main.py.
"""

from datetime import date, datetime

from sqlalchemy import Date, DateTime, Float, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin


class PayrollRun(Base, TimestampMixin):
    """Monthly salary sheet through its approval workflow."""

    __tablename__ = "payroll_runs"
    __table_args__ = (UniqueConstraint("school_id", "month", "year", name="uq_payroll_run_school_period"),)

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True)
    month: Mapped[int] = mapped_column(nullable=False)
    year: Mapped[int] = mapped_column(nullable=False)
    # draft -> submitted -> approved -> paid (or rejected back to draft)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft")
    total_gross: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    total_deductions: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    total_net: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    total_paid: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    prepared_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    approved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    preparer = relationship("User", foreign_keys=[prepared_by])
    approver = relationship("User", foreign_keys=[approved_by])
    payments = relationship("SalaryPayment", back_populates="run")

    def __repr__(self) -> str:
        return f"<PayrollRun {self.id} {self.year}-{self.month:02d} {self.status}>"


class SalaryPayment(Base, TimestampMixin):
    """Money paid to one employee for one salary sheet."""

    __tablename__ = "salary_payments"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True)
    payroll_run_id: Mapped[int | None] = mapped_column(
        ForeignKey("payroll_runs.id", ondelete="SET NULL"), nullable=True, index=True
    )
    salary_id: Mapped[int | None] = mapped_column(
        ForeignKey("employee_salaries.id", ondelete="SET NULL"), nullable=True, index=True
    )
    teacher_id: Mapped[int | None] = mapped_column(
        ForeignKey("teachers.id", ondelete="CASCADE"), nullable=True, index=True
    )
    payment_date: Mapped[date] = mapped_column(Date, nullable=False)
    amount: Mapped[float] = mapped_column(Float, nullable=False)
    # cash | bank | cheque | online | other
    payment_method: Mapped[str] = mapped_column(String(30), nullable=False, default="cash")
    reference: Mapped[str | None] = mapped_column(String(120), nullable=True)
    remarks: Mapped[str | None] = mapped_column(Text, nullable=True)
    # paid | reversed
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="paid")
    paid_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    financial_transaction_id: Mapped[int | None] = mapped_column(
        ForeignKey("financial_transactions.id", ondelete="SET NULL"), nullable=True
    )
    reversed_at: Mapped[date | None] = mapped_column(Date, nullable=True)
    reversed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    reversal_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    run = relationship("PayrollRun", back_populates="payments")
    salary = relationship("EmployeeSalary")
    teacher = relationship("Teacher")
    payer = relationship("User", foreign_keys=[paid_by])

    def __repr__(self) -> str:
        return f"<SalaryPayment {self.id} {self.amount} {self.status}>"
