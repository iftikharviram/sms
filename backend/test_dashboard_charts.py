"""End-to-end test for the interactive dashboard charts.

Covers the three endpoints added to `app/api/v1/dashboard.py`:

  * `/charts/attendance-trend` - per-day counts plus a present rate, with a
    window that ends on the LATEST MARKED DAY rather than on today, so a
    school that has stopped marking attendance still gets a real chart
    instead of an empty grid (and the returned window keeps the UI honest
    about how old the data is);
  * `/charts/fee-collection`   - billed (invoices due) vs collected
    (payments received), one point per month, months contiguous and zero-
    filled so the bar chart's x-axis never collapses;
  * `/charts/enrollment`       - active students by class and by gender.

Guards: the three share `_school_dashboard_user` with the main dashboard,
so a pure teacher is turned away exactly as the school-wide dashboard turns
them away (403), anonymous is 401, and a student never reaches the router
at all (`forbid_student`). Every endpoint is read-only.

Run: .venv/Scripts/python.exe test_dashboard_charts.py
"""

import sys
from datetime import date, timedelta

sys.path.insert(0, ".")

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.main import app

client = TestClient(app)
BASE = "/api/v1"
DB_URL = "postgresql+psycopg://postgres:Kviram$123@localhost:5432/sms_db"
engine = create_engine(DB_URL)

results: list[tuple[str, bool, object]] = []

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


def get(path: str, headers: dict | None = None, params: dict | None = None):
    return client.get(f"{BASE}{path}", headers=headers, params=params)


def iso(d: str) -> date:
    return date.fromisoformat(d)


