"""End-to-end test for the Inventory module (items, cash sales, credit khata posting)."""
from datetime import date

import requests

BASE = "http://localhost:8000/api/v1"
results = []


def check(name, cond, detail=""):
    results.append((name, bool(cond), detail))
    print(("PASS" if cond else "FAIL"), "-", name, ("| " + str(detail) if detail else ""))


# --- login as school admin -------------------------------------------------
r = requests.post(f"{BASE}/auth/login", json={"username": "admin", "password": "admin123"}, timeout=15)
check("login as admin", r.status_code == 200, r.status_code)
H = {"Authorization": f"Bearer {r.json()['access_token']}"}

# --- baseline (the school may already have real stock/sales) ---------------
_s = requests.get(f"{BASE}/inventory/summary", headers=H, timeout=15)
BASE_CREDIT = _s.json().get("credit_outstanding", 0) if _s.status_code == 200 else 0
BASE_MONTH_SALES = _s.json().get("sales_this_month", 0) if _s.status_code == 200 else 0
_r = requests.get(f"{BASE}/inventory/sales", headers=H, timeout=15)
BASE_SALES = len(_r.json()) if _r.status_code == 200 else 0
_r = requests.get(f"{BASE}/inventory/sales", headers=H, params={"payment_type": "credit"}, timeout=15)
BASE_CREDIT_SALES = len(_r.json()) if _r.status_code == 200 else 0

# --- items CRUD ------------------------------------------------------------
r = requests.get(f"{BASE}/inventory/items", headers=H, timeout=15)
check("list items starts empty-ish", r.status_code == 200, r.status_code)

items = [
    {"name": "Test Uniform Shirt", "category": "uniform", "unit": "piece", "cost_price": 300, "sale_price": 500, "stock_qty": 10, "low_stock_threshold": 3},
    {"name": "Test Notebook 100pg", "category": "notebook", "unit": "piece", "cost_price": 40, "sale_price": 80, "stock_qty": 50, "low_stock_threshold": 10},
    {"name": "Test Blue Pen", "category": "stationery", "unit": "piece", "cost_price": 8, "sale_price": 15, "stock_qty": 100, "low_stock_threshold": 20},
]
created = []
for it in items:
    r = requests.post(f"{BASE}/inventory/items", headers=H, json=it, timeout=15)
    check(f"create item {it['name']}", r.status_code == 201, f"{r.status_code} {r.text[:120]}")
    if r.status_code == 201:
        created.append(r.json())

# duplicate name rejected
r = requests.post(f"{BASE}/inventory/items", headers=H, json={"name": "test uniform shirt"}, timeout=15)
check("duplicate item name rejected", r.status_code == 400, r.status_code)

# patch item price
if created:
    r = requests.patch(f"{BASE}/inventory/items/{created[0]['id']}", headers=H, json={"sale_price": 550}, timeout=15)
    check("patch item price", r.status_code == 200 and r.json()["sale_price"] == 550, r.status_code)

# --- get a student for credit sale ----------------------------------------
r = requests.get(f"{BASE}/students/", headers=H, params={"limit": 5}, timeout=15)
students = r.json() if r.status_code == 200 else []
check("list students", len(students) > 0, len(students))
student = students[0]

# --- cash sale -------------------------------------------------------------
shirt = created[0]
r = requests.post(f"{BASE}/inventory/sales", headers=H, json={
    "payment_type": "cash",
    "items": [{"item_id": shirt["id"], "quantity": 2}],
    "notes": "test cash sale",
}, timeout=15)
check("create cash sale", r.status_code == 201, f"{r.status_code} {r.text[:200]}")
cash_sale = r.json() if r.status_code == 201 else {}
if cash_sale:
    check("cash sale number format", cash_sale["sale_number"].startswith("SAL-"), cash_sale["sale_number"])
    check("cash sale total = 1100", cash_sale["total_amount"] == 1100, cash_sale["total_amount"])
    check("cash sale paid in full", cash_sale["paid_amount"] == cash_sale["total_amount"], cash_sale["paid_amount"])
    check("cash sale no invoice", cash_sale["invoice_id"] is None, cash_sale["invoice_id"])
    check("cash sale has line items", len(cash_sale["items"]) == 1 and cash_sale["items"][0]["quantity"] == 2, cash_sale["items"])

# stock decremented 10 -> 8
r = requests.get(f"{BASE}/inventory/items", headers=H, params={"search": "Uniform"}, timeout=15)
row = next((i for i in r.json() if i["id"] == shirt["id"]), None)
check("stock decremented 10->8", row and row["stock_qty"] == 8, row and row["stock_qty"])

