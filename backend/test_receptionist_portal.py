"""End-to-end test for the Receptionist Portal.

Covers: reception1/admin login + the Receptionist role's exact permission
set (and what it must NOT reach) -> dashboard KPIs compared against the
database -> visitor records (log in, search, check out, student link) ->
phone calls (directions, validation, links) -> appointments (status
transitions, date filters) -> parent inquiries (channels, statuses, parent/
student links) -> the shared admission front door (record, update, convert,
submit - while approvals stay refused) -> the desk's student/parent lookup
-> communication reads (notices, announcements, notifications) with writes
refused -> boundaries (money, users, roles, settings, promotions, exams and
other schools all 403) -> tenant probes for school 3 in every front-desk
table. Everything created is removed in cleanup so the suite can be re-run.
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

TODAY = date.today()
TODAY_ISO = TODAY.isoformat()

# Tables this suite writes. Captured as id floors at start, deleted above
# them in cleanup - baseline rows (left behind by other suites) stay intact.
FLOOR_TABLES = (
    "visitor_logs",
    "phone_calls",
    "appointments",
    "parent_inquiries",
    "student_admissions",
    "admission_inquiries",
    "student_changes",
    "notifications",
    "student_documents",
)

results: list[tuple[str, bool, object]] = []
floors: dict[str, int] = {}

# Ids created by this run.
created: dict[str, int] = {}


def check(name: str, cond: bool, detail: object = "") -> None:
    results.append((name, bool(cond), detail))
    shown = str(detail)[:300]
    print(("PASS" if cond else "FAIL"), "-", name, ("| " + shown) if shown else "")


def login(username: str, password: str) -> dict:
    r = client.post(f"{BASE}/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, f"login {username} failed: {r.status_code} {r.text}"
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


reception = login("reception1", "reception123")
admin = login("admin", "admin123")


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


def db_today():
    """The database's own notion of today (what the KPI queries bucket by)."""
    return db_scalar("SELECT CURRENT_DATE")


def _capture_floors() -> None:
    for table in FLOOR_TABLES:
        floors[table] = int(db_scalar(f"SELECT COALESCE(max(id), 0) FROM {table}") or 0)


def _cleanup_once() -> None:
    """Delete every row this suite created (children first)."""
    f = floors

    def above(table: str) -> str:
        return f" WHERE id > {f.get(table, 10**9)}"

    # The converted inquiry points at the draft application; drop the link
    # before the application itself goes.
    db_exec(
        "UPDATE admission_inquiries SET admission_id = NULL " "WHERE id > :floor AND admission_id IS NOT NULL",
        floor=f.get("admission_inquiries", 10**9),
    )
    for sql in (
        "DELETE FROM visitor_logs" + above("visitor_logs"),
        "DELETE FROM phone_calls" + above("phone_calls"),
        "DELETE FROM appointments" + above("appointments"),
        "DELETE FROM parent_inquiries" + above("parent_inquiries"),
        "DELETE FROM student_documents" + above("student_documents"),
        "DELETE FROM student_changes" + above("student_changes"),
        "DELETE FROM notifications" + above("notifications"),
        "DELETE FROM student_admissions" + above("student_admissions"),
        "DELETE FROM admission_inquiries" + above("admission_inquiries"),
    ):
        db_exec(sql)

    # The school-3 probe rows used for the tenant checks.
    db_exec("DELETE FROM visitor_logs WHERE visitor_name = 'BFHS Probe Visitor'")
    db_exec("DELETE FROM phone_calls WHERE phone = 'BFHS-PROBE-CALL'")
    db_exec("DELETE FROM appointments WHERE title = 'BFHS Probe Appointment'")
    db_exec("DELETE FROM parent_inquiries WHERE subject = 'BFHS Probe Inquiry'")
    db_exec("DELETE FROM admission_inquiries WHERE student_name = 'BFHS Probe Lead'")
    db_exec("DELETE FROM students WHERE student_id = 'BFHS-PROBE-1'")


def cleanup() -> None:
    try:
        _cleanup_once()
    except Exception as exc:  # noqa: BLE001 - cleanup must not mask a failure
        print("cleanup error:", exc)


# ---------------------------------- main ----------------------------------- #


