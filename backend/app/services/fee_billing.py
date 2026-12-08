"""Automatic monthly fee billing: invoices first, then the challans to pay them.

Design notes
------------
**Why a hand-rolled loop instead of APScheduler.** The app is a single
uvicorn process with no Redis/Celery, and the job has one requirement a cron
library does not give us for free: *catch-up*. If the server is off on the
1st, a naive cron silently skips the month and nobody notices until parents
ask why there is no challan. So the scheduler does a check on boot as well as
on schedule - level-triggered rather than edge-triggered.

**Why an advisory lock.** ``generate_monthly_invoices`` and
``generate_challans_bulk`` each call ``db.commit()`` internally, so a
transaction-scoped lock would be released halfway through the run. We take a
*session* lock on a dedicated connection instead and release it in
``finally``. That makes a scheduler firing at 00:15 and a human clicking
Generate at 00:15 mutually exclusive rather than doubly-billing.

**Why the DB constraints still matter.** The lock only protects processes
that take it. ``uq_fee_invoice_student_head_period`` is the backstop for
anything that does not, and ``uq_fee_billing_auto_success`` makes the
"already billed this month" answer a fact in the database rather than a
check in memory.

**Failure is not atomic, deliberately.** Invoices commit, then challans
commit. If the second half fails we record ``failed`` with the invoice counts
already achieved; a retry skips the existing invoices (idempotent) and only
does the missing half. Partial progress is recoverable, not corrupting.
"""

import logging
from datetime import date, datetime, timedelta, UTC
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import SessionLocal, engine
from app.crud.academic_year import get_current_academic_year
from app.crud.fee_challan import generate_challans_bulk
from app.crud.fee_operations import generate_monthly_invoices
from app.models.fee_billing_run import FeeBillingRun
from app.models.school import School
from app.schemas.fee_challan import FeeChallanBulkCreate

logger = logging.getLogger("fee.billing")

#: Arbitrary namespace so our advisory locks cannot collide with any other
#: advisory lock taken elsewhere in the database.
_LOCK_NAMESPACE = 0x00FE_EE01

#: The month we bill, as "YYYY-MM".
def current_period(today: date | None = None) -> str:
    return (today or date.today()).strftime("%Y-%m")


def _already_billed(db: Session, school_id: int, period: str) -> FeeBillingRun | None:
    """Has the *scheduler* already billed this month?

    Filtered to ``trigger='auto'`` on purpose. Manual runs are recorded for
    the audit trail but must not gate the scheduler: someone can click
    Generate Monthly (invoices only) and never open the challans page, and if
    that row suppressed the automatic run the month would ship without
    vouchers. Letting auto proceed makes it a reconciler - existing invoices
    are skipped and only the missing half is done.

    The database backs this up with ``uq_fee_billing_auto_success``, so two
    workers racing here cannot both win.
    """
    return (
        db.query(FeeBillingRun)
        .filter(
            FeeBillingRun.school_id == school_id,
            FeeBillingRun.period == period,
            FeeBillingRun.trigger == "auto",
            FeeBillingRun.status == "success",
        )
        .order_by(FeeBillingRun.id.desc())
        .first()
    )


def _expired_year_message(academic_year, today: date) -> str | None:
    """Refuse to bill against an academic year that has already closed.

    ``get_current_academic_year`` only looks at ``is_current`` - it never
    checks the dates - so a year left flagged current after its end date
    would happily generate invoices with a dead calendar behind them. A human
    clicking Generate would notice; a scheduler would not.
    """
    if academic_year is None:
        return "No current academic year is set for this school."
    if academic_year.end_date and academic_year.end_date < today:
        return (
            f"Academic year {academic_year.name} ended on "
            f"{academic_year.end_date.isoformat()} but is still marked current. "
            "Set the new academic year before billing."
        )
    return None


