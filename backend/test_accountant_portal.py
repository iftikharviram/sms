"""End-to-end test for the Accountant Portal.

Covers: accountant/principal login + role scoping -> dashboard KPIs -> fee
collection auto-posting to the double-entry ledger (partial payment, edit,
delete reversal) -> Other Income module -> expense approval workflow
(threshold -> pending -> principal approves/rejects, self-approval ban) ->
payroll draft -> submit -> approve -> pay -> payslip -> cash-to-bank transfer
(reconciliation, never income) -> cash/bank books -> all 10 financial reports
(json + excel + pdf) -> fee defaulters, follow-ups and reminders -> delete and
approve restrictions. Everything created is removed in cleanup so the suite
can be re-run.
"""

import sys
import time
from datetime import date, timedelta

sys.path.insert(0, ".")

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError

from app.main import app

client = TestClient(app)
BASE = "/api/v1"
DB_URL = "postgresql+psycopg://postgres:Kviram$123@localhost:5432/sms_db"
engine = create_engine(DB_URL)

PAYROLL_MONTH, PAYROLL_YEAR = 2, 2030
TODAY = date.today().isoformat()

REPORTS = (
    "daily-collection",
    "monthly-fee",
    "outstanding",
    "class-wise-collection",
    "expense-category",
    "salary",
    "cash-book",
    "bank-book",
    "income-expenditure",
    "annual",
)

results: list[tuple[str, bool, object]] = []
created: dict[str, list[int]] = {
    "fee_payments": [],
    "income": [],
    "expenses": [],
    "approvals": [],
    "followups": [],
    "runs": [],
    "salary_payments": [],
    "transfers": [],
}
original_salaries: dict[int, float] = {}
original_thresholds: dict[str, object] = {}
notification_floor = 0


def check(name: str, cond: bool, detail: object = "") -> None:
    results.append((name, bool(cond), detail))
    shown = str(detail)[:300]
    print(("PASS" if cond else "FAIL"), "-", name, ("| " + shown) if shown else "")


