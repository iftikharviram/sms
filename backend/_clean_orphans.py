"""Remove the 24 orphan fee invoices a pytest pass leaves behind.

`tests/test_transport_fee.py` calls POST /fee-invoices/generate-monthly and
then dies before its own cleanup, so every `pytest tests` run adds 24 invoices
(`INV-1-1-<1..24>-3-202612`, period 2026-12) that nothing references. Three
script suites hardcode `fee_invoices == 153` and go red on the next run.

This script refuses to delete anything that is not provably orphaned:

  * the row must match the orphan pattern;
  * it must have no fee_payment, no fee_challan link and no ledger row;
  * `paid_amount` and `fine_amount` must be zero (no money moved).

Prints what it removed and the resulting count. Idempotent.
"""

import sys

sys.path.insert(0, ".")

from sqlalchemy import create_engine, text

engine = create_engine("postgresql+psycopg://postgres:Kviram$123@localhost:5432/sms_db")
PRED = "invoice_number LIKE 'INV-1-1-%-3-202612'"


def one(sql: str):
    with engine.connect() as conn:
        row = conn.execute(text(sql)).first()
        return row[0] if row else None


def rows(sql: str):
    with engine.connect() as conn:
        return [tuple(r) for r in conn.execute(text(sql)).all()]


candidates = rows(f"SELECT id FROM fee_invoices WHERE {PRED} ORDER BY id")
if not candidates:
    print("No orphan invoices present - nothing to do.")
    sys.exit(0)

ids = ", ".join(str(i) for i, in candidates)
print(f"Considering {len(candidates)} candidate rows: {ids}")

unsafe = []
unsafe.append(("payments", one(
    f"SELECT count(*) FROM fee_payments WHERE invoice_id IN ({ids})"
)))
unsafe.append(("challan links", one(
    f"SELECT count(*) FROM fee_challan_invoices WHERE invoice_id IN ({ids})"
)))
unsafe.append(("ledger rows", one(
    f"SELECT count(*) FROM financial_transactions "
    f"WHERE source_type = 'fee_invoice' AND source_id IN ({ids})"
)))
unsafe.append(("nonzero paid/fine", one(
    f"SELECT count(*) FROM fee_invoices WHERE id IN ({ids}) "
    f"AND (paid_amount <> 0 OR fine_amount <> 0)"
)))
unsafe.append(("non-pending status", one(
    f"SELECT count(*) FROM fee_invoices WHERE id IN ({ids}) AND status <> 'pending'"
)))

blocked = [(name, n) for name, n in unsafe if n]
if blocked:
    print("REFUSING - these rows are not provably orphaned:")
    for name, n in blocked:
        print(f"  {name}: {n}")
    sys.exit(1)

print("All safety probes passed (0 payments, 0 links, 0 ledger, 0 money, all pending).")

with engine.begin() as conn:
    deleted = conn.execute(text(f"DELETE FROM fee_invoices WHERE {PRED}")).rowcount

print(f"Deleted {deleted} orphan invoices.")
print("fee_invoices now:", one("SELECT count(*) FROM fee_invoices"))
print("fee_challans now:", one("SELECT count(*) FROM fee_challans"))
print("fee_payments now:", one("SELECT count(*) FROM fee_payments"))
print("financial_transactions now:", one("SELECT count(*) FROM financial_transactions"))
