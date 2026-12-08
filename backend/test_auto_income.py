"""End-to-end test: every money activity auto-records into Income & Expenses.

Covers:
  * cash store sale -> income (summary, trend, income breakdown)
  * payment-account filter (bank sale hidden from cash filter, vice versa)
  * credit store sale excluded until the parent pays the challan
  * restock -> stock up + auto Expense ("Store Purchases")
  * penalty marked paid -> penalty income (waive -> cleared)
  * wallet FeePayment excluded from fee_collected (no double counting)
  * net = total_income - expenses
Everything created here is cleaned up at the end.
"""
from datetime import date

import requests
from sqlalchemy import create_engine, text

BASE = "http://localhost:8000/api/v1"
DB_URL = "postgresql+psycopg://postgres:Kviram$123@localhost:5432/sms_db"
results = []


def check(name, cond, detail=""):
    results.append((name, bool(cond), detail))
    print(("PASS" if cond else "FAIL"), "-", name, ("| " + str(detail) if detail else ""))


def approx(a, b, tol=0.01):
    return abs(float(a) - float(b)) <= tol


engine = create_engine(DB_URL)

# baseline row counts so cleanup can be verified without assuming an empty DB
with engine.connect() as conn:
    baseline_counts = {
        "penalties": conn.execute(text("SELECT COUNT(*) FROM student_penalties")).scalar(),
        "auto_cats": conn.execute(text(
            "SELECT COUNT(*) FROM expense_categories WHERE name IN ('Store Purchases', 'Store & Stationery')"
        )).scalar(),
        # the school may already have real stock/sales - never assert these to 0
        "items": conn.execute(text("SELECT COUNT(*) FROM inventory_items")).scalar(),
        "sales": conn.execute(text("SELECT COUNT(*) FROM inventory_sales")).scalar(),
    }

# --- login ------------------------------------------------------------------
r = requests.post(f"{BASE}/auth/login", json={"username": "admin", "password": "admin123"}, timeout=15)
check("login as admin", r.status_code == 200, r.status_code)
H = {"Authorization": f"Bearer {r.json()['access_token']}"}

P = {"period": "this_month"}
base = requests.get(f"{BASE}/finance/summary", headers=H, params=P, timeout=15)
check("baseline finance summary", base.status_code == 200, base.status_code)
base = base.json()
b_income, b_exp, b_net = base["income"], base["expenses"], base["net"]

check("baseline has new total_income field", "total_income" in b_income, list(b_income))
check(
    "baseline total_income = fees + store + penalties",
    approx(b_income["total_income"], b_income["fee_collected"] + b_income["store_sales"] + b_income["penalty_income"]),
    b_income["total_income"],
)
check("baseline net uses total_income", approx(b_net, b_income["total_income"] - b_exp["total"]), b_net)

# --- 1. cash store sale (paid via bank) becomes income ----------------------
item = {"name": "Test AutoIncome Pen", "category": "stationery", "unit": "piece",
        "cost_price": 10, "sale_price": 25, "stock_qty": 20, "low_stock_threshold": 2}
r = requests.post(f"{BASE}/inventory/items", headers=H, json=item, timeout=15)
check("create item", r.status_code == 201, f"{r.status_code} {r.text[:150]}")
item = r.json()

r = requests.post(f"{BASE}/inventory/sales", headers=H, json={
    "payment_type": "cash", "payment_method": "bank",
    "items": [{"item_id": item["id"], "quantity": 4}],
}, timeout=15)
check("cash sale paid via bank", r.status_code == 201, f"{r.status_code} {r.text[:200]}")
bank_sale = r.json() if r.status_code == 201 else {}
SALE_TOTAL = 4 * 25
check("sale stores payment_method=bank", bank_sale.get("payment_method") == "bank", bank_sale.get("payment_method"))

s = requests.get(f"{BASE}/finance/summary", headers=H, params=P, timeout=15).json()["income"]
check("store_sales += cash sale", approx(s["store_sales"], b_income["store_sales"] + SALE_TOTAL), s["store_sales"])
check("store_sale_count += 1", s["store_sale_count"] == b_income["store_sale_count"] + 1, s["store_sale_count"])
check("fee_collected unchanged by store sale", approx(s["fee_collected"], b_income["fee_collected"]), s["fee_collected"])
check(
    "total_income += cash sale",
    approx(s["total_income"], b_income["total_income"] + SALE_TOTAL),
    s["total_income"],
)