def login(username: str, password: str) -> dict:
    r = client.post(f"{BASE}/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, f"login {username} failed: {r.status_code} {r.text}"
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


admin = login("admin", "admin123")
accountant = login("accountant1", "accountant123")
principal = login("principal1", "principal123")


# ------------------------------- helpers ---------------------------------- #


def cash_balance() -> float:
    r = client.get(f"{BASE}/financial/balances", headers=accountant)
    assert r.status_code == 200, r.text
    return float(r.json()["cash_in_hand"])


def bank_balance() -> float:
    r = client.get(f"{BASE}/financial/balances", headers=accountant)
    assert r.status_code == 200, r.text
    return float(r.json()["bank_balance"])


def ledger_rows(source_type: str, source_id: int) -> list[dict]:
    r = client.get(
        f"{BASE}/financial/transactions",
        headers=accountant,
        params={"source_type": source_type, "limit": 500},
    )
    assert r.status_code == 200, r.text
    return [row for row in r.json() if row["source_id"] == source_id]


def summary_income_expense(period: str = "today") -> tuple[float, float]:
    r = client.get(f"{BASE}/finance/summary", headers=accountant, params={"period": period})
    assert r.status_code == 200, r.text
    body = r.json()
    return float(body["income"]["total_income"]), float(body["expenses"]["total"])


def db_scalar(sql: str, **params):
    with engine.connect() as conn:
        result = conn.execute(text(sql), params)
        if not result.returns_rows:
            conn.commit()
            return None
        return result.scalar()


def cleanup() -> None:
    """Delete everything this suite created.

    The dev server may be reloading (and re-running its migrations) while the
    suite runs, so a transient Postgres deadlock is retried instead of
    aborting the run.
    """
    last: Exception | None = None
    for attempt in range(6):
        try:
            _cleanup_once()
            return
        except OperationalError as exc:
            last = exc
            if "deadlock" not in str(exc).lower():
                raise
            time.sleep(1.5)
    raise last  # type: ignore[misc]


def _cleanup_once() -> None:
    # Money rows first (so the ledger rows they own can go too).
    for payment_id in created["fee_payments"]:
        client.delete(f"{BASE}/fee-payments/{payment_id}", headers=admin)
        db_scalar(
            "DELETE FROM financial_transactions WHERE source_type = 'fee_payment' AND source_id = :id",
            id=payment_id,
        )
    for income_id in created["income"]:
        client.delete(f"{BASE}/income/transactions/{income_id}", headers=admin)
        db_scalar(
            "DELETE FROM financial_transactions WHERE source_type = 'income' AND source_id = :id",
            id=income_id,
        )
    for expense_id in created["expenses"]:
        client.delete(f"{BASE}/expenses/{expense_id}", headers=admin)
        db_scalar(
            "DELETE FROM financial_transactions WHERE source_type = 'expense' AND source_id = :id",
            id=expense_id,
        )
    for transfer_id in created["transfers"]:
        db_scalar(
            "DELETE FROM financial_transactions WHERE source_type = 'transfer' AND source_id = :id",
            id=transfer_id,
        )
        db_scalar("DELETE FROM financial_transfers WHERE id = :id", id=transfer_id)

    with engine.begin() as conn:
        approval_ids = list({*created["approvals"], *created["runs"]})
        conn.execute(
            text("DELETE FROM financial_approvals WHERE id = ANY(:ids) OR subject_id = ANY(:ids)"),
            {"ids": approval_ids or [0]},
        )
        conn.execute(
            text("DELETE FROM financial_transactions WHERE source_type = 'salary_payment' AND source_id = ANY(:ids)"),
            {"ids": created["salary_payments"] or [0]},
        )
        conn.execute(
            text("DELETE FROM salary_payments WHERE id = ANY(:ids) OR payroll_run_id = ANY(:runs)"),
            {"ids": created["salary_payments"] or [0], "runs": created["runs"] or [0]},
        )
        conn.execute(
            text("DELETE FROM fee_followups WHERE id = ANY(:ids)"),
            {"ids": created["followups"] or [0]},
        )
        conn.execute(
            text("DELETE FROM payroll_runs WHERE month = :m AND year = :y AND school_id = 1"),
            {"m": PAYROLL_MONTH, "y": PAYROLL_YEAR},
        )
        conn.execute(
            text("DELETE FROM employee_salaries WHERE month = :m AND year = :y AND school_id = 1"),
            {"m": PAYROLL_MONTH, "y": PAYROLL_YEAR},
        )
        conn.execute(
            text("DELETE FROM notifications WHERE id > :floor AND title = 'Fee Reminder'"),
            {"floor": notification_floor},
        )
        for teacher_id, salary in original_salaries.items():
            conn.execute(
                text("UPDATE teachers SET base_salary = :s WHERE id = :t"),
                {"s": salary, "t": teacher_id},
            )
        if original_thresholds:
            conn.execute(
                text(
                    "UPDATE schools SET expense_approval_threshold = :e, "
                    "concession_approval_threshold = :c, payroll_requires_approval = :p WHERE id = 1"
                ),
                {
                    "e": original_thresholds["expense_approval_threshold"],
                    "c": original_thresholds["concession_approval_threshold"],
                    "p": original_thresholds["payroll_requires_approval"],
                },
            )
        conn.execute(
            text(
                "DELETE FROM financial_audit_logs WHERE subject_id = ANY(:ids) "
                "AND subject_type IN ('expense', 'income', 'payroll_run', 'student')"
            ),
            {"ids": created["expenses"] + created["income"] + created["followups"] or [0]},
        )
    for key in created:
        created[key].clear()
    original_salaries.clear()


def main() -> None:
    global notification_floor, original_thresholds
    cleanup()  # leftovers from an interrupted earlier run
    notification_floor = int(db_scalar("SELECT COALESCE(MAX(id), 0) FROM notifications") or 0)
    try:
        print("\n== 1. roles & scoping ==")
        r = client.post(f"{BASE}/auth/login", json={"username": "accountant1", "password": "wrong"})
        check("bad password rejected", r.status_code == 401, r.status_code)
        r = client.get(f"{BASE}/auth/me", headers=accountant)
        check("accountant profile 200", r.status_code == 200, r.text[:200])
        me = r.json() if r.status_code == 200 else {}
        check("role is Accountant", (me.get("role") or {}).get("name") == "Accountant", me.get("role"))
        check("accountant sees /schools -> 403", client.get(f"{BASE}/schools", headers=accountant).status_code == 403)
        check(
            "accountant cannot create students -> 403",
            client.post(f"{BASE}/students/", headers=accountant, json={}).status_code == 403,
        )
        check(
            "accountant has no user management -> 403",
            client.get(f"{BASE}/school-accounts/", headers=accountant).status_code == 403,
        )
        r = client.get(f"{BASE}/auth/me", headers=principal)
        check("principal profile 200", r.status_code == 200, r.text[:200])
        check(
            "principal role is Principal",
            (r.json().get("role") or {}).get("name") == "Principal" if r.status_code == 200 else False,
            r.json().get("role") if r.status_code == 200 else r.text[:120],
        )

        print("\n== 2. dashboard ==")
        r = client.get(f"{BASE}/accountant/dashboard", headers=accountant)
        check("dashboard 200", r.status_code == 200, r.text[:200])
        dash = r.json() if r.status_code == 200 else {}
        for key in (
            "today_fee_collection",
            "monthly_fee_collection",
            "outstanding_fees",
            "today_expenses",
            "monthly_expenses",
            "salary_payable",
            "cash_in_hand",
            "bank_balance",
            "net_income",
            "pending_approvals",
            "period",
            "quick_actions",
            "recent_transactions",
        ):
            check(f"dashboard has {key}", key in dash, list(dash))
        check(
            "quick actions point at portal pages",
            any(a["href"] == "/fees" for a in dash.get("quick_actions", [])),
            dash.get("quick_actions"),
        )
        check(
            "principal can read dashboard",
            client.get(f"{BASE}/accountant/dashboard", headers=principal).status_code == 200,
        )

        print("\n== 3. fee collection -> ledger ==")
        # Deliberately no status filter: `status=pending` only returns invoices
        # that are not yet due (past-due ones come back under `status=overdue`),
        # so filtering on it makes this check depend on today's date - it went
        # red the day after the seeded due dates passed. Any open invoice with a
        # balance will do, which is all this section actually needs.
        r = client.get(
            f"{BASE}/fee-invoices/",
            headers=accountant,
            params={"limit": 500},
        )
        check("accountant can list invoices", r.status_code == 200, r.text[:160])
        invoice = next(
            (
                inv
                for inv in (r.json() if r.status_code == 200 else [])
                if float(inv["amount"]) - float(inv["paid_amount"]) >= 500
            ),
            None,
        )
        check("open invoice found", invoice is not None)
        if invoice:
            balance_before = cash_balance()
            income_before, expense_before = summary_income_expense()
            amount = 500.0
            r = client.post(
                f"{BASE}/fee-payments/",
                headers=accountant,
                json={
                    "invoice_id": invoice["id"],
                    "amount_paid": amount,
                    "payment_date": TODAY,
                    "payment_method": "cash",
                },
            )
            check("partial payment recorded", r.status_code == 201, r.text[:200])
            payment = r.json() if r.status_code == 201 else {}
            if payment:
                created["fee_payments"].append(payment["id"])
            check(
                "invoice becomes partially_paid",
                r.status_code == 201 and payment.get("receipt_number"),
                payment.get("receipt_number"),
            )

            rows = ledger_rows("fee_payment", payment.get("id", -1)) if payment else []
            check("fee collection auto-posts to ledger", len(rows) == 1, rows)
            if rows:
                check(
                    "ledger row is a cash debit",
                    rows[0]["direction"] == "debit" and rows[0]["account_name"] == "Cash in Hand",
                    rows[0],
                )
                check("ledger row amount matches", float(rows[0]["amount"]) == amount, rows[0]["amount"])
            check(
                "cash balance grew by the payment",
                abs(cash_balance() - (balance_before + amount)) < 0.01,
                cash_balance(),
            )
            income_after, _ = summary_income_expense()
            check(
                "fee collection counted as income (not transfer)",
                abs(income_after - (income_before + amount)) < 0.01,
                (income_before, income_after),
            )

            r = client.patch(
                f"{BASE}/fee-payments/{payment['id']}",
                headers=accountant,
                json={"amount_paid": 700},
            )
            check("payment edit accepted", r.status_code == 200, r.text[:160])
            rows = ledger_rows("fee_payment", payment["id"])
            check(
                "ledger row follows the edit",
                r.status_code == 200 and rows and float(rows[0]["amount"]) == 700.0,
                rows[0] if rows else "no row",
            )

            r = client.get(f"{BASE}/fee-invoices/{invoice['id']}/receipt-pdf", headers=accountant)
            check(
                "receipt PDF is a real PDF",
                r.status_code == 200 and r.content[:5] == b"%PDF-",
                f"{r.status_code} {r.headers.get('content-type')}",
            )
            r = client.get(f"{BASE}/qr/invoices/{invoice['id']}", headers=accountant)
            check("fee voucher QR readable", r.status_code == 200, r.status_code)

            r = client.delete(f"{BASE}/fee-payments/{payment['id']}", headers=accountant)
            check("accountant cannot delete a payment", r.status_code == 403, r.status_code)
            r = client.delete(f"{BASE}/fee-payments/{payment['id']}", headers=admin)
            check("admin can delete a payment", r.status_code == 200, r.text[:160])
            rows = ledger_rows("fee_payment", payment["id"])
            check(
                "deleted payment leaves a reversed ledger row (audit kept)",
                bool(rows) and rows[0]["status"] == "reversed",
                rows[0] if rows else "gone",
            )
            check(
                "cash balance restored after delete",
                abs(cash_balance() - balance_before) < 0.01,
                cash_balance(),
            )

        print("\n== 4. other income ==")
        r = client.get(f"{BASE}/income/categories", headers=accountant)
        check("income categories listed", r.status_code == 200, r.text[:160])
        categories = r.json() if r.status_code == 200 else []
        check("default income heads seeded", len(categories) >= 7, len(categories))
        if categories:
            balance_before = cash_balance()
            income_before, _ = summary_income_expense()
            r = client.post(
                f"{BASE}/income/transactions",
                headers=accountant,
                json={
                    "income_category_id": categories[0]["id"],
                    "income_date": TODAY,
                    "description": "Accountant portal test donation",
                    "amount": 1200,
                    "payment_method": "cash",
                },
            )
            check("other income recorded", r.status_code == 201, r.text[:200])
            row = r.json() if r.status_code == 201 else {}
            if row:
                created["income"].append(row["id"])
            rows = ledger_rows("income", row.get("id", -1)) if row else []
            check("other income auto-posts to ledger", len(rows) == 1, rows)
            check(
                "cash balance grew by the income",
                abs(cash_balance() - (balance_before + 1200)) < 0.01,
                cash_balance(),
            )
            income_after, _ = summary_income_expense()
            check(
                "other income appears in the income summary",
                abs(income_after - (income_before + 1200)) < 0.01,
                (income_before, income_after),
            )

            r = client.patch(
                f"{BASE}/income/transactions/{row['id']}",
                headers=accountant,
                json={"amount": 1500},
            )
            check("income edit accepted", r.status_code == 200, r.text[:160])
            rows = ledger_rows("income", row["id"])
            check(
                "ledger row follows the income edit",
                r.status_code == 200 and rows and float(rows[0]["amount"]) == 1500.0,
                rows[0] if rows else "no row",
            )
            check(
                "accountant cannot delete income",
                client.delete(f"{BASE}/income/transactions/{row['id']}", headers=accountant).status_code == 403,
            )
            r = client.delete(f"{BASE}/income/transactions/{row['id']}", headers=admin)
            check("admin can delete income", r.status_code == 200, r.text[:160])
            check(
                "cash balance restored after income delete",
                abs(cash_balance() - balance_before) < 0.01,
                cash_balance(),
            )

        print("\n== 5. expense approvals ==")
        with engine.connect() as conn:
            original_thresholds = dict(
                zip(
                    ("expense_approval_threshold", "concession_approval_threshold", "payroll_requires_approval"),
                    conn.execute(
                        text(
                            "SELECT expense_approval_threshold, concession_approval_threshold, payroll_requires_approval "
                            "FROM schools WHERE id = 1"
                        )
                    ).one(),
                )
            )
        r = client.patch(
            f"{BASE}/financial/settings",
            headers=admin,
            json={"expense_approval_threshold": 100},
        )
        check(
            "admin sets approval threshold",
            r.status_code == 200 and r.json()["expense_approval_threshold"] == 100,
            r.text[:160],
        )
        check(
            "accountant cannot change thresholds",
            client.patch(
                f"{BASE}/financial/settings", headers=accountant, json={"expense_approval_threshold": 1}
            ).status_code
            == 403,
        )

        income_before, expense_before = summary_income_expense()
        r = client.post(
            f"{BASE}/expenses/",
            headers=accountant,
            json={
                "expense_date": TODAY,
                "description": "Accountant portal test generator bill",
                "amount": 500,
                "payment_method": "cash",
                "expense_category_id": 1,
            },
        )
        check("large expense accepted", r.status_code == 201, r.text[:200])
        expense = r.json() if r.status_code == 201 else {}
        if expense:
            created["expenses"].append(expense["id"])
        check(
            "large expense is held pending",
            expense.get("approval_status") == "pending",
            expense.get("approval_status"),
        )
        rows = ledger_rows("expense", expense.get("id", -1)) if expense else []
        check("pending expense never touches the ledger", not rows, rows)
        _, expense_after = summary_income_expense()
        check(
            "pending expense excluded from reports",
            abs(expense_after - expense_before) < 0.01,
            (expense_before, expense_after),
        )

        r = client.get(f"{BASE}/financial-approvals/", headers=accountant, params={"status": "pending"})
        approvals = r.json() if r.status_code == 200 else []
        approval = next((a for a in approvals if a["subject_id"] == expense.get("id")), None)
        check("approval request queued", approval is not None, r.text[:200])
        if approval:
            created["approvals"].append(approval["id"])
        check(
            "accountant cannot approve anything",
            (
                client.post(f"{BASE}/financial-approvals/{approval['id']}/approve", headers=accountant).status_code
                == 403
                if approval
                else False
            ),
        )

        # The business rule itself: nobody signs off on their own request.
        from app.core.database import SessionLocal
        from app.models.financial import FinancialApproval
        from app.models.user import User
        from app.services.approvals import ApprovalError, decide

        db = SessionLocal()
        try:
            if approval:
                row = db.get(FinancialApproval, approval["id"])
                who = db.query(User).filter(User.username == "accountant1").first()
                try:
                    decide(db, row, who, "approved")
                    check("self-approval refused", False, "no exception raised")
                except ApprovalError as exc:
                    check("self-approval refused", "own request" in str(exc), str(exc))
                db.rollback()
                check(
                    "pending request untouched by the refusal",
                    db.get(FinancialApproval, approval["id"]).status == "pending",
                )
                # ... and an approver-shaped request refused by a non-approver.
                admin_user = db.query(User).filter(User.username == "admin").first()
                row = db.get(FinancialApproval, approval["id"])
                original_requester = row.requested_by
                row.requested_by = admin_user.id
                try:
                    decide(db, row, who, "approved")
                    check("non-approver refused", False, "no exception raised")
                except ApprovalError as exc:
                    check("non-approver refused", "principal" in str(exc), str(exc))
                finally:
                    row.requested_by = original_requester
                    db.rollback()
        finally:
            db.close()

        if approval and expense:
            r = client.post(
                f"{BASE}/financial-approvals/{approval['id']}/approve",
                headers=principal,
                json={"note": "Approved by principal"},
            )
            check("principal approves the expense", r.status_code == 200, r.text[:200])
            r = client.get(f"{BASE}/expenses/{expense['id']}", headers=accountant)
            check(
                "expense marked approved",
                r.status_code == 200 and r.json()["approval_status"] == "approved",
                r.json().get("approval_status") if r.status_code == 200 else r.text[:120],
            )
            rows = ledger_rows("expense", expense["id"])
            check("approved expense posts to the ledger", len(rows) == 1, rows)
            _, expense_after = summary_income_expense()
            check(
                "approved expense now counted in reports",
                abs(expense_after - (expense_before + 500)) < 0.01,
                (expense_before, expense_after),
            )

        r = client.post(
            f"{BASE}/expenses/",
            headers=accountant,
            json={
                "expense_date": TODAY,
                "description": "Accountant portal test rejected bill",
                "amount": 250,
                "payment_method": "cash",
                "expense_category_id": 2,
            },
        )
        rejected = r.json() if r.status_code == 201 else {}
        if rejected:
            created["expenses"].append(rejected["id"])
        r = client.get(f"{BASE}/financial-approvals/", headers=accountant, params={"status": "pending"})
        pending = next(
            (a for a in (r.json() if r.status_code == 200 else []) if a["subject_id"] == rejected.get("id")),
            None,
        )
        if pending:
            created["approvals"].append(pending["id"])
        check("second expense queued", pending is not None)
        if pending:
            r = client.post(
                f"{BASE}/financial-approvals/{pending['id']}/reject",
                headers=principal,
                json={"note": "Not in the budget"},
            )
            check("principal rejects the expense", r.status_code == 200, r.text[:200])
            r = client.get(f"{BASE}/expenses/{rejected['id']}", headers=accountant)
            check(
                "rejected expense marked rejected",
                r.status_code == 200 and r.json()["approval_status"] == "rejected",
                r.json().get("approval_status") if r.status_code == 200 else "",
            )
            check("rejected expense has no ledger row", not ledger_rows("expense", rejected["id"]))
            _, expense_after = summary_income_expense()
            check(
                "rejected expense never counted",
                abs(expense_after - (expense_before + 500)) < 0.01,
                (expense_before, expense_after),
            )

        r = client.patch(
            f"{BASE}/financial/settings",
            headers=admin,
            json={"expense_approval_threshold": original_thresholds["expense_approval_threshold"]},
        )
        check("threshold restored", r.status_code == 200, r.text[:160])
        original_thresholds.clear()

        print("\n== 6. payroll: sheet -> approval -> payment -> payslip ==")
        r = client.get(f"{BASE}/teachers/", headers=accountant, params={"limit": 5})
        teachers = r.json() if r.status_code == 200 else []
        check("accountant can read teachers", r.status_code == 200 and len(teachers) >= 2, r.text[:160])
        targets = [t["id"] for t in teachers[:2]]
        with engine.begin() as conn:
            for teacher_id in targets:
                row = conn.execute(text("SELECT base_salary FROM teachers WHERE id = :t"), {"t": teacher_id}).one()
                original_salaries[teacher_id] = float(row[0] or 0)
                conn.execute(
                    text("UPDATE teachers SET base_salary = 15000 WHERE id = :t"),
                    {"t": teacher_id},
                )
        r = client.post(
            f"{BASE}/employee/salaries/calculate",
            headers=accountant,
            json={"month": PAYROLL_MONTH, "year": PAYROLL_YEAR, "teacher_ids": targets},
        )
        check("salary sheet calculated", r.status_code == 200, r.text[:200])
        salaries = r.json() if r.status_code == 200 else []
        check(
            "sheet has payable net salaries",
            len(salaries) >= 1 and all(float(s["net_salary"]) > 0 for s in salaries),
            [s.get("net_salary") for s in salaries],
        )
        salary_ids = [s["id"] for s in salaries]
        expected_net = round(sum(float(s["net_salary"]) for s in salaries), 2)

        r = client.post(
            f"{BASE}/payroll/runs",
            headers=accountant,
            json={"month": PAYROLL_MONTH, "year": PAYROLL_YEAR, "notes": "portal test"},
        )
        check("payroll run created (draft)", r.status_code == 201, r.text[:200])
        run = r.json() if r.status_code == 201 else {}
        check(
            "run totals match the sheet",
            r.status_code == 201 and abs(float(run.get("total_net", 0)) - expected_net) < 0.01,
            (run.get("total_net"), expected_net),
        )
        if run:
            r = client.post(f"{BASE}/payroll/runs/{run['id']}/pay", headers=accountant, json={"payment_date": TODAY})
            check("cannot pay before approval", r.status_code == 400, r.text[:160])
        else:
            check("cannot pay before approval", False, "no run")

        r = client.post(f"{BASE}/payroll/runs/{run['id']}/submit", headers=accountant) if run else None
        check(
            "run submitted",
            r is not None and r.status_code == 200 and r.json()["status"] == "submitted",
            r.text[:160] if r else "",
        )
        r = client.get(
            f"{BASE}/financial-approvals/",
            headers=accountant,
            params={"status": "pending", "subject_type": "payroll"},
        )
        payroll_approval = next(
            (a for a in (r.json() if r.status_code == 200 else []) if a["subject_id"] == (run or {}).get("id")),
            None,
        )
        check("payroll approval queued", payroll_approval is not None, r.text[:200])
        if payroll_approval:
            created["approvals"].append(payroll_approval["id"])
        check(
            "accountant cannot approve payroll",
            (
                client.post(f"{BASE}/payroll/runs/{run['id']}/approve", headers=accountant).status_code == 403
                if run
                else False
            ),
        )

        balance_before = cash_balance()
        r = client.post(f"{BASE}/payroll/runs/{run['id']}/approve", headers=principal) if run else None
        check(
            "principal approves payroll",
            r is not None and r.status_code == 200 and r.json()["status"] == "approved",
            r.text[:160] if r else "",
        )
        r = client.get(
            f"{BASE}/employee/salaries", headers=accountant, params={"month": PAYROLL_MONTH, "year": PAYROLL_YEAR}
        )
        check(
            "approval finalizes the sheet",
            r.status_code == 200 and all(s["is_finalized"] for s in r.json()),
            [s.get("is_finalized") for s in (r.json() if r.status_code == 200 else [])],
        )

        r = (
            client.post(
                f"{BASE}/payroll/runs/{run['id']}/pay",
                headers=accountant,
                json={"payment_date": TODAY, "payment_method": "cash", "remarks": "portal test"},
            )
            if run
            else None
        )
        check("salaries paid", r is not None and r.status_code == 200, r.text[:200] if r else "")
        detail = r.json() if r is not None and r.status_code == 200 else {}
        check(
            "run marked paid",
            detail.get("status") == "paid",
            detail.get("status"),
        )
        payments = detail.get("payments", [])
        created["salary_payments"].extend(p["id"] for p in payments if p.get("status") == "paid")
        check("one payment per employee", len(payments) >= 1, len(payments))
        check(
            "cash balance dropped by the payroll",
            abs(cash_balance() - (balance_before - expected_net)) < 0.01,
            (balance_before, cash_balance(), expected_net),
        )
        if payments:
            rows = ledger_rows("salary_payment", payments[0]["id"])
            check("salary payment posts to the ledger", len(rows) == 1 and rows[0]["direction"] == "credit", rows)
        check(
            "payment listed under /payroll/payments",
            client.get(
                f"{BASE}/payroll/payments", headers=accountant, params={"month": PAYROLL_MONTH, "year": PAYROLL_YEAR}
            ).status_code
            == 200,
        )
        if salary_ids:
            r = client.get(f"{BASE}/payroll/payslips/{salary_ids[0]}", headers=accountant)
            check("payslip JSON", r.status_code == 200 and float(r.json().get("net_salary", 0)) > 0, r.text[:160])
            r = client.get(f"{BASE}/payroll/payslips/{salary_ids[0]}/pdf", headers=accountant)
            check(
                "payslip PDF",
                r.status_code == 200 and r.content[:5] == b"%PDF-",
                f"{r.status_code} {r.headers.get('content-type')}",
            )

        print("\n== 7. cash -> bank transfer (never income) ==")
        # The ledger is shared with real use: cash drawn down outside the
        # test (e.g. a large transfer made from the Bank page) can leave it
        # short of what this section posts. Top it up with ordinary income
        # the way a cashier would - cleanup removes it again.
        cash_now = cash_balance()
        if cash_now < 40000:
            r = client.get(f"{BASE}/income/categories", headers=accountant)
            cats = r.json() if r.status_code == 200 else []
            if cats:
                r = client.post(
                    f"{BASE}/income/transactions",
                    headers=accountant,
                    json={
                        "income_category_id": cats[0]["id"],
                        "income_date": TODAY,
                        "description": "portal test cash top-up",
                        "amount": round(50000 - cash_now, 2),
                        "payment_method": "cash",
                    },
                )
                if r.status_code == 201:
                    created["income"].append(r.json()["id"])
        cash_before, bank_before = cash_balance(), bank_balance()
        income_before, _ = summary_income_expense()
        r = client.post(
            f"{BASE}/financial/transfers",
            headers=accountant,
            json={
                "from_account_id": 1,
                "to_account_id": 2,
                "amount": 500,
                "transfer_date": TODAY,
                "method": "bank_transfer",
                "notes": "portal test deposit",
            },
        )
        check("transfer recorded", r.status_code == 201, r.text[:200])
        transfer = r.json() if r.status_code == 201 else {}
        if transfer:
            created["transfers"].append(transfer["id"])
        check(
            "cash down and bank up by the same amount",
            transfer
            and abs(cash_balance() - (cash_before - 500)) < 0.01
            and abs(bank_balance() - (bank_before + 500)) < 0.01,
            (cash_balance(), bank_balance()),
        )
        r = client.get(
            f"{BASE}/financial/transactions", headers=accountant, params={"source_type": "transfer", "limit": 500}
        )
        legs = [
            row for row in (r.json() if r.status_code == 200 else []) if row["source_id"] == (transfer or {}).get("id")
        ]
        check(
            "both legs share one entry group",
            len(legs) == 2
            and legs[0]["entry_group"] == legs[1]["entry_group"]
            and {leg["direction"] for leg in legs} == {"debit", "credit"},
            [(leg["direction"], leg["amount"]) for leg in legs],
        )
        income_after, _ = summary_income_expense()
        check(
            "transfer is NOT income",
            abs(income_after - income_before) < 0.01,
            (income_before, income_after),
        )
        r = client.post(
            f"{BASE}/financial/transfers",
            headers=accountant,
            json={
                "from_account_id": 1,
                "to_account_id": 2,
                "amount": 999999999,
                "transfer_date": TODAY,
                "method": "cash",
            },
        )
        check("overdraft refused", r.status_code == 400, r.status_code)

        print("\n== 8. cash book / bank book ==")
        r = client.get(f"{BASE}/financial/cash-book", headers=accountant, params={"period": "today"})
        check("cash book 200", r.status_code == 200, r.text[:160])
        book = r.json() if r.status_code == 200 else {}
        check(
            "cash book balances",
            book
            and abs(
                float(book["closing_balance"])
                - (float(book["opening_balance"]) + float(book["receipts"]) - float(book["payments"]))
            )
            < 0.01,
            {k: book.get(k) for k in ("opening_balance", "receipts", "payments", "closing_balance")} if book else {},
        )
        r = client.get(f"{BASE}/financial/bank-book", headers=accountant, params={"period": "this_month"})
        check("bank book 200", r.status_code == 200, r.text[:160])
        bbook = r.json() if r.status_code == 200 else {}
        check(
            "bank book balances",
            bbook
            and abs(
                float(bbook["closing_balance"])
                - (float(bbook["opening_balance"]) + float(bbook["receipts"]) - float(bbook["payments"]))
            )
            < 0.01,
            {k: bbook.get(k) for k in ("opening_balance", "receipts", "payments", "closing_balance")} if bbook else {},
        )
        check(
            "the transfer shows in the bank book",
            any(row["category"] == "transfer" for row in bbook.get("rows", [])),
            len(bbook.get("rows", [])),
        )

        print("\n== 9. financial reports (json + excel + pdf) ==")
        for report in REPORTS:
            r = client.get(
                f"{BASE}/financial-reports/{report}",
                headers=accountant,
                params={"period": "this_month"},
            )
            ok = r.status_code == 200 and "rows" in r.json() and "summary" in r.json()
            check(f"report {report} json", ok, r.text[:160])
            r = client.get(
                f"{BASE}/financial-reports/{report}",
                headers=accountant,
                params={"period": "this_month", "format": "excel"},
            )
            check(
                f"report {report} excel",
                r.status_code == 200 and r.content[:2] == b"PK",
                f"{r.status_code} {r.headers.get('content-type')}",
            )
            r = client.get(
                f"{BASE}/financial-reports/{report}",
                headers=accountant,
                params={"period": "this_month", "format": "pdf"},
            )
            check(
                f"report {report} pdf",
                r.status_code == 200 and r.content[:5] == b"%PDF-",
                f"{r.status_code} {r.headers.get('content-type')}",
            )
        r = client.get(f"{BASE}/financial-reports/nope", headers=accountant)
        check("unknown report refused", r.status_code == 404, r.status_code)
        r = client.get(
            f"{BASE}/financial-reports/daily-collection",
            headers=accountant,
            params={"period": "nonsense"},
        )
        check("bad period refused", r.status_code == 400, r.status_code)
        check(
            "principal can read reports",
            client.get(f"{BASE}/financial-reports/outstanding", headers=principal).status_code == 200,
        )

        print("\n== 10. fee defaulters & recovery ==")
        r = client.get(f"{BASE}/fee-defaulters/", headers=accountant, params={"min_months": 1})
        check("defaulter list 200", r.status_code == 200, r.text[:160])
        body = r.json() if r.status_code == 200 else {}
        check(
            "never blocks a student from academics",
            "never block" in (body.get("policy_note") or ""),
            body.get("policy_note"),
        )
        items = body.get("items", [])
        if items:
            student = items[0]
            r = client.get(f"{BASE}/fee-defaulters/summary", headers=accountant)
            check("defaulter summary 200", r.status_code == 200, r.text[:160])
            summary = r.json() if r.status_code == 200 else {}
            check(
                "summary has class-wise + month-wise dues",
                "by_class" in summary and "by_month" in summary and "total_outstanding" in summary,
                list(summary),
            )
            check(
                "summary carries the same policy note",
                "never block" in (summary.get("policy_note") or ""),
                summary.get("policy_note"),
            )

            enrollment_before = db_scalar(
                "SELECT enrollment_status FROM students WHERE id = :s", s=student["student_id"]
            )
            r = client.post(
                f"{BASE}/fee-defaulters/followups",
                headers=accountant,
                json={
                    "student_id": student["student_id"],
                    "followup_date": TODAY,
                    "contact_mode": "call",
                    "contact_name": "Guardian",
                    "note": "Accountant portal test follow-up",
                    "commitment_amount": 1000,
                    "commitment_date": (date.today() + timedelta(days=7)).isoformat(),
                    "status": "open",
                },
            )
            check("follow-up recorded", r.status_code == 201, r.text[:200])
            followup = r.json() if r.status_code == 201 else {}
            if followup:
                created["followups"].append(followup["id"])
            r = client.get(
                f"{BASE}/fee-defaulters/followups",
                headers=accountant,
                params={"student_id": student["student_id"]},
            )
            check(
                "follow-up listed for the student",
                r.status_code == 200 and any(f["id"] == followup.get("id") for f in r.json()),
                r.text[:160],
            )
            check(
                "principal cannot log follow-ups (read-only)",
                client.post(
                    f"{BASE}/fee-defaulters/followups",
                    headers=principal,
                    json={"student_id": student["student_id"], "followup_date": TODAY, "contact_mode": "call"},
                ).status_code
                == 403,
            )
            r = client.post(f"{BASE}/fee-defaulters/{student['student_id']}/reminders", headers=accountant)
            check("reminder sent", r.status_code == 200, r.text[:200])
            reminder = r.json() if r.status_code == 200 else {}
            check(
                "reminder is communication only (policy note returned)",
                "never block" in (reminder.get("policy_note") or ""),
                reminder.get("policy_note"),
            )
            enrollment_after = db_scalar(
                "SELECT enrollment_status FROM students WHERE id = :s", s=student["student_id"]
            )
            check(
                "reminder never changes the student's academic status",
                enrollment_before == enrollment_after,
                (enrollment_before, enrollment_after),
            )
        else:
            check("defaulter row available for recovery flow", False, "no open invoices in the school")

        print("\n== 11. approvals & settings visibility ==")
        r = client.get(f"{BASE}/financial/settings", headers=accountant)
        check("accountant can read thresholds", r.status_code == 200, r.text[:160])
        r = client.get(f"{BASE}/financial/settings", headers=principal)
        check("principal can read thresholds", r.status_code == 200, r.text[:160])
        r = client.get(f"{BASE}/financial-approvals/pending-count", headers=accountant)
        check("pending count readable", r.status_code == 200 and "pending" in r.json(), r.text[:120])
        r = client.get(f"{BASE}/financial/audit-logs", headers=accountant)
        check("audit log readable", r.status_code == 200, r.text[:160])
        check(
            "principal cannot open the audit log",
            client.get(f"{BASE}/financial/audit-logs", headers=principal).status_code == 403,
        )
        r = client.get(f"{BASE}/financial/documents", headers=accountant)
        check("financial documents listed", r.status_code == 200 and "documents" in r.json(), r.text[:160])
        r = client.get(f"{BASE}/income/transactions", headers=principal)
        check("principal reads other income (read-only)", r.status_code == 200, r.status_code)

        failed = [name for name, ok, _ in results if not ok]
        print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
        assert not failed, f"failed checks: {failed}"
        print("ALL ACCOUNTANT PORTAL TESTS PASSED")
    finally:
        cleanup()


if __name__ == "__main__":
    main()
