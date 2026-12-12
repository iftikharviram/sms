"""End-to-end test for the Platform Super Admin Portal (suite 20).

Covers: superadmin login + the structural `platform_admin` gate (a
school-scoped superuser, a receptionist, a student and school 3's admin are
all refused with the exact platform string) -> the seeded price list (CRUD,
duplicate-code 400, in-use 409) -> subscriptions (one per school, fee
defaults to the plan, plan moves re-price, delete-vs-cancel guard) -> bulk
monthly invoices (idempotent re-generate, computed overdue, `overdue` can
never be PATCHed, money has no DELETE) -> payments (one payment settles an
invoice, overpay/waived/already-paid refused) -> platform users (school-less
only, last-superadmin demote/deactivate guards, cannot delete yourself) ->
support tickets (CRUD, resolved_at stamping) -> tenant suspension end to
end (login + refresh + existing token all 403 with the exact string, the
platform superadmin stays exempt) -> dashboard KPIs compared field-by-field
against SQL while the suite's data is live -> the subscribed-schools roster
(every school with its active-student headcount and date of subscription,
compared field-by-field against SQL, plus its status/search filters and the
platform gate covering it) -> full cleanup with every table back to its floor
and the 298/11/66/25 baselines intact. Re-runnable.
"""

import sys
from datetime import date, timedelta

sys.path.insert(0, ".")

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.core.security import create_access_token
from app.main import app

client = TestClient(app)
BASE = "/api/v1"
DB_URL = "postgresql+psycopg://postgres:Kviram$123@localhost:5432/sms_db"
engine = create_engine(DB_URL)

TODAY = date.today()
CUR_MONTH = date(TODAY.year, TODAY.month, 1)
OLD_MONTH = date(TODAY.year, TODAY.month - 2, 1) if TODAY.month > 2 else date(TODAY.year - 1, 12, 1)

GATE = "Only the platform superadmin can manage the platform"
SUSPENDED = "Your school is suspended — contact the platform"

# Tables this suite writes. Captured as id floors at start, deleted above
# them in cleanup - seeded plans and any real data stay intact.
FLOOR_TABLES = (
    "subscription_plans",
    "subscriptions",
    "platform_invoices",
    "platform_payments",
    "support_tickets",
)

# Fixtures by exact marker (prune after a crashed run, name-scoped).
SUITE_NOTE = "SUITE superadmin portal"
PLAN_CODE = "SUITEPRO"
TICKET_PREFIX = "SUITE:"
PLATFORM_USERS = ("suite.platform", "suite.aide", "probe.user")

results: list[tuple[str, bool, object]] = []
floors: dict[str, int] = {}


def check(name: str, cond: bool, detail: object = "") -> None:
    results.append((name, bool(cond), detail))
    shown = str(detail)[:300]
    print(("PASS" if cond else "FAIL"), "-", name, ("| " + shown) if shown else "")


