"""Other Income - money that is NOT a student fee.

Admission/registration/transport/exam/certificate charges and donations that
arrive outside the fee system land here. A payment must never be recorded in
both Fee Collection and Other Income: fee collection posts to the ledger by
itself, so only genuinely non-fee receipts belong in `income_transactions`.
"""

from datetime import date

from sqlalchemy import Date, Float, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin


class IncomeCategory(Base, TimestampMixin):
    __tablename__ = "income_categories"
    __table_args__ = (UniqueConstraint("school_id", "name", name="uq_income_category_school_name"),)

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(nullable=False, default=True)
    is_default: Mapped[bool] = mapped_column(nullable=False, default=False)  # seeded by the system

    school = relationship("School")
    transactions = relationship("IncomeTransaction", back_populates="category")

    def __repr__(self) -> str:
        return f"<IncomeCategory {self.id} {self.name} School:{self.school_id}>"


class IncomeTransaction(Base, TimestampMixin):
    __tablename__ = "income_transactions"
    __table_args__ = (Index("ix_income_txn_school_date", "school_id", "income_date"),)

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True)
    income_category_id: Mapped[int] = mapped_column(
        ForeignKey("income_categories.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    income_date: Mapped[date] = mapped_column(Date, nullable=False)
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    amount: Mapped[float] = mapped_column(Float, nullable=False)
    # cash | bank | cheque | online | other
    payment_method: Mapped[str] = mapped_column(String(30), nullable=False, default="cash")
    reference: Mapped[str | None] = mapped_column(String(120), nullable=True)
    attachment: Mapped[str | None] = mapped_column(String(500), nullable=True)
    received_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    financial_transaction_id: Mapped[int | None] = mapped_column(
        ForeignKey("financial_transactions.id", ondelete="SET NULL"), nullable=True
    )

    category = relationship("IncomeCategory", back_populates="transactions")
    receiver = relationship("User", foreign_keys=[received_by])

    def __repr__(self) -> str:
        return f"<IncomeTransaction {self.id} {self.amount} {self.payment_method}>"
