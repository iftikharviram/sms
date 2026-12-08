"""Automatic monthly fee billing: the guards, the audit trail, the wiring.

What this pins down, in the order the feature depends on it:

  1. **Duplicate-invoice guard is a DB fact**, not a Python `SELECT`-then-`INSERT`.
     `uq_fee_invoice_student_head_period` is a *partial* unique index over
     `(student_id, fee_head_id, period)` - partial so the legacy ad-hoc invoices
     (fee_head_id and period both NULL, `INV-1-1-1`..`INV-1-1-8`) are untouched.
     Postgres treats NULLs as distinct, so they were never at risk; excluding
     them keeps the intent explicit and the index small.
  2. **Expired-academic-year guard.** `get_current_academic_year` only looks at
     `is_current` and never at the dates, so a year left flagged current after
     its end date would happily bill a dead calendar. Automatic runs refuse;
     the manual button deliberately still works as a human override.
  3. **`fee_billing_runs` audit table.** Append-only, one row per attempt with
     `trigger` (auto/manual), `status` (success/blocked/failed) and the counts.
     `uq_fee_billing_auto_success` makes "already billed this month" a fact in
     the database, so a restart, a second worker or a boot-time catch-up can
     never bill twice.
  4. **Non-success rows dedupe** per (school, period, trigger, status): the
     scheduler ticks daily, so without it an expired year would append one
     `blocked` row every day and bury the real history.
  5. **Wiring.** The per-school `auto_billing_enabled` toggle (default OFF, so a
     fresh install bills nothing until someone opts in after a month or two of
     manual runs), its API, and the `/fees` billing-runs feed.

The success-path checks bill the far-future period `2099-01`, which starts with
zero invoices, and delete everything they create. `2098-*` is used for the
blocked paths. The academic year's `end_date` is extended for the duration of
the success check and restored in `finally`.

Run: .venv/Scripts/python.exe test_fee_billing_auto.py
"""

import sys

sys.path.insert(0, ".")

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

from app.main import app

client = TestClient(app)
BASE = "/api/v1"
DB_URL = "postgresql+psycopg://postgres:Kviram$123@localhost:5432/sms_db"
engine = create_engine(DB_URL)

results: list[tuple[str, bool, object]] = []

#: Periods this run borrows. Both start empty and are emptied again in `finally`.
BLOCKED_PERIOD = "2098-01"      # auto refused -> `blocked` rows only
BLOCKED_PERIOD_2 = "2098-02"    # second guard, so the two messages stay distinct
RUN_ALL_PERIOD = "2098-03"      # run_all_schools sweep
SUCCESS_PERIOD = "2099-01"      # the only period that actually generates rows
MANUAL_PERIOD = "2098-04"       # manual endpoint recording

TEST_PERIODS = (BLOCKED_PERIOD, BLOCKED_PERIOD_2, RUN_ALL_PERIOD, SUCCESS_PERIOD, MANUAL_PERIOD)

SCHOOL_ID = 1


def check(name: str, cond: bool, detail: object = "") -> None:
    results.append((name, bool(cond), detail))
    shown = str(detail)[:300]
    print(("PASS" if cond else "FAIL"), "-", name, ("| " + shown) if shown else "")