def main() -> None:
    baselines = {
        table: db_scalar(f"SELECT count(*) FROM {table}")
        for table in ("users", "user_roles", "audit_logs", "attendance", "attendance_details")
    }

    admin = login("admin", "admin123")  # superuser + Admin role, school 1
    teacher = login("teacher1", "teacher123")  # pure Teacher: must be 403
    endpoints = (
        "/dashboard/charts/attendance-trend",
        "/dashboard/charts/fee-collection",
        "/dashboard/charts/enrollment",
    )

    # ------------------------------ guards ------------------------------ #
    print("\n=== Guards ===")
    for ep in endpoints:
        check(f"anonymous {ep.split('/')[-1]} -> 401", get(ep).status_code == 401, get(ep).status_code)
    for ep in endpoints:
        r = get(ep, teacher)
        check(
            f"pure teacher {ep.split('/')[-1]} -> 403",
            r.status_code == 403,
            (r.status_code, str(r.json().get("detail", ""))[:120]),
        )
    for ep in endpoints:
        check(f"admin {ep.split('/')[-1]} -> 200", get(ep, admin).status_code == 200, get(ep, admin).status_code)

    # The refactor that extracted the shared guard must not have changed
    # the two dashboards that already existed.
    check("main dashboard still 200", get("/dashboard/", admin).status_code == 200)
    check("teacher dashboard still 200", get("/dashboard/teacher", teacher).status_code == 200)

    # --------------------- attendance trend shape ----------------------- #
    print("\n=== Attendance trend ===")
    r = get("/dashboard/charts/attendance-trend", admin, {"days": 30})
    body = r.json()
    points = body["points"]
    latest = db_scalar(
        "SELECT max(date) FROM attendance WHERE school_id = :s", s=SCHOOL_ID
    )

    check("30 points returned", len(points) == 30, len(points))
    check(
        "window ends on the LATEST MARKED DAY, not today",
        iso(body["window_end"]) == latest,
        (body["window_end"], str(latest), "today=" + str(date.today())),
    )
    check(
        "window is exactly `days` calendar days wide",
        iso(body["window_end"]) - iso(body["window_start"]) == timedelta(days=29),
        (body["window_start"], body["window_end"]),
    )
    check(
        "first and last point match the window",
        points[0]["date"] == body["window_start"] and points[-1]["date"] == body["window_end"],
        (points[0]["date"], points[-1]["date"]),
    )
    check(
        "dates are contiguous (no skipped day)",
        all(
            iso(points[i + 1]["date"]) - iso(points[i]["date"]) == timedelta(days=1)
            for i in range(len(points) - 1)
        ),
    )

    marked = [p for p in points if p["total"] > 0]
    unmarked = [p for p in points if p["total"] == 0]
    check(
        "marked_days agrees with the points",
        body["marked_days"] == len(marked),
        (body["marked_days"], len(marked)),
    )
    check(
        "rate is null exactly when nothing was marked",
        all(p["present_rate"] is None for p in unmarked)
        and all(p["present_rate"] is not None for p in marked),
        [(p["date"], p["present_rate"]) for p in unmarked[:3]],
    )
    check(
        "rate equals present/total on every marked day",
        all(abs(p["present_rate"] - round(p["present"] / p["total"], 4)) < 1e-9 for p in marked),
        [(p["present"], p["total"], p["present_rate"]) for p in marked[:3]],
    )
    check(
        "status counts sum to the day's total",
        all(p["present"] + p["absent"] + p["late"] + p["leave"] == p["total"] for p in points),
    )

    # The totals must match the database, not just be internally consistent.
    db_total = db_scalar(
        "SELECT count(*) FROM attendance_details d "
        "JOIN attendance a ON a.id = d.attendance_id "
        "WHERE a.school_id = :s AND a.date BETWEEN :a AND :b",
        s=SCHOOL_ID,
        a=body["window_start"],
        b=body["window_end"],
    )
    check(
        "charted headcount matches the database",
        sum(p["total"] for p in points) == db_total,
        (sum(p["total"] for p in points), db_total),
    )
    db_present = db_scalar(
        "SELECT count(*) FROM attendance_details d "
        "JOIN attendance a ON a.id = d.attendance_id "
        "WHERE a.school_id = :s AND a.date BETWEEN :a AND :b AND d.status = 'present'",
        s=SCHOOL_ID,
        a=body["window_start"],
        b=body["window_end"],
    )
    check(
        "charted present count matches the database",
        sum(p["present"] for p in points) == db_present,
        (sum(p["present"] for p in points), db_present),
    )

    # ------------------------- param validation ------------------------- #
    print("\n=== Params ===")
    check("days=6 is refused (min 7)", get("/dashboard/charts/attendance-trend", admin, {"days": 6}).status_code == 422)
    check("days=500 is refused (max 180)", get("/dashboard/charts/attendance-trend", admin, {"days": 500}).status_code == 422)
    check("days=7 is accepted", get("/dashboard/charts/attendance-trend", admin, {"days": 7}).status_code == 200)
    check("months=2 is refused (min 3)", get("/dashboard/charts/fee-collection", admin, {"months": 2}).status_code == 422)
    check("months=25 is refused (max 24)", get("/dashboard/charts/fee-collection", admin, {"months": 25}).status_code == 422)

    r = get("/dashboard/charts/attendance-trend", admin, {"days": 7})
    check("days=7 really returns 7 points", len(r.json()["points"]) == 7, len(r.json()["points"]))

    # --------------------------- fee trend ------------------------------ #
    print("\n=== Fee collection ===")
    r = get("/dashboard/charts/fee-collection", admin, {"months": 12})
    body = r.json()
    fpoints = body["points"]
    check("12 monthly points", len(fpoints) == 12, len(fpoints))
    check(
        "months are unique, sorted and contiguous",
        len({p["month"] for p in fpoints}) == 12
        and fpoints == sorted(fpoints, key=lambda p: p["month"])
        and all(
            int(fpoints[i + 1]["month"][5:7]) - int(fpoints[i]["month"][5:7]) in (1, -11)
            for i in range(len(fpoints) - 1)
        ),
        [p["month"] for p in fpoints],
    )
    today = date.today()
    expected_end = today.replace(day=1)
    check("window ends on the 1st of this month", iso(body["window_end"]) == expected_end, body["window_end"])
    check(
        "window is 12 months wide",
        (expected_end.year * 12 + expected_end.month) - (iso(body["window_start"]).year * 12 + iso(body["window_start"]).month) == 11,
        (body["window_start"], body["window_end"]),
    )
    check(
        "every point carries both series",
        all(p["billed"] >= 0 and p["collected"] >= 0 for p in fpoints),
    )

    db_collected = db_scalar(
        "SELECT coalesce(sum(amount_paid), 0) FROM fee_payments "
        "WHERE school_id = :s AND payment_date >= :a AND payment_date < :b",
        s=SCHOOL_ID,
        a=body["window_start"],
        b=date(expected_end.year + (expected_end.month == 12), expected_end.month % 12 + 1, 1),
    )
    check(
        "charted collections match the database",
        abs(sum(p["collected"] for p in fpoints) - float(db_collected)) < 0.01,
        (sum(p["collected"] for p in fpoints), db_collected),
    )

    # --------------------------- enrollment ----------------------------- #
    print("\n=== Enrollment ===")
    body = get("/dashboard/charts/enrollment", admin).json()
    by_class, by_gender, total = body["by_class"], body["by_gender"], body["total_active"]

    db_total = db_scalar(
        "SELECT count(*) FROM students WHERE school_id = :s AND enrollment_status = 'active'",
        s=SCHOOL_ID,
    )
    check("total_active matches the database", total == db_total, (total, db_total))
    check("classes are listed", len(by_class) > 0, len(by_class))
    check("genders are listed", len(by_gender) > 0, len(by_gender))
    check(
        "class counts add up to the total (no student dropped)",
        sum(c["count"] for c in by_class) == total,
        (sum(c["count"] for c in by_class), total),
    )
    check(
        "gender counts add up to the total",
        sum(c["count"] for c in by_gender) == total,
        (sum(c["count"] for c in by_gender), total),
    )
    check(
        "sorted largest class first",
        all(by_class[i]["count"] >= by_class[i + 1]["count"] for i in range(len(by_class) - 1)),
        [(c["label"], c["count"]) for c in by_class],
    )
    check(
        "every label is non-empty",
        all(c["label"].strip() for c in by_class + by_gender),
        [(c["label"], c["count"]) for c in by_gender],
    )
    check(
        "gender labels are title-cased, not raw",
        all(c["label"] in ("Male", "Female", "Not recorded") for c in by_gender),
        [c["label"] for c in by_gender],
    )

    # ------------------------------ scoping ----------------------------- #
    print("\n=== Scoping ===")
    bfhs = login("bfhs.admin", "admin123")  # the OTHER school (id 3)
    bfhs_enroll = get("/dashboard/charts/enrollment", bfhs).json()
    bfhs_total = db_scalar(
        "SELECT count(*) FROM students WHERE school_id = 3 AND enrollment_status = 'active'"
    )
    check(
        "the other school sees only its own students",
        bfhs_enroll["total_active"] == bfhs_total,
        (bfhs_enroll["total_active"], bfhs_total),
    )
    check(
        "school 3 does not inherit school 1's class list",
        bfhs_enroll["total_active"] != total or bfhs_enroll["by_class"] != by_class,
        bfhs_enroll["total_active"],
    )
    superadmin = login("superadmin", "SuperAdmin@123")
    r = get("/dashboard/charts/enrollment", superadmin)
    check(
        "a login with no school gets an empty (not broken) payload",
        r.status_code == 200 and r.json()["total_active"] == 0,
        (r.status_code, r.json() if r.status_code == 200 else r.text[:120]),
    )

    # ---------------------------- read-only ----------------------------- #
    print("\n=== Read-only ===")
    for table, expected in baselines.items():
        got = db_scalar(f"SELECT count(*) FROM {table}")
        check(f"{table} untouched ({expected})", got == expected, got)

    # ----------------------------- summary ------------------------------ #
    failed = [name for name, ok, _ in results if not ok]
    print(f"\n{'=' * 60}")
    print(f"TOTAL: {len(results)}  PASS: {len(results) - len(failed)}  FAIL: {len(failed)}")
    if failed:
        print("Failed checks:")
        for name in failed:
            print("  -", name)
        sys.exit(1)
    print("All dashboard chart checks passed.")


if __name__ == "__main__":
    main()