# --- 2. payment-account filter ---------------------------------------------
s_cash = requests.get(f"{BASE}/finance/summary", headers=H, params={**P, "payment_method": "cash"}, timeout=15).json()["income"]
check(
    "cash filter hides bank store sale",
    approx(s_cash["store_sales"], 0) if b_income["store_sales"] == 0 else approx(s_cash["store_sales"], b_income["store_sales"]),
    s_cash["store_sales"],
)
s_bank = requests.get(f"{BASE}/finance/summary", headers=H, params={**P, "payment_method": "bank"}, timeout=15).json()["income"]
check("bank filter shows bank store sale", approx(s_bank["store_sales"], SALE_TOTAL), s_bank["store_sales"])

# --- 3. income breakdown row ------------------------------------------------
bd = requests.get(f"{BASE}/finance/income-breakdown", headers=H, params=P, timeout=15).json()
row = next((r_ for r_ in bd if r_["key"] == "store_sales"), None)
check("breakdown has Store Sales row", row is not None, [r_["label"] for r_ in bd])
if row:
    check("Store Sales amount (baseline + this sale)", approx(row["amount"], b_income["store_sales"] + SALE_TOTAL), row["amount"])
    check("Store Sales count (baseline + 1)", row["count"] == b_income["store_sale_count"] + 1, row["count"])

# --- 4. credit sale excluded until paid ------------------------------------
r = requests.get(f"{BASE}/students/", headers=H, params={"limit": 5}, timeout=15)
students = r.json() if r.status_code == 200 else []
check("list students for credit sale", len(students) > 0, len(students))
student = students[0]

r = requests.post(f"{BASE}/inventory/sales", headers=H, json={
    "payment_type": "credit", "student_id": student["id"],
    "items": [{"item_id": item["id"], "quantity": 3}],
}, timeout=15)
check("credit sale created", r.status_code == 201, f"{r.status_code} {r.text[:200]}")
credit_sale = r.json() if r.status_code == 201 else {}

s2 = requests.get(f"{BASE}/finance/summary", headers=H, params=P, timeout=15).json()["income"]
check(
    "credit sale NOT counted as income yet",
    approx(s2["store_sales"], s["store_sales"]),
    f"{s2['store_sales']} (expected {s['store_sales']})",
)
check("credit sale still raises total_income by 0", approx(s2["total_income"], s["total_income"]), s2["total_income"])

# --- 5. trend includes store sales -----------------------------------------
tr = requests.get(f"{BASE}/finance/trend", headers=H, params=P, timeout=15).json()
bucket = f"{date.today().year:04d}-{date.today().month:02d}"
month = next((rw for rw in tr["rows"] if rw["month"] == bucket), None)
check("trend has current month bucket", month is not None, bucket)
if month:
    # baseline trend was not captured earlier; verify the store sale landed inside month income
    check(
        "trend month income >= store sale total",
        month["income"] >= SALE_TOTAL - 0.01,
        month["income"],
    )

# --- 6. restock -> stock up + auto expense ----------------------------------
r = requests.post(f"{BASE}/inventory/items/{item['id']}/restock", headers=H, json={
    "quantity": 10, "unit_cost": 10, "payment_method": "cash",
}, timeout=15)
check("restock accepted", r.status_code == 200, f"{r.status_code} {r.text[:250]}")
restocked = r.json() if r.status_code == 200 else {}
# sold 4 + 3 = 7, so 20 - 7 = 13, + 10 = 23
check("stock raised by restock", approx(restocked.get("stock_qty", 0), 23), restocked.get("stock_qty"))

RESTOCK_AMOUNT = 10 * 10
e = requests.get(f"{BASE}/finance/summary", headers=H, params=P, timeout=15).json()["expenses"]
check(
    "restock purchase recorded as expense",
    approx(e["operational"], b_exp["operational"] + RESTOCK_AMOUNT),
    f"{e['operational']} (expected {b_exp['operational'] + RESTOCK_AMOUNT})",
)

