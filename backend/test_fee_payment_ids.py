"""Blank Transaction IDs must not collide with each other.

`fee_payments` carries two partial unique indexes:

    uq_fee_payment_transaction_school  UNIQUE (school_id, transaction_id)
                                       WHERE transaction_id IS NOT NULL
    uq_fee_payment_receipt_school      UNIQUE (school_id, receipt_number)
                                       WHERE receipt_number IS NOT NULL

Postgres treats the empty string as NOT NULL, so it participates in both.
The Record Payment dialog sends `transaction_id: ""` when the operator leaves
that field alone, which meant the FIRST payment of a session succeeded and
every one after it failed - surfacing as the generic IntegrityError 409
("the record is still referenced by other records, or that value is already
in use") that looks like a foreign-key complaint rather than a duplicate one.

This suite pins the fix end to end:

  * two consecutive payments with a blank Transaction ID both succeed;
  * the stored value is NULL, not '';
  * receipts minted in the same second stay distinct (microsecond stamp);
  * PATCHing a blank id back also normalises to NULL;
  * the underlying index is deliberately left intact - the fix is to store
    real NULLs, not to weaken the constraint.

Guards: anonymous is 401 and a Transport Manager (who may never touch fee
collection) is 403. Everything is cleaned up and every touched table is
restored to its starting count.

Run: .venv/Scripts/python.exe test_fee_payment_ids.py
"""

import sys

sys.path.insert(0, ".")

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.main import app

client = TestClient(app)
BASE = "/api/v1"
DB_URL = "postgresql+psycopg://postgres:Kviram$123@localhost:5432/sms_db"
engine = create_engine(DB_URL)

results: list[tuple[str, bool, object]] = []

#: Payment ids this run created, so cleanup can always find them.
created_payments: list[int] = []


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
    """Run a statement that returns no rows (DELETE/UPDATE)."""
    with engine.begin() as conn:
        conn.execute(text(sql), params)


def db_row(sql: str, **params):
    with engine.connect() as conn:
        row = conn.execute(text(sql), params).first()
        return tuple(row) if row is not None else None


def cleanup(admin: dict) -> None:
    """Delete whatever this run created, then its orphaned ledger rows."""
    for payment_id in created_payments:
        client.delete(f"{BASE}/fee-payments/{payment_id}", headers=admin)
        db_exec(
            "DELETE FROM financial_transactions WHERE source_type = 'fee_payment' AND source_id = :id",
            id=payment_id,
        )
    created_payments.clear()


def pick_open_invoice(admin: dict) -> dict | None:
    """Any school-1 invoice we can pay against.

    Deliberately no `status` filter: the API narrows `pending` to invoices
    that are not yet due, which would tie this test to the calendar (and to
    whatever bulk data happens to exist). We only need balance, and we insist
    on `paid_amount == 0` so the delete at the end restores the row exactly
    as it was found.
    """
    r = client.get(f"{BASE}/fee-invoices/", headers=admin, params={"limit": 500})
    for inv in r.json():
        if float(inv["paid_amount"]) == 0 and float(inv["amount"]) >= 100:
            return inv
    return None


