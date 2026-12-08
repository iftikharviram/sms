from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text, func, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin


class FeeBillingRun(Base, TimestampMixin):
    """One row per monthly billing attempt - the audit trail for auto-billing.

    Append-only: a re-run adds a row rather than rewriting history, so you can
    always answer "who billed December, when, and what did it create?".

    `status`:
      success - invoices/challans were generated (or already existed)
      blocked - refused on purpose (expired academic year, auto disabled)
      failed  - raised; `message` holds the error

    Two different guarantees live in the indexes:

    * ``uq_fee_billing_auto_success`` - at most ONE successful *automatic*
      run per school per month. Combined with the skip-check in the runner it
      means a restarted server, a second worker, or a boot-time catch-up can
      never bill the same month twice.

    Manual runs are NOT constrained: generating is idempotent (existing
    invoices are skipped), so re-running by hand to pick up a late enrolment
    is legitimate and worth recording. The runner instead *checks* for any
    prior success before firing automatically, so "I billed December by hand"
    still stops December being billed again by the scheduler.

    Failed and blocked rows are deliberately unrestricted: a refused run must
    stay retryable, and both are worth keeping for the audit trail.
    """

    __tablename__ = "fee_billing_runs"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True)
    academic_year_id: Mapped[int | None] = mapped_column(
        ForeignKey("academic_years.id", ondelete="SET NULL"), nullable=True
    )

    #: Billing month as "YYYY-MM".
    period: Mapped[str] = mapped_column(String(7), nullable=False, index=True)
    #: "auto" = the scheduler, "manual" = someone clicked Generate.
    trigger: Mapped[str] = mapped_column(String(10), nullable=False, default="manual")
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="success")

    invoices_created: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    invoices_skipped: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    challans_created: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    challans_updated: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    challans_skipped: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    #: Why a run was blocked, or the error summary of a failed one.
    message: Mapped[str | None] = mapped_column(Text, nullable=True)
    ran_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    school = relationship("School", foreign_keys=[school_id])

    __table_args__ = (
        Index(
            "uq_fee_billing_auto_success",
            "school_id",
            "period",
            unique=True,
            postgresql_where=text("trigger = 'auto' AND status = 'success'"),
        ),
        Index("ix_fee_billing_runs_school_period", "school_id", "period"),
    )

    def __repr__(self) -> str:
        return f"<FeeBillingRun {self.school_id} {self.period} {self.status}/{self.trigger}>"