ebd = requests.get(f"{BASE}/finance/expense-breakdown", headers=H, params=P, timeout=15).json()
erow = next((r_ for r_ in ebd if r_["label"] == "Store Purchases"), None)
check("expense breakdown has Store Purchases", erow is not None, [r_["label"] for r_ in ebd])
if erow:
    check("Store Purchases amount", approx(erow["amount"], RESTOCK_AMOUNT), erow["amount"])

# invalid payment method rejected
r = requests.post(f"{BASE}/inventory/items/{item['id']}/restock", headers=H,
                  json={"quantity": 1, "payment_method": "bitcoin"}, timeout=15)
check("restock rejects unknown payment method", r.status_code == 400, r.status_code)

# --- 7. penalty marked paid -> income ---------------------------------------
r = requests.post(f"{BASE}/penalties/", headers=H, json={
    "student_id": student["id"], "penalty_type": "other", "amount": 50,
    "reason": "auto income test",
}, timeout=15)
check("create penalty", r.status_code == 201, f"{r.status_code} {r.text[:200]}")
penalty = r.json() if r.status_code == 201 else {}

before_pen = requests.get(f"{BASE}/finance/summary", headers=H, params=P, timeout=15).json()["income"]
check("unpaid penalty not counted", approx(before_pen["penalty_income"], b_income["penalty_income"]), before_pen["penalty_income"])

r = requests.patch(f"{BASE}/penalties/{penalty['id']}", headers=H, json={"status": "paid"}, timeout=15)
check("penalty marked paid", r.status_code == 200 and r.json()["status"] == "paid", r.status_code)

s3 = requests.get(f"{BASE}/finance/summary", headers=H, params=P, timeout=15).json()["income"]
check(
    "penalty income added",
    approx(s3["penalty_income"], b_income["penalty_income"] + 50),
    s3["penalty_income"],
)
check("penalty_count added", s3["penalty_count"] == b_income["penalty_count"] + 1, s3["penalty_count"])
check(
    "total_income = fees + store + penalties",
    approx(s3["total_income"], s3["fee_collected"] + s3["store_sales"] + s3["penalty_income"]),
    s3["total_income"],
)

bd2 = requests.get(f"{BASE}/finance/income-breakdown", headers=H, params=P, timeout=15).json()
prow = next((r_ for r_ in bd2 if r_["key"] == "penalties"), None)
check("breakdown has Penalty Collections row", prow is not None, [r_["label"] for r_ in bd2])

# waive -> income cleared
r = requests.patch(f"{BASE}/penalties/{penalty['id']}", headers=H, json={"status": "waived"}, timeout=15)
check("penalty waived", r.status_code == 200 and r.json()["status"] == "waived", r.status_code)
s4 = requests.get(f"{BASE}/finance/summary", headers=H, params=P, timeout=15).json()["income"]
check("waived penalty removed from income", approx(s4["penalty_income"], b_income["penalty_income"]), s4["penalty_income"])

# --- 8. wallet FeePayment excluded from fee_collected -----------------------
with engine.connect() as conn:
    inv = conn.execute(text(
        "SELECT id FROM fee_invoices WHERE school_id = 1 ORDER BY id LIMIT 1"
    )).first()
check("found an invoice for wallet test", inv is not None, inv)

if inv:
    with engine.begin() as conn:
        wid = conn.execute(text(
            "INSERT INTO fee_payments (amount_paid, payment_date, payment_method, invoice_id, school_id, created_at, updated_at) "
            "VALUES (:amt, :d, 'wallet', :inv, 1, now(), now()) RETURNING id"
        ), {"amt": 444, "d": date.today().isoformat(), "inv": inv[0]}).scalar()

    w = requests.get(f"{BASE}/finance/summary", headers=H, params=P, timeout=15).json()["income"]
    check(
        "wallet payment NOT double-counted as fee income",
        approx(w["fee_collected"], b_income["fee_collected"]),
        f"{w['fee_collected']} (expected {b_income['fee_collected']})",
    )
    check("wallet absent from by_method", all(m["payment_method"] != "wallet" for m in w["by_method"]),
          [m["payment_method"] for m in w["by_method"]])
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM fee_payments WHERE id = :id"), {"id": wid})

