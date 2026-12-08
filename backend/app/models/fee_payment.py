from datetime import date

from sqlalchemy import Date, Float, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin


class FeePayment(Base, TimestampMixin):
    __tablename__ = "fee_payments"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    amount_paid: Mapped[float] = mapped_column(Float, nullable=False)
    payment_date: Mapped[date] = mapped_column(Date, nullable=False)
    payment_method: Mapped[str] = mapped_column(String(30), nullable=False)
    transaction_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    reference_number: Mapped[str | None] = mapped_column(String(100), nullable=True)
    receipt_number: Mapped[str | None] = mapped_column(String(50), nullable=True)

    invoice_id: Mapped[int] = mapped_column(ForeignKey("fee_invoices.id", ondelete="CASCADE"), nullable=False)
    received_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False)
    # which fee challan (PSID voucher) this payment settled - null for ad-hoc payments
    challan_id: Mapped[int | None] = mapped_column(ForeignKey("fee_challans.id", ondelete="SET NULL"), nullable=True, index=True)

    invoice = relationship("FeeInvoice", back_populates="payments")
    challan = relationship("FeeChallan", back_populates="payments")

    def __repr__(self) -> str:
        return f"<FeePayment {self.amount_paid} Invoice:{self.invoice_id}>"