def login(username: str, password: str) -> dict:
    r = client.post(f"{BASE}/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, f"login {username} failed: {r.status_code} {r.text}"
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def db_scalar(sql: str, **params):
    with engine.connect() as conn:
        return conn.execute(text(sql), params).scalar()


def db_exec(sql: str, **params) -> None:
    with engine.begin() as conn:
        conn.execute(text(sql), params)


def db_row(sql: str, **params):
    with engine.connect() as conn:
        row = conn.execute(text(sql), params).first()
        return tuple(row) if row is not None else None


def run_rows(period: str, school_id: int = SCHOOL_ID) -> list[tuple]:
    with engine.connect() as conn:
        return [
            tuple(r)
            for r in conn.execute(
                text(
                    "SELECT id, trigger, status, invoices_created, challans_created, message "
                    "FROM fee_billing_runs WHERE period = :p AND school_id = :s ORDER BY id"
                ),
                {"p": period, "s": school_id},
            ).all()
        ]


def set_auto(enabled: bool) -> None:
    db_exec("UPDATE schools SET auto_billing_enabled = :v WHERE id = :s", v=enabled, s=SCHOOL_ID)


def extend_year(end_date: str) -> str:
    """Push the current academic year's end date out, returning the old one."""
    old = db_scalar(
        "SELECT end_date::text FROM academic_years WHERE school_id = :s AND is_current",
        s=SCHOOL_ID,
    )
    db_exec(
        "UPDATE academic_years SET end_date = :d WHERE school_id = :s AND is_current",
        d=end_date,
        s=SCHOOL_ID,
    )
    return old


def restore_year(end_date: str) -> None:
    if end_date:
        db_exec(
            "UPDATE academic_years SET end_date = :d WHERE school_id = :s AND is_current",
            d=end_date,
            s=SCHOOL_ID,
        )


def cleanup() -> None:
    """Remove every row this run created, in FK-safe order."""
    for period in TEST_PERIODS:
        db_exec(
            "DELETE FROM fee_challan_invoices WHERE invoice_id IN "
            "(SELECT id FROM fee_invoices WHERE period = :p)",
            p=period,
        )
        db_exec("DELETE FROM fee_challans WHERE period = :p", p=period)
        db_exec("DELETE FROM fee_invoices WHERE period = :p", p=period)
        db_exec("DELETE FROM fee_billing_runs WHERE period = :p", p=period)


def main() -> None:
    baselines = {
        table: db_scalar(f"SELECT count(*) FROM {table}")
        for table in (
            "fee_invoices",
            "fee_challans",
            "fee_challan_invoices",
            "fee_billing_runs",
            "financial_transactions",
            "fee_payments",
            "users",
            "students",
        )
    }
    old_year_end = db_scalar(
        "SELECT end_date::text FROM academic_years WHERE school_id = :s AND is_current", s=SCHOOL_ID
    )
    old_auto = db_scalar("SELECT auto_billing_enabled FROM schools WHERE id = :s", s=SCHOOL_ID)

    admin = login("admin", "admin123")            # has update_school + generate_feeinvoice
    accountant = login("saad", "saad123")          # fee collector, but no update_school
    outsider = login("transport1", "transport123")  # may never touch billing

    try:
        # ---------------------------------------------------------------- #
        # 1. Schema: the constraints exist and behave
        # ---------------------------------------------------------------- #
        idx = db_scalar(
            "SELECT count(*) FROM pg_indexes "
            "WHERE tablename = 'fee_invoices' AND indexname = 'uq_fee_invoice_student_head_period'"
        )
        check("partial unique index on (student, fee_head, period) exists", idx == 1, idx)

        where = db_scalar(
            "SELECT indexdef FROM pg_indexes "
            "WHERE tablename = 'fee_invoices' AND indexname = 'uq_fee_invoice_student_head_period'"
        )
        # Postgres renders the predicate with its own parenthesisation, so match
        # on the two IS NOT NULL terms rather than the exact clause text.
        check(
            "index is partial (excludes NULL fee_head/period)",
            where
            and "WHERE" in where
            and "fee_head_id IS NOT NULL" in where
            and "period IS NOT NULL" in where,
            where,
        )

        col = db_scalar(
            "SELECT column_default FROM information_schema.columns "
            "WHERE table_name = 'schools' AND column_name = 'auto_billing_enabled'"
        )
        check("schools.auto_billing_enabled defaults to false", col == "false", col)

        tbl = db_scalar("SELECT to_regclass('fee_billing_runs')")
        check("fee_billing_runs table exists", tbl == "fee_billing_runs", tbl)

        # The eight legacy ad-hoc invoices must still be there, untouched.
        adhoc = db_scalar(
            "SELECT count(*) FROM fee_invoices WHERE fee_head_id IS NULL AND period IS NULL"
        )
        check("legacy ad-hoc (NULL/NULL) invoices untouched", adhoc >= 8, adhoc)

        # And the index must actually reject a duplicate.
        sample = db_row(
            "SELECT student_id, fee_head_id, period, academic_year_id, school_id "
            "FROM fee_invoices WHERE fee_head_id IS NOT NULL AND period IS NOT NULL LIMIT 1"
        )
        check("a billed invoice exists to probe with", sample is not None, sample)
        if sample:
            student_id, fee_head_id, period, ay_id, sch_id = sample
            try:
                db_exec(
                    "INSERT INTO fee_invoices (invoice_number, base_amount, discount_amount, amount, "
                    "paid_amount, due_date, status, fine_amount, student_id, fee_head_id, period, "
                    "academic_year_id, school_id, created_at, updated_at) "
                    "VALUES ('DUP-PROBE', 1, 0, 1, 0, now(), 'pending', 0, :st, :fh, :pe, :ay, :sc, now(), now())",
                    st=student_id, fh=fee_head_id, pe=period, ay=ay_id, sc=sch_id,
                )
                check("duplicate (student, fee_head, period) is rejected", False, "insert succeeded")
            except IntegrityError as exc:
                check(
                    "duplicate (student, fee_head, period) is rejected",
                    "uq_fee_invoice_student_head_period" in str(exc),
                    str(exc).splitlines()[0][:160],
                )

            # An ad-hoc invoice (both NULL) must still be allowed.
            try:
                db_exec(
                    "INSERT INTO fee_invoices (invoice_number, base_amount, discount_amount, amount, "
                    "paid_amount, due_date, status, fine_amount, student_id, fee_head_id, period, "
                    "academic_year_id, school_id, created_at, updated_at) "
                    "VALUES ('ADHOC-PROBE', 1, 0, 1, 0, now(), 'pending', 0, :st, NULL, NULL, :ay, :sc, now(), now())",
                    st=student_id, ay=ay_id, sc=sch_id,
                )
                db_exec("DELETE FROM fee_invoices WHERE invoice_number = 'ADHOC-PROBE'")
                check("ad-hoc (NULL/NULL) invoice still allowed", True)
            except IntegrityError as exc:
                check("ad-hoc (NULL/NULL) invoice still allowed", False, str(exc).splitlines()[0][:160])

        # ---------------------------------------------------------------- #
        # 2. The per-school toggle and its API
        # ---------------------------------------------------------------- #
        set_auto(False)
        r = client.get(f"{BASE}/school-settings/auto-billing", headers=admin)
        check("GET auto-billing as school admin", r.status_code == 200, r.status_code)
        check("auto-billing starts OFF", r.json().get("enabled") is False, r.json())

        r = client.patch(f"{BASE}/school-settings/auto-billing", headers=admin, json={"enabled": True})
        check("PATCH auto-billing on", r.status_code == 200 and r.json()["enabled"] is True, r.json())
        check(
            "the flag is really stored on the school row",
            db_scalar("SELECT auto_billing_enabled FROM schools WHERE id = :s", s=SCHOOL_ID) is True,
        )

        r = client.patch(f"{BASE}/school-settings/auto-billing", headers=accountant, json={"enabled": False})
        check("an Accountant (no update_school) cannot flip it", r.status_code in (401, 403), r.status_code)

        r = client.patch(f"{BASE}/school-settings/auto-billing", headers=outsider, json={"enabled": True})
        check("a Transport Manager cannot flip it", r.status_code in (401, 403), r.status_code)

        r = client.patch(f"{BASE}/school-settings/auto-billing", json={"enabled": True})
        check("anonymous cannot flip it", r.status_code == 401, r.status_code)

        set_auto(False)

        # ---------------------------------------------------------------- #
        # 3. Guard A: auto billing still switched off
        # ---------------------------------------------------------------- #
        from app.services.fee_billing import run_all_schools, run_monthly_billing
        from app.core.database import SessionLocal

        db = SessionLocal()
        try:
            run = run_monthly_billing(db, SCHOOL_ID, BLOCKED_PERIOD, trigger="auto")
            check("auto run with the toggle OFF is blocked", run.status == "blocked", run.status)
            check(
                "blocked run explains the toggle",
                run.message and "Automatic billing is turned off" in run.message,
                run.message,
            )
            check("blocked run recorded as trigger=auto", run.trigger == "auto", run.trigger)

            run2 = run_monthly_billing(db, SCHOOL_ID, BLOCKED_PERIOD, trigger="auto")
            rows = run_rows(BLOCKED_PERIOD)
            check(
                "a repeated blocked run does not append a second row",
                len(rows) == 1,
                rows,
            )
            check(
                "the repeat still reports blocked to the caller",
                run2.status == "blocked",
                run2.status,
            )

            # ---------------------------------------------------------------- #
            # 4. Guard B: expired academic year
            # ---------------------------------------------------------------- #
            set_auto(True)
            # Year 1 (2025-2026) ended 2026-03-31 but is still `is_current`.
            run = run_monthly_billing(db, SCHOOL_ID, BLOCKED_PERIOD_2, trigger="auto")
            check("auto run against an expired year is blocked", run.status == "blocked", run.status)
            check(
                "the refusal names the year and its end date",
                run.message and "ended on" in run.message and "2026-03-31" in run.message,
                run.message,
            )
            check(
                "nothing was generated while blocked",
                db_scalar("SELECT count(*) FROM fee_invoices WHERE period = :p", p=BLOCKED_PERIOD_2) == 0,
            )

            # The manual button must survive the guard - it is the human override.
            manual = run_monthly_billing(db, SCHOOL_ID, BLOCKED_PERIOD_2, trigger="manual")
            check(
                "the manual trigger is NOT blocked by the expired year",
                manual.status == "success",
                (manual.status, manual.message),
            )
            check(
                "the manual run still left an audit row",
                len(run_rows(BLOCKED_PERIOD_2)) == 2,
                run_rows(BLOCKED_PERIOD_2),
            )

            # ---------------------------------------------------------------- #
            # 5. run_all_schools only visits opted-in schools
            # ---------------------------------------------------------------- #
            set_auto(False)
            runs = run_all_schools(RUN_ALL_PERIOD, trigger="auto")
            check(
                "run_all_schools bills nothing while every school is opted out",
                runs == [],
                [(r.school_id, r.status) for r in runs],
            )
            check(
                "and writes no audit rows at all (no daily blocked noise)",
                run_rows(RUN_ALL_PERIOD) == [],
                run_rows(RUN_ALL_PERIOD),
            )

            # ---------------------------------------------------------------- #
            # 6. Success path: invoices + challans, then idempotent re-run
            # ---------------------------------------------------------------- #
            old_end = extend_year("2099-12-31")
            try:
                set_auto(True)
                before_invoices = db_scalar(
                    "SELECT count(*) FROM fee_invoices WHERE period = :p", p=SUCCESS_PERIOD
                )
                check("success period starts empty", before_invoices == 0, before_invoices)

                run = run_monthly_billing(db, SCHOOL_ID, SUCCESS_PERIOD, trigger="auto")
                check("auto run succeeds once the year is valid", run.status == "success", (run.status, run.message))
                check("invoices were created", run.invoices_created > 0, run.invoices_created)
                check("challans were created", run.challans_created > 0, run.challans_created)

                got = db_scalar("SELECT count(*) FROM fee_invoices WHERE period = :p", p=SUCCESS_PERIOD)
                check(
                    "the invoices are really in the table",
                    got == run.invoices_created,
                    {"expected": run.invoices_created, "got": got},
                )

                chl = db_scalar("SELECT count(*) FROM fee_challans WHERE period = :p", p=SUCCESS_PERIOD)
                check("one challan per billed student", chl == run.challans_created, chl)

                linked = db_scalar(
                    "SELECT count(*) FROM fee_challan_invoices i "
                    "JOIN fee_invoices v ON v.id = i.invoice_id WHERE v.period = :p",
                    p=SUCCESS_PERIOD,
                )
                check("challans are linked to their invoices", linked == got, linked)

                # Re-running must be a no-op, not a second round of billing.
                again = run_monthly_billing(db, SCHOOL_ID, SUCCESS_PERIOD, trigger="auto")
                check(
                    "the second auto run returns the FIRST run (idempotent)",
                    again.id == run.id,
                    {"first": run.id, "second": again.id},
                )
                got_after = db_scalar("SELECT count(*) FROM fee_invoices WHERE period = :p", p=SUCCESS_PERIOD)
                check("no duplicate invoices on re-run", got_after == got, got_after)

                auto_success = db_scalar(
                    "SELECT count(*) FROM fee_billing_runs WHERE period = :p AND trigger = 'auto' AND status = 'success'",
                    p=SUCCESS_PERIOD,
                )
                check("exactly one auto-success row per period", auto_success == 1, auto_success)

                # The DB, not just the app, enforces that.
                try:
                    db_exec(
                        "INSERT INTO fee_billing_runs (school_id, period, trigger, status, "
                        "invoices_created, invoices_skipped, challans_created, challans_updated, "
                        "challans_skipped, ran_at, created_at, updated_at) "
                        "VALUES (:s, :p, 'auto', 'success', 0, 0, 0, 0, 0, now(), now(), now())",
                        s=SCHOOL_ID, p=SUCCESS_PERIOD,
                    )
                    check("uq_fee_billing_auto_success blocks a second auto success", False, "insert succeeded")
                except IntegrityError as exc:
                    check(
                        "uq_fee_billing_auto_success blocks a second auto success",
                        "uq_fee_billing_auto_success" in str(exc),
                        str(exc).splitlines()[0][:160],
                    )

                # A *manual* success for the same month is still allowed: the
                # monthly generation is idempotent, so a human re-running to
                # pick up a late enrolment is legitimate.
                manual_ok = run_monthly_billing(db, SCHOOL_ID, SUCCESS_PERIOD, trigger="manual")
                check(
                    "a manual run for the same month is still permitted",
                    manual_ok.status == "success" and manual_ok.trigger == "manual",
                    (manual_ok.status, manual_ok.trigger),
                )
            finally:
                restore_year(old_end)

            # ---------------------------------------------------------------- #
            # 7. The manual endpoint writes an audit row too
            # ---------------------------------------------------------------- #
            r = client.post(
                f"{BASE}/fee-invoices/generate-monthly",
                headers=admin,
                json={"year_month": MANUAL_PERIOD},
            )
            check("manual Generate Monthly succeeds", r.status_code == 200, (r.status_code, r.text[:200]))
            check("it created invoices", r.json().get("created", 0) > 0, r.json())

            rows = run_rows(MANUAL_PERIOD)
            check("the manual click is recorded in fee_billing_runs", len(rows) == 1, rows)
            if rows:
                check(
                    "recorded with trigger=manual and the invoice count",
                    rows[0][1] == "manual" and rows[0][2] == "success" and rows[0][3] == r.json()["created"],
                    rows[0],
                )

            # A manual run must never suppress the scheduler for that month.
            check(
                "a manual success does NOT gate the scheduler",
                db_scalar(
                    "SELECT count(*) FROM fee_billing_runs WHERE period = :p "
                    "AND trigger = 'auto' AND status = 'success'",
                    p=MANUAL_PERIOD,
                )
                == 0,
            )
        finally:
            db.close()

        # ---------------------------------------------------------------- #
        # 8. The /fees billing-runs feed
        # ---------------------------------------------------------------- #
        r = client.get(f"{BASE}/school-settings/billing-runs", headers=admin)
        check("GET billing-runs as school admin", r.status_code == 200, r.status_code)
        body = r.json()
        check("billing-runs returns rows", isinstance(body, list) and len(body) > 0, len(body))
        if body:
            check(
                "newest first",
                body[0]["ran_at"] >= body[-1]["ran_at"],
                {"newest": body[0]["ran_at"], "oldest": body[-1]["ran_at"]},
            )
            keys = {"id", "period", "trigger", "status", "invoices_created", "challans_created", "ran_at"}
            check("each row exposes the audit fields", keys <= set(body[0]), sorted(body[0]))

        r = client.get(f"{BASE}/school-settings/billing-runs", headers=outsider)
        check("a Transport Manager cannot read billing runs", r.status_code in (401, 403), r.status_code)
        r = client.get(f"{BASE}/school-settings/billing-runs")
        check("anonymous cannot read billing runs", r.status_code == 401, r.status_code)

        r = client.get(f"{BASE}/school-settings/auto-billing", headers=admin)
        check(
            "auto-billing reads back as whatever we last set",
            r.status_code == 200 and "enabled" in r.json(),
            r.json(),
        )

        # ---------------------------------------------------------------- #
        # 9. Scheduler plumbing
        # ---------------------------------------------------------------- #
        from app.services.fee_billing import (
            _seconds_until_next_run,
            current_period,
            start_billing_scheduler,
            stop_billing_scheduler,
        )
        from datetime import date

        secs = _seconds_until_next_run()
        check(
            "the next tick is in the future but under ~32 days",
            0 < secs <= 32 * 24 * 3600,
            secs,
        )
        check("current_period() is YYYY-MM", current_period() == date.today().strftime("%Y-%m"), current_period())

        try:
            start_billing_scheduler()   # no running loop under TestClient -> logged, not raised
            stop_billing_scheduler()
            check("scheduler start/stop are safe outside a running loop", True)
        except Exception as exc:  # noqa: BLE001
            check("scheduler start/stop are safe outside a running loop", False, repr(exc))

    finally:
        cleanup()
        restore_year(old_year_end)
        set_auto(bool(old_auto))

        print("\n=== Baselines restored ===")
        for table, expected in baselines.items():
            got = db_scalar(f"SELECT count(*) FROM {table}")
            check(f"{table} back to {expected}", got == expected, got)

        for period in TEST_PERIODS:
            leftover = db_scalar("SELECT count(*) FROM fee_invoices WHERE period = :p", p=period)
            check(f"no invoices left in {period}", leftover == 0, leftover)

        check(
            "no billing-run rows left behind",
            db_scalar("SELECT count(*) FROM fee_billing_runs") == baselines["fee_billing_runs"],
            db_scalar("SELECT count(*) FROM fee_billing_runs"),
        )

        check(
            "academic year end_date restored",
            db_scalar(
                "SELECT end_date::text FROM academic_years WHERE school_id = :s AND is_current", s=SCHOOL_ID
            )
            == old_year_end,
            {"expected": old_year_end},
        )
        check(
            "auto_billing_enabled restored",
            db_scalar("SELECT auto_billing_enabled FROM schools WHERE id = :s", s=SCHOOL_ID) == bool(old_auto),
        )

        failed = [name for name, ok, _ in results if not ok]
        print(f"\n{'=' * 60}")
        print(f"TOTAL: {len(results)}  PASS: {len(results) - len(failed)}  FAIL: {len(failed)}")
        if failed:
            print("Failed checks:")
            for name in failed:
                print("  -", name)
            sys.exit(1)
        print("All automatic-billing checks passed.")


if __name__ == "__main__":
    main()
