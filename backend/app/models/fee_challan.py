from datetime import date, datetime

from sqlalchemy import Date, DateTime, Float, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin


class FeeChallan(Base, TimestampMixin):
    """A 3-copy fee voucher (bank/student/school) carrying a unique 15-digit PSID.

    One challan covers ALL of a student's invoices for a single billing month,
    which is what makes the PSID formula (campus+year+month+student) collision-free.
    """

    __tablename__ = "fee_challans"
    __table_args__ = (
        UniqueConstraint("school_id", "student_id", "period", name="uq_fee_challan_student_period"),
        UniqueConstraint("school_id", "psid", name="uq_fee_challan_psid"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True)
    academic_year_id: Mapped[int] = mapped_column(ForeignKey("academic_years.id", ondelete="CASCADE"), nullable=False)

    period: Mapped[str] = mapped_column(String(7), nullable=False)  # YYYY-MM billing month
    psid: Mapped[str] = mapped_column(String(15), nullable=False, index=True)
    challan_number: Mapped[str] = mapped_column(String(50), nullable=False, index=True)

    amount: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)  # total payable on the challan
    paid_amount: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    due_date: Mapped[date] = mapped_column(Date, nullable=False)

    # pending / partially_paid / paid / cancelled / expired
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending", index=True)
    payment_method: Mapped[str | None] = mapped_column(String(20), nullable=True)  # cash / bank / card / mobile / other
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # 1Link/1Bill gateway state
    gateway_status: Mapped[str] = mapped_column(String(20), nullable=False, default="none")  # none / pending / paid / failed
    gateway_ref: Mapped[str | None] = mapped_column(String(100), nullable=True)  # bank transaction id
    gateway_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    student = relationship("Student")
    academic_year = relationship("AcademicYear")
    school = relationship("School")
    creator = relationship("User", foreign_keys=[created_by])
    invoices = relationship("FeeChallanInvoice", back_populates="challan", cascade="all, delete-orphan")
    payments = relationship("FeePayment", back_populates="challan")

    @property
    def balance(self) -> float:
        return round((self.amount or 0.0) - (self.paid_amount or 0.0), 2)

    @property
    def is_open(self) -> bool:
        return self.status in ("pending", "partially_paid")

    def __repr__(self) -> str:
        return f"<FeeChallan {self.challan_number} PSID:{self.psid} {self.status}>"


class FeeChallanInvoice(Base):
    """Join: which fee invoices a challan collects."""

    __tablename__ = "fee_challan_invoices"

    challan_id: Mapped[int] = mapped_column(ForeignKey("fee_challans.id", ondelete="CASCADE"), primary_key=True)
    invoice_id: Mapped[int] = mapped_column(ForeignKey("fee_invoices.id", ondelete="CASCADE"), primary_key=True)

    challan = relationship("FeeChallan", back_populates="invoices")
    invoice = relationship("FeeInvoice")

    def __repr__(self) -> str:
        return f"<FeeChallanInvoice challan:{self.challan_id} invoice:{self.invoice_id}>"
