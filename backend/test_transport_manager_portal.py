"""End-to-end test for the Transport Manager Portal.

Covers: transport1/admin login + the Transport Manager role's exact permission
set (and what it must NOT reach) -> dashboard KPIs compared against the
database -> routes, stops and vehicles (CRUD, validation, delete guards) ->
drivers (statuses, vehicle mirror, delete) -> student allocation (seat
capacity 409, fee-line sync at the effective fee, custom fees, route fee
propagation, route-delete guard, assignment delete) -> the transport fee
assignment view and the stop-delete fee fallback -> maintenance records
(types, statuses, recorder, no delete) -> the daily bus attendance sheet
(roster merge, bulk upsert, patch) -> communication reads with writes
refused -> boundaries (money, users, roles, settings, promotions, exams and
other schools all 403) -> tenant probes for school 3 in every fleet table.
Everything created is removed in cleanup so the suite can be re-run.
"""

import sys
from datetime import date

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
    "transport_routes",
    "transport_stops",
    "transport_vehicles",
    "transport_drivers",
    "transport_maintenance",
    "transport_attendance",
    "student_transport_assignments",
    "student_fee_assignments",
    "fee_heads",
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


transport = login("transport1", "transport123")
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


def expected_transport_kpis() -> dict:
    """The dashboard's KPIs, computed straight from the database."""
    active = (
        "school_id = 1 AND is_active "
        "AND start_date <= CURRENT_DATE "
        "AND (end_date IS NULL OR end_date >= CURRENT_DATE)"
    )
    return {
        "routes": int(db_scalar("SELECT count(*) FROM transport_routes WHERE school_id = 1")),
        "stops": int(db_scalar("SELECT count(*) FROM transport_stops WHERE school_id = 1")),
        "vehicles": int(db_scalar("SELECT count(*) FROM transport_vehicles WHERE school_id = 1")),
        "drivers_active": int(
            db_scalar("SELECT count(*) FROM transport_drivers WHERE school_id = 1 AND status = 'active'")
        ),
        "assignments_active": int(db_scalar(f"SELECT count(*) FROM student_transport_assignments WHERE {active}")),
        "students_on_transport": int(
            db_scalar(f"SELECT count(DISTINCT student_id) FROM student_transport_assignments WHERE {active}")
        ),
        "maintenance_open": int(
            db_scalar(
                "SELECT count(*) FROM transport_maintenance "
                "WHERE school_id = 1 AND status IN ('scheduled', 'in_progress')"
            )
        ),
        "maintenance_due": int(
            db_scalar(
                "SELECT count(*) FROM transport_maintenance "
                "WHERE school_id = 1 AND status <> 'completed' "
                "AND next_due_date IS NOT NULL AND next_due_date <= CURRENT_DATE"
            )
        ),
        "attendance_today": int(
            db_scalar(
                "SELECT count(*) FROM transport_attendance WHERE school_id = 1 AND attendance_date = CURRENT_DATE"
            )
        ),
    }


def _prune_fixtures() -> None:
    """Start-of-suite sweep: remove rows a previous crashed run may have left.

    Name-based and scoped to this suite's fixtures (and the three fixture
    students) so any real transport data a human added is left alone.
    """
    db_exec("DELETE FROM transport_attendance WHERE student_id IN (1, 2, 3)")
    db_exec(
        "DELETE FROM transport_maintenance WHERE vehicle_id IN "
        "(SELECT id FROM transport_vehicles WHERE registration_no IN ('TM-BUS-01', 'TM-VAN-02', 'TM-SPARE'))"
    )
    db_exec("DELETE FROM transport_drivers WHERE name IN ('Dan Driver', 'Dora Driver')")
    db_exec(
        "DELETE FROM student_transport_assignments WHERE student_id IN (1, 2, 3) "
        "AND route_id IN (SELECT id FROM transport_routes WHERE name IN ('TM Test Route', 'TM Spare Route'))"
    )
    db_exec(
        "DELETE FROM student_fee_assignments WHERE student_id IN (1, 2, 3) "
        "AND fee_head_id IN (SELECT id FROM fee_heads WHERE name = 'Transport Fee')"
    )
    db_exec("DELETE FROM transport_stops WHERE name IN ('TM Main Stop', 'TM Spare Stop')")
    db_exec("DELETE FROM transport_vehicles WHERE registration_no IN ('TM-BUS-01', 'TM-VAN-02', 'TM-SPARE')")
    db_exec("DELETE FROM transport_routes WHERE name IN ('TM Test Route', 'TM Spare Route')")
    db_exec(
        "DELETE FROM fee_heads WHERE name = 'Transport Fee' "
        "AND NOT EXISTS (SELECT 1 FROM student_fee_assignments WHERE fee_head_id = fee_heads.id)"
    )


def _capture_floors() -> None:
    for table in FLOOR_TABLES:
        floors[table] = int(db_scalar(f"SELECT COALESCE(max(id), 0) FROM {table}") or 0)


def _cleanup_once() -> None:
    """Delete every row this suite created (children first)."""
    f = floors

    def above(table: str) -> str:
        return f" WHERE id > {f.get(table, 10**9)}"

    # The school-3 probe rows used for the tenant checks.
    db_exec("DELETE FROM transport_attendance WHERE school_id = 3")
    db_exec("DELETE FROM transport_maintenance WHERE school_id = 3")
    db_exec("DELETE FROM transport_drivers WHERE school_id = 3")
    db_exec("DELETE FROM transport_stops WHERE school_id = 3")
    db_exec("DELETE FROM transport_vehicles WHERE school_id = 3")
    db_exec("DELETE FROM transport_routes WHERE school_id = 3")

    for sql in (
        "DELETE FROM transport_attendance" + above("transport_attendance"),
        "DELETE FROM transport_maintenance" + above("transport_maintenance"),
        "DELETE FROM transport_drivers" + above("transport_drivers"),
        "DELETE FROM student_transport_assignments" + above("student_transport_assignments"),
        "DELETE FROM student_fee_assignments" + above("student_fee_assignments"),
        "DELETE FROM transport_stops" + above("transport_stops"),
        "DELETE FROM transport_vehicles" + above("transport_vehicles"),
        "DELETE FROM transport_routes" + above("transport_routes"),
        "DELETE FROM fee_heads" + above("fee_heads"),
    ):
        db_exec(sql)

    db_exec("DELETE FROM students WHERE student_id = 'BFHS-PROBE-1'")


def cleanup() -> None:
    try:
        _cleanup_once()
    except Exception as exc:  # noqa: BLE001 - cleanup must not mask a failure
        print("cleanup error:", exc)


# ---------------------------------- main ----------------------------------- #