# --- credit sale -----------------------------------------------------------
nb = created[1]
r = requests.post(f"{BASE}/inventory/sales", headers=H, json={
    "payment_type": "credit",
    "student_id": student["id"],
    "items": [{"item_id": nb["id"], "quantity": 5}],
    # Must be inside the current month: sales_this_month filters on it, and the
    # khata invoice's due date (sale + 30 days) has to stay in the future or
    # the invoice is reported overdue rather than pending.
    "sale_date": date.today().isoformat(),
}, timeout=15)
check("create credit sale", r.status_code == 201, f"{r.status_code} {r.text[:300]}")
credit_sale = r.json() if r.status_code == 201 else {}
if credit_sale:
    check("credit sale total = 400", credit_sale["total_amount"] == 400, credit_sale["total_amount"])
    check("credit sale unpaid", credit_sale["paid_amount"] == 0, credit_sale["paid_amount"])
    check("credit sale has invoice", credit_sale["invoice_id"] is not None, credit_sale["invoice_id"])
    check("invoice number INV-STORE-", (credit_sale.get("invoice_number") or "").startswith("INV-STORE-"), credit_sale.get("invoice_number"))
    check("invoice status pending", credit_sale.get("invoice_status") == "pending", credit_sale.get("invoice_status"))
    check("invoice balance 400", credit_sale.get("invoice_balance") == 400, credit_sale.get("invoice_balance"))
    check("credit sale student_name", bool(credit_sale.get("student_name")), credit_sale.get("student_name"))

# credit sale without student rejected
r = requests.post(f"{BASE}/inventory/sales", headers=H, json={
    "payment_type": "credit", "items": [{"item_id": nb["id"], "quantity": 1}],
}, timeout=15)
check("credit without student rejected", r.status_code == 400, f"{r.status_code} {r.json().get('detail', '')[:80]}")

# insufficient stock rejected
r = requests.post(f"{BASE}/inventory/sales", headers=H, json={
    "payment_type": "cash", "items": [{"item_id": shirt["id"], "quantity": 999}],
}, timeout=15)
check("insufficient stock rejected", r.status_code == 400, f"{r.status_code} {r.json().get('detail', '')[:80]}")

# unknown item rejected
r = requests.post(f"{BASE}/inventory/sales", headers=H, json={
    "payment_type": "cash", "items": [{"item_id": 999999, "quantity": 1}],
}, timeout=15)
check("unknown item rejected", r.status_code == 404, r.status_code)

# unit_price override
pen = created[2]
r = requests.post(f"{BASE}/inventory/sales", headers=H, json={
    "payment_type": "cash", "items": [{"item_id": pen["id"], "quantity": 3, "unit_price": 10}],
}, timeout=15)
check("unit_price override honored", r.status_code == 201 and r.json()["total_amount"] == 30,
      f"{r.status_code} {r.json().get('total_amount') if r.status_code == 201 else r.text[:120]}")
price_sale = r.json() if r.status_code == 201 else {}

# duplicate lines merged (2 + 3 of same item)
r = requests.post(f"{BASE}/inventory/sales", headers=H, json={
    "payment_type": "cash",
    "items": [{"item_id": pen["id"], "quantity": 2}, {"item_id": pen["id"], "quantity": 3}],
}, timeout=15)
check("duplicate lines merged (5 pens, 75)", r.status_code == 201 and r.json()["total_amount"] == 75,
      f"{r.status_code} {r.json().get('total_amount') if r.status_code == 201 else r.text[:150]}")
merged_sale = r.json() if r.status_code == 201 else {}

# --- summary ---------------------------------------------------------------
r = requests.get(f"{BASE}/inventory/summary", headers=H, timeout=15)
s = r.json() if r.status_code == 200 else {}
check("summary ok", r.status_code == 200, r.status_code)
check("summary total_items >= 3", s.get("total_items", 0) >= 3, s.get("total_items"))
check("summary credit_outstanding = baseline + 400", s.get("credit_outstanding") == BASE_CREDIT + 400, s.get("credit_outstanding"))
check("summary sales_this_month = baseline + 1605 (1100+30+75 cash + 400 credit)", s.get("sales_this_month") == BASE_MONTH_SALES + 1605, s.get("sales_this_month"))

# --- sales list + detail ---------------------------------------------------
r = requests.get(f"{BASE}/inventory/sales", headers=H, timeout=15)
sales = r.json() if r.status_code == 200 else []
check("list sales = baseline + 4", len(sales) == BASE_SALES + 4, len(sales))
r = requests.get(f"{BASE}/inventory/sales/{sales[0]['id']}", headers=H, timeout=15)
check("sale detail", r.status_code == 200 and len(r.json()["items"]) >= 1, r.status_code)
r = requests.get(f"{BASE}/inventory/sales", headers=H, params={"payment_type": "credit"}, timeout=15)
check("filter credit sales", r.status_code == 200 and len(r.json()) == BASE_CREDIT_SALES + 1, len(r.json()))