# --- 9. invalid payment method on sale --------------------------------------
r = requests.post(f"{BASE}/inventory/sales", headers=H, json={
    "payment_type": "cash", "payment_method": "bitcoin",
    "items": [{"item_id": item["id"], "quantity": 1}],
}, timeout=15)
check("sale rejects unknown payment method", r.status_code == 400, r.status_code)

# ============ cleanup ============
# collect ids created in this run
sale_id_list = [bank_sale.get("id"), credit_sale.get("id")]
sale_id_list = [i for i in sale_id_list if i]
expense_ids = []
with engine.begin() as conn:
    if sale_id_list:
        marks = ",".join(str(i) for i in sale_id_list)
        conn.execute(text(f"""
            DELETE FROM fee_invoices WHERE id IN (
                SELECT invoice_id FROM inventory_sales WHERE id IN ({marks}) AND invoice_id IS NOT NULL
            )
        """))
        conn.execute(text(f"DELETE FROM inventory_sale_items WHERE sale_id IN ({marks})"))
        conn.execute(text(f"DELETE FROM inventory_sales WHERE id IN ({marks})"))
    # penalty (also clears the paid_at stamp we set)
    if penalty.get("id"):
        conn.execute(text("DELETE FROM student_penalties WHERE id = :id"), {"id": penalty["id"]})
    # the restock expense + its auto-created category (only if nothing else uses it)
    rows = conn.execute(text(
        "SELECT id FROM expenses WHERE school_id = 1 AND description LIKE 'Stock purchase: Test AutoIncome Pen%'"
    )).fetchall()
    expense_ids = [r_[0] for r_ in rows]
    if expense_ids:
        marks = ",".join(str(i) for i in expense_ids)
        conn.execute(text(f"DELETE FROM expenses WHERE id IN ({marks})"))
    conn.execute(text(
        "DELETE FROM expense_categories WHERE school_id = 1 AND name = 'Store Purchases' "
        "AND NOT EXISTS (SELECT 1 FROM expenses e WHERE e.expense_category_id = expense_categories.id)"
    ))
    # fee head auto-created for the credit sale's khata invoice (only if unused)
    conn.execute(text(
        "DELETE FROM fee_heads WHERE school_id = 1 AND name = 'Store & Stationery' "
        "AND NOT EXISTS (SELECT 1 FROM fee_invoices fi WHERE fi.fee_head_id = fee_heads.id)"
    ))
    if item.get("id"):
        conn.execute(text("DELETE FROM inventory_items WHERE id = :id"), {"id": item["id"]})

# verify DB is clean again
with engine.connect() as conn:
    left_sales = conn.execute(text("SELECT COUNT(*) FROM inventory_sales")).scalar()
    left_items = conn.execute(text("SELECT COUNT(*) FROM inventory_items")).scalar()
    left_pen = conn.execute(text("SELECT COUNT(*) FROM student_penalties")).scalar()
    left_cat = conn.execute(text(
        "SELECT COUNT(*) FROM expense_categories WHERE name IN ('Store Purchases', 'Store & Stationery')"
    )).scalar()
check("cleanup: inventory sales back to baseline", left_sales == baseline_counts["sales"], left_sales)
check("cleanup: inventory items back to baseline", left_items == baseline_counts["items"], left_items)
check("cleanup: penalties back to baseline", left_pen == baseline_counts["penalties"], left_pen)
check("cleanup: auto categories removed", left_cat == baseline_counts["auto_cats"], left_cat)

# summary still healthy after cleanup
s_final = requests.get(f"{BASE}/finance/summary", headers=H, params=P, timeout=15).json()["income"]
check("post-cleanup store_sales back to baseline", approx(s_final["store_sales"], b_income["store_sales"]), s_final["store_sales"])
check("post-cleanup total_income consistent",
      approx(s_final["total_income"], s_final["fee_collected"] + s_final["store_sales"] + s_final["penalty_income"]),
      s_final["total_income"])

failed = [n for n, ok, _ in results if not ok]
print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
if failed:
    print("FAILED:", *failed, sep="\n  - ")
raise SystemExit(1 if failed else 0)
