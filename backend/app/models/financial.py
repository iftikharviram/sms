"""Double-entry financial foundation for the Accountant Portal.

`financial_transactions` is the ledger: every money movement the school makes
(collections, other income, expenses, payroll, internal transfers) is posted
there against a `financial_accounts` row (cash in hand / bank account). The
portal screens stay simple (cash book, bank book, income & expenditure) but
the underlying rows always balance because a transfer writes both sides with
the same `entry_group`.

Every table here is school-owned: `school_id` on every row.
"""

from datetime import date, datetime

from sqlalchemy import Date, DateTime, Float, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin


class FinancialAccount(Base, TimestampMixin):
    """A pot of money: cash drawer, bank account, mobile wallet, ..."""

    __tablename__ = "financial_accounts"
    __table_args__ = (UniqueConstraint("school_id", "name", name="uq_financial_account_school_name"),)

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    # cash | bank | wallet | other
    account_type: Mapped[str] = mapped_column(String(20), nullable=False, default="cash")
    bank_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    account_number: Mapped[str | None] = mapped_column(String(60), nullable=True)
    opening_balance: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    is_default: Mapped[bool] = mapped_column(nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(nullable=False, default=True)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    school = relationship("School")

    def __repr__(self) -> str:
        return f"<FinancialAccount {self.id} {self.name} School:{self.school_id}>"


class FinancialTransaction(Base, TimestampMixin):
    """One side of a ledger entry. `direction` is from the account's view:

    debit  = money flowed INTO the account (fee collection, income, deposit)
    credit = money flowed OUT of the account (expense, salary, withdrawal)
    """

    __tablename__ = "financial_transactions"
    __table_args__ = (
        Index("ix_financial_txn_school_date", "school_id", "txn_date"),
        Index("ix_financial_txn_source", "school_id", "source_type", "source_id"),
        Index("ix_financial_txn_entry_group", "entry_group"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True)
    account_id: Mapped[int] = mapped_column(
        ForeignKey("financial_accounts.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    # ties the two legs of a transfer (and any future multi-leg entry) together
    entry_group: Mapped[str] = mapped_column(String(36), nullable=False)
    direction: Mapped[str] = mapped_column(String(10), nullable=False)  # debit | credit
    amount: Mapped[float] = mapped_column(Float, nullable=False)
    txn_date: Mapped[date] = mapped_column(Date, nullable=False)
    # fee | income | expense | salary | transfer | adjustment
    category: Mapped[str] = mapped_column(String(30), nullable=False)
    description: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    payment_method: Mapped[str | None] = mapped_column(String(30), nullable=True)
    reference: Mapped[str | None] = mapped_column(String(120), nullable=True)
    source_type: Mapped[str | None] = mapped_column(String(40), nullable=True)  # fee_payment / expense / ...
    source_id: Mapped[int | None] = mapped_column(nullable=True)
    # posted = counted in balances, reversed = voided but kept for audit
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="posted")
    entered_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    reversed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reversal_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    account = relationship("FinancialAccount")
    entered_by_user = relationship("User", foreign_keys=[entered_by])

    def __repr__(self) -> str:
        return f"<FinancialTransaction {self.id} {self.direction} {self.amount} {self.category}>"


class FinancialTransfer(Base, TimestampMixin):
    """Cash -> bank, bank -> cash or bank -> bank. Never income or expense."""

    __tablename__ = "financial_transfers"
    __table_args__ = (Index("ix_financial_transfer_school_date", "school_id", "transfer_date"),)

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True)
    from_account_id: Mapped[int] = mapped_column(
        ForeignKey("financial_accounts.id", ondelete="RESTRICT"), nullable=False
    )
    to_account_id: Mapped[int] = mapped_column(ForeignKey("financial_accounts.id", ondelete="RESTRICT"), nullable=False)
    amount: Mapped[float] = mapped_column(Float, nullable=False)
    transfer_date: Mapped[date] = mapped_column(Date, nullable=False)
    # cash | bank_transfer | cheque | online | other
    method: Mapped[str] = mapped_column(String(30), nullable=False, default="cash")
    reference: Mapped[str | None] = mapped_column(String(120), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    entry_group: Mapped[str] = mapped_column(String(36), nullable=False)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="completed")

    from_account = relationship("FinancialAccount", foreign_keys=[from_account_id])
    to_account = relationship("FinancialAccount", foreign_keys=[to_account_id])
    creator = relationship("User", foreign_keys=[created_by])

    def __repr__(self) -> str:
        return f"<FinancialTransfer {self.id} {self.amount} {self.from_account_id}->{self.to_account_id}>"


class FinancialApproval(Base, TimestampMixin):
    """Approval workflow rows: the accountant submits, the principal/admin decides."""

    __tablename__ = "financial_approvals"
    __table_args__ = (Index("ix_financial_approval_school_status", "school_id", "status"),)

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True)
    # expense | payroll | concession | transfer
    subject_type: Mapped[str] = mapped_column(String(30), nullable=False)
    subject_id: Mapped[int | None] = mapped_column(nullable=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    requested_amount: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    threshold: Mapped[float | None] = mapped_column(Float, nullable=True)
    requested_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")  # pending|approved|rejected
    decided_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)

    requester = relationship("User", foreign_keys=[requested_by])
    decider = relationship("User", foreign_keys=[decided_by])

    def __repr__(self) -> str:
        return f"<FinancialApproval {self.id} {self.subject_type}:{self.subject_id} {self.status}>"


class FinancialAuditLog(Base, TimestampMixin):
    """Who did what to the school's money - kept even when a row is reversed."""

    __tablename__ = "financial_audit_logs"
    __table_args__ = (Index("ix_financial_audit_school_created", "school_id", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True)
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    action: Mapped[str] = mapped_column(String(60), nullable=False)
    subject_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    subject_id: Mapped[int | None] = mapped_column(nullable=True)
    detail: Mapped[str | None] = mapped_column(Text, nullable=True)

    actor = relationship("User", foreign_keys=[actor_id])

    def __repr__(self) -> str:
        return f"<FinancialAuditLog {self.id} {self.action} School:{self.school_id}>"


class FeeFollowup(Base, TimestampMixin):
    """Fee-recovery contact log: notes, reminders and payment commitments.

    Recording a follow-up NEVER blocks a student from academics - it is a
    communication trail only.
    """

    __tablename__ = "fee_followups"
    __table_args__ = (Index("ix_fee_followup_school_date", "school_id", "followup_date"),)

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True)
    followup_date: Mapped[date] = mapped_column(Date, nullable=False)
    # call | sms | visit | reminder | other
    contact_mode: Mapped[str] = mapped_column(String(20), nullable=False, default="call")
    contact_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    commitment_amount: Mapped[float | None] = mapped_column(Float, nullable=True)
    commitment_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    # open | kept | broken | resolved
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="open")
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    student = relationship("Student")
    creator = relationship("User", foreign_keys=[created_by])

    def __repr__(self) -> str:
        return f"<FeeFollowup {self.id} Student:{self.student_id} {self.status}>"