def main() -> None:
    _prune_fixtures()
    cleanup()
    _capture_floors()

    # Baseline this suite depends on (real school data, captured by floors).
    for name, expected in (
        ("students", 25),
        ("users", 66),
        ("permissions", 298),
        ("roles", 11),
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
                "SELECT (SELECT count(*) FROM transport_routes WHERE name = 'BFHS Probe Route')"
                " + (SELECT count(*) FROM transport_stops WHERE name = 'BFHS Probe Stop')"
                " + (SELECT count(*) FROM transport_vehicles WHERE registration_no = 'BFHS-PROBE-BUS')"
                " + (SELECT count(*) FROM transport_drivers WHERE name = 'BFHS Probe Driver')"
                " + (SELECT count(*) FROM transport_maintenance WHERE school_id = 3)"
                " + (SELECT count(*) FROM transport_attendance WHERE school_id = 3)"
                " + (SELECT count(*) FROM students WHERE student_id = 'BFHS-PROBE-1')"
            )
            == 0,
        )
        check(
            "transport1 still exists and is active",
            db_scalar("SELECT is_active FROM users WHERE username = 'transport1'") is True,
        )
        check(
            "the Transport Manager role keeps its 15 permissions",
            db_scalar(
                "SELECT count(*) FROM role_permissions rp "
                "JOIN roles r ON r.id = rp.role_id JOIN permissions p ON p.id = rp.permission_id "
                "WHERE r.name = 'Transport Manager'"
            )
            == 15,
        )
        check(
            "298 permissions in total (276 + 14 library + 8 paper-generator ones)",
            db_scalar("SELECT count(*) FROM permissions") == 298,
            db_scalar("SELECT count(*) FROM permissions"),
        )
        check("users untouched", db_scalar("SELECT count(*) FROM users") == 66)
        check("students untouched", db_scalar("SELECT count(*) FROM students") == 25)
        check(
            "fee_invoices untouched (transport never issues invoices)",
            db_scalar("SELECT count(*) FROM fee_invoices") == 153,
            db_scalar("SELECT count(*) FROM fee_invoices"),
        )
        check(
            "student_fee_assignments back to baseline",
            db_scalar("SELECT count(*) FROM student_fee_assignments") == 120,
            db_scalar("SELECT count(*) FROM student_fee_assignments"),
        )
        check("fee_heads back to baseline", db_scalar("SELECT count(*) FROM fee_heads") == 6)
        check(
            "no Transport Fee rows left",
            db_scalar(
                "SELECT count(*) FROM student_fee_assignments sfa "
                "JOIN fee_heads h ON h.id = sfa.fee_head_id WHERE h.name = 'Transport Fee'"
            )
            == 0,
        )
        check("no checks failed before cleanup", failed == [], failed)

    print(f"\n{len(results) - len([1 for _, ok, _ in results if not ok])}/{len(results)} checks passed")
    failed = [name for name, ok, _ in results if not ok]
    assert not failed, f"failed checks: {failed}"
    print("ALL TRANSPORT MANAGER PORTAL TESTS PASSED")