def _record(
    db: Session,
    *,
    school_id: int,
    academic_year_id: int | None,
    period: str,
    trigger: str,
    status: str,
    message: str | None = None,
    invoices_created: int = 0,
    invoices_skipped: int = 0,
    challans_created: int = 0,
    challans_updated: int = 0,
    challans_skipped: int = 0,
) -> FeeBillingRun:
    # Non-success rows are deduplicated per (school, period, trigger, status).
    # The scheduler ticks daily, so without this an expired academic year
    # would append one `blocked` row every single day and bury the real
    # history. Refreshing `ran_at`/`message` instead keeps the audit honest -
    # the row still says when we last complained and why.
    if status != "success":
        existing = (
            db.query(FeeBillingRun)
            .filter(
                FeeBillingRun.school_id == school_id,
                FeeBillingRun.period == period,
                FeeBillingRun.trigger == trigger,
                FeeBillingRun.status == status,
            )
            .order_by(FeeBillingRun.id.desc())
            .first()
        )
        if existing is not None:
            existing.message = message
            existing.ran_at = datetime.now(UTC)
            db.commit()
            db.refresh(existing)
            return existing

    run = FeeBillingRun(
        school_id=school_id,
        academic_year_id=academic_year_id,
        period=period,
        trigger=trigger,
        status=status,
        message=message,
        invoices_created=invoices_created,
        invoices_skipped=invoices_skipped,
        challans_created=challans_created,
        challans_updated=challans_updated,
        challans_skipped=challans_skipped,
        ran_at=datetime.now(UTC),
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


class _AdvisoryLock:
    """Session-level Postgres lock held on its own connection.

    The generate helpers commit mid-run, which would drop a transaction-scoped
    lock, so this pins a connection for the whole run instead. Releasing in
    ``finally`` matters: a leaked session lock outlives the request and would
    block every later run for that school and month.
    """

    def __init__(self, school_id: int, period: str) -> None:
        self._school_id = school_id
        self._period = period
        self._conn = None

    def __enter__(self) -> "_AdvisoryLock":
        self._conn = engine.connect()
        self._conn.execute(
            text("SELECT pg_advisory_lock(:ns, hashtext(:key))"),
            {"ns": _LOCK_NAMESPACE, "key": f"{self._school_id}:{self._period}"},
        )
        return self

    def __exit__(self, *exc) -> None:
        try:
            if self._conn is not None:
                self._conn.execute(
                    text("SELECT pg_advisory_unlock(:ns, hashtext(:key))"),
                    {"ns": _LOCK_NAMESPACE, "key": f"{self._school_id}:{self._period}"},
                )
        finally:
            if self._conn is not None:
                self._conn.close()
                self._conn = None


def run_monthly_billing(
    db: Session,
    school_id: int,
    period: str | None = None,
    trigger: str = "manual",
) -> FeeBillingRun:
    """Generate one school's monthly invoices and challans for ``period``.

    Returns the recorded :class:`FeeBillingRun`. Never raises for an expected
    refusal (expired year, already billed) - those are recorded as ``blocked``
    so the audit trail explains the absence of invoices instead of leaving a
    silent gap. Unexpected errors are recorded as ``failed`` and re-raised.
    """
    period = period or current_period()
    today = date.today()

    with _AdvisoryLock(school_id, period):
        # A fresh session: the lock lives on its own connection, and the
        # generate helpers commit, so we want clean visible state here.
        school = db.get(School, school_id)
        if school is None:
            raise ValueError(f"School {school_id} not found")

        # Auto must not rebill a month it already succeeded on. Manual skips
        # this check on purpose - regenerating by hand to pick up a late
        # enrolment is legitimate and idempotent. See _already_billed.
        if trigger == "auto":
            prior = _already_billed(db, school_id, period)
            if prior is not None:
                logger.info(
                    "auto billing skipped: school=%s period=%s already billed by %s run #%s",
                    school_id, period, prior.trigger, prior.id,
                )
                return prior

        academic_year = get_current_academic_year(db, school_id=school_id)
        academic_year_id = academic_year.id if academic_year else None

        # Guard applies to unattended runs only: the manual button stays a
        # deliberate human override, and tests/existing flows depend on it.
        if trigger == "auto":
            if not school.auto_billing_enabled:
                return _record(
                    db, school_id=school_id, academic_year_id=academic_year_id,
                    period=period, trigger=trigger, status="blocked",
                    message="Automatic billing is turned off for this school.",
                )
            blocked = _expired_year_message(academic_year, today)
            if blocked:
                logger.warning(
                    "auto billing blocked: school=%s period=%s - %s",
                    school_id, period, blocked,
                )
                return _record(
                    db, school_id=school_id, academic_year_id=academic_year_id,
                    period=period, trigger=trigger, status="blocked", message=blocked,
                )
        elif academic_year is None:
            return _record(
                db, school_id=school_id, academic_year_id=None,
                period=period, trigger=trigger, status="blocked",
                message="No current academic year is set for this school.",
            )

        invoice_created = invoice_skipped = 0
        try:
            result = generate_monthly_invoices(db, school_id, academic_year_id, period)
            invoice_created, invoice_skipped = result.created, result.skipped

            challan = generate_challans_bulk(
                db,
                school,
                academic_year,
                FeeChallanBulkCreate(period=period),
                created_by=None,
            )

            run = _record(
                db, school_id=school_id, academic_year_id=academic_year_id,
                period=period, trigger=trigger, status="success",
                invoices_created=invoice_created,
                invoices_skipped=invoice_skipped,
                challans_created=challan.get("created", 0),
                challans_updated=challan.get("updated", 0),
                challans_skipped=challan.get("skipped", 0),
                message=None,
            )
            logger.info(
                "billing run ok: school=%s period=%s trigger=%s "
                "invoices +%s/%s skip, challans +%s update %s skip",
                school_id, period, trigger,
                invoice_created, invoice_skipped,
                run.challans_created, run.challans_updated, run.challans_skipped,
            )
            return run
        except Exception as exc:  # noqa: BLE001 - must be recorded, then re-raised
            db.rollback()
            logger.exception(
                "billing run FAILED: school=%s period=%s trigger=%s after %s invoices",
                school_id, period, trigger, invoice_created,
            )
            _record(
                db, school_id=school_id, academic_year_id=academic_year_id,
                period=period, trigger=trigger, status="failed",
                message=f"{type(exc).__name__}: {exc}"[:2000],
                invoices_created=invoice_created,
                invoices_skipped=invoice_skipped,
            )
            raise


def record_manual_run(
    db: Session,
    *,
    school_id: int,
    academic_year_id: int | None,
    period: str,
    invoices_created: int = 0,
    invoices_skipped: int = 0,
    challans_created: int = 0,
    challans_updated: int = 0,
    challans_skipped: int = 0,
    message: str | None = None,
) -> FeeBillingRun:
    """Record a human clicking Generate Monthly / Generate.

    Written by the manual endpoints so the audit table answers "who billed
    December?" for both triggers. These rows never gate the scheduler (see
    ``_already_billed``) - they are history, not a lock.
    """
    return _record(
        db,
        school_id=school_id,
        academic_year_id=academic_year_id,
        period=period,
        trigger="manual",
        status="success",
        message=message,
        invoices_created=invoices_created,
        invoices_skipped=invoices_skipped,
        challans_created=challans_created,
        challans_updated=challans_updated,
        challans_skipped=challans_skipped,
    )


def run_all_schools(period: str | None = None, trigger: str = "auto") -> list[FeeBillingRun]:
    """Bill every active school. One school's failure never stops the rest.

    For automatic runs only opted-in schools are visited: without that filter
    every boot would write a ``blocked`` row for every school that has not
    turned the feature on, drowning the audit trail in noise.
    """
    period = period or current_period()
    runs: list[FeeBillingRun] = []
    db = SessionLocal()
    try:
        query = db.query(School).filter(School.is_active.is_(True))
        if trigger == "auto":
            query = query.filter(School.auto_billing_enabled.is_(True))
        for school in query.all():
            try:
                runs.append(run_monthly_billing(db, school.id, period, trigger=trigger))
            except Exception:  # noqa: BLE001 - already recorded as `failed`
                logger.exception("billing failed for school=%s period=%s", school.id, period)
        return runs
    finally:
        db.close()


# --------------------------------------------------------------------------- #
# Scheduler
# --------------------------------------------------------------------------- #
_scheduler_task = None


def _seconds_until_next_run(now: datetime | None = None) -> float:
    """Seconds until the next daily tick at the configured wall-clock time.

    Daily rather than monthly on purpose: the run is level-triggered, so
    waking every day costs one indexed query per opted-in school and buys three
    things a 1st-of-month cron cannot give us - a server that was down on the
    1st still bills on the 2nd, a school switched on mid-month is picked up on
    the next tick, and a month already billed is a cheap early return.
    """
    tz = ZoneInfo(settings.AUTO_BILLING_TIMEZONE)
    now = now.astimezone(tz) if now else datetime.now(tz)

    candidate = now.replace(
        hour=settings.AUTO_BILLING_HOUR,
        minute=settings.AUTO_BILLING_MINUTE,
        second=0,
        microsecond=0,
    )
    if candidate <= now:
        # Rebuild from the date rather than adding 24h: adding a timedelta
        # across a DST transition would land on the wrong wall-clock time.
        nxt = (candidate + timedelta(days=1)).date()
        candidate = candidate.replace(
            year=nxt.year, month=nxt.month, day=nxt.day
        )
    return (candidate - now).total_seconds()


async def _scheduler_loop() -> None:
    """Tick daily: bill anything not yet billed, then sleep until tomorrow."""
    import asyncio

    logger.info(
        "fee billing scheduler started (tz=%s, next tick in %.0fs)",
        settings.AUTO_BILLING_TIMEZONE,
        _seconds_until_next_run(),
    )
    while True:
        try:
            # Level-triggered: this is safe to run at every tick and every boot
            # because a month that already has a success row early-returns.
            runs = await asyncio.to_thread(run_all_schools, current_period(), "auto")
            if runs:
                logger.info("billing tick produced %s run(s)", len(runs))
        except Exception:  # noqa: BLE001 - a dead scheduler must not kill the app
            logger.exception("fee billing tick failed")

        try:
            await asyncio.sleep(_seconds_until_next_run())
        except asyncio.CancelledError:
            logger.info("fee billing scheduler stopped")
            raise


def start_billing_scheduler() -> None:
    """Launch the background loop. Idempotent, and a no-op when disabled."""
    import asyncio

    global _scheduler_task
    if not settings.AUTO_BILLING_SCHEDULER:
        logger.info("fee billing scheduler disabled by configuration")
        return
    if _scheduler_task is not None and not _scheduler_task.done():
        return
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        logger.warning("fee billing scheduler not started: no running event loop")
        return
    _scheduler_task = loop.create_task(_scheduler_loop())


def stop_billing_scheduler() -> None:
    """Cancel the loop on shutdown so uvicorn exits cleanly."""
    global _scheduler_task
    if _scheduler_task is not None and not _scheduler_task.done():
        _scheduler_task.cancel()
    _scheduler_task = None