def main() -> None:
    cleanup()
    _capture_floors()

    # Baseline this suite depends on (real school data, captured by floors).
    for name, expected in (
        ("students", 25),
        ("parents", 25),
        ("families", 1),
    ):
        actual = db_scalar(f"SELECT count(*) FROM {name}")
        check(f"baseline {name}", actual == expected, (actual, expected))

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
            "no BFHS probe rows left behind",
            db_scalar(
                "SELECT (SELECT count(*) FROM visitor_logs WHERE visitor_name = 'BFHS Probe Visitor')"
                " + (SELECT count(*) FROM phone_calls WHERE phone = 'BFHS-PROBE-CALL')"
                " + (SELECT count(*) FROM appointments WHERE title = 'BFHS Probe Appointment')"
                " + (SELECT count(*) FROM parent_inquiries WHERE subject = 'BFHS Probe Inquiry')"
                " + (SELECT count(*) FROM students WHERE student_id = 'BFHS-PROBE-1')"
            )
            == 0,
        )
        check(
            "reception1 still exists and is active",
            db_scalar("SELECT is_active FROM users WHERE username = 'reception1'") is True,
        )
        check(
            "the Receptionist role keeps its 28 permissions",
            db_scalar(
                "SELECT count(*) FROM role_permissions rp "
                "JOIN roles r ON r.id = rp.role_id JOIN permissions p ON p.id = rp.permission_id "
                "WHERE r.name = 'Receptionist'"
            )
            == 28,
        )
        check(
            "298 permissions in total (276 + 14 library + 8 paper-generator ones)",
            db_scalar("SELECT count(*) FROM permissions") == 298,
            db_scalar("SELECT count(*) FROM permissions"),
        )
        check("students untouched", db_scalar("SELECT count(*) FROM students") == 25)
        check("no checks failed before cleanup", failed == [], failed)

    print(f"\n{len(results) - len([1 for _, ok, _ in results if not ok])}/{len(results)} checks passed")
    failed = [name for name, ok, _ in results if not ok]
    assert not failed, f"failed checks: {failed}"
    print("ALL RECEPTIONIST PORTAL TESTS PASSED")


