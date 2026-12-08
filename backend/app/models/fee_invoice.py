from datetime import date

from sqlalchemy import Date, Float, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin


class FeeInvoice(Base, TimestampMixin):
    __tablename__ = "fee_invoices"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    invoice_number: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    base_amount: Mapped[float] = mapped_column(Float, default=0.0)  # original fee before concessions
    discount_amount: Mapped[float] = mapped_column(Float, default=0.0)  # sibling/student concession
    amount: Mapped[float] = mapped_column(Float, nullable=False)  # net amount = base - discount
    paid_amount: Mapped[float] = mapped_column(Float, default=0.0)
    due_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    fine_amount: Mapped[float] = mapped_column(Float, default=0.0)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), nullable=False)
    fee_type_id: Mapped[int | None] = mapped_column(ForeignKey("fee_types.id", ondelete="CASCADE"), nullable=True)
    fee_head_id: Mapped[int | None] = mapped_column(ForeignKey("fee_heads.id", ondelete="CASCADE"), nullable=True)
    period: Mapped[str | None] = mapped_column(String(20), nullable=True)  # 2026-08 (monthly) / year (annual) / once
    academic_year_id: Mapped[int] = mapped_column(ForeignKey("academic_years.id", ondelete="CASCADE"), nullable=False)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False)

    student = relationship("Student")
    fee_type = relationship("FeeType", back_populates="invoices")
    fee_head = relationship("FeeHead")
    academic_year = relationship("AcademicYear")
    payments = relationship("FeePayment", back_populates="invoice", cascade="all, delete-orphan")

    def __repr__(self) -> str:
        return f"<FeeInvoice {self.invoice_number}>"