# --- the credit invoice must be visible in the fee khata -------------------
r = requests.get(f"{BASE}/fee-invoices/", headers=H, params={"student_id": student["id"]}, timeout=15)
invs = r.json() if r.status_code == 200 else []
# match THIS run's invoice (the student may already have other store credit)
store_inv = next(
    (i for i in invs if i.get("invoice_number") == credit_sale.get("invoice_number")),
    None,
)
check("credit invoice visible in fee invoices (khata)", store_inv is not None,
      f"{r.status_code} count={len(invs)}")
if store_inv:
    check("khata invoice amount 400", store_inv["amount"] == 400, store_inv["amount"])
    check("khata invoice unpaid", store_inv["status"] == "pending" and store_inv["paid_amount"] == 0,
          (store_inv["status"], store_inv["paid_amount"]))

# --- delete semantics ------------------------------------------------------
r = requests.delete(f"{BASE}/inventory/items/{pen['id']}", headers=H, timeout=15)
check("delete sold item -> soft (is_active False)", r.status_code == 200 and r.json()["is_active"] is False,
      f"{r.status_code} {r.json().get('is_active') if r.status_code == 200 else r.text[:100]}")
never_sold = requests.post(f"{BASE}/inventory/items", headers=H,
                           json={"name": "Test Never Sold Eraser", "category": "stationery", "stock_qty": 5}, timeout=15)
if never_sold.status_code == 201:
    eid = never_sold.json()["id"]
    r = requests.delete(f"{BASE}/inventory/items/{eid}", headers=H, timeout=15)
    gone = requests.get(f"{BASE}/inventory/items", headers=H, params={"search": "Never Sold"}, timeout=15)
    check("delete never-sold item -> hard", r.status_code == 200 and len(gone.json()) == 0,
          f"{r.status_code} remaining={len(gone.json())}")

# --- superadmin platform behavior -----------------------------------------
r = requests.post(f"{BASE}/auth/login", json={"username": "superadmin", "password": "SuperAdmin@123"}, timeout=15)
SH = {"Authorization": f"Bearer {r.json()['access_token']}"}
r = requests.get(f"{BASE}/inventory/items", headers=SH, timeout=15)
check("superadmin can list (platform view)", r.status_code == 200 and len(r.json()) >= 2, f"{r.status_code} n={len(r.json()) if r.status_code == 200 else '?'}")
r = requests.post(f"{BASE}/inventory/items", headers=SH, json={"name": "Test Super Item"}, timeout=15)
check("superadmin create without school -> clear 400", r.status_code == 400 and "not linked to a school" in r.json().get("detail", ""), f"{r.status_code} {r.json().get('detail', '')[:70]}")
r = requests.post(f"{BASE}/inventory/items", headers=SH, params={"school_id": 1}, json={"name": "Test Super Item", "stock_qty": 1}, timeout=15)
check("superadmin create with ?school_id=1 works", r.status_code == 201, f"{r.status_code} {r.text[:120]}")
super_item = r.json() if r.status_code == 201 else {}

# --- permission enforcement ------------------------------------------------
r = requests.post(f"{BASE}/auth/login", json={"username": "student1", "password": "student123"}, timeout=15)
STH = {"Authorization": f"Bearer {r.json()['access_token']}"}
r = requests.get(f"{BASE}/inventory/items", headers=STH, timeout=15)
check("student blocked from inventory", r.status_code == 403, r.status_code)

# --- cleanup: remove everything this run created (school's real data stays) --
try:
    from sqlalchemy import create_engine, text as _text

    _eng = create_engine(
        "postgresql+psycopg://postgres:Kviram$123@localhost:5432/sms_db"
    )
    sale_ids = [
        s_.get("id")
        for s_ in (cash_sale, credit_sale, price_sale, merged_sale)
        if s_.get("id")
    ]
    item_ids = [i["id"] for i in created if i.get("id")]
    if super_item.get("id"):
        item_ids.append(super_item["id"])
    with _eng.begin() as _c:
        if sale_ids:
            _m = ",".join(str(i) for i in sale_ids)
            _c.execute(_text(
                f"DELETE FROM fee_invoices WHERE id IN ("
                f"SELECT invoice_id FROM inventory_sales WHERE id IN ({_m}) AND invoice_id IS NOT NULL)"
            ))
            _c.execute(_text(f"DELETE FROM inventory_sale_items WHERE sale_id IN ({_m})"))
            _c.execute(_text(f"DELETE FROM inventory_sales WHERE id IN ({_m})"))
        if item_ids:
            _m = ",".join(str(i) for i in item_ids)
            _c.execute(_text(f"DELETE FROM inventory_items WHERE id IN ({_m})"))
    print("cleanup: this run's sales/items/invoices removed")
except Exception as _exc:  # pragma: no cover - cleanup is best effort
    print("cleanup skipped:", _exc)

# =========================================================================
print()
fails = [x for x in results if not x[1]]
print(f"TOTAL {len(results)} | PASS {len(results) - len(fails)} | FAIL {len(fails)}")
for name, _, detail in fails:
    print("  FAILED:", name, "|", detail)