def _run() -> None:
    # ===================== 1. role, login, permissions =================== #
    print("\n=== 1. Role, login and permissions ===")
    r = client.get(f"{BASE}/auth/me", headers=reception)
    check("reception1 reads /auth/me", r.status_code == 200, r.status_code)
    me = r.json()
    check(
        "role is Receptionist",
        (me.get("role") or {}).get("name") == "Receptionist",
        me.get("role"),
    )
    check("role id is 9", (me.get("role") or {}).get("id") == 9, (me.get("role") or {}).get("id"))
    check("school is Green Valley", me.get("school_id") == 1, me.get("school_id"))
    check("account is active", me.get("is_active") is True)

    perms = {p["codename"] for p in (me.get("role") or {}).get("permissions", [])}
    expected = {
        # the desk's own four tables
        "view_visitorlog",
        "create_visitorlog",
        "update_visitorlog",
        "view_phonecall",
        "create_phonecall",
        "update_phonecall",
        "view_appointment",
        "create_appointment",
        "update_appointment",
        "view_parentinquiry",
        "create_parentinquiry",
        "update_parentinquiry",
        # context
        "view_dashboard",
        "view_notification",
        "view_notice",
        "view_announcement",
        # shared admission front door (drafts only)
        "view_admissioninquiry",
        "create_admissioninquiry",
        "update_admissioninquiry",
        "view_admission",
        "create_admission",
        "update_admission",
        "view_studentdocument",
        "create_studentdocument",
        # lookups
        "view_student",
        "view_parent",
        "view_class",
        "view_section",
    }
    check(
        "holds exactly the 28 portal permissions",
        perms == expected,
        sorted(perms ^ expected),
    )

    forbidden = {
        "approve_admission",
        "manage_admission",
        "create_student",
        "update_student",
        "create_parent",
        "view_feeinvoice",
        "create_feepayment",
        "view_finance",
        "view_employeesalary",
        "create_user",
        "view_role",
        "update_school",
        "manage_promotion",
        "create_exam",
        "publish_exam",
        "create_notice",
        "update_notice",
        "create_grade",
        "delete_notice",
    }
    check("holds none of the forbidden permissions", not (perms & forbidden), sorted(perms & forbidden))

    r = client.post(f"{BASE}/auth/login", json={"username": "reception1", "password": "wrong"})
    check("wrong password refused", r.status_code in (400, 401), r.status_code)

    db_exec("UPDATE users SET is_active = FALSE WHERE username = 'reception1'")
    try:
        r = client.post(f"{BASE}/auth/login", json={"username": "reception1", "password": "reception123"})
        check("deactivated login refused with 403", r.status_code == 403, (r.status_code, r.text[:80]))
    finally:
        db_exec("UPDATE users SET is_active = TRUE WHERE username = 'reception1'")

    # The Admin inherits the desk; the Principal does not.
    r = client.get(f"{BASE}/auth/me", headers=admin)
    admin_perms = {p["codename"] for p in r.json()["role"]["permissions"]}
    check("Admin also holds the portal permissions", expected <= admin_perms, sorted(expected - admin_perms))
    r = client.get(f"{BASE}/auth/me", headers=login("principal1", "principal123"))
    principal_perms = {p["codename"] for p in r.json()["role"]["permissions"]}
    check(
        "Principal gets none of the front-desk writes",
        not ({"create_visitorlog", "create_appointment"} & principal_perms),
    )
    check("Principal cannot log a visitor", "create_visitorlog" not in principal_perms)

    # ============================ 2. dashboard =========================== #
    print("\n=== 2. Dashboard ===")
    r = client.get(f"{BASE}/reception/dashboard", headers=reception)
    check("dashboard responds", r.status_code == 200, r.status_code)
    dash = r.json()
    k = dash["kpis"]
    expected_kpis = {
        "visitors_today": int(
            db_scalar("SELECT count(*) FROM visitor_logs WHERE school_id = 1 " "AND date(checked_in_at) = CURRENT_DATE")
        ),
        "visitors_on_site": int(
            db_scalar(
                "SELECT count(*) FROM visitor_logs WHERE school_id = 1 "
                "AND date(checked_in_at) = CURRENT_DATE AND checked_out_at IS NULL"
            )
        ),
        "calls_today": int(
            db_scalar("SELECT count(*) FROM phone_calls WHERE school_id = 1 AND date(called_at) = CURRENT_DATE")
        ),
        "calls_incoming": int(
            db_scalar(
                "SELECT count(*) FROM phone_calls WHERE school_id = 1 "
                "AND date(called_at) = CURRENT_DATE AND direction = 'incoming'"
            )
        ),
        "calls_outgoing": int(
            db_scalar(
                "SELECT count(*) FROM phone_calls WHERE school_id = 1 "
                "AND date(called_at) = CURRENT_DATE AND direction = 'outgoing'"
            )
        ),
        "appointments_today": int(
            db_scalar("SELECT count(*) FROM appointments WHERE school_id = 1 AND appointment_date = CURRENT_DATE")
        ),
        "appointments_pending": int(
            db_scalar(
                "SELECT count(*) FROM appointments WHERE school_id = 1 "
                "AND status = 'scheduled' AND appointment_date >= CURRENT_DATE"
            )
        ),
        "parent_inquiries_open": int(
            db_scalar(
                "SELECT count(*) FROM parent_inquiries WHERE school_id = 1 " "AND status IN ('open', 'follow_up')"
            )
        ),
        "admission_inquiries_open": int(
            db_scalar(
                "SELECT count(*) FROM admission_inquiries WHERE school_id = 1 "
                "AND status IN ('new', 'contacted', 'visit_scheduled')"
            )
        ),
    }
    for key, expected_value in expected_kpis.items():
        check(f"KPI {key} matches the database", k.get(key) == expected_value, (k.get(key), expected_value))
    check(
        "incoming + outgoing = calls today",
        k["calls_incoming"] + k["calls_outgoing"] == k["calls_today"],
        k,
    )
    check(
        "dashboard offers the six quick actions",
        len(dash["quick_actions"]) == 6,
        [a["href"] for a in dash["quick_actions"]],
    )
    check(
        "dashboard lists are shaped for the desk",
        all(
            isinstance(dash[key], list)
            for key in (
                "recent_visitors",
                "recent_calls",
                "upcoming_appointments",
                "open_parent_inquiries",
                "open_admission_inquiries",
            )
        ),
    )

    # ========================= 3. visitor records ========================= #
    print("\n=== 3. Visitor records ===")
    r = client.post(
        f"{BASE}/reception/visitors",
        headers=reception,
        json={
            "visitor_name": "Visitor One",
            "phone": "0300-5550001",
            "purpose": "Fee slip collection",
            "person_to_meet": "Accountant",
            "student_id": 1,
            "notes": "asked at the gate",
        },
    )
    check("visitor checked in", r.status_code == 201, (r.status_code, r.text[:160]))
    visitor = r.json()
    created["visitor"] = visitor["id"]
    check(
        "student link is denormalised",
        visitor["student_name"] == "Ali Ahmed",
        visitor["student_name"],
    )
    check(
        "recorded by the receptionist",
        visitor["recorded_by_name"] == "Rimsha Khan",
        visitor["recorded_by_name"],
    )
    check("visit starts on site", visitor["checked_out_at"] is None)

    r = client.post(
        f"{BASE}/reception/visitors",
        headers=reception,
        json={"visitor_name": "Visitor Two", "purpose": "Delivery"},
    )
    check("second visitor checked in", r.status_code == 201, r.status_code)
    created["visitor2"] = r.json()["id"]

    r = client.post(
        f"{BASE}/reception/visitors",
        headers=reception,
        json={"visitor_name": "No Purpose"},
    )
    check("purpose is required", r.status_code == 422, r.status_code)

    r = client.post(
        f"{BASE}/reception/visitors",
        headers=reception,
        json={"visitor_name": "Ghost", "purpose": "x", "student_id": 999999},
    )
    check("unknown student link refused", r.status_code == 404, (r.status_code, r.text[:100]))

    r = client.get(f"{BASE}/reception/visitors", headers=reception)
    check("visitors listed", r.status_code == 200 and len(r.json()) >= 2, r.status_code)

    r = client.get(f"{BASE}/reception/visitors", headers=reception, params={"q": "Fee slip"})
    check(
        "search by purpose finds the visit",
        [row["id"] for row in r.json()] == [created["visitor"]],
        [row["visitor_name"] for row in r.json()],
    )

    r = client.get(f"{BASE}/reception/visitors", headers=reception, params={"q": "nobody-here"})
    check("search with no hits is empty", r.status_code == 200 and r.json() == [])

    r = client.get(f"{BASE}/reception/visitors", headers=reception, params={"on_site": "true"})
    on_site_ids = {row["id"] for row in r.json()}
    check(
        "on-site filter shows both open visits",
        created["visitor"] in on_site_ids and created["visitor2"] in on_site_ids,
        sorted(on_site_ids),
    )

    r = client.patch(
        f"{BASE}/reception/visitors/{created['visitor']}",
        headers=reception,
        json={"purpose": "Fee slip collection (delayed)", "notes": "came back later"},
    )
    check("visit can be edited", r.status_code == 200 and "delayed" in r.json()["purpose"], r.text[:140])

    r = client.patch(
        f"{BASE}/reception/visitors/{created['visitor']}",
        headers=reception,
        json={"checked_out_at": f"{TODAY_ISO}T12:00:00"},
    )
    check(
        "check-out stamps the time",
        r.status_code == 200 and r.json()["checked_out_at"] is not None,
        r.text[:140],
    )

    r = client.get(f"{BASE}/reception/visitors", headers=reception, params={"on_site": "false"})
    check(
        "checked-out visit leaves the on-site list",
        created["visitor"] in {row["id"] for row in r.json()},
        [row["visitor_name"] for row in r.json()],
    )

    r = client.get(
        f"{BASE}/reception/visitors",
        headers=reception,
        params={"from_date": (db_today() + timedelta(days=1)).isoformat()},
    )
    check("date filter can exclude today's visits", r.json() == [], r.text[:120])

    r = client.get(f"{BASE}/reception/dashboard", headers=reception)
    k2 = r.json()["kpis"]
    check(
        "dashboard sees today's two check-ins",
        k2["visitors_today"] == expected_kpis["visitors_today"] + 2,
        (k2["visitors_today"], expected_kpis["visitors_today"]),
    )
    check(
        "one visitor has left the building",
        k2["visitors_on_site"] == expected_kpis["visitors_on_site"] + 1,
        (k2["visitors_on_site"], expected_kpis["visitors_on_site"]),
    )

    # ========================== 4. phone calls =========================== #
    print("\n=== 4. Phone calls ===")
    r = client.post(
        f"{BASE}/reception/calls",
        headers=reception,
        json={
            "direction": "incoming",
            "caller_name": "Mrs Qureshi",
            "phone": "0300-5550002",
            "topic": "Admission timing for class 6",
            "duration_minutes": 4,
            "notes": "asked about the fee structure",
        },
    )
    check("incoming call logged", r.status_code == 201, (r.status_code, r.text[:160]))
    call = r.json()
    created["call"] = call["id"]

    r = client.post(
        f"{BASE}/reception/calls",
        headers=reception,
        json={"direction": "outgoing", "phone": "0300-5550003", "topic": "Callback to Mrs Qureshi"},
    )
    check("outgoing call logged", r.status_code == 201, r.status_code)
    created["call2"] = r.json()["id"]

    r = client.post(
        f"{BASE}/reception/calls",
        headers=reception,
        json={"direction": "sideways", "phone": "0300"},
    )
    check("bad direction refused", r.status_code == 400, (r.status_code, r.text[:120]))

    r = client.post(f"{BASE}/reception/calls", headers=reception, json={"direction": "incoming"})
    check("phone number is required", r.status_code == 422, r.status_code)

    r = client.post(
        f"{BASE}/reception/calls",
        headers=reception,
        json={"direction": "incoming", "phone": "0300", "inquiry_id": 999999},
    )
    check("unknown inquiry link refused", r.status_code == 404, (r.status_code, r.text[:100]))

    r = client.get(f"{BASE}/reception/calls", headers=reception, params={"direction": "outgoing"})
    check(
        "direction filter works",
        [row["id"] for row in r.json()] == [created["call2"]],
        [row["caller_name"] for row in r.json()],
    )

    r = client.get(f"{BASE}/reception/calls", headers=reception, params={"q": "Admission timing"})
    check(
        "search by topic finds the call",
        [row["id"] for row in r.json()] == [created["call"]],
        [row["topic"] for row in r.json()],
    )

    r = client.patch(
        f"{BASE}/reception/calls/{created['call']}",
        headers=reception,
        json={"duration_minutes": 6, "notes": "callback promised tomorrow"},
    )
    check("call can be amended", r.status_code == 200 and r.json()["duration_minutes"] == 6, r.text[:140])

    r = client.get(f"{BASE}/reception/dashboard", headers=reception)
    k3 = r.json()["kpis"]
    check(
        "dashboard counts both calls today",
        k3["calls_today"] == expected_kpis["calls_today"] + 2,
        (k3["calls_today"], expected_kpis["calls_today"]),
    )
    check(
        "the split adds up",
        k3["calls_incoming"] - expected_kpis["calls_incoming"] == 1
        and k3["calls_outgoing"] - expected_kpis["calls_outgoing"] == 1,
        k3,
    )

    # ========================= 5. appointments =========================== #
    print("\n=== 5. Appointments ===")
    day = (TODAY + timedelta(days=5)).isoformat()
    r = client.post(
        f"{BASE}/reception/appointments",
        headers=reception,
        json={
            "title": "Admission discussion",
            "person_name": "Mr Siddiqui",
            "phone": "0300-5550004",
            "appointment_date": day,
            "start_time": "10:00",
            "end_time": "10:30",
            "student_id": 1,
            "notes": "wants class 6 seat availability",
        },
    )
    check("appointment booked", r.status_code == 201, (r.status_code, r.text[:160]))
    appt = r.json()
    created["appt"] = appt["id"]
    check("starts as scheduled", appt["status"] == "scheduled", appt["status"])
    check(
        "appointment carries the student link",
        appt["student_name"] == "Ali Ahmed",
        appt["student_name"],
    )

    r = client.post(
        f"{BASE}/reception/appointments",
        headers=reception,
        json={"title": "Bad status", "person_name": "x", "appointment_date": day, "status": "whenever"},
    )
    check("bad status refused on create", r.status_code == 400, (r.status_code, r.text[:120]))

    r = client.post(
        f"{BASE}/reception/appointments",
        headers=reception,
        json={"title": "Bad date", "person_name": "x"},
    )
    check("appointment date is required", r.status_code == 422, r.status_code)

    r = client.get(f"{BASE}/reception/appointments", headers=reception, params={"status": "scheduled"})
    check(
        "status filter finds the booking",
        created["appt"] in {row["id"] for row in r.json()},
        len(r.json()),
    )

    r = client.get(
        f"{BASE}/reception/appointments",
        headers=reception,
        params={"from_date": day, "to_date": day},
    )
    check(
        "date filter finds the booking",
        [row["id"] for row in r.json()] == [created["appt"]],
        [row["title"] for row in r.json()],
    )

    r = client.patch(
        f"{BASE}/reception/appointments/{created['appt']}",
        headers=reception,
        json={"status": "completed"},
    )
    check("appointment marked completed", r.status_code == 200 and r.json()["status"] == "completed", r.text[:140])

    r = client.patch(
        f"{BASE}/reception/appointments/{created['appt']}",
        headers=reception,
        json={"status": "party"},
    )
    check("bad status refused on update", r.status_code == 400, (r.status_code, r.text[:120]))

    r = client.patch(
        f"{BASE}/reception/appointments/{created['appt']}",
        headers=reception,
        json={"title": "Admission discussion (rebooked)"},
    )
    check("appointment can be renamed", r.status_code == 200 and "rebooked" in r.json()["title"], r.text[:140])

    r = client.post(
        f"{BASE}/reception/appointments",
        headers=reception,
        json={"title": "Today visit", "person_name": "Walk-in", "appointment_date": TODAY_ISO},
    )
    check("an appointment for today", r.status_code == 201, r.status_code)
    created["appt_today"] = r.json()["id"]
    r = client.patch(
        f"{BASE}/reception/appointments/{created['appt_today']}",
        headers=reception,
        json={"status": "no_show"},
    )
    check("no-show is a valid outcome", r.status_code == 200 and r.json()["status"] == "no_show")

    r = client.get(f"{BASE}/reception/dashboard", headers=reception)
    k4 = r.json()["kpis"]
    check(
        "dashboard counts today's appointment",
        k4["appointments_today"] == expected_kpis["appointments_today"] + 1,
        (k4["appointments_today"], expected_kpis["appointments_today"]),
    )
    check(
        "completed/no-show bookings leave the pending queue",
        k4["appointments_pending"] == expected_kpis["appointments_pending"],
        (k4["appointments_pending"], expected_kpis["appointments_pending"]),
    )

    # ======================= 6. parent inquiries ========================= #
    print("\n=== 6. Parent inquiries ===")
    parent_id = db_scalar("SELECT id FROM parents WHERE school_id = 1 ORDER BY id LIMIT 1")
    r = client.post(
        f"{BASE}/reception/parent-inquiries",
        headers=reception,
        json={
            "subject": "Uniform sizing for class 6",
            "channel": "walk_in",
            "detail": "Needs a larger blazer for Ali",
            "student_id": 1,
            "parent_id": parent_id,
            "phone": "0300-5550005",
        },
    )
    check("parent inquiry recorded", r.status_code == 201, (r.status_code, r.text[:160]))
    inquiry = r.json()
    created["parent_inquiry"] = inquiry["id"]
    check(
        "student and parent links are denormalised",
        inquiry["student_name"] == "Ali Ahmed" and inquiry["parent_name"],
        (inquiry["student_name"], inquiry["parent_name"]),
    )

    r = client.post(
        f"{BASE}/reception/parent-inquiries",
        headers=reception,
        json={"subject": "Bad channel", "channel": "telepathy"},
    )
    check("bad channel refused", r.status_code == 400, (r.status_code, r.text[:120]))

    r = client.post(
        f"{BASE}/reception/parent-inquiries",
        headers=reception,
        json={"subject": "Bad status", "status": "sorted"},
    )
    check("bad status refused on create", r.status_code == 400, (r.status_code, r.text[:120]))

    r = client.post(
        f"{BASE}/reception/parent-inquiries",
        headers=reception,
        json={"subject": "Ghost parent", "parent_id": 999999},
    )
    check("unknown parent link refused", r.status_code == 404, (r.status_code, r.text[:100]))

    r = client.get(
        f"{BASE}/reception/parent-inquiries",
        headers=reception,
        params={"status": "open"},
    )
    check(
        "open filter finds the inquiry",
        created["parent_inquiry"] in {row["id"] for row in r.json()},
        len(r.json()),
    )

    r = client.get(
        f"{BASE}/reception/parent-inquiries",
        headers=reception,
        params={"q": "blazer"},
    )
    check(
        "search by detail finds the inquiry",
        [row["id"] for row in r.json()] == [created["parent_inquiry"]],
        [row["subject"] for row in r.json()],
    )

    r = client.patch(
        f"{BASE}/reception/parent-inquiries/{created['parent_inquiry']}",
        headers=reception,
        json={"status": "follow_up"},
    )
    check("inquiry moved to follow_up", r.status_code == 200 and r.json()["status"] == "follow_up")

    r = client.patch(
        f"{BASE}/reception/parent-inquiries/{created['parent_inquiry']}",
        headers=reception,
        json={"status": "resolved", "resolution": "Ordered size 34 from the vendor"},
    )
    check(
        "inquiry resolved with a note",
        r.status_code == 200 and r.json()["status"] == "resolved" and "34" in r.json()["resolution"],
        r.text[:160],
    )

    r = client.get(f"{BASE}/reception/dashboard", headers=reception)
    k5 = r.json()["kpis"]
    check(
        "dashboard's open count dropped after the resolution",
        k5["parent_inquiries_open"] == expected_kpis["parent_inquiries_open"],
        (k5["parent_inquiries_open"], expected_kpis["parent_inquiries_open"]),
    )

    # ==================== 7. the admission front door ==================== #
    print("\n=== 7. Admission front door ===")
    r = client.post(
        f"{BASE}/admission-inquiries/",
        headers=reception,
        json={
            "student_name": "Reception Probe",
            "guardian_name": "Probe Guardian",
            "contact_number": "0300-5550006",
            "inquiry_date": TODAY_ISO,
            "source": "visit",
            "remarks": "walked in off the street",
            "status": "new",
        },
    )
    check("admission inquiry recorded", r.status_code == 201, (r.status_code, r.text[:160]))
    lead = r.json()
    created["admission_inquiry"] = lead["id"]

    r = client.get(f"{BASE}/admission-inquiries/", headers=reception, params={"q": "Reception Probe"})
    check(
        "the lead is searchable from this desk",
        [row["id"] for row in r.json()] == [created["admission_inquiry"]],
        len(r.json()),
    )

    r = client.put(
        f"{BASE}/admission-inquiries/{created['admission_inquiry']}",
        headers=reception,
        json={"status": "contacted"},
    )
    check("lead moved to contacted", r.status_code == 200 and r.json()["status"] == "contacted")

    r = client.post(
        f"{BASE}/reception/dashboard",
        headers=reception,
    )
    check("dashboard is GET-only", r.status_code in (404, 405), r.status_code)

    r = client.get(f"{BASE}/reception/dashboard", headers=reception)
    open_ids = [row["id"] for row in r.json()["open_admission_inquiries"]]
    check(
        "open lead appears on the dashboard",
        created["admission_inquiry"] in open_ids,
        open_ids,
    )

    r = client.post(
        f"{BASE}/admission-inquiries/{created['admission_inquiry']}/convert",
        headers=reception,
    )
    check("lead converted into an application", r.status_code == 200, (r.status_code, r.text[:200]))
    created["admission"] = r.json()["admission_id"]
    check(
        "inquiry marked converted",
        r.json()["status"] == "converted",
        r.json()["status"],
    )

    r = client.post(
        f"{BASE}/admission-inquiries/{created['admission_inquiry']}/convert",
        headers=reception,
    )
    check("converting twice is refused", r.status_code == 409, (r.status_code, r.text[:120]))

    r = client.get(f"{BASE}/admissions/", headers=reception)
    check(
        "the draft application is listed",
        r.status_code == 200 and created["admission"] in {row["id"] for row in r.json()},
        r.status_code,
    )

    r = client.post(f"{BASE}/admissions/{created['admission']}/submit", headers=reception)
    check("receptionist can submit the draft", r.status_code == 200 and r.json()["status"] == "submitted", r.text[:160])

    r = client.post(f"{BASE}/admissions/{created['admission']}/review", headers=reception)
    check(
        "receptionist can move it to review",
        r.status_code == 200 and r.json()["status"] == "under_review",
        r.text[:160],
    )

    for action in ("approve", "reject", "enroll"):
        r = client.post(f"{BASE}/admissions/{created['admission']}/{action}", headers=reception)
        check(
            f"admission {action} stays with the registrar",
            r.status_code == 403,
            (action, r.status_code, r.text[:120]),
        )

    r = client.get(f"{BASE}/reception/dashboard", headers=reception)
    open_after = [row["id"] for row in r.json()["open_admission_inquiries"]]
    check(
        "converted lead leaves the open queue",
        created["admission_inquiry"] not in open_after,
        open_after,
    )

    # ==================== 8. student and parent lookup =================== #
    print("\n=== 8. Student and parent lookup ===")
    r = client.get(f"{BASE}/reception/students", headers=reception, params={"q": "Ali Ahmed"})
    rows = r.json()
    check("student search by name", r.status_code == 200 and len(rows) >= 1, r.status_code)
    ali = next((row for row in rows if row["name"] == "Ali Ahmed"), None)
    check("Ali Ahmed found with his class", ali is not None and ali["class_name"] == "Class 6", ali)
    check(
        "lookup shows who to call",
        ali is not None and bool(ali["father_phone"]),
        ali and ali["father_phone"],
    )

    r = client.get(f"{BASE}/reception/students", headers=reception, params={"q": "2025-6A-1001"})
    check(
        "search by admission number",
        any(row["name"] == "Ali Ahmed" for row in r.json()),
        [row["student_no"] for row in r.json()],
    )

    r = client.get(f"{BASE}/reception/students", headers=reception, params={"q": "zzz-no-such"})
    check("no-hit search is empty", r.status_code == 200 and r.json() == [])

    r = client.get(f"{BASE}/reception/students", headers=reception, params={"limit": 2})
    check("lookup respects the limit", len(r.json()) <= 2, len(r.json()))

    r = client.get(f"{BASE}/students/", headers=reception, params={"q": "Ali"})
    check("full student list reachable too", r.status_code == 200, r.status_code)

    r = client.get(f"{BASE}/registrar/parents", headers=reception, params={"q": "0300"})
    check("parent search reachable", r.status_code == 200, r.status_code)

    r = client.get(f"{BASE}/classes/", headers=reception)
    check("class list reachable", r.status_code == 200 and len(r.json()) > 0, r.status_code)

    # ========================= 9. communication ========================== #
    print("\n=== 9. Communication ===")
    r = client.get(f"{BASE}/notices/", headers=reception)
    check("notices readable", r.status_code == 200, r.status_code)

    r = client.post(
        f"{BASE}/notices/",
        headers=reception,
        json={"title": "Reception notice", "content": "should be refused"},
    )
    check("notices stay read-only for this desk", r.status_code == 403, (r.status_code, r.text[:120]))

    r = client.get(f"{BASE}/announcements/", headers=reception)
    check("announcements readable", r.status_code == 200, r.status_code)

    r = client.post(
        f"{BASE}/announcements/",
        headers=reception,
        json={"title": "Reception announcement", "content": "should be refused"},
    )
    check("announcements stay read-only for this desk", r.status_code == 403, (r.status_code, r.text[:120]))

    r = client.get(f"{BASE}/notifications/", headers=reception)
    check("own notifications readable", r.status_code == 200, r.status_code)

    r = client.get(f"{BASE}/notifications/unread-count", headers=reception)
    check(
        "unread counter responds",
        r.status_code == 200 and isinstance(r.json().get("unread_count"), int),
        r.text[:80],
    )

    # ========================== 10. boundaries =========================== #
    print("\n=== 10. What this desk must not reach ===")
    denied = [
        ("GET", "/users/", None),
        ("POST", "/roles/", {"name": "Rogue"}),
        ("POST", "/students/", {"first_name": "x", "last_name": "y"}),
        ("POST", "/parents/", {"first_name": "x", "last_name": "y", "phone": "0300"}),
        ("POST", "/admissions/1/approve", {}),
        ("GET", "/employee/list", None),
        ("POST", "/promotions/confirm", {}),
        ("PATCH", "/school-settings/student-portal", {}),
        ("POST", "/fee-payments/", {}),
        ("GET", "/finance/summary", None),
        ("POST", "/exams/", {}),
        ("POST", "/grades/", {"name": "R", "min_percentage": 0, "max_percentage": 1, "grade_point": 0}),
        ("GET", "/roles/", None),
        ("PATCH", "/users/1", {"first_name": "hacked"}),
    ]
    for method, path, body in denied:
        r = client.request(method, f"{BASE}{path}", headers=reception, json=body)
        check(
            f"{method} {path} refused",
            r.status_code == 403,
            (method, path, r.status_code, r.text[:100]),
        )

    # --- tenant isolation: school 3 rows are invisible from this desk --- #
    db_exec(
        """
        INSERT INTO visitor_logs (school_id, visitor_name, purpose, checked_in_at, created_at, updated_at)
        SELECT 3, 'BFHS Probe Visitor', 'probe', now(), now(), now()
        WHERE NOT EXISTS (SELECT 1 FROM visitor_logs WHERE visitor_name = 'BFHS Probe Visitor')
        """
    )
    db_exec(
        """
        INSERT INTO phone_calls (school_id, direction, phone, topic, called_at, created_at, updated_at)
        SELECT 3, 'incoming', 'BFHS-PROBE-CALL', 'probe', now(), now(), now()
        WHERE NOT EXISTS (SELECT 1 FROM phone_calls WHERE phone = 'BFHS-PROBE-CALL')
        """
    )
    db_exec(
        """
        INSERT INTO appointments (school_id, title, person_name, appointment_date, status, created_at, updated_at)
        SELECT 3, 'BFHS Probe Appointment', 'Someone', CURRENT_DATE + 3, 'scheduled', now(), now()
        WHERE NOT EXISTS (SELECT 1 FROM appointments WHERE title = 'BFHS Probe Appointment')
        """
    )
    db_exec(
        """
        INSERT INTO parent_inquiries (school_id, subject, channel, status, created_at, updated_at)
        SELECT 3, 'BFHS Probe Inquiry', 'phone', 'open', now(), now()
        WHERE NOT EXISTS (SELECT 1 FROM parent_inquiries WHERE subject = 'BFHS Probe Inquiry')
        """
    )
    db_exec(
        """
        INSERT INTO admission_inquiries (school_id, student_name, inquiry_date, status, created_at, updated_at)
        SELECT 3, 'BFHS Probe Lead', CURRENT_DATE, 'new', now(), now()
        WHERE NOT EXISTS (SELECT 1 FROM admission_inquiries WHERE student_name = 'BFHS Probe Lead')
        """
    )
    db_exec(
        """
        INSERT INTO students (student_id, first_name, last_name, enrollment_status, school_id, created_at, updated_at)
        SELECT 'BFHS-PROBE-1', 'BFHS', 'Probe', 'active', 3, now(), now()
        WHERE NOT EXISTS (SELECT 1 FROM students WHERE student_id = 'BFHS-PROBE-1')
        """
    )

    bfhs_visitor = db_scalar("SELECT id FROM visitor_logs WHERE visitor_name = 'BFHS Probe Visitor'")
    bfhs_call = db_scalar("SELECT id FROM phone_calls WHERE phone = 'BFHS-PROBE-CALL'")
    bfhs_appt = db_scalar("SELECT id FROM appointments WHERE title = 'BFHS Probe Appointment'")
    bfhs_inq = db_scalar("SELECT id FROM parent_inquiries WHERE subject = 'BFHS Probe Inquiry'")
    bfhs_lead = db_scalar("SELECT id FROM admission_inquiries WHERE student_name = 'BFHS Probe Lead'")
    check("school-3 probe rows created", all([bfhs_visitor, bfhs_call, bfhs_appt, bfhs_inq, bfhs_lead]))

    for label, path, row_id in (
        ("visitor", "/reception/visitors", bfhs_visitor),
        ("call", "/reception/calls", bfhs_call),
        ("appointment", "/reception/appointments", bfhs_appt),
        ("parent inquiry", "/reception/parent-inquiries", bfhs_inq),
    ):
        r = client.patch(
            f"{BASE}{path}/{row_id}",
            headers=reception,
            json={"notes": "should not land"},
        )
        check(f"another school's {label} is 404", r.status_code == 404, (label, r.status_code))

    r = client.post(
        f"{BASE}/admission-inquiries/{bfhs_lead}/convert",
        headers=reception,
    )
    check("another school's lead is 404", r.status_code == 404, (r.status_code, r.text[:100]))

    for path, needle in (
        ("/reception/visitors", "BFHS Probe Visitor"),
        ("/reception/calls", "BFHS-PROBE-CALL"),
        ("/reception/appointments", "BFHS Probe Appointment"),
        ("/reception/parent-inquiries", "BFHS Probe Inquiry"),
    ):
        r = client.get(f"{BASE}{path}", headers=reception, params={"limit": 500})
        names = " ".join(
            str(row.get("visitor_name") or row.get("phone") or row.get("title") or row.get("subject"))
            for row in r.json()
        )
        check(f"{path} stays tenant-scoped", needle not in names, needle)

    r = client.get(f"{BASE}/reception/students", headers=reception, params={"q": "BFHS Probe", "limit": 100})
    check(
        "student lookup is tenant-scoped",
        all(row["student_no"] != "BFHS-PROBE-1" for row in r.json()),
        [row["student_no"] for row in r.json()],
    )

    r = client.get(f"{BASE}/reception/dashboard", headers=reception)
    dash_text = r.text
    check(
        "dashboard never shows another school's rows",
        "BFHS Probe" not in dash_text and "BFHS-PROBE" not in dash_text,
        dash_text[:200],
    )


if __name__ == "__main__":
    main()