def _run() -> None:
    # ===================== 1. role, login, permissions =================== #
    print("\n=== 1. Role, login and permissions ===")
    r = client.get(f"{BASE}/auth/me", headers=transport)
    check("transport1 reads /auth/me", r.status_code == 200, r.status_code)
    me = r.json()
    check(
        "role is Transport Manager",
        (me.get("role") or {}).get("name") == "Transport Manager",
        me.get("role"),
    )
    check("role id is 10", (me.get("role") or {}).get("id") == 10, (me.get("role") or {}).get("id"))
    check("school is Green Valley", me.get("school_id") == 1, me.get("school_id"))
    check("account is active", me.get("is_active") is True)

    perms = {p["codename"] for p in (me.get("role") or {}).get("permissions", [])}
    expected = {
        # the shared transport module
        "view_transport",
        "create_transport",
        "update_transport",
        "delete_transport",
        # vehicle maintenance (booked and updated, never deleted)
        "view_maintenance",
        "create_maintenance",
        "update_maintenance",
        # the daily bus attendance sheet
        "view_transportattendance",
        "create_transportattendance",
        "update_transportattendance",
        # context
        "view_student",
        "view_dashboard",
        "view_notification",
        "view_notice",
        "view_announcement",
    }
    check(
        "holds exactly the 15 portal permissions",
        perms == expected,
        sorted(perms ^ expected),
    )

    forbidden = {
        "approve_admission",
        "create_student",
        "update_student",
        "create_parent",
        "view_feeinvoice",
        "create_feepayment",
        "view_finance",
        "view_employeesalary",
        "create_user",
        "update_user",
        "view_role",
        "update_school",
        "manage_promotion",
        "create_exam",
        "publish_exam",
        "create_notice",
        "update_notice",
        "delete_notice",
        "create_grade",
    }
    check("holds none of the forbidden permissions", not (perms & forbidden), sorted(perms & forbidden))

    r = client.post(f"{BASE}/auth/login", json={"username": "transport1", "password": "wrong"})
    check("wrong password refused", r.status_code in (400, 401), r.status_code)

    db_exec("UPDATE users SET is_active = FALSE WHERE username = 'transport1'")
    try:
        r = client.post(f"{BASE}/auth/login", json={"username": "transport1", "password": "transport123"})
        check("deactivated login refused with 403", r.status_code == 403, (r.status_code, r.text[:80]))
    finally:
        db_exec("UPDATE users SET is_active = TRUE WHERE username = 'transport1'")

    # The Admin inherits the fleet; the Principal does not.
    r = client.get(f"{BASE}/auth/me", headers=admin)
    admin_perms = {p["codename"] for p in r.json()["role"]["permissions"]}
    check("Admin also holds the portal permissions", expected <= admin_perms, sorted(expected - admin_perms))
    r = client.get(f"{BASE}/auth/me", headers=login("principal1", "principal123"))
    principal_perms = {p["codename"] for p in r.json()["role"]["permissions"]}
    fleet_writes = expected - {
        "view_student",
        "view_dashboard",
        "view_notification",
        "view_notice",
        "view_announcement",
    }
    check(
        "Principal gets none of the fleet permissions",
        not (fleet_writes & principal_perms),
        sorted(fleet_writes & principal_perms),
    )

    # ============================ 2. dashboard =========================== #
    print("\n=== 2. Dashboard ===")
    r = client.get(f"{BASE}/transport/dashboard", headers=transport)
    check("dashboard responds", r.status_code == 200, r.status_code)
    dash = r.json()
    k = dash["kpis"]
    check(
        "nine KPI keys",
        set(k)
        == {
            "routes",
            "stops",
            "vehicles",
            "drivers_active",
            "assignments_active",
            "students_on_transport",
            "maintenance_open",
            "maintenance_due",
            "attendance_today",
        },
        sorted(k),
    )
    expected_kpis = expected_transport_kpis()
    check("KPIs match the database", k == expected_kpis, (k, expected_kpis))
    check("no fleet rows yet (baseline)", all(v == 0 for v in k.values()), k)
    check("monthly fee total starts at zero", dash["monthly_fee_total"] == 0.0, dash["monthly_fee_total"])
    check("no maintenance due yet", dash["due_maintenance"] == [])
    check("no vehicle load yet", dash["vehicle_load"] == [])
    check("no recent assignments yet", dash["recent_assignments"] == [])
    check(
        "six quick actions",
        dash["quick_actions"]
        == [
            {"label": "New route", "href": "/transport"},
            {"label": "Add vehicle", "href": "/transport"},
            {"label": "Add driver", "href": "/transport/drivers"},
            {"label": "Book maintenance", "href": "/transport/maintenance"},
            {"label": "Mark attendance", "href": "/transport/attendance"},
            {"label": "Transport fees", "href": "/transport/fees"},
        ],
        dash["quick_actions"],
    )

    # ==================== 3. routes, stops and vehicles ================== #
    print("\n=== 3. Routes, stops and vehicles ===")
    r = client.post(
        f"{BASE}/transport/routes",
        headers=transport,
        json={"name": "TM Test Route", "monthly_fee": 1500},
    )
    check("route created", r.status_code == 201, (r.status_code, r.text[:160]))
    created["route"] = r.json()["id"]
    check("route carries school 1", r.json()["school_id"] == 1, r.json()["school_id"])
    check("route fee recorded", r.json()["monthly_fee"] == 1500.0, r.json()["monthly_fee"])

    r = client.post(f"{BASE}/transport/routes", headers=transport, json={})
    check("route name is required", r.status_code == 422, r.status_code)

    r = client.patch(
        f"{BASE}/transport/routes/{created['route']}",
        headers=transport,
        json={"description": "main corridor"},
    )
    check("route can be edited", r.status_code == 200 and r.json()["description"] == "main corridor", r.text[:140])

    r = client.get(f"{BASE}/transport/routes", headers=transport)
    check(
        "routes listed",
        r.status_code == 200 and created["route"] in [row["id"] for row in r.json()],
        r.status_code,
    )

    r = client.post(
        f"{BASE}/transport/stops",
        headers=transport,
        json={"route_id": created["route"], "name": "TM Main Stop", "monthly_fee": 1600, "order_index": 1},
    )
    check("stop created", r.status_code == 201, (r.status_code, r.text[:160]))
    created["stop"] = r.json()["id"]
    check("stop carries the route", r.json()["route_id"] == created["route"], r.json()["route_id"])

    r = client.patch(
        f"{BASE}/transport/stops/{created['stop']}",
        headers=transport,
        json={"monthly_fee": 1700},
    )
    check("stop fee can be edited", r.status_code == 200 and r.json()["monthly_fee"] == 1700.0, r.text[:140])

    r = client.get(f"{BASE}/transport/stops", headers=transport, params={"route_id": created["route"]})
    check(
        "stops filtered by route",
        r.status_code == 200 and [row["id"] for row in r.json()] == [created["stop"]],
        [row["name"] for row in r.json()],
    )

    # A second route + stop, used later for the cross-route stop check.
    r = client.post(
        f"{BASE}/transport/routes",
        headers=transport,
        json={"name": "TM Spare Route", "monthly_fee": 900},
    )
    check("spare route created", r.status_code == 201, r.status_code)
    created["spare_route"] = r.json()["id"]
    r = client.post(
        f"{BASE}/transport/stops",
        headers=transport,
        json={"route_id": created["spare_route"], "name": "TM Spare Stop", "monthly_fee": 950},
    )
    check("spare stop created", r.status_code == 201, r.status_code)
    created["spare_stop"] = r.json()["id"]

    r = client.post(
        f"{BASE}/transport/vehicles",
        headers=transport,
        json={"registration_no": "TM-BUS-01", "model": "Hino", "capacity": 2},
    )
    check("bus created", r.status_code == 201, (r.status_code, r.text[:160]))
    created["bus"] = r.json()["id"]

    r = client.post(
        f"{BASE}/transport/vehicles",
        headers=transport,
        json={"registration_no": "TM-VAN-02", "model": "Toyota"},
    )
    check("van created (no capacity = unlimited)", r.status_code == 201, r.status_code)
    created["van"] = r.json()["id"]

    r = client.post(f"{BASE}/transport/vehicles", headers=transport, json={})
    check("registration number is required", r.status_code == 422, r.status_code)

    r = client.patch(
        f"{BASE}/transport/vehicles/{created['bus']}",
        headers=transport,
        json={"model": "Hino 350"},
    )
    check("vehicle can be edited", r.status_code == 200 and r.json()["model"] == "Hino 350", r.text[:140])

    r = client.get(f"{BASE}/transport/vehicles", headers=transport)
    vehicles = {row["id"]: row for row in r.json()}
    check(
        "vehicles listed with capacity",
        vehicles.get(created["bus"], {}).get("capacity") == 2
        and vehicles.get(created["van"], {}).get("capacity") is None,
        [(row["registration_no"], row["capacity"]) for row in r.json()],
    )

    for method, path, needle in (
        ("PATCH", f"/transport/routes/999999", "Route not found"),
        ("DELETE", f"/transport/routes/999999", "Route not found"),
        ("PATCH", f"/transport/stops/999999", "Stop not found"),
        ("DELETE", f"/transport/stops/999999", "Stop not found"),
        ("PATCH", f"/transport/vehicles/999999", "Vehicle not found"),
        ("DELETE", f"/transport/vehicles/999999", "Vehicle not found"),
    ):
        r = client.request(
            method, f"{BASE}{path}", headers=transport, json={"name": "x"} if method == "PATCH" else None
        )
        check(
            f"{method} {path.split('/')[-2]}/{path.split('/')[-1]} is 404",
            r.status_code == 404 and needle in r.text,
            (r.status_code, r.text[:100]),
        )

    # ============================= 4. drivers ============================ #
    print("\n=== 4. Drivers ===")
    r = client.post(
        f"{BASE}/transport/drivers",
        headers=transport,
        json={"name": "Bad Driver", "status": "retired"},
    )
    check(
        "driver status validated",
        r.status_code == 400 and r.json()["detail"] == "status must be one of active, on_leave, inactive",
        (r.status_code, r.text[:140]),
    )

    r = client.post(
        f"{BASE}/transport/drivers",
        headers=transport,
        json={"name": "Ghost", "vehicle_id": 999999},
    )
    check(
        "unknown vehicle refused", r.status_code == 404 and "Vehicle not found" in r.text, (r.status_code, r.text[:100])
    )

    r = client.post(
        f"{BASE}/transport/drivers",
        headers=transport,
        json={"name": "Dan Driver", "phone": "0300-111", "status": "active", "vehicle_id": created["bus"]},
    )
    check("driver created", r.status_code == 201, (r.status_code, r.text[:160]))
    created["driver"] = r.json()["id"]
    check(
        "driver knows its vehicle",
        r.json()["vehicle_registration"] == "TM-BUS-01",
        r.json()["vehicle_registration"],
    )

    r = client.get(f"{BASE}/transport/vehicles", headers=transport)
    bus = [row for row in r.json() if row["id"] == created["bus"]][0]
    check(
        "driver contact mirrored onto the vehicle",
        bus["driver_name"] == "Dan Driver" and bus["driver_phone"] == "0300-111",
        (bus["driver_name"], bus["driver_phone"]),
    )

    r = client.get(f"{BASE}/transport/drivers", headers=transport, params={"vehicle_id": created["bus"]})
    check(
        "drivers filtered by vehicle",
        r.status_code == 200 and [row["id"] for row in r.json()] == [created["driver"]],
        [row["name"] for row in r.json()],
    )
    r = client.get(f"{BASE}/transport/drivers", headers=transport, params={"vehicle_id": 999999})
    check("filter with no hits is empty", r.status_code == 200 and r.json() == [])

    r = client.patch(
        f"{BASE}/transport/drivers/{created['driver']}",
        headers=transport,
        json={"phone": "0300-222", "status": "on_leave"},
    )
    check("driver can be edited", r.status_code == 200 and r.json()["phone"] == "0300-222", r.text[:140])
    r = client.get(f"{BASE}/transport/vehicles", headers=transport)
    bus = [row for row in r.json() if row["id"] == created["bus"]][0]
    check("mirror follows the edit", bus["driver_phone"] == "0300-222", bus["driver_phone"])
    r = client.patch(
        f"{BASE}/transport/drivers/{created['driver']}",
        headers=transport,
        json={"status": "active"},
    )
    check("driver back on duty", r.status_code == 200 and r.json()["status"] == "active", r.text[:120])

    r = client.post(f"{BASE}/transport/drivers", headers=transport, json={"name": "Dora Driver"})
    check("second driver created", r.status_code == 201, r.status_code)
    spare_driver = r.json()["id"]
    r = client.delete(f"{BASE}/transport/drivers/{spare_driver}", headers=transport)
    check("driver deleted", r.status_code == 200 and r.json()["message"] == "Driver deleted", r.text[:120])
    r = client.delete(f"{BASE}/transport/drivers/{spare_driver}", headers=transport)
    check("second delete is 404", r.status_code == 404 and "Driver not found" in r.text, (r.status_code, r.text[:80]))
    r = client.patch(f"{BASE}/transport/drivers/999999", headers=transport, json={"name": "x"})
    check("unknown driver patch is 404", r.status_code == 404 and "Driver not found" in r.text, r.status_code)

    # ================= 5. allocation, seats and fee sync ================= #
    print("\n=== 5. Student allocation, seats and fee sync ===")
    r = client.post(
        f"{BASE}/transport/assignments",
        headers=transport,
        json={
            "student_id": 1,
            "route_id": created["route"],
            "stop_id": created["stop"],
            "vehicle_id": created["bus"],
            "fee_mode": "route",
        },
    )
    check("student 1 allocated with the stop", r.status_code == 201, (r.status_code, r.text[:160]))
    created["assign1"] = r.json()["id"]
    check("student is Ali Ahmed", r.json()["student_name"] == "Ali Ahmed", r.json()["student_name"])
    check(
        "stop charge is the effective fee",
        r.json()["monthly_fee"] == 1700.0 and r.json()["stop_name"] == "TM Main Stop",
        (r.json()["monthly_fee"], r.json()["stop_name"]),
    )

    r = client.post(
        f"{BASE}/transport/assignments",
        headers=transport,
        json={
            "student_id": 2,
            "route_id": created["route"],
            "vehicle_id": created["bus"],
            "fee_mode": "route",
        },
    )
    check("student 2 allocated", r.status_code == 201, (r.status_code, r.text[:160]))
    created["assign2"] = r.json()["id"]
    check(
        "route fee is the effective fee",
        r.json()["monthly_fee"] == 1500.0 and r.json()["stop_name"] is None,
        (r.json()["monthly_fee"], r.json()["stop_name"]),
    )

    r = client.post(
        f"{BASE}/transport/assignments",
        headers=transport,
        json={"student_id": 3, "route_id": created["route"], "vehicle_id": created["bus"], "fee_mode": "route"},
    )
    check(
        "third seat refused with 409",
        r.status_code == 409 and r.json()["detail"] == "Vehicle TM-BUS-01 is at capacity (2 seats)",
        (r.status_code, r.text[:140]),
    )

    r = client.post(
        f"{BASE}/transport/assignments",
        headers=transport,
        json={"student_id": 3, "route_id": created["route"], "vehicle_id": created["van"], "fee_mode": "route"},
    )
    check("student 3 fits the unlimited van", r.status_code == 201, (r.status_code, r.text[:160]))
    created["assign3"] = r.json()["id"]

    r = client.post(
        f"{BASE}/transport/assignments",
        headers=transport,
        json={"student_id": 1, "route_id": created["route"], "vehicle_id": created["bus"], "fee_mode": "weekly"},
    )
    check(
        "fee mode validated",
        r.status_code == 400 and r.json()["detail"] == "fee_mode must be 'route' or 'custom'",
        (r.status_code, r.text[:140]),
    )
    r = client.post(
        f"{BASE}/transport/assignments",
        headers=transport,
        json={"student_id": 1, "route_id": created["route"], "fee_mode": "custom"},
    )
    check(
        "custom fee required for custom mode",
        r.status_code == 400 and r.json()["detail"] == "custom_fee is required when fee_mode is 'custom'",
        (r.status_code, r.text[:140]),
    )
    r = client.post(
        f"{BASE}/transport/assignments",
        headers=transport,
        json={"student_id": 1, "route_id": 999999, "fee_mode": "route"},
    )
    check(
        "unknown route refused",
        r.status_code == 400 and r.json()["detail"] == "Transport route not found",
        (r.status_code, r.text[:140]),
    )
    r = client.post(
        f"{BASE}/transport/assignments",
        headers=transport,
        json={
            "student_id": 1,
            "route_id": created["route"],
            "stop_id": created["spare_stop"],
            "fee_mode": "route",
        },
    )
    check(
        "stop must belong to the route",
        r.status_code == 400 and r.json()["detail"] == "Transport stop not found for this route",
        (r.status_code, r.text[:140]),
    )

    # The scheduled fee line follows the effective fee for every rider.
    r = client.get(f"{BASE}/transport/fee-assignments", headers=transport)
    rows = {row["student_id"]: row for row in r.json()}
    check("three riders listed", r.status_code == 200 and len(rows) == 3, sorted(rows))
    check(
        "student 1 scheduled at the stop charge",
        rows[1]["monthly_fee"] == 1700.0 and rows[1]["fee_line_amount"] == 1700.0,
        (rows[1]["monthly_fee"], rows[1]["fee_line_amount"]),
    )
    check(
        "student 2 scheduled at the route fee",
        rows[2]["monthly_fee"] == 1500.0 and rows[2]["fee_line_amount"] == 1500.0,
        (rows[2]["monthly_fee"], rows[2]["fee_line_amount"]),
    )
    check(
        "scheduled line mirrors the effective fee",
        all(row["fee_line_amount"] == row["monthly_fee"] for row in rows.values()),
        [(row["student_id"], row["monthly_fee"], row["fee_line_amount"]) for row in rows.values()],
    )
    check(
        "fee line written to the database",
        db_scalar(
            "SELECT sfa.amount FROM student_fee_assignments sfa "
            "JOIN fee_heads h ON h.id = sfa.fee_head_id "
            "WHERE h.name = 'Transport Fee' AND sfa.student_id = 1"
        )
        == 1700.0,
        db_scalar(
            "SELECT sfa.amount FROM student_fee_assignments sfa "
            "JOIN fee_heads h ON h.id = sfa.fee_head_id "
            "WHERE h.name = 'Transport Fee' AND sfa.student_id = 1"
        ),
    )

    r = client.get(f"{BASE}/transport/fee-preview/1", headers=transport)
    check(
        "fee preview shows the stop charge",
        r.status_code == 200
        and r.json()["uses_transport"] is True
        and r.json()["monthly_fee"] == 1700.0
        and r.json()["stop_name"] == "TM Main Stop",
        r.json(),
    )
    r = client.get(f"{BASE}/transport/fee-preview/999999", headers=transport)
    check(
        "fee preview of unknown student is 404",
        r.status_code == 404 and r.json()["detail"] == "Student not found",
        (r.status_code, r.text[:100]),
    )
    r = client.get(f"{BASE}/transport/assignments/active/1", headers=transport)
    check("active assignment readable", r.status_code == 200 and r.json()["id"] == created["assign1"], r.status_code)
    r = client.get(f"{BASE}/transport/assignments/active/999999", headers=transport)
    check(
        "active assignment of unknown student is 404",
        r.status_code == 404 and r.json()["detail"] == "Student not found",
        (r.status_code, r.text[:100]),
    )

    # A route fee change propagates to riders on the route fee - but never
    # past a stop charge or a custom override.
    r = client.patch(
        f"{BASE}/transport/routes/{created['route']}",
        headers=transport,
        json={"monthly_fee": 1550},
    )
    check("route fee raised", r.status_code == 200 and r.json()["monthly_fee"] == 1550.0, r.text[:120])
    rows = {row["student_id"]: row for row in client.get(f"{BASE}/transport/fee-assignments", headers=transport).json()}
    check(
        "route rider repriced to 1550",
        rows[2]["monthly_fee"] == 1550.0 and rows[2]["fee_line_amount"] == 1550.0,
        (rows[2]["monthly_fee"], rows[2]["fee_line_amount"]),
    )
    check(
        "stop charge unaffected by the route fee",
        rows[1]["monthly_fee"] == 1700.0,
        rows[1]["monthly_fee"],
    )
    r = client.patch(
        f"{BASE}/transport/routes/{created['route']}",
        headers=transport,
        json={"monthly_fee": 1500},
    )
    check("route fee restored", r.status_code == 200, r.status_code)

    # A custom override wins over both.
    r = client.patch(
        f"{BASE}/transport/assignments/{created['assign2']}",
        headers=transport,
        json={"fee_mode": "custom", "custom_fee": 1800},
    )
    check("custom fee applied", r.status_code == 200 and r.json()["monthly_fee"] == 1800.0, r.text[:140])
    rows = {row["student_id"]: row for row in client.get(f"{BASE}/transport/fee-assignments", headers=transport).json()}
    check(
        "scheduled line follows the custom fee",
        rows[2]["fee_line_amount"] == 1800.0,
        rows[2]["fee_line_amount"],
    )
    r = client.patch(
        f"{BASE}/transport/assignments/{created['assign2']}",
        headers=transport,
        json={"fee_mode": "route", "custom_fee": None},
    )
    check("back on the route fee", r.status_code == 200 and r.json()["monthly_fee"] == 1500.0, r.text[:140])

    # Re-saving on a full bus does not trip its own capacity check.
    r = client.patch(
        f"{BASE}/transport/assignments/{created['assign2']}",
        headers=transport,
        json={"notes": "regular rider"},
    )
    check("re-save on a full bus is allowed", r.status_code == 200, (r.status_code, r.text[:140]))
    r = client.patch(
        f"{BASE}/transport/assignments/{created['assign3']}",
        headers=transport,
        json={"vehicle_id": created["bus"]},
    )
    check(
        "moving onto a full bus is refused",
        r.status_code == 409 and r.json()["detail"] == "Vehicle TM-BUS-01 is at capacity (2 seats)",
        (r.status_code, r.text[:140]),
    )

    r = client.delete(f"{BASE}/transport/assignments/{created['assign3']}", headers=transport)
    check("assignment deleted", r.status_code == 200 and r.json()["message"] == "Assignment deleted", r.text[:120])
    r = client.delete(f"{BASE}/transport/assignments/999999", headers=transport)
    check(
        "unknown assignment delete is 404",
        r.status_code == 404 and r.json()["detail"] == "Assignment not found",
        (r.status_code, r.text[:100]),
    )
    check(
        "deleted rider's fee line deactivated",
        db_scalar(
            "SELECT sfa.is_active FROM student_fee_assignments sfa "
            "JOIN fee_heads h ON h.id = sfa.fee_head_id "
            "WHERE h.name = 'Transport Fee' AND sfa.student_id = 3"
        )
        is False,
    )
    r = client.get(f"{BASE}/transport/fee-assignments", headers=transport)
    check("two riders remain", len(r.json()) == 2, len(r.json()))
    r = client.get(f"{BASE}/transport/assignments", headers=transport, params={"active_only": "true"})
    check("active-only list has two", r.status_code == 200 and len(r.json()) == 2, len(r.json()))
    r = client.get(f"{BASE}/transport/assignments", headers=transport, params={"student_id": 1})
    check("assignment list filtered by student", len(r.json()) == 1, len(r.json()))

    r = client.delete(f"{BASE}/transport/routes/{created['route']}", headers=transport)
    check(
        "route with riders cannot be deleted",
        r.status_code == 409
        and r.json()["detail"] == "Cannot delete: students are assigned to this route. End their assignments first.",
        (r.status_code, r.text[:160]),
    )

    # The spare fixtures prove the plain delete paths.
    r = client.delete(f"{BASE}/transport/stops/{created['spare_stop']}", headers=transport)
    check("stop deleted", r.status_code == 200 and r.json()["message"] == "Stop deleted", r.text[:120])
    r = client.delete(f"{BASE}/transport/routes/{created['spare_route']}", headers=transport)
    check("empty route deleted", r.status_code == 200 and r.json()["message"] == "Route deleted", r.text[:120])
    r = client.delete(f"{BASE}/transport/routes/{created['spare_route']}", headers=transport)
    check("second route delete is 404", r.status_code == 404, r.status_code)

    # =================== 6. transport fee assignments ==================== #
    print("\n=== 6. Transport fee assignments ===")
    r = client.get(f"{BASE}/transport/fee-assignments", headers=transport)
    check("fee assignment view responds", r.status_code == 200, r.status_code)
    rows = {row["student_id"]: row for row in r.json()}
    check("both riders listed", len(rows) == 2, sorted(rows))
    check(
        "student 1 row is fully denormalised",
        rows[1]["student_no"] == "2025-6A-1001"
        and rows[1]["class_name"] == "Class 6"
        and rows[1]["route_name"] == "TM Test Route"
        and rows[1]["stop_name"] == "TM Main Stop"
        and rows[1]["vehicle_registration"] == "TM-BUS-01"
        and rows[1]["fee_mode"] == "route"
        and rows[1]["is_active"] is True
        and rows[1]["start_date"] is not None,
        rows[1],
    )
    check(
        "student 2 rides without a stop",
        rows[2]["stop_name"] is None and rows[2]["monthly_fee"] == 1500.0,
        (rows[2]["stop_name"], rows[2]["monthly_fee"]),
    )

    # Deleting the stop falls the rider back to the route fee (SET NULL + resync).
    r = client.delete(f"{BASE}/transport/stops/{created['stop']}", headers=transport)
    check("stop deleted", r.status_code == 200 and r.json()["message"] == "Stop deleted", r.text[:120])
    rows = {row["student_id"]: row for row in client.get(f"{BASE}/transport/fee-assignments", headers=transport).json()}
    check(
        "rider falls back to the route fee",
        rows[1]["stop_name"] is None and rows[1]["monthly_fee"] == 1500.0 and rows[1]["fee_line_amount"] == 1500.0,
        (rows[1]["stop_name"], rows[1]["monthly_fee"], rows[1]["fee_line_amount"]),
    )
    r = client.get(f"{BASE}/transport/assignments/active/1", headers=transport)
    check(
        "assignment lost its stop",
        r.status_code == 200 and r.json()["stop_id"] is None and r.json()["stop_name"] is None,
        (r.json()["stop_id"], r.json()["stop_name"]),
    )
    check(
        "stop row gone",
        db_scalar("SELECT count(*) FROM transport_stops WHERE name = 'TM Main Stop'") == 0,
    )

    # ======================= 7. vehicle maintenance ======================= #
    print("\n=== 7. Vehicle maintenance ===")
    r = client.post(
        f"{BASE}/transport/maintenance",
        headers=transport,
        json={"vehicle_id": created["bus"], "maintenance_type": "wash", "service_date": TODAY_ISO},
    )
    check(
        "maintenance type validated",
        r.status_code == 400
        and r.json()["detail"]
        == "maintenance_type must be one of service, oil_change, tyres, repair, insurance, fitness, other",
        (r.status_code, r.text[:180]),
    )
    r = client.post(
        f"{BASE}/transport/maintenance",
        headers=transport,
        json={"vehicle_id": created["bus"], "maintenance_type": "service", "service_date": TODAY_ISO, "status": "done"},
    )
    check(
        "maintenance status validated",
        r.status_code == 400 and r.json()["detail"] == "status must be one of scheduled, in_progress, completed",
        (r.status_code, r.text[:160]),
    )
    r = client.post(
        f"{BASE}/transport/maintenance",
        headers=transport,
        json={"vehicle_id": 999999, "maintenance_type": "service", "service_date": TODAY_ISO},
    )
    check(
        "unknown vehicle refused", r.status_code == 404 and "Vehicle not found" in r.text, (r.status_code, r.text[:100])
    )

    r = client.post(
        f"{BASE}/transport/maintenance",
        headers=transport,
        json={
            "vehicle_id": created["bus"],
            "maintenance_type": "service",
            "description": "full service",
            "cost": 250,
            "service_date": TODAY_ISO,
            "status": "scheduled",
            "next_due_date": TODAY_ISO,
            "vendor": "TM Workshop",
        },
    )
    check("maintenance booked", r.status_code == 201, (r.status_code, r.text[:160]))
    created["maintenance"] = r.json()["id"]
    check(
        "recorded by the Transport Manager",
        r.json()["recorded_by_name"] == "Tina Transport",
        r.json()["recorded_by_name"],
    )
    check(
        "record knows its vehicle",
        r.json()["vehicle_registration"] == "TM-BUS-01",
        r.json()["vehicle_registration"],
    )

    r = client.patch(
        f"{BASE}/transport/maintenance/{created['maintenance']}",
        headers=transport,
        json={"status": "in_progress"},
    )
    check("work started", r.status_code == 200 and r.json()["status"] == "in_progress", r.text[:140])

    r = client.get(f"{BASE}/transport/maintenance", headers=transport, params={"status": "in_progress"})
    check(
        "maintenance filtered by status",
        r.status_code == 200 and [row["id"] for row in r.json()] == [created["maintenance"]],
        [row["maintenance_type"] for row in r.json()],
    )
    r = client.get(f"{BASE}/transport/maintenance", headers=transport, params={"vehicle_id": created["bus"]})
    check(
        "maintenance filtered by vehicle",
        r.status_code == 200 and [row["id"] for row in r.json()] == [created["maintenance"]],
        r.status_code,
    )
    r = client.get(f"{BASE}/transport/maintenance", headers=transport, params={"vehicle_id": 999999})
    check("vehicle filter is tenant-scoped", r.status_code == 200 and r.json() == [])

    r = client.patch(f"{BASE}/transport/maintenance/999999", headers=transport, json={"cost": 1})
    check(
        "unknown maintenance patch is 404",
        r.status_code == 404 and r.json()["detail"] == "Maintenance record not found",
        (r.status_code, r.text[:100]),
    )
    r = client.delete(f"{BASE}/transport/maintenance/{created['maintenance']}", headers=transport)
    check("maintenance has no delete endpoint", r.status_code == 405, r.status_code)

    # ======================== 8. bus attendance =========================== #
    print("\n=== 8. Bus attendance ===")
    r = client.get(f"{BASE}/transport/attendance/roster", headers=transport)
    check("roster responds", r.status_code == 200, r.status_code)
    roster = r.json()
    check("both riders on the roster", len(roster) == 2, [(row["student_id"], row["student_name"]) for row in roster])
    check(
        "roster row fully denormalised",
        roster[0]["student_name"] == "Ali Ahmed"
        and roster[0]["student_no"] == "2025-6A-1001"
        and roster[0]["class_name"] == "Class 6"
        and roster[0]["route_name"] == "TM Test Route"
        and roster[0]["vehicle_registration"] == "TM-BUS-01",
        roster[0],
    )
    check("no marks yet", all(row["status"] is None and row["attendance_id"] is None for row in roster), roster)

    r = client.get(f"{BASE}/transport/attendance", headers=transport, params={"date": TODAY_ISO})
    check("no marks for today yet", r.status_code == 200 and r.json() == [], r.status_code)

    r = client.post(
        f"{BASE}/transport/attendance",
        headers=transport,
        json={
            "attendance_date": TODAY_ISO,
            "items": [
                {"student_id": 1, "status": "present"},
                {"student_id": 2, "status": "absent", "notes": "late"},
            ],
        },
    )
    check("sheet saved", r.status_code == 201, (r.status_code, r.text[:200]))
    marks = r.json()
    check("two marks saved", len(marks) == 2, len(marks))
    check(
        "marks carry route, vehicle and recorder",
        all(
            mark["route_name"] == "TM Test Route"
            and mark["vehicle_registration"] == "TM-BUS-01"
            and mark["recorded_by_name"] == "Tina Transport"
            for mark in marks
        ),
        [(mark["student_id"], mark["route_name"], mark["recorded_by_name"]) for mark in marks],
    )

    r = client.post(
        f"{BASE}/transport/attendance",
        headers=transport,
        json={"attendance_date": TODAY_ISO, "items": [{"student_id": 1, "status": "absent"}]},
    )
    check("re-saving upserts the mark", r.status_code == 201 and r.json()[0]["status"] == "absent", r.text[:160])
    r = client.get(f"{BASE}/transport/attendance", headers=transport, params={"date": TODAY_ISO})
    check("still only two marks (no duplicates)", len(r.json()) == 2, len(r.json()))

    r = client.get(f"{BASE}/transport/attendance/roster", headers=transport, params={"date": TODAY_ISO})
    roster = {row["student_id"]: row for row in r.json()}
    check(
        "roster merges existing marks",
        roster[1]["status"] == "absent"
        and roster[1]["attendance_id"] is not None
        and roster[2]["status"] == "absent"
        and roster[2]["attendance_id"] is not None,
        [(sid, row["status"], row["attendance_id"]) for sid, row in roster.items()],
    )

    r = client.patch(
        f"{BASE}/transport/attendance/{roster[1]['attendance_id']}",
        headers=transport,
        json={"status": "present", "notes": "corrected"},
    )
    check(
        "mark patched",
        r.status_code == 200 and r.json()["status"] == "present" and r.json()["notes"] == "corrected",
        r.text[:160],
    )
    r = client.patch(
        f"{BASE}/transport/attendance/{roster[1]['attendance_id']}",
        headers=transport,
        json={"status": "maybe"},
    )
    check(
        "attendance status validated",
        r.status_code == 400 and r.json()["detail"] == "status must be one of present, absent",
        (r.status_code, r.text[:140]),
    )
    r = client.patch(f"{BASE}/transport/attendance/999999", headers=transport, json={"status": "present"})
    check(
        "unknown mark patch is 404",
        r.status_code == 404 and r.json()["detail"] == "Attendance record not found",
        (r.status_code, r.text[:100]),
    )

    r = client.post(
        f"{BASE}/transport/attendance",
        headers=transport,
        json={"attendance_date": TODAY_ISO, "items": [{"student_id": 1, "status": "maybe"}]},
    )
    check(
        "sheet validates every status",
        r.status_code == 400 and r.json()["detail"] == "status must be one of present, absent",
        (r.status_code, r.text[:140]),
    )
    r = client.post(
        f"{BASE}/transport/attendance",
        headers=transport,
        json={"attendance_date": TODAY_ISO, "items": [{"student_id": 999999, "status": "present"}]},
    )
    check(
        "sheet refuses unknown students",
        r.status_code == 404 and r.json()["detail"] == "Student not found",
        (r.status_code, r.text[:100]),
    )
    r = client.post(f"{BASE}/transport/attendance", headers=transport, json={"attendance_date": TODAY_ISO, "items": []})
    check("empty sheet refused", r.status_code == 422, r.status_code)

    # The dashboard now sees the whole day.
    r = client.get(f"{BASE}/transport/dashboard", headers=transport)
    dash = r.json()
    k = dash["kpis"]
    expected_kpis = expected_transport_kpis()
    check("dashboard KPIs still match the database", k == expected_kpis, (k, expected_kpis))
    check("two riders marked today", k["attendance_today"] == 2, k["attendance_today"])
    check("one open maintenance job", k["maintenance_open"] == 1 and k["maintenance_due"] == 1, k)
    check("monthly fee total is 3000", dash["monthly_fee_total"] == 3000.0, dash["monthly_fee_total"])
    load = {row["registration_no"]: row for row in dash["vehicle_load"]}
    check(
        "bus loaded to capacity, van empty",
        load["TM-BUS-01"]["assigned"] == 2 and load["TM-VAN-02"]["assigned"] == 0,
        load,
    )
    check(
        "due maintenance listed",
        len(dash["due_maintenance"]) == 1
        and dash["due_maintenance"][0]["id"] == created["maintenance"]
        and dash["due_maintenance"][0]["vendor"] == "TM Workshop",
        [(row["id"], row["status"]) for row in dash["due_maintenance"]],
    )
    check(
        "recent assignments listed",
        len(dash["recent_assignments"]) == 2 and {row["student_id"] for row in dash["recent_assignments"]} == {1, 2},
        [row["student_id"] for row in dash["recent_assignments"]],
    )

    # ========================= 9. communication ========================== #
    print("\n=== 9. Communication ===")
    r = client.get(f"{BASE}/notices/", headers=transport)
    check("notices readable", r.status_code == 200, r.status_code)
    r = client.post(
        f"{BASE}/notices/",
        headers=transport,
        json={"title": "Transport notice", "content": "should be refused"},
    )
    check("notices stay read-only for this desk", r.status_code == 403, (r.status_code, r.text[:120]))

    r = client.get(f"{BASE}/announcements/", headers=transport)
    check("announcements readable", r.status_code == 200, r.status_code)
    r = client.post(
        f"{BASE}/announcements/",
        headers=transport,
        json={"title": "Transport announcement", "content": "should be refused"},
    )
    check("announcements stay read-only for this desk", r.status_code == 403, (r.status_code, r.text[:120]))

    r = client.get(f"{BASE}/notifications/", headers=transport)
    check("own notifications readable", r.status_code == 200, r.status_code)
    r = client.get(f"{BASE}/notifications/unread-count", headers=transport)
    check(
        "unread count readable",
        r.status_code == 200 and isinstance(r.json().get("unread_count"), int),
        r.text[:80],
    )

    r = client.get(f"{BASE}/students/", headers=transport)
    check("student lookup readable", r.status_code == 200, r.status_code)

    # ========================== 10. boundaries =========================== #
    print("\n=== 10. What this desk must not reach ===")
    denied = [
        ("GET", "/users/", None),
        ("POST", "/users/", {"username": "x", "password": "y", "email": "x@y.z"}),
        ("GET", "/roles/", None),
        ("POST", "/roles/", {"name": "Rogue"}),
        ("PATCH", "/users/1", {"first_name": "hacked"}),
        ("POST", "/students/", {"first_name": "x", "last_name": "y"}),
        ("POST", "/parents/", {"first_name": "x", "last_name": "y", "phone": "0300"}),
        ("GET", "/schools/", None),
        ("PATCH", "/school-settings/student-portal", {}),
        ("POST", "/fee-payments/", {}),
        ("GET", "/finance/summary", None),
        ("GET", "/fee-invoices/", None),
        ("GET", "/fee-structures/", None),
        ("POST", "/exams/", {}),
        ("POST", "/grades/", {"name": "R", "min_percentage": 0, "max_percentage": 1, "grade_point": 0}),
        ("POST", "/promotions/confirm", {}),
        ("GET", "/employee/list", None),
        ("POST", "/admissions/1/approve", {}),
        ("GET", "/attendance/", None),
    ]
    for method, path, body in denied:
        r = client.request(method, f"{BASE}{path}", headers=transport, json=body)
        check(
            f"{method} {path} refused",
            r.status_code == 403,
            (r.status_code, r.text[:100]),
        )

    # =================== 11. tenant probes for school 3 ================== #
    print("\n=== 11. Tenant probes for school 3 ===")
    db_exec(
        """
        INSERT INTO transport_routes (school_id, name, monthly_fee, created_at, updated_at)
        SELECT 3, 'BFHS Probe Route', 900, now(), now()
        WHERE NOT EXISTS (SELECT 1 FROM transport_routes WHERE name = 'BFHS Probe Route')
        """
    )
    db_exec(
        """
        INSERT INTO transport_stops (school_id, route_id, name, monthly_fee, order_index, created_at, updated_at)
        SELECT 3, (SELECT id FROM transport_routes WHERE name = 'BFHS Probe Route'),
               'BFHS Probe Stop', 950, 1, now(), now()
        WHERE NOT EXISTS (SELECT 1 FROM transport_stops WHERE name = 'BFHS Probe Stop')
        """
    )
    db_exec(
        """
        INSERT INTO transport_vehicles (school_id, registration_no, created_at, updated_at)
        SELECT 3, 'BFHS-PROBE-BUS', now(), now()
        WHERE NOT EXISTS (SELECT 1 FROM transport_vehicles WHERE registration_no = 'BFHS-PROBE-BUS')
        """
    )
    db_exec(
        """
        INSERT INTO transport_drivers (school_id, name, status, created_at, updated_at)
        SELECT 3, 'BFHS Probe Driver', 'active', now(), now()
        WHERE NOT EXISTS (SELECT 1 FROM transport_drivers WHERE name = 'BFHS Probe Driver')
        """
    )
    db_exec(
        """
        INSERT INTO transport_maintenance
            (school_id, vehicle_id, maintenance_type, cost, service_date, status, created_at, updated_at)
        SELECT 3, (SELECT id FROM transport_vehicles WHERE registration_no = 'BFHS-PROBE-BUS'),
               'service', 100, CURRENT_DATE, 'scheduled', now(), now()
        WHERE NOT EXISTS (
            SELECT 1 FROM transport_maintenance m
            JOIN transport_vehicles v ON v.id = m.vehicle_id
            WHERE v.registration_no = 'BFHS-PROBE-BUS'
        )
        """
    )
    db_exec(
        """
        INSERT INTO students (student_id, first_name, last_name, enrollment_status, school_id, created_at, updated_at)
        SELECT 'BFHS-PROBE-1', 'BFHS', 'Probe', 'active', 3, now(), now()
        WHERE NOT EXISTS (SELECT 1 FROM students WHERE student_id = 'BFHS-PROBE-1')
        """
    )
    db_exec(
        """
        INSERT INTO transport_attendance
            (school_id, student_id, attendance_date, status, created_at, updated_at)
        SELECT 3, (SELECT id FROM students WHERE student_id = 'BFHS-PROBE-1'),
               CURRENT_DATE, 'present', now(), now()
        WHERE NOT EXISTS (
            SELECT 1 FROM transport_attendance a
            JOIN students s ON s.id = a.student_id
            WHERE s.student_id = 'BFHS-PROBE-1' AND a.attendance_date = CURRENT_DATE
        )
        """
    )

    bfhs_route = db_scalar("SELECT id FROM transport_routes WHERE name = 'BFHS Probe Route'")
    bfhs_stop = db_scalar("SELECT id FROM transport_stops WHERE name = 'BFHS Probe Stop'")
    bfhs_vehicle = db_scalar("SELECT id FROM transport_vehicles WHERE registration_no = 'BFHS-PROBE-BUS'")
    bfhs_driver = db_scalar("SELECT id FROM transport_drivers WHERE name = 'BFHS Probe Driver'")
    bfhs_maintenance = db_scalar(
        "SELECT m.id FROM transport_maintenance m "
        "JOIN transport_vehicles v ON v.id = m.vehicle_id "
        "WHERE v.registration_no = 'BFHS-PROBE-BUS'"
    )
    bfhs_student = db_scalar("SELECT id FROM students WHERE student_id = 'BFHS-PROBE-1'")
    bfhs_attendance = db_scalar(
        "SELECT a.id FROM transport_attendance a JOIN students s ON s.id = a.student_id "
        "WHERE s.student_id = 'BFHS-PROBE-1'"
    )
    check(
        "school-3 probe rows created",
        all([bfhs_route, bfhs_stop, bfhs_vehicle, bfhs_driver, bfhs_maintenance, bfhs_student, bfhs_attendance]),
    )

    for label, method, path, body, needle in (
        ("route", "PATCH", f"/transport/routes/{bfhs_route}", {"name": "x"}, "Route not found"),
        ("route", "DELETE", f"/transport/routes/{bfhs_route}", None, "Route not found"),
        ("stop", "PATCH", f"/transport/stops/{bfhs_stop}", {"name": "x"}, "Stop not found"),
        ("stop", "DELETE", f"/transport/stops/{bfhs_stop}", None, "Stop not found"),
        ("vehicle", "PATCH", f"/transport/vehicles/{bfhs_vehicle}", {"model": "x"}, "Vehicle not found"),
        ("vehicle", "DELETE", f"/transport/vehicles/{bfhs_vehicle}", None, "Vehicle not found"),
        ("driver", "PATCH", f"/transport/drivers/{bfhs_driver}", {"name": "x"}, "Driver not found"),
        ("driver", "DELETE", f"/transport/drivers/{bfhs_driver}", None, "Driver not found"),
        (
            "maintenance",
            "PATCH",
            f"/transport/maintenance/{bfhs_maintenance}",
            {"cost": 1},
            "Maintenance record not found",
        ),
        (
            "attendance",
            "PATCH",
            f"/transport/attendance/{bfhs_attendance}",
            {"status": "absent"},
            "Attendance record not found",
        ),
    ):
        r = client.request(method, f"{BASE}{path}", headers=transport, json=body)
        check(
            f"another school's {label} is 404",
            r.status_code == 404 and needle in r.text,
            (label, method, r.status_code, r.text[:100]),
        )

    r = client.post(
        f"{BASE}/transport/maintenance",
        headers=transport,
        json={"vehicle_id": bfhs_vehicle, "maintenance_type": "service", "service_date": TODAY_ISO},
    )
    check(
        "another school's vehicle is 404 for booking",
        r.status_code == 404 and "Vehicle not found" in r.text,
        (r.status_code, r.text[:100]),
    )
    r = client.post(
        f"{BASE}/transport/drivers",
        headers=transport,
        json={"name": "Rogue Driver", "vehicle_id": bfhs_vehicle},
    )
    check(
        "another school's vehicle is 404 for drivers",
        r.status_code == 404 and "Vehicle not found" in r.text,
        (r.status_code, r.text[:100]),
    )
    r = client.post(
        f"{BASE}/transport/stops",
        headers=transport,
        json={"route_id": bfhs_route, "name": "Rogue Stop"},
    )
    check(
        "another school's route is 404 for stops",
        r.status_code == 404 and "Route not found" in r.text,
        (r.status_code, r.text[:100]),
    )
    r = client.post(
        f"{BASE}/transport/assignments",
        headers=transport,
        json={"student_id": bfhs_student, "route_id": created["route"], "fee_mode": "route"},
    )
    check(
        "another school's student is refused",
        r.status_code == 400 and r.json()["detail"] == "Student not found",
        (r.status_code, r.text[:100]),
    )
    r = client.get(f"{BASE}/transport/assignments/active/{bfhs_student}", headers=transport)
    check(
        "another school's student is 404 for active assignment",
        r.status_code == 404 and r.json()["detail"] == "Student not found",
        (r.status_code, r.text[:100]),
    )
    r = client.get(f"{BASE}/transport/fee-preview/{bfhs_student}", headers=transport)
    check(
        "another school's student is 404 for fee preview",
        r.status_code == 404 and r.json()["detail"] == "Student not found",
        (r.status_code, r.text[:100]),
    )
    r = client.get(f"{BASE}/transport/stops", headers=transport, params={"route_id": bfhs_route})
    check("stops of another school's route come back empty", r.status_code == 200 and r.json() == [], r.text[:100])

    for path, needle in (
        ("/transport/routes", "BFHS Probe Route"),
        ("/transport/vehicles", "BFHS-PROBE-BUS"),
        ("/transport/drivers", "BFHS Probe Driver"),
        ("/transport/maintenance", "BFHS-PROBE"),
        ("/transport/assignments", "BFHS"),
        ("/transport/fee-assignments", "BFHS"),
    ):
        r = client.get(f"{BASE}{path}", headers=transport)
        check(f"{path} stays tenant-scoped", needle not in r.text, needle)

    r = client.get(f"{BASE}/transport/attendance", headers=transport, params={"date": TODAY_ISO})
    check(
        "attendance list never shows another school's marks",
        all(row["student_id"] != bfhs_student for row in r.json()),
        [row["student_id"] for row in r.json()],
    )

    r = client.get(f"{BASE}/transport/dashboard", headers=transport)
    check(
        "dashboard never shows another school's rows",
        "BFHS Probe" not in r.text and "BFHS-PROBE" not in r.text,
        r.text[:200],
    )


if __name__ == "__main__":
    main()
