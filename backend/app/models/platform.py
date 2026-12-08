"""The platform (SaaS) side: what the business runs on, not any one school.

Five tables, all new and platform-owned - none of them carries a tenant's
academic data:

- `subscription_plans`  the price list (seeded with three real plans).
- `subscriptions`       one row per school: which plan, how much, status.
- `platform_invoices`   one row per school per month, generated in bulk.
- `platform_payments`   money received against those invoices.
- `support_tickets`     help requests a school files with the platform.

School-owned rows elsewhere keep their `school_id`; here the school link is
the *subject* of the row (who we bill, who asked), while plans themselves are
platform-wide. Suspension of a tenant lives on `schools.is_active` - see
`app/api/v1/auth.py` for the login enforcement.
"""

from datetime import date, datetime

from sqlalchemy import Date, DateTime, Float, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin

# Status vocabularies (validated by the API too).
SUBSCRIPTION_STATUSES = ("trial", "active", "past_due", "cancelled")
INVOICE_STATUSES = ("pending", "paid", "overdue", "waived")
PAYMENT_METHODS = ("cash", "bank", "card", "cheque")
TICKET_STATUSES = ("open", "in_progress", "resolved", "closed")
TICKET_PRIORITIES = ("low", "normal", "high", "urgent")


class SubscriptionPlan(Base, TimestampMixin):
    """A priced package the platform sells. Platform-wide: no school_id."""

    __tablename__ = "subscription_plans"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    code: Mapped[str] = mapped_column(String(30), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    monthly_fee: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    max_students: Mapped[int | None] = mapped_column(nullable=True)  # NULL = unlimited
    is_active: Mapped[bool] = mapped_column(nullable=False, default=True)

    subscriptions = relationship("Subscription", back_populates="plan")

    def __repr__(self) -> str:
        return f"<SubscriptionPlan {self.code} {self.monthly_fee}>"


class Subscription(Base, TimestampMixin):
    """Exactly one row per school: the deal that school is on."""

    __tablename__ = "subscriptions"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    school_id: Mapped[int] = mapped_column(
        ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, unique=True, index=True
    )
    plan_id: Mapped[int] = mapped_column(
        ForeignKey("subscription_plans.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    # Fee frozen at subscribe time so a later price-list edit never rewrites
    # what this school actually agreed to pay.
    monthly_fee: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="trial")
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    plan = relationship("SubscriptionPlan", back_populates="subscriptions")
    school = relationship("School")
    invoices = relationship("PlatformInvoice", back_populates="subscription")

    @property
    def plan_name(self) -> str | None:
        return self.plan.name if self.plan else None

    @property
    def school_name(self) -> str | None:
        return self.school.name if self.school else None

    @property
    def school_code(self) -> str | None:
        return self.school.code if self.school else None

    @property
    def status_label(self) -> str:
        return {
            "trial": "Trial",
            "active": "Active",
            "past_due": "Past due",
            "cancelled": "Cancelled",
        }.get(self.status, self.status)

    def __repr__(self) -> str:
        return f"<Subscription school={self.school_id} {self.status} {self.monthly_fee}>"


class PlatformInvoice(Base, TimestampMixin):
    """One month's bill for one school, created by the bulk generator."""

    __tablename__ = "platform_invoices"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True)
    subscription_id: Mapped[int] = mapped_column(
        ForeignKey("subscriptions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # First day of the month being billed.
    period_month: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    amount: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    # pending | paid | waived are stored; `pending` past `due_date` reads as
    # overdue (see `effective_status` - no cron needed).
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    due_date: Mapped[date] = mapped_column(Date, nullable=False)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    __table_args__ = (UniqueConstraint("subscription_id", "period_month", name="uq_platform_invoice_sub_month"),)

    subscription = relationship("Subscription", back_populates="invoices")
    school = relationship("School")
    payments = relationship("PlatformPayment", back_populates="invoice")

    @property
    def school_name(self) -> str | None:
        return self.school.name if self.school else None

    @property
    def school_code(self) -> str | None:
        return self.school.code if self.school else None

    @property
    def effective_status(self) -> str:
        """`pending` past its due date is overdue - computed, never stored."""
        if self.status == "pending" and self.due_date < date.today():
            return "overdue"
        return self.status

    @property
    def status_label(self) -> str:
        return {
            "pending": "Pending",
            "paid": "Paid",
            "overdue": "Overdue",
            "waived": "Waived",
        }.get(self.effective_status, self.effective_status)

    @property
    def period_label(self) -> str:
        return f"{self.period_month.year}-{self.period_month.month:02d}"

    def __repr__(self) -> str:
        return f"<PlatformInvoice school={self.school_id} {self.period_label} {self.amount} {self.status}>"


class PlatformPayment(Base, TimestampMixin):
    """Money received against a platform invoice. Never deleted."""

    __tablename__ = "platform_payments"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    invoice_id: Mapped[int] = mapped_column(
        ForeignKey("platform_invoices.id", ondelete="CASCADE"), nullable=False, index=True
    )
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True)
    amount: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    method: Mapped[str] = mapped_column(String(20), nullable=False, default="cash")
    reference: Mapped[str | None] = mapped_column(String(100), nullable=True)  # cheque/txn no.
    paid_at: Mapped[date] = mapped_column(Date, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    recorded_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    invoice = relationship("PlatformInvoice", back_populates="payments")
    school = relationship("School")
    recorder = relationship("User", foreign_keys=[recorded_by])

    @property
    def school_name(self) -> str | None:
        return self.school.name if self.school else None

    @property
    def method_label(self) -> str:
        return {"cash": "Cash", "bank": "Bank", "card": "Card", "cheque": "Cheque"}.get(self.method, self.method)

    @property
    def recorded_by_name(self) -> str | None:
        if not self.recorder:
            return None
        return f"{self.recorder.first_name} {self.recorder.last_name}".strip() or self.recorder.username

    def __repr__(self) -> str:
        return f"<PlatformPayment invoice={self.invoice_id} {self.amount} {self.method}>"


class SupportTicket(Base, TimestampMixin):
    """A school's help request to the platform. Status + priority tracked."""

    __tablename__ = "support_tickets"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True)
    subject: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="open")
    priority: Mapped[str] = mapped_column(String(20), nullable=False, default="normal")
    # The school user who filed it (SET NULL if that account goes away).
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    school = relationship("School")
    reporter = relationship("User", foreign_keys=[created_by])

    @property
    def status_label(self) -> str:
        return {
            "open": "Open",
            "in_progress": "In progress",
            "resolved": "Resolved",
            "closed": "Closed",
        }.get(self.status, self.status)

    @property
    def priority_label(self) -> str:
        return {
            "low": "Low",
            "normal": "Normal",
            "high": "High",
            "urgent": "Urgent",
        }.get(self.priority, self.priority)

    @property
    def school_name(self) -> str | None:
        return self.school.name if self.school else None

    @property
    def filed_by(self) -> str | None:
        if not self.reporter:
            return None
        return f"{self.reporter.first_name} {self.reporter.last_name}".strip() or self.reporter.username

    def __repr__(self) -> str:
        return f"<SupportTicket {self.subject!r} {self.status}>"