def login(username: str, password: str) -> dict:
    r = client.post(f"{BASE}/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, f"login {username} failed: {r.status_code} {r.text}"
    body = r.json()
    return {"headers": {"Authorization": f"Bearer {body['access_token']}"}, "refresh": body["refresh_token"]}


# ------------------------------- helpers ---------------------------------- #


def db_rows(sql: str, **params) -> list:
    with engine.connect() as conn:
        return conn.execute(text(sql), params).fetchall()


def db_scalar(sql: str, **params):
    with engine.connect() as conn:
        return conn.execute(text(sql), params).scalar()


def db_exec(sql: str, **params) -> None:
    with engine.begin() as conn:
        conn.execute(text(sql), params)


def _effective(status: str, due_date: date) -> str:
    """Mirror of PlatformInvoice.effective_status (pending past due = overdue)."""
    if status == "pending" and due_date < TODAY:
        return "overdue"
    return status


def _month_end(day: date) -> date:
    if day.month == 12:
        return date(day.year, 12, 31)
    return date(day.year, day.month + 1, 1) - timedelta(days=1)


def expected_dashboard() -> dict:
    """Every dashboard KPI computed straight from the database."""

    def n(sql: str) -> int:
        return int(db_scalar(sql) or 0)

    def f(sql: str) -> float:
        return float(db_scalar(sql) or 0)

    live = "status IN ('trial','active','past_due')"
    schools = db_rows("SELECT id, name, code, is_active FROM schools ORDER BY id")
    students = dict(db_rows("SELECT school_id, count(*) FROM students GROUP BY school_id"))
    users = dict(db_rows("SELECT school_id, count(*) FROM users WHERE school_id IS NOT NULL GROUP BY school_id"))
    tickets = dict(
        db_rows(
            "SELECT school_id, count(*) FROM support_tickets WHERE status IN ('open','in_progress') GROUP BY school_id"
        )
    )
    subs = {
        row[0]: row
        for row in db_rows(
            "SELECT s.id, s.school_id, s.status, s.monthly_fee, p.name "
            "FROM subscriptions s JOIN subscription_plans p ON p.id = s.plan_id"
        )
    }
    # Latest invoice per school, effective status computed in Python.
    last_inv: dict[int, str] = {}
    for sid, status, due in db_rows(
        "SELECT school_id, status, due_date FROM platform_invoices ORDER BY period_month DESC, id DESC"
    ):
        last_inv.setdefault(sid, _effective(status, due))

    school_rows = []
    for sid, name, code, active in schools:
        sub = next((s for s in subs.values() if s[1] == sid), None)
        school_rows.append(
            {
                "id": sid,
                "name": name,
                "code": code,
                "is_active": active,
                "students": int(students.get(sid, 0)),
                "users": int(users.get(sid, 0)),
                "plan_name": sub[4] if sub else None,
                "subscription_status": sub[2] if sub else None,
                "monthly_fee": sub[3] if sub else None,
                "open_tickets": int(tickets.get(sid, 0)),
                "last_invoice_status": last_inv.get(sid),
            }
        )

    return {
        "tenants_total": n("SELECT count(*) FROM schools"),
        "tenants_active": n("SELECT count(*) FROM schools WHERE is_active"),
        "tenants_suspended": n("SELECT count(*) FROM schools WHERE NOT is_active"),
        "mrr": f(f"SELECT COALESCE(sum(monthly_fee),0) FROM subscriptions WHERE {live}"),
        "overdue_count": n("SELECT count(*) FROM platform_invoices WHERE status='pending' AND due_date < CURRENT_DATE"),
        "overdue_amount": round(
            f(
                "SELECT COALESCE(sum(amount),0) FROM platform_invoices "
                "WHERE status='pending' AND due_date < CURRENT_DATE"
            ),
            2,
        ),
        "unpaid_count": n("SELECT count(*) FROM platform_invoices WHERE status='pending'"),
        "unpaid_amount": round(f("SELECT COALESCE(sum(amount),0) FROM platform_invoices WHERE status='pending'"), 2),
        "paid_this_month": round(
            f(f"SELECT COALESCE(sum(amount),0) FROM platform_payments WHERE paid_at >= '{CUR_MONTH.isoformat()}'"), 2
        ),
        "open_tickets": n("SELECT count(*) FROM support_tickets WHERE status IN ('open','in_progress')"),
        "platform_users": n("SELECT count(*) FROM users WHERE school_id IS NULL"),
        "plans_active": n("SELECT count(*) FROM subscription_plans WHERE is_active"),
        "schools": school_rows,
    }


def _prune_fixtures() -> None:
    """Start-of-suite sweep: remove rows a previous crashed run may have left.

    Name/marker-scoped to this suite's fixtures, plus two crash repairs that
    must run before anyone can log in (a suspended school or a demoted
    superadmin would take the whole suite down before it starts).
    """
    markers = ", ".join(f"'{u}'" for u in PLATFORM_USERS)
    db_exec(
        "DELETE FROM platform_payments WHERE invoice_id IN ("
        " SELECT id FROM platform_invoices WHERE subscription_id IN"
        " (SELECT id FROM subscriptions WHERE notes = :note)) OR invoice_id NOT IN"
        " (SELECT id FROM platform_invoices)",
        note=SUITE_NOTE,
    )
    db_exec(
        "DELETE FROM platform_invoices WHERE subscription_id IN"
        " (SELECT id FROM subscriptions WHERE notes = :note)"
        " OR subscription_id NOT IN (SELECT id FROM subscriptions)",
        note=SUITE_NOTE,
    )
    db_exec("DELETE FROM subscriptions WHERE notes = :note", note=SUITE_NOTE)
    db_exec(f"DELETE FROM support_tickets WHERE subject LIKE '{TICKET_PREFIX}%'")
    db_exec(f"DELETE FROM subscription_plans WHERE code = '{PLAN_CODE}'")
    db_exec(f"DELETE FROM users WHERE username IN ({markers})")
    db_exec("UPDATE schools SET is_active = true WHERE is_active = false")
    db_exec(
        "UPDATE users SET is_active = true, is_superuser = true"
        " WHERE username = 'superadmin' AND (is_active = false OR is_superuser = false)"
    )


def _capture_floors() -> None:
    for table in FLOOR_TABLES:
        floors[table] = int(db_scalar(f"SELECT COALESCE(max(id), 0) FROM {table}") or 0)


def _cleanup_once() -> None:
    """Delete every row this suite created (children first)."""
    f = floors

    def above(table: str) -> str:
        return f" WHERE id > {f.get(table, 10**9)}"

    for sql in (
        "DELETE FROM platform_payments" + above("platform_payments"),
        "DELETE FROM platform_invoices" + above("platform_invoices"),
        "DELETE FROM subscriptions" + above("subscriptions"),
        "DELETE FROM support_tickets" + above("support_tickets"),
        "DELETE FROM subscription_plans" + above("subscription_plans"),
        "DELETE FROM users WHERE username IN ('suite.platform', 'suite.aide', 'probe.user')",
        "UPDATE schools SET is_active = true WHERE is_active = false",
        "UPDATE users SET is_active = true, is_superuser = true"
        " WHERE username = 'superadmin' AND (is_active = false OR is_superuser = false)",
    ):
        db_exec(sql)


def cleanup() -> None:
    try:
        _cleanup_once()
    except Exception as exc:  # noqa: BLE001 - cleanup must not mask a failure
        print("cleanup error:", exc)


# ---------------------------------- main ----------------------------------- #


def main() -> None:
    _prune_fixtures()
    _capture_floors()

    # Baseline this suite depends on (real school data).
    for name, expected in (
        ("students", 25),
        ("users", 66),
        ("permissions", 298),
        ("roles", 11),
        ("fee_invoices", 153),
        ("student_fee_assignments", 120),
        ("fee_heads", 6),
    ):
        actual = db_scalar(f"SELECT count(*) FROM {name}")
        check(f"baseline {name}", actual == expected, (actual, expected))
    check(
        "baseline both schools active",
        db_scalar("SELECT count(*) FROM schools WHERE is_active") == 2,
    )
    check(
        "baseline subscription_plans seeded with 3",
        db_scalar("SELECT count(*) FROM subscription_plans") == 3,
        db_scalar("SELECT count(*) FROM subscription_plans"),
    )

    try:
        _run()
    finally:
        failed = [name for name, ok, _ in results if not ok]
        cleanup()
        for table in FLOOR_TABLES:
            actual = int(db_scalar(f"SELECT COALESCE(max(id), 0) FROM {table}") or 0)
            check(
                f"{table} back to its floor",
                actual == floors.get(table, actual),
                (actual, floors.get(table)),
            )
        check(
            "no suite markers left behind",
            db_scalar(
                "SELECT (SELECT count(*) FROM subscriptions WHERE notes = 'SUITE superadmin portal')"
                " + (SELECT count(*) FROM subscription_plans WHERE code = 'SUITEPRO')"
                " + (SELECT count(*) FROM support_tickets WHERE subject LIKE 'SUITE:%')"
                " + (SELECT count(*) FROM users WHERE username IN ('suite.platform', 'suite.aide', 'probe.user'))"
            )
            == 0,
        )
        check("both schools active again", db_scalar("SELECT count(*) FROM schools WHERE is_active") == 2)
        check(
            "superadmin active and still superuser",
            db_scalar(
                "SELECT is_active AND is_superuser AND school_id IS NULL" " FROM users WHERE username = 'superadmin'"
            )
            is True,
        )
        check("users back to 66", db_scalar("SELECT count(*) FROM users") == 66)
        check("permissions back to 298", db_scalar("SELECT count(*) FROM permissions") == 298)
        check("roles back to 11", db_scalar("SELECT count(*) FROM roles") == 11)
        check("students back to 25", db_scalar("SELECT count(*) FROM students") == 25)
        check(
            "Admin keeps its 296 permissions",
            db_scalar(
                "SELECT count(*) FROM role_permissions rp" " JOIN roles r ON r.id = rp.role_id WHERE r.name = 'Admin'"
            )
            == 296,
        )
        check("fee_invoices untouched", db_scalar("SELECT count(*) FROM fee_invoices") == 153)
        check("student_fee_assignments untouched", db_scalar("SELECT count(*) FROM student_fee_assignments") == 120)
        check("fee_heads untouched", db_scalar("SELECT count(*) FROM fee_heads") == 6)
        check(
            "price list back to the 3 seeded plans",
            db_scalar("SELECT string_agg(code, ',' ORDER BY id) FROM subscription_plans")
            == "BASIC,STANDARD,ENTERPRISE",
            db_scalar("SELECT string_agg(code, ',' ORDER BY id) FROM subscription_plans"),
        )

        # Dashboard back to an empty platform (skip if login never succeeded).
        if superadmin:
            d = client.get(f"{BASE}/platform/dashboard", headers=superadmin).json()
            check(
                "post-cleanup dashboard: no money left",
                d["overdue_count"] == 0 and d["unpaid_count"] == 0 and d["paid_this_month"] == 0 and d["mrr"] == 0,
                d,
            )
            check("post-cleanup dashboard: no open tickets", d["open_tickets"] == 0, d["open_tickets"])
            check(
                "post-cleanup dashboard: tenants both active",
                d["tenants_active"] == 2 and d["tenants_suspended"] == 0,
                d["tenants_active"],
            )
            check(
                "post-cleanup dashboard: per-school rows clean",
                all(row["plan_name"] is None and row["last_invoice_status"] is None for row in d["schools"]),
                d["schools"],
            )

        # The portal still works after cleanup.
        r = client.post(f"{BASE}/auth/login", json={"username": "reception1", "password": "reception123"})
        check("reception1 can log in again", r.status_code == 200, r.status_code)

        check("no checks failed before cleanup", failed == [], failed)

    print(f"\n{len(results) - len([1 for _, ok, _ in results if not ok])}/{len(results)} checks passed")
    failed = [name for name, ok, _ in results if not ok]
    assert not failed, f"failed checks: {failed}"
    print("ALL SUPERADMIN PORTAL TESTS PASSED")


def _run() -> None:
    global superadmin

    # ==================== 1. login and the platform gate ================ #
    print("\n=== 1. Superadmin login and the platform gate ===")
    superadmin = login("superadmin", "SuperAdmin@123")["headers"]
    admin = login("admin", "admin123")["headers"]
    reception = login("reception1", "reception123")
    student = login("student1", "student123")["headers"]
    bfhs_id = db_scalar("SELECT id FROM users WHERE username = 'bfhs.admin'")
    assert bfhs_id, "bfhs.admin must exist for the tenant probes"
    bfhs = {"Authorization": f"Bearer {create_access_token(data={'sub': str(bfhs_id)})}"}

    r = client.get(f"{BASE}/auth/me", headers=superadmin)
    check("superadmin reads /auth/me", r.status_code == 200, r.status_code)
    me = r.json()
    check("superadmin has no school", me.get("school_id") is None, me.get("school_id"))
    check("superadmin is superuser", me.get("is_superuser") is True)

    r = client.get(f"{BASE}/platform/dashboard", headers=superadmin)
    check("superadmin reaches the dashboard", r.status_code == 200, r.status_code)

    # The roster at baseline: the seed creates plans but no subscriptions, so
    # every school must still be listed with a null date of subscription. A
    # tenant nobody has signed up is the row an operator most needs to see -
    # hiding it behind an inner join would make an unbilled school vanish.
    r = client.get(f"{BASE}/platform/schools", headers=superadmin)
    check("roster reaches 200", r.status_code == 200, r.status_code)
    base_roster = r.json()
    check(
        "baseline roster lists both schools",
        [row["school_id"] for row in base_roster["schools"]] == [3, 1],
        [(row["school_id"], row["name"]) for row in base_roster["schools"]],
    )
    check(
        "baseline roster has no subscription dates yet",
        base_roster["subscribed"] == 0
        and all(row["start_date"] is None and row["plan_name"] is None for row in base_roster["schools"]),
        [(row["code"], row["start_date"], row["plan_name"]) for row in base_roster["schools"]],
    )
    check(
        "baseline roster counts the 25 active students",
        base_roster["active_students"] == 25 and base_roster["schools"][1]["active_students"] == 25,
        (base_roster["active_students"], [row["active_students"] for row in base_roster["schools"]]),
    )

    # Nobody else gets in - same exact string on every platform route.
    # Probes are chosen so that even a broken gate cannot leave residue:
    # unknown ids, the suite's own markers, no real suspend target.
    probes = [
        ("admin (superuser but school-scoped)", admin),
        ("reception1", reception["headers"]),
        ("student1", student),
        ("bfhs.admin (school 3)", bfhs),
    ]
    routes = [
        ("GET", "/platform/dashboard", None),
        ("GET", "/platform/plans", None),
        ("POST", "/platform/plans", {"code": PLAN_CODE, "name": "Probe", "monthly_fee": 1}),
        ("POST", "/platform/subscriptions", {"school_id": 1, "plan_id": 1, "notes": SUITE_NOTE}),
        ("POST", "/platform/invoices/generate", {"period_month": CUR_MONTH.isoformat()}),
        ("GET", "/platform/schools", None),
        ("POST", "/platform/schools/999/suspend", None),
        ("GET", "/platform/users", None),
        (
            "POST",
            "/platform/users",
            {
                "email": "probe@probe.edu",
                "username": "probe.user",
                "first_name": "P",
                "last_name": "Robe",
                "password": "password1",
            },
        ),
        ("PATCH", "/platform/users/999999", {"first_name": "X"}),
        ("POST", "/platform/tickets", {"school_id": 999, "subject": "probe"}),
        ("DELETE", "/platform/tickets/999999", None),
    ]
    for label, headers in probes:
        bad = []
        for method, path, body in routes:
            fn = getattr(client, method.lower())
            r = (
                fn(f"{BASE}{path}", headers=headers, json=body)
                if body is not None
                else fn(f"{BASE}{path}", headers=headers)
            )
            if not (r.status_code == 403 and r.json().get("detail") == GATE):
                bad.append((method, path, r.status_code, r.text[:80]))
        check(f"gate refuses {label} on all 12 routes", not bad, bad)

    # No token at all is a different refusal from a wrong identity: 401, not
    # the platform's 403 string.
    r = client.get(f"{BASE}/platform/schools")
    check("roster refuses anonymous with 401", r.status_code == 401, r.status_code)

    # ============================ 2. price list ========================== #
    print("\n=== 2. Subscription plans (the price list) ===")
    r = client.get(f"{BASE}/platform/plans", headers=superadmin)
    check("3 seeded plans", r.status_code == 200 and len(r.json()) == 3, r.text[:200])
    codes = [p["code"] for p in r.json()]
    check("seeded codes BASIC/STANDARD/ENTERPRISE", codes == ["BASIC", "STANDARD", "ENTERPRISE"], codes)

    r = client.post(
        f"{BASE}/platform/plans",
        headers=superadmin,
        json={
            "code": PLAN_CODE.lower(),
            "name": "Suite Plan",
            "monthly_fee": 999,
            "max_students": 10,
            "description": "Created and deleted by suite 20",
        },
    )
    check("plan create 201, code uppercased", r.status_code == 201 and r.json()["code"] == PLAN_CODE, r.text[:200])
    suite_plan = r.json()["id"]

    r = client.post(
        f"{BASE}/platform/plans",
        headers=superadmin,
        json={
            "code": PLAN_CODE,
            "name": "Dup",
            "monthly_fee": 1,
        },
    )
    check("duplicate plan code 400", r.status_code == 400, r.text[:160])
    r = client.patch(f"{BASE}/platform/plans/{suite_plan}", headers=superadmin, json={"monthly_fee": 1111})
    check("plan patch 200", r.status_code == 200 and r.json()["monthly_fee"] == 1111, r.text[:160])
    r = client.patch(f"{BASE}/platform/plans/999999", headers=superadmin, json={"monthly_fee": 1})
    check("plan patch 404", r.status_code == 404, r.text[:160])
    r = client.delete(f"{BASE}/platform/plans/{suite_plan}", headers=superadmin)
    check("unused plan deletes 200", r.status_code == 200, r.text[:160])
    r = client.delete(f"{BASE}/platform/plans/999999", headers=superadmin)
    check("plan delete 404", r.status_code == 404, r.text[:160])

    # ========================== 3. subscriptions ========================= #
    print("\n=== 3. Subscriptions (one deal per school) ===")
    r = client.post(
        f"{BASE}/platform/subscriptions", headers=superadmin, json={"school_id": 1, "plan_id": 1, "notes": SUITE_NOTE}
    )
    check(
        "create for school 1: fee defaults to plan (15000), trial, starts today",
        r.status_code == 201
        and r.json()["monthly_fee"] == 15000
        and r.json()["status"] == "trial"
        and r.json()["start_date"] == TODAY.isoformat()
        and r.json()["plan_name"] == "Basic"
        and r.json()["school_code"] == "GVHS001",
        r.text[:250],
    )
    sub1 = r.json()["id"]

    r = client.post(f"{BASE}/platform/subscriptions", headers=superadmin, json={"school_id": 1, "plan_id": 2})
    check("second subscription for one school 409", r.status_code == 409, r.text[:160])
    r = client.post(f"{BASE}/platform/subscriptions", headers=superadmin, json={"school_id": 999, "plan_id": 1})
    check("unknown school 404", r.status_code == 404, r.text[:160])
    r = client.post(f"{BASE}/platform/subscriptions", headers=superadmin, json={"school_id": 3, "plan_id": 999})
    check("unknown plan 404", r.status_code == 404, r.text[:160])
    r = client.post(
        f"{BASE}/platform/subscriptions", headers=superadmin, json={"school_id": 3, "plan_id": 2, "status": "bogus"}
    )
    check("bad status 400", r.status_code == 400, r.text[:160])
    r = client.post(
        f"{BASE}/platform/subscriptions",
        headers=superadmin,
        json={"school_id": 3, "plan_id": 2, "status": "active", "notes": SUITE_NOTE},
    )
    check(
        "create for school 3: STANDARD fee 30000",
        r.status_code == 201
        and r.json()["monthly_fee"] == 30000
        and r.json()["status"] == "active"
        and r.json()["plan_name"] == "Standard",
        r.text[:250],
    )
    sub3 = r.json()["id"]

    r = client.patch(f"{BASE}/platform/subscriptions/{sub1}", headers=superadmin, json={"plan_id": 2})
    check("moving plans re-prices (30000)", r.status_code == 200 and r.json()["monthly_fee"] == 30000, r.text[:200])
    r = client.patch(f"{BASE}/platform/subscriptions/{sub1}", headers=superadmin, json={"plan_id": 1})
    check("moving back re-prices (15000)", r.status_code == 200 and r.json()["monthly_fee"] == 15000, r.text[:200])
    r = client.patch(f"{BASE}/platform/subscriptions/{sub1}", headers=superadmin, json={"status": "bogus"})
    check("PATCH bad status 400", r.status_code == 400, r.text[:160])
    r = client.patch(f"{BASE}/platform/subscriptions/999999", headers=superadmin, json={"status": "active"})
    check("subscription patch 404", r.status_code == 404, r.text[:160])

    r = client.get(f"{BASE}/platform/subscriptions", headers=superadmin, params={"status": "active"})
    check(
        "filter status=active finds only school 3",
        r.status_code == 200 and [s["school_id"] for s in r.json()] == [3],
        r.text[:200],
    )
    r = client.get(f"{BASE}/platform/subscriptions", headers=superadmin, params={"school_id": 1})
    check(
        "filter school_id=1 finds only school 1",
        r.status_code == 200 and [s["school_id"] for s in r.json()] == [1],
        r.text[:200],
    )
    r = client.get(f"{BASE}/platform/subscriptions", headers=superadmin, params={"status": "bogus"})
    check("bad filter 400", r.status_code == 400, r.text[:160])

    r = client.delete(f"{BASE}/platform/subscriptions/{sub3}", headers=superadmin)
    check("subscription without invoices deletes 200", r.status_code == 200, r.text[:160])
    r = client.post(
        f"{BASE}/platform/subscriptions",
        headers=superadmin,
        json={"school_id": 3, "plan_id": 2, "status": "active", "notes": SUITE_NOTE},
    )
    check("school 3 subscription re-created", r.status_code == 201, r.text[:160])
    sub3 = r.json()["id"]
    r = client.delete(f"{BASE}/platform/plans/1", headers=superadmin)
    check(
        "plan in use refuses delete 409",
        r.status_code == 409 and "subscription(s) use this plan" in r.json()["detail"],
        r.text[:200],
    )

    # ============================ 4. invoices =========================== #
    print("\n=== 4. Bulk monthly invoices ===")
    r = client.post(f"{BASE}/platform/invoices/generate", headers=superadmin, json={})
    check("generate without month 422", r.status_code == 422, r.status_code)

    live = int(db_scalar("SELECT count(*) FROM subscriptions WHERE status IN ('trial','active','past_due')"))
    r = client.post(
        f"{BASE}/platform/invoices/generate", headers=superadmin, json={"period_month": CUR_MONTH.isoformat()}
    )
    check(
        "generate current month bills every live subscription",
        r.status_code == 200 and r.json()["created"] == live and r.json()["live_subscriptions"] == live,
        r.text[:200],
    )
    check(
        "due date is the month end",
        db_scalar(
            "SELECT count(*) FROM platform_invoices WHERE period_month = :m AND due_date = :d"
            " AND subscription_id IN (:s1, :s3)",
            m=CUR_MONTH,
            d=_month_end(CUR_MONTH),
            s1=sub1,
            s3=sub3,
        )
        == live,
        (CUR_MONTH.isoformat(), _month_end(CUR_MONTH).isoformat(), live),
    )

    r = client.post(f"{BASE}/platform/invoices/generate", headers=superadmin, json={"period_month": TODAY.isoformat()})
    check(
        "re-generate is idempotent (day normalized to the 1st, 0 created)",
        r.status_code == 200 and r.json()["created"] == 0 and r.json()["skipped"] == live,
        r.text[:200],
    )

    r = client.post(
        f"{BASE}/platform/invoices/generate", headers=superadmin, json={"period_month": OLD_MONTH.isoformat()}
    )
    check("back-dated month creates its invoices", r.status_code == 200 and r.json()["created"] == live, r.text[:200])

    r = client.get(
        f"{BASE}/platform/invoices", headers=superadmin, params={"status": "overdue", "month": OLD_MONTH.isoformat()}
    )
    overdue = r.json()
    check(
        "back-dated invoices read as overdue",
        len(overdue) == live
        and all(
            i["effective_status"] == "overdue" and i["status_label"] == "Overdue" and i["due_date"] < TODAY.isoformat()
            for i in overdue
        ),
        r.text[:250],
    )
    check("period_label is YYYY-MM", all(len(i["period_label"]) == 7 for i in overdue), overdue[:1])

    r = client.get(f"{BASE}/platform/invoices", headers=superadmin, params={"month": CUR_MONTH.isoformat()})
    current = r.json()
    check(
        "current month still pending (due in the future)",
        len(current) == live and all(i["effective_status"] == "pending" for i in current),
        r.text[:250],
    )

    old_s1 = next(i for i in overdue if i["school_id"] == 1)
    cur_s1 = next(i for i in current if i["school_id"] == 1)
    old_s3 = next(i for i in overdue if i["school_id"] == 3)

    r = client.patch(f"{BASE}/platform/invoices/{old_s1['id']}", headers=superadmin, json={"status": "overdue"})
    check(
        "overdue can never be PATCHed (computed on read)",
        r.status_code == 400 and "overdue is computed from the due date" in r.json()["detail"],
        r.text[:220],
    )
    r = client.patch(f"{BASE}/platform/invoices/999999", headers=superadmin, json={"status": "paid"})
    check("invoice patch 404", r.status_code == 404, r.text[:160])
    r = client.patch(
        f"{BASE}/platform/invoices/{cur_s1['id']}",
        headers=superadmin,
        json={"status": "waived", "notes": "waived by suite 20"},
    )
    check("waive 200", r.status_code == 200 and r.json()["status"] == "waived", r.text[:220])
    r = client.delete(f"{BASE}/platform/invoices/{old_s1['id']}", headers=superadmin)
    check("money has no DELETE (405)", r.status_code == 405, r.status_code)

    r = client.get(f"{BASE}/platform/invoices", headers=superadmin, params={"status": "paid"})
    check("nothing paid yet", r.status_code == 200 and r.json() == [], r.text[:200])
    r = client.get(f"{BASE}/platform/invoices", headers=superadmin, params={"status": "waived"})
    check(
        "exactly the one waived invoice",
        r.status_code == 200 and [i["id"] for i in r.json()] == [cur_s1["id"]],
        r.text[:200],
    )
    check(
        "school 3's back-dated invoice is still owed",
        old_s3["effective_status"] == "overdue" and old_s3["school_id"] == 3,
        old_s3,
    )

    # ============================ 5. payments =========================== #
    print("\n=== 5. Payments settle the ledger ===")
    r = client.post(f"{BASE}/platform/payments", headers=superadmin, json={"invoice_id": cur_s1["id"], "amount": 100})
    check("paying a waived invoice 409", r.status_code == 409, r.text[:160])
    r = client.post(
        f"{BASE}/platform/payments",
        headers=superadmin,
        json={"invoice_id": old_s1["id"], "amount": old_s1["amount"] + 1},
    )
    check(
        "overpay refused 400",
        r.status_code == 400 and "cannot exceed the invoice amount" in r.json()["detail"],
        r.text[:220],
    )
    r = client.post(f"{BASE}/platform/payments", headers=superadmin, json={"invoice_id": 999999, "amount": 100})
    check("unknown invoice 404", r.status_code == 404, r.text[:160])
    r = client.post(
        f"{BASE}/platform/payments",
        headers=superadmin,
        json={"invoice_id": old_s1["id"], "amount": 1, "method": "bitcoin"},
    )
    check("bad method 400", r.status_code == 400, r.text[:160])

    r = client.post(
        f"{BASE}/platform/payments",
        headers=superadmin,
        json={"invoice_id": old_s1["id"], "amount": old_s1["amount"], "method": "bank", "reference": "SUITE-TXN-20"},
    )
    check(
        "payment accepted 201 with labels and recorder",
        r.status_code == 201
        and r.json()["method_label"] == "Bank"
        and r.json()["recorded_by_name"] is not None
        and r.json()["reference"] == "SUITE-TXN-20",
        r.text[:250],
    )
    pay_id = r.json()["id"]

    r = client.get(f"{BASE}/platform/invoices", headers=superadmin, params={"school_id": 1})
    inv = next(i for i in r.json() if i["id"] == old_s1["id"])
    check(
        "one payment settles the invoice",
        inv["status"] == "paid" and inv["effective_status"] == "paid" and inv["paid_at"] is not None,
        inv,
    )
    r = client.post(f"{BASE}/platform/payments", headers=superadmin, json={"invoice_id": old_s1["id"], "amount": 1})
    check("already-paid invoice refuses a second payment 409", r.status_code == 409, r.text[:160])
    r = client.delete(f"{BASE}/platform/payments/{pay_id}", headers=superadmin)
    check("payments have no DELETE (404/405)", r.status_code in (404, 405), r.status_code)

    r = client.get(f"{BASE}/platform/payments", headers=superadmin, params={"invoice_id": old_s1["id"]})
    check("payments list filters by invoice", r.status_code == 200 and len(r.json()) == 1, r.text[:200])
    r = client.get(f"{BASE}/platform/payments", headers=superadmin, params={"method": "bank"})
    check(
        "payments list filters by method",
        r.status_code == 200 and all(p["method"] == "bank" for p in r.json()),
        r.text[:200],
    )
    r = client.get(f"{BASE}/platform/payments", headers=superadmin, params={"method": "bitcoin"})
    check("bad method filter 400", r.status_code == 400, r.text[:160])

    # History rules: an invoiced subscription is cancelled, never deleted.
    r = client.delete(f"{BASE}/platform/subscriptions/{sub1}", headers=superadmin)
    check(
        "invoiced subscription refuses delete 409",
        r.status_code == 409 and "Cancel it instead" in r.json()["detail"],
        r.text[:220],
    )
    r = client.patch(f"{BASE}/platform/subscriptions/{sub1}", headers=superadmin, json={"status": "cancelled"})
    check(
        "cancel stamps end_date",
        r.status_code == 200 and r.json()["end_date"] == TODAY.isoformat() and r.json()["status_label"] == "Cancelled",
        r.text[:250],
    )

    # ========================= 6. platform users ======================== #
    print("\n=== 6. Platform (school-less) users ===")
    r = client.get(f"{BASE}/platform/users", headers=superadmin)
    listed = {u["username"] for u in r.json()}
    db_listed = {row[0] for row in db_rows("SELECT username FROM users WHERE school_id IS NULL")}
    check(
        "list is exactly the school-less accounts",
        r.status_code == 200 and listed == db_listed,
        (sorted(listed), sorted(db_listed)),
    )
    check("school users are not platform users", "reception1" not in listed, sorted(listed))

    r = client.post(
        f"{BASE}/platform/users",
        headers=superadmin,
        json={
            "email": "suite.platform@platformadmin.edu",
            "username": "suite.platform",
            "first_name": "Suite",
            "last_name": "Platform",
            "password": "suitepass1",
        },
    )
    check(
        "platform user create 201 (school-less)", r.status_code == 201 and r.json()["school_id"] is None, r.text[:220]
    )
    puser = r.json()["id"]

    r = client.post(
        f"{BASE}/platform/users",
        headers=superadmin,
        json={
            "email": "other@platformadmin.edu",
            "username": "suite.platform",
            "first_name": "X",
            "last_name": "Y",
            "password": "suitepass1",
        },
    )
    check("duplicate username 400", r.status_code == 400, r.text[:160])
    r = client.post(
        f"{BASE}/platform/users",
        headers=superadmin,
        json={
            "email": "suite.platform@platformadmin.edu",
            "username": "suite.other",
            "first_name": "X",
            "last_name": "Y",
            "password": "suitepass1",
        },
    )
    check("duplicate email 400", r.status_code == 400, r.text[:160])

    r = client.patch(f"{BASE}/platform/users/{puser}", headers=superadmin, json={"first_name": "Patched"})
    check("platform user patch 200", r.status_code == 200 and r.json()["first_name"] == "Patched", r.text[:220])
    reception_id = db_scalar("SELECT id FROM users WHERE username = 'reception1'")
    r = client.patch(f"{BASE}/platform/users/{reception_id}", headers=superadmin, json={"first_name": "Nope"})
    check("a school user is not reachable here 404", r.status_code == 404, r.text[:160])
    r = client.delete(f"{BASE}/platform/users/999999", headers=superadmin)
    check("delete unknown 404", r.status_code == 404, r.text[:160])

    r = client.post(f"{BASE}/platform/users/{puser}/password", headers=superadmin, json={"password": "abc"})
    check("short reset password 400", r.status_code == 400, r.text[:160])
    r = client.post(f"{BASE}/platform/users/{puser}/password", headers=superadmin, json={"password": "suitepass2"})
    check("password reset 200", r.status_code == 200, r.text[:160])
    r = client.post(f"{BASE}/auth/login", json={"username": "suite.platform", "password": "suitepass2"})
    check("reset password logs in", r.status_code == 200, r.text[:160])
    r = client.patch(f"{BASE}/platform/users/{puser}", headers=superadmin, json={"is_active": False})
    check("deactivated platform user 200", r.status_code == 200 and r.json()["is_active"] is False, r.text[:200])
    r = client.post(f"{BASE}/auth/login", json={"username": "suite.platform", "password": "suitepass2"})
    check("deactivated login refused 403", r.status_code == 403, r.text[:160])
    r = client.patch(f"{BASE}/platform/users/{puser}", headers=superadmin, json={"is_active": True})
    check("re-activated 200", r.status_code == 200, r.text[:160])

    # The platform must never lock itself out.
    super_id = db_scalar("SELECT id FROM users WHERE username = 'superadmin'")
    r = client.patch(f"{BASE}/platform/users/{super_id}", headers=superadmin, json={"is_superuser": False})
    check(
        "demoting the last platform superadmin 400",
        r.status_code == 400 and r.json()["detail"] == "Cannot demote: last platform superadmin",
        r.text[:220],
    )
    r = client.patch(f"{BASE}/platform/users/{super_id}", headers=superadmin, json={"is_active": False})
    check(
        "deactivating the last platform superadmin 400",
        r.status_code == 400 and r.json()["detail"] == "Cannot deactivate: last platform superadmin",
        r.text[:220],
    )
    r = client.delete(f"{BASE}/platform/users/{super_id}", headers=superadmin)
    check(
        "deleting yourself 400", r.status_code == 400 and r.json()["detail"] == "Cannot delete yourself", r.text[:220]
    )
    check(
        "superadmin untouched by all three attempts",
        db_scalar("SELECT is_active AND is_superuser FROM users WHERE username = 'superadmin'") is True,
    )

    # A second platform superadmin may come and go while superadmin exists.
    r = client.post(
        f"{BASE}/platform/users",
        headers=superadmin,
        json={
            "email": "suite.aide@platformadmin.edu",
            "username": "suite.aide",
            "first_name": "Suite",
            "last_name": "Aide",
            "password": "suitepass1",
        },
    )
    check("second platform user created", r.status_code == 201, r.text[:200])
    aide = r.json()["id"]
    r = client.patch(f"{BASE}/platform/users/{aide}", headers=superadmin, json={"is_superuser": True})
    check(
        "promote to superuser allowed (another exists)",
        r.status_code == 200 and r.json()["is_superuser"] is True,
        r.text[:220],
    )
    r = client.patch(f"{BASE}/platform/users/{aide}", headers=superadmin, json={"is_superuser": False})
    check("demote the aide allowed", r.status_code == 200 and r.json()["is_superuser"] is False, r.text[:220])
    r = client.delete(f"{BASE}/platform/users/{aide}", headers=superadmin)
    check("aide deleted 200", r.status_code == 200, r.text[:160])

    r = client.delete(f"{BASE}/platform/users/{puser}", headers=superadmin)
    check("platform user deleted 200", r.status_code == 200, r.text[:160])
    r = client.get(f"{BASE}/platform/users", headers=superadmin)
    check("back to just the superadmin", [u["username"] for u in r.json()] == ["superadmin"], r.text[:200])

    # ========================== 7. support tickets ======================= #
    print("\n=== 7. Support tickets ===")
    r = client.post(
        f"{BASE}/platform/tickets",
        headers=superadmin,
        json={
            "school_id": 1,
            "subject": f"{TICKET_PREFIX} projector broken",
            "description": "Room 4",
            "priority": "high",
        },
    )
    check(
        "ticket create 201 (open, filed by superadmin)",
        r.status_code == 201
        and r.json()["status"] == "open"
        and r.json()["status_label"] == "Open"
        and r.json()["priority_label"] == "High"
        and r.json()["filed_by"] == "Platform SuperAdmin",
        r.text[:250],
    )
    t1 = r.json()["id"]

    r = client.post(
        f"{BASE}/platform/tickets",
        headers=superadmin,
        json={
            "school_id": 3,
            "subject": f"{TICKET_PREFIX} cannot export results",
            "priority": "normal",
        },
    )
    check("ticket for school 3 201", r.status_code == 201, r.text[:200])
    t2 = r.json()["id"]

    r = client.post(f"{BASE}/platform/tickets", headers=superadmin, json={"school_id": 999, "subject": "x"})
    check("unknown school 404", r.status_code == 404, r.text[:160])
    r = client.post(
        f"{BASE}/platform/tickets", headers=superadmin, json={"school_id": 1, "subject": "x", "priority": "bogus"}
    )
    check("bad priority 400", r.status_code == 400, r.text[:160])
    r = client.patch(f"{BASE}/platform/tickets/{t1}", headers=superadmin, json={"status": "bogus"})
    check("bad status 400", r.status_code == 400, r.text[:160])
    r = client.patch(f"{BASE}/platform/tickets/{t1}", headers=superadmin, json={"priority": "bogus"})
    check("bad PATCH priority 400", r.status_code == 400, r.text[:160])
    r = client.patch(f"{BASE}/platform/tickets/{t1}", headers=superadmin, json={"subject": "   "})
    check("blank subject 400", r.status_code == 400, r.text[:160])

    r = client.patch(f"{BASE}/platform/tickets/{t1}", headers=superadmin, json={"status": "resolved"})
    check(
        "resolve stamps resolved_at",
        r.status_code == 200 and r.json()["resolved_at"] is not None and r.json()["status_label"] == "Resolved",
        r.text[:250],
    )
    r = client.patch(f"{BASE}/platform/tickets/{t1}", headers=superadmin, json={"status": "in_progress"})
    check("reopening clears resolved_at", r.status_code == 200 and r.json()["resolved_at"] is None, r.text[:250])

    r = client.get(f"{BASE}/platform/tickets", headers=superadmin, params={"status": "open"})
    check(
        "status filter finds only school 3's ticket",
        r.status_code == 200 and [t["id"] for t in r.json()] == [t2],
        r.text[:250],
    )
    r = client.get(f"{BASE}/platform/tickets", headers=superadmin, params={"priority": "high"})
    check("priority filter", r.status_code == 200 and [t["id"] for t in r.json()] == [t1], r.text[:250])
    r = client.get(f"{BASE}/platform/tickets", headers=superadmin, params={"school_id": 3})
    check("school filter", r.status_code == 200 and [t["id"] for t in r.json()] == [t2], r.text[:250])
    r = client.get(f"{BASE}/platform/tickets", headers=superadmin, params={"status": "bogus"})
    check("bad status filter 400", r.status_code == 400, r.text[:160])

    r = client.delete(f"{BASE}/platform/tickets/{t2}", headers=superadmin)
    check("ticket delete 200", r.status_code == 200, r.text[:160])
    r = client.delete(f"{BASE}/platform/tickets/{t2}", headers=superadmin)
    check("ticket delete again 404", r.status_code == 404, r.text[:160])

    # ========================== 8. suspension ============================ #
    print("\n=== 8. Tenant suspension (the kill switch) ===")
    r = client.post(f"{BASE}/platform/schools/3/suspend", headers=superadmin)
    check("suspend school 3", r.status_code == 200 and r.json()["is_active"] is False, r.text[:200])
    r = client.post(f"{BASE}/platform/schools/3/suspend", headers=superadmin)
    check("double suspend 400", r.status_code == 400, r.text[:160])
    r = client.get(f"{BASE}/auth/me", headers=bfhs)
    check(
        "school 3 token dies with the exact string",
        r.status_code == 403 and r.json()["detail"] == SUSPENDED,
        r.text[:220],
    )
    r = client.post(f"{BASE}/platform/schools/3/activate", headers=superadmin)
    check("activate school 3", r.status_code == 200 and r.json()["is_active"] is True, r.text[:200])
    r = client.post(f"{BASE}/platform/schools/3/activate", headers=superadmin)
    check("double activate 400", r.status_code == 400, r.text[:160])
    r = client.get(f"{BASE}/auth/me", headers=bfhs)
    check("school 3 token works again after activate", r.status_code == 200, r.text[:200])

    # Full end-to-end on school 1: login, refresh and existing tokens all die.
    r = client.post(f"{BASE}/platform/schools/1/suspend", headers=superadmin)
    check("suspend school 1", r.status_code == 200 and r.json()["is_active"] is False, r.text[:200])
    try:
        d = client.get(f"{BASE}/platform/dashboard", headers=superadmin).json()
        check(
            "dashboard sees the suspended tenant",
            d["tenants_suspended"] == 1 and d["tenants_active"] == 1,
            (d["tenants_active"], d["tenants_suspended"]),
        )
        r = client.post(f"{BASE}/auth/login", json={"username": "reception1", "password": "reception123"})
        check(
            "suspended login 403 with the exact string",
            r.status_code == 403 and r.json()["detail"] == SUSPENDED,
            r.text[:220],
        )
        r = client.post(f"{BASE}/auth/refresh", json={"refresh_token": reception["refresh"]})
        check(
            "suspended refresh 403 with the exact string",
            r.status_code == 403 and r.json()["detail"] == SUSPENDED,
            r.text[:220],
        )
        r = client.get(f"{BASE}/auth/me", headers=reception["headers"])
        check(
            "existing token 403 with the exact string",
            r.status_code == 403 and r.json()["detail"] == SUSPENDED,
            r.text[:220],
        )
        r = client.get(f"{BASE}/dashboard", headers=admin)
        check(
            "a school-scoped superuser's token dies too",
            r.status_code == 403 and r.json()["detail"] == SUSPENDED,
            r.text[:220],
        )
        r = client.post(f"{BASE}/auth/login", json={"username": "superadmin", "password": "SuperAdmin@123"})
        check("platform superadmin still logs in while a tenant is suspended", r.status_code == 200, r.text[:200])
        r = client.get(f"{BASE}/platform/dashboard", headers=superadmin)
        check("platform portal still reachable while a tenant is suspended", r.status_code == 200, r.status_code)
    finally:
        r = client.post(f"{BASE}/platform/schools/1/activate", headers=superadmin)
        check("reactivate school 1 (finally)", r.status_code == 200 and r.json()["is_active"] is True, r.text[:200])

    r = client.post(f"{BASE}/auth/login", json={"username": "reception1", "password": "reception123"})
    check("login works again after reactivation", r.status_code == 200, r.status_code)

    # ========================== 9. dashboard KPIs ======================== #
    print("\n=== 9. Dashboard KPIs vs SQL (suite data still live) ===")
    r = client.get(f"{BASE}/platform/dashboard", headers=superadmin)
    check("dashboard 200", r.status_code == 200, r.text[:200])
    got = r.json()
    want = expected_dashboard()
    for key in (
        "tenants_total",
        "tenants_active",
        "tenants_suspended",
        "mrr",
        "overdue_count",
        "overdue_amount",
        "unpaid_count",
        "unpaid_amount",
        "paid_this_month",
        "open_tickets",
        "platform_users",
        "plans_active",
    ):
        check(f"KPI {key}", got[key] == want[key], (got[key], want[key]))
    check(
        "KPI schools rows match SQL",
        got["schools"] == want["schools"],
        [(g, w) for g, w in zip(got["schools"], want["schools"]) if g != w],
    )
    check(
        "suite data really is live (money + tickets present)",
        want["overdue_count"] >= 1 and want["paid_this_month"] > 0 and want["open_tickets"] >= 1 and want["mrr"] > 0,
        want,
    )

    # Sanity: the suite's own subscription shows up in its school's row.
    row1 = next(row for row in got["schools"] if row["id"] == 1)
    check(
        "school 1 row: plan, status and last invoice",
        row1["plan_name"] == "Basic"
        and row1["subscription_status"] == "cancelled"
        and row1["last_invoice_status"] == "waived",
        row1,
    )
    row3 = next(row for row in got["schools"] if row["id"] == 3)
    check(
        "school 3 row: plan + pending last invoice",
        row3["plan_name"] == "Standard"
        and row3["subscription_status"] == "active"
        and row3["last_invoice_status"] == "pending",
        row3,
    )
    check("school rows carry the real student count", row1["students"] == 25, row1["students"])

    # ------------------- the subscribed-schools roster ------------------- #
    # The operator's list: every school with its active-student headcount and
    # its date of subscription. Suite data is still live here, so both schools
    # hold a subscription and school 1's dates are real values to compare.
    r = client.get(f"{BASE}/platform/schools", headers=superadmin)
    check("roster 200", r.status_code == 200, r.text[:200])
    roster = r.json()
    rrows = {row["school_id"]: row for row in roster["schools"]}
    check("roster lists both schools", set(rrows) == {1, 3}, sorted(rrows))
    check(
        "roster totals describe the rows shown",
        roster["total_schools"] == 2
        and roster["subscribed"] == 2
        and roster["active_students"] == sum(row["active_students"] for row in roster["schools"]),
        (roster["total_schools"], roster["subscribed"], roster["active_students"]),
    )

    # A headcount is only trustworthy compared against the query it claims
    # to mirror - the same `enrollment_status = 'active'` definition the
    # student lists use.
    want_active = {
        int(school_id): int(n)
        for school_id, n in db_rows(
            "SELECT school_id, count(*) FROM students" " WHERE enrollment_status = 'active' GROUP BY school_id"
        )
    }
    check(
        "roster active_students match SQL per school",
        all(row["active_students"] == want_active.get(row["school_id"], 0) for row in roster["schools"]),
        [(row["school_id"], row["active_students"], want_active.get(row["school_id"], 0)) for row in roster["schools"]],
    )
    check("school 1 shows its 25 active students", rrows[1]["active_students"] == 25, rrows[1]["active_students"])
    check(
        "school 3 shows 0 active students",
        rrows[3]["active_students"] == 0,
        rrows[3]["active_students"],
    )

    # The date of subscription is the subscription's own start_date, echoed.
    want_start = {
        int(school_id): start.isoformat() if start else None
        for school_id, start in db_rows("SELECT school_id, start_date FROM subscriptions")
    }
    check(
        "roster start_date equals subscriptions.start_date",
        all(row["start_date"] == want_start.get(row["school_id"]) for row in roster["schools"]),
        [(row["school_id"], row["start_date"], want_start.get(row["school_id"])) for row in roster["schools"]],
    )
    check(
        "both subscribed rows carry a real date",
        all(rrows[sid]["start_date"] for sid in (1, 3)),
        [(sid, rrows[sid]["start_date"]) for sid in (1, 3)],
    )
    check(
        "plan and status travel with the row",
        rrows[1]["plan_name"] == "Basic"
        and rrows[1]["subscription_status"] == "cancelled"
        and rrows[3]["plan_name"] == "Standard"
        and rrows[3]["subscription_status"] == "active",
        (
            rrows[1]["plan_name"],
            rrows[1]["subscription_status"],
            rrows[3]["plan_name"],
            rrows[3]["subscription_status"],
        ),
    )

    # Filters, and the metacharacter that must not widen a search.
    r = client.get(f"{BASE}/platform/schools?status=cancelled", headers=superadmin)
    check(
        "status=cancelled narrows to school 1",
        r.status_code == 200 and [row["school_id"] for row in r.json()["schools"]] == [1],
        r.text[:200],
    )
    r = client.get(f"{BASE}/platform/schools?status=subscribed", headers=superadmin)
    check("status=subscribed returns both", r.status_code == 200 and len(r.json()["schools"]) == 2, r.text[:200])
    r = client.get(f"{BASE}/platform/schools?q=bfhs", headers=superadmin)
    check(
        "search narrows to school 3",
        r.status_code == 200 and [row["school_id"] for row in r.json()["schools"]] == [3],
        r.text[:200],
    )
    r = client.get(f"{BASE}/platform/schools?q=%25", headers=superadmin)
    check("a literal % matches no school", r.status_code == 200 and r.json()["schools"] == [], r.text[:200])
    r = client.get(f"{BASE}/platform/schools?status=nonsense", headers=superadmin)
    check("roster bad status 400", r.status_code == 400, r.text[:160])


superadmin: dict = {}


if __name__ == "__main__":
    main()