def main() -> None:
    baselines = {
        table: db_scalar(f"SELECT count(*) FROM {table}")
        for table in ("fee_payments", "financial_transactions", "users", "audit_logs", "fee_challans")
    }

    admin = login("admin", "admin123")
    transport = login("transport1", "transport123")  # never allowed to collect fees
    invoice: dict | None = None
    before: tuple | None = None

    try:
        # ------------------------------ guards ------------------------------ #
        print("\n=== Guards ===")
        r = client.post(f"{BASE}/fee-payments/", json={"invoice_id": 1, "transaction_id": ""})
        check("anonymous -> 401", r.status_code == 401, r.status_code)

        invoice = pick_open_invoice(admin)
        check("an unpaid invoice is available to test against", invoice is not None)
        if not invoice:
            return

        # Snapshot the row as stored (the API reports a *computed* status, so
        # it is not a fair baseline to compare against at the end).
        before = db_row(
            "SELECT paid_amount, status FROM fee_invoices WHERE id = :id", id=invoice["id"]
        )

        r = client.post(
            f"{BASE}/fee-payments/",
            headers=transport,
            json={
                "invoice_id": invoice["id"],
                "amount_paid": 1,
                "payment_date": "2026-12-05",
                "payment_method": "cash",
                "transaction_id": "",
            },
        )
        check(
            "transport manager -> 403 (may never collect fees)",
            r.status_code == 403,
            (r.status_code, str(r.json().get("detail", ""))[:120]),
        )

        # --------------------- the regression itself ------------------------ #
        print("\n=== Blank Transaction ID ===")
        check(
            "the index the bug tripped is still enforced",
            db_scalar(
                "SELECT count(*) FROM pg_indexes "
                "WHERE indexname = 'uq_fee_payment_transaction_school'"
            )
            == 1,
        )
        # Prove the guardrail is real by writing a literal '' and rolling it
        # back: the fix stores NULLs, it does not weaken the index. Two
        # inserts in ONE transaction, because uniqueness is what matters -
        # the first '' fits (nothing legacy holds one any more, which is the
        # point of the normalisation), the second must collide with it.
        with engine.connect() as conn:
            blank_insert = (
                "INSERT INTO fee_payments (amount_paid, payment_date, payment_method, "
                "transaction_id, receipt_number, invoice_id, school_id, status, "
                "created_at, updated_at) "
                "VALUES (1, now()::date, 'cash', '', :rcpt, "
                ":inv, 1, 'completed', now(), now())"
            )
            try:
                conn.execute(text(blank_insert), {"inv": invoice["id"], "rcpt": "ROLLBACK-PROOF-1"})
                conn.execute(text(blank_insert), {"inv": invoice["id"], "rcpt": "ROLLBACK-PROOF-2"})
                conn.rollback()
                check(
                    "a literal '' is still rejected by Postgres",
                    False,
                    "second '' insert succeeded - index no longer covers ''",
                )
            except Exception as exc:  # noqa: BLE001 - we want the DB error
                conn.rollback()
                check(
                    "a literal '' is still rejected by Postgres",
                    "uq_fee_payment_transaction_school" in str(exc),
                    str(exc).splitlines()[0][:160],
                )

        # Two payments back to back, both leaving Transaction ID blank -
        # exactly what the dialog used to send. Before the fix the SECOND
        # one returned 409.
        statuses: list[int] = []
        receipt_numbers: list[str] = []
        for label in ("first", "second"):
            r = client.post(
                f"{BASE}/fee-payments/",
                headers=admin,
                json={
                    "invoice_id": invoice["id"],
                    "amount_paid": 100,
                    "payment_date": "2026-12-05",
                    "payment_method": "cash",
                    "transaction_id": "",
                    "reference_number": "",
                },
            )
            statuses.append(r.status_code)
            if r.status_code == 201:
                payment = r.json()
                created_payments.append(payment["id"])
                receipt_numbers.append(payment.get("receipt_number") or "")
            else:
                print("   body:", r.text[:300])

        check(
            "BOTH blank-Transaction-ID payments succeed (2nd was 409)",
            statuses == [201, 201],
            statuses,
        )
        if len(created_payments) < 2:
            return

        first_id, second_id = created_payments[0], created_payments[1]
        for pid, label in ((first_id, "first"), (second_id, "second")):
            stored = db_scalar(
                "SELECT transaction_id FROM fee_payments WHERE id = :id", id=pid
            )
            check(f"{label} payment stored NULL, not ''", stored is None, repr(stored))

        for pid, label in ((first_id, "first"), (second_id, "second")):
            stored = db_scalar(
                "SELECT reference_number FROM fee_payments WHERE id = :id", id=pid
            )
            check(f"{label} payment reference_number stored NULL", stored is None, repr(stored))

        check(
            "the two receipts are distinct",
            len(set(receipt_numbers)) == 2 and all(receipt_numbers),
            receipt_numbers,
        )
        check(
            "receipts carry a microsecond stamp (same-second safe)",
            all(len(r.split("-")[-1]) >= 10 for r in receipt_numbers),
            receipt_numbers,
        )

        # ---------------------- blank via PATCH too ------------------------- #
        print("\n=== PATCH ===")
        r = client.patch(
            f"{BASE}/fee-payments/{second_id}",
            headers=admin,
            json={"transaction_id": " "},
        )
        check("PATCH with a blank id is accepted", r.status_code == 200, r.status_code)
        stored = db_scalar("SELECT transaction_id FROM fee_payments WHERE id = :id", id=second_id)
        check("PATCH normalises whitespace-only id to NULL", stored is None, repr(stored))

        # ---------------------- the constraint still bites ------------------ #
        print("\n=== Duplicate real ids are still refused ===")
        real_id = "TXN-DUPLICATE-PROOF"
        r = client.post(
            f"{BASE}/fee-payments/",
            headers=admin,
            json={
                "invoice_id": invoice["id"],
                "amount_paid": 1,
                "payment_date": "2026-12-05",
                "payment_method": "cash",
                "transaction_id": real_id,
            },
        )
        first_dup = r.status_code
        if first_dup == 201:
            created_payments.append(r.json()["id"])
        r = client.post(
            f"{BASE}/fee-payments/",
            headers=admin,
            json={
                "invoice_id": invoice["id"],
                "amount_paid": 1,
                "payment_date": "2026-12-05",
                "payment_method": "cash",
                "transaction_id": real_id,
            },
        )
        check(
            "a genuinely duplicated id is still refused",
            first_dup == 201 and r.status_code == 409,
            (first_dup, r.status_code, str(r.json().get("detail", ""))[:120]),
        )

        # --------------------------- read-only ------------------------------ #
        print("\n=== Read-only ===")
        r = client.get(f"{BASE}/fee-payments/", headers=transport)
        check(
            "a user without view_feepayment cannot list payments",
            r.status_code in (401, 403),
            r.status_code,
        )

    finally:
        cleanup(admin)
        print("\n=== Baselines restored ===")
        for table, expected in baselines.items():
            got = db_scalar(f"SELECT count(*) FROM {table}")
            check(f"{table} back to {expected}", got == expected, got)

        # The invoice we paid against must be exactly as we found it.
        if invoice and before:
            after = db_row(
                "SELECT paid_amount, status FROM fee_invoices WHERE id = :id", id=invoice["id"]
            )
            check(
                "invoice restored to its original amount AND status",
                after == before,
                {"before": before, "after": after},
            )

        # Summarise inside `finally` so an early return (no usable invoice)
        # still reports and still exits non-zero when a check failed.
        failed = [name for name, ok, _ in results if not ok]
        print(f"\n{'=' * 60}")
        print(f"TOTAL: {len(results)}  PASS: {len(results) - len(failed)}  FAIL: {len(failed)}")
        if failed:
            print("Failed checks:")
            for name in failed:
                print("  -", name)
            sys.exit(1)
        print("All fee-payment id checks passed.")


if __name__ == "__main__":
    main()
