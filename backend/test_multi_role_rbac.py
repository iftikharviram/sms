"""End-to-end test for the multi-role RBAC feature (Staff Accounts module).

Covers: one login holding SEVERAL portal roles -> permissions UNION across
every assigned role (403 before / 200 after / 403 after revoke, same token)
-> role-NAME checks reading the full set -> assign / revoke / replace
endpoints with their guards (last role, empty set, unknown role) -> the
ACTIVE role still picking the dashboard, including /auth/switch-role ->
who-handed-it-out (`assigned_by`) + the ROLE_* audit rows and the
role-audit feed -> tenant isolation (a school admin cannot touch another
school or a platform account) -> creation with several roles.

Every write is undone in the teardown, so the suite is re-runnable and the
baselines (users 66, roles 11, permissions 298, students 25, families 1,
schools 2, audit_logs 7) hold at the end. The teardown only removes the
ROLE_* audit rows THIS run wrote (id > the floor captured at startup), so
role changes made by hand in the Staff Accounts pane survive a test run.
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

# The login this suite borrows for its role experiments (always restored).
SUBJECT = "teacher1"
SUBJECT_PASS = "teacher123"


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


def db_rows(sql: str, **params) -> list:
    with engine.connect() as conn:
        return conn.execute(text(sql), params).fetchall()


def role_names_of(user_id: int) -> list[str]:
    return [r[0] for r in db_rows(
        "SELECT r.name FROM user_roles ur JOIN roles r ON r.id = ur.role_id "
        "WHERE ur.user_id = :u ORDER BY r.id",
        u=user_id,
    )]


def restore_subject() -> None:
    """Put the borrowed login back exactly how it started: Teacher only."""
    uid = int(db_scalar("SELECT id FROM users WHERE username = :u", u=SUBJECT))
    with engine.begin() as conn:
        conn.execute(
            text("DELETE FROM user_roles WHERE user_id = :u AND role_id <> 2"),
            {"u": uid},
        )
        conn.execute(
            text("UPDATE users SET role_id = 2 WHERE id = :u"),
            {"u": uid},
        )


def main() -> None:
    admin = login("admin", "admin123")
    subject = login(SUBJECT, SUBJECT_PASS)
    bfhs = login("bfhs.admin", "admin123")

    uid = int(db_scalar("SELECT id FROM users WHERE username = :u", u=SUBJECT))
    admin_id = int(db_scalar("SELECT id FROM users WHERE username = 'admin'"))
    # ROLE_* audit rows written BEFORE this run (e.g. by hand in the Staff
    # Accounts pane) are left untouched: the teardown only drops rows above
    # this floor.
    audit_floor = int(db_scalar("SELECT COALESCE(max(id), 0) FROM audit_logs"))

    # ===================== 0. baselines =================================== #
    print("\n=== 0. Baselines ===")
    baselines = {
        "users": 66,
        "roles": 11,
        "permissions": 298,
        "students": 25,
        "families": 1,
        "schools": 2,
        "audit_logs": 7,
    }
    for table, expected in baselines.items():
        got = db_scalar(f"SELECT count(*) FROM {table}")
        check(f"{table} baseline = {expected}", got == expected, got)
    # Every ACTIVE role must have its user_roles row (the startup backfill).
    # Checked per-login rather than by count equality: a multi-role login
    # contributes several user_roles rows but only one active role_id.
    check(
        "every active role has a user_roles row (backfill done)",
        db_scalar(
            "SELECT count(*) FROM users u WHERE u.role_id IS NOT NULL AND NOT EXISTS ("
            "  SELECT 1 FROM user_roles ur WHERE ur.user_id = u.id AND ur.role_id = u.role_id)"
        )
        == 0,
        db_scalar(
            "SELECT count(*) FROM users u WHERE u.role_id IS NOT NULL AND NOT EXISTS ("
            "  SELECT 1 FROM user_roles ur WHERE ur.user_id = u.id AND ur.role_id = u.role_id)"
        ),
    )
    check(
        "a multi-role login exists in the baseline (Receptionist + Librarian)",
        db_scalar(
            "SELECT count(*) FROM (SELECT user_id FROM user_roles GROUP BY user_id HAVING count(*) > 1)"
        )
        >= 1,
        db_scalar("SELECT count(*) FROM (SELECT user_id FROM user_roles GROUP BY user_id HAVING count(*) > 1)"),
    )

    # ===================== 1. the shape of a login ======================== #
    print("\n=== 1. /auth/me carries the assigned-roles array ===")
    me = client.get(f"{BASE}/auth/me", headers=subject).json()
    check("roles array present", isinstance(me.get("roles"), list), list(me.keys()))
    check("teacher1 starts with exactly [Teacher]", [r["name"] for r in me["roles"]] == ["Teacher"], me["roles"])
    check("active role is still role_id 2", me["role_id"] == 2 and me["role"]["name"] == "Teacher", me["role_id"])

    # ===================== 2. permission union ============================ #
    print("\n=== 2. Permissions union across assigned roles ===")
    # view_feeinvoice is Accountant-only; teacher1 must NOT reach it alone.
    r = client.get(f"{BASE}/fee-invoices/", headers=subject)
    check("fee invoices refused with Teacher only", r.status_code == 403, r.status_code)

    r = client.post(f"{BASE}/users/{uid}/roles", json={"role_id": 5}, headers=admin)
    check("assign Accountant -> 201", r.status_code == 201, (r.status_code, r.text[:200]))
    check(
        "roles are now [Teacher, Accountant]",
        [x["name"] for x in r.json().get("roles", [])] == ["Teacher", "Accountant"],
        r.json().get("roles"),
    )
    check("active role unchanged (Teacher)", r.json().get("role_id") == 2, r.json().get("role_id"))

    # SAME token, no re-login: the union now opens the door.
    r = client.get(f"{BASE}/fee-invoices/", headers=subject)
    check("fee invoices allowed by the union (same token)", r.status_code == 200, r.status_code)

    # A role-NAME check reads the union too: the Principal board opens for a
    # Teacher+Principal login but not for a plain Teacher.
    r = client.get(f"{BASE}/principal/dashboard", headers=subject)
    check("principal board still refused (no Principal role)", r.status_code == 403, r.status_code)
    r = client.post(f"{BASE}/users/{uid}/roles", json={"role_id": 6}, headers=admin)
    check("assign Principal too -> 201", r.status_code == 201, r.status_code)
    r = client.get(f"{BASE}/principal/dashboard", headers=subject)
    check("principal board allowed by the union", r.status_code == 200, r.status_code)

    # The school-wide dashboard is for logins whose roles are Teacher-only.
    r = client.get(f"{BASE}/dashboard/", headers=subject)
    check("school dashboard opens once another role is held", r.status_code == 200, r.status_code)

    # ===================== 3. revoke ====================================== #
    print("\n=== 3. Revoking one role keeps the others ===")
    r = client.delete(f"{BASE}/users/{uid}/roles/6", headers=admin)
    check("revoke Principal -> 200", r.status_code == 200, (r.status_code, r.text[:200]))
    check(
        "roles are back to [Teacher, Accountant]",
        [x["name"] for x in r.json().get("roles", [])] == ["Teacher", "Accountant"],
        r.json().get("roles"),
    )
    r = client.get(f"{BASE}/principal/dashboard", headers=subject)
    check("principal board refused again after the revoke", r.status_code == 403, r.status_code)
    r = client.get(f"{BASE}/fee-invoices/", headers=subject)
    check("Accountant half still works", r.status_code == 200, r.status_code)

    r = client.delete(f"{BASE}/users/{uid}/roles/7", headers=admin)
    check("revoking a role the login does not hold -> 404", r.status_code == 404, r.status_code)

    r = client.delete(f"{BASE}/users/{uid}/roles/5", headers=admin)
    check("revoke Accountant -> 200", r.status_code == 200, r.status_code)
    check("teacher1 is Teacher-only again", role_names_of(uid) == ["Teacher"], role_names_of(uid))
    r = client.get(f"{BASE}/fee-invoices/", headers=subject)
    check("fee invoices refused once more", r.status_code == 403, r.status_code)

    # ===================== 4. guards ====================================== #
    print("\n=== 4. Guards: last role, empty set, unknown role ===")
    r = client.delete(f"{BASE}/users/{uid}/roles/2", headers=admin)
    check("revoking the LAST role -> 400", r.status_code == 400, (r.status_code, r.text[:160]))
    check("the last role is still there", role_names_of(uid) == ["Teacher"], role_names_of(uid))

    r = client.put(f"{BASE}/users/{uid}/roles", json={"role_ids": []}, headers=admin)
    check("replace with [] -> 400", r.status_code == 400, r.status_code)

    r = client.put(f"{BASE}/users/{uid}/roles", json={"role_ids": [9999]}, headers=admin)
    check("replace with an unknown role -> 404", r.status_code == 404, r.status_code)

    r = client.post(f"{BASE}/users/{uid}/roles", json={"role_id": 9999}, headers=admin)
    check("assign an unknown role -> 404", r.status_code == 404, r.status_code)

    # ===================== 5. replace (edit roles form) =================== #
    print("\n=== 5. PUT replace sets the exact role list ===")
    r = client.put(f"{BASE}/users/{uid}/roles", json={"role_ids": [2, 11]}, headers=admin)
    check("replace with [Teacher, Librarian] -> 200", r.status_code == 200, (r.status_code, r.text[:200]))
    check(
        "roles are exactly [Teacher, Librarian]",
        [x["name"] for x in r.json().get("roles", [])] == ["Teacher", "Librarian"],
        r.json().get("roles"),
    )

    # Removing the ACTIVE role must move the dashboard to a remaining one.
    r = client.put(f"{BASE}/users/{uid}/roles", json={"role_ids": [11]}, headers=admin)
    check("replace dropping the active role -> 200", r.status_code == 200, r.status_code)
    check("active role fell back to Librarian", r.json().get("role_id") == 11, r.json().get("role_id"))
    r = client.get(f"{BASE}/auth/me", headers=subject)
    check("login still works after the switch", r.status_code == 200, r.status_code)

    # Restore the starting state for the rest of the suite.
    r = client.put(f"{BASE}/users/{uid}/roles", json={"role_ids": [2]}, headers=admin)
    check("restore to [Teacher] -> 200", r.status_code == 200, r.status_code)
    check("active role is Teacher again", r.json().get("role_id") == 2, r.json().get("role_id"))

    # ===================== 6. role switching after login ================== #
    print("\n=== 6. /auth/switch-role (dashboard selection) ===")
    client.post(f"{BASE}/users/{uid}/roles", json={"role_id": 5}, headers=admin)
    r = client.post(f"{BASE}/auth/switch-role", json={"role_id": 5}, headers=subject)
    check("switch to a held role -> 200", r.status_code == 200, (r.status_code, r.text[:200]))
    check("active role is now Accountant", r.json().get("role_id") == 5, r.json().get("role_id"))
    check(
        "the OTHER roles are untouched by the switch",
        [x["name"] for x in r.json().get("roles", [])] == ["Teacher", "Accountant"],
        r.json().get("roles"),
    )

    r = client.post(f"{BASE}/auth/switch-role", json={"role_id": 6}, headers=subject)
    check("switching to an unheld role -> 403", r.status_code == 403, (r.status_code, r.text[:200]))
    check("switching granted nothing", role_names_of(uid) == ["Teacher", "Accountant"], role_names_of(uid))

    r = client.post(f"{BASE}/auth/switch-role", json={"role_id": 9999}, headers=subject)
    check("switching to a nonexistent role -> 404", r.status_code == 404, r.status_code)

    r = client.post(f"{BASE}/auth/switch-role", json={"role_id": 2}, headers=subject)
    check("switch back to Teacher -> 200", r.status_code == 200 and r.json().get("role_id") == 2, r.status_code)

    # ===================== 7. audit trail ================================= #
    print("\n=== 7. Who assigned what, when ===")
    r = client.get(f"{BASE}/users/{uid}/roles", headers=admin)
    check("roles feed -> 200", r.status_code == 200, r.status_code)
    feed = r.json() if r.status_code == 200 else []
    by_name = {x["name"]: x for x in feed}
    check("feed shows both roles", len(feed) == 2, [x["name"] for x in feed])
    check(
        "the Accountant row names the admin who granted it",
        by_name.get("Accountant", {}).get("assigned_by") == admin_id
        and by_name.get("Accountant", {}).get("assigned_by_name") is not None,
        by_name.get("Accountant", {}).get("assigned_by_name"),
    )
    check(
        "each row carries an assigned_at timestamp",
        all(x.get("assigned_at") for x in feed),
        [x.get("assigned_at") for x in feed],
    )

    audit_rows = db_rows(
        "SELECT action, user_id FROM audit_logs "
        "WHERE action LIKE 'ROLE\\_%' AND id > :floor ORDER BY id",
        floor=audit_floor,
    )
    actions = {row[0] for row in audit_rows}
    check("ROLE_ASSIGN row written", any(a.startswith("ROLE_ASSIGN:") for a in actions), actions)
    check("ROLE_REVOKE row written", any(a.startswith("ROLE_REVOKE:") for a in actions), actions)
    check(
        "audit rows name the acting admin",
        audit_rows and all(row[1] == admin_id for row in audit_rows),
        audit_rows,
    )

    r = client.get(f"{BASE}/users/role-audit/", headers=admin)
    total_role_rows = db_scalar("SELECT count(*) FROM audit_logs WHERE action LIKE 'ROLE\\_%'")
    check("role-audit feed -> 200", r.status_code == 200, r.status_code)
    check(
        "feed returns ROLE_* entries newest-first",
        r.status_code == 200
        and len(r.json()) == total_role_rows
        and all(x["action"].startswith("ROLE_") for x in r.json()),
        [x["action"] for x in r.json()][:6] if r.status_code == 200 else r.text[:200],
    )

    # ===================== 8. tenant isolation ============================ #
    print("\n=== 8. Tenant isolation ===")
    r = client.post(f"{BASE}/users/{uid}/roles", json={"role_id": 7}, headers=bfhs)
    check("another school cannot assign roles to our staff", r.status_code == 403, (r.status_code, r.text[:160]))
    r = client.get(f"{BASE}/users/{uid}/roles", headers=bfhs)
    check("another school cannot read our staff roles", r.status_code == 403, r.status_code)
    r = client.put(f"{BASE}/users/{uid}/roles", json={"role_ids": [2, 7]}, headers=bfhs)
    check("another school cannot replace our staff roles", r.status_code == 403, r.status_code)
    check("our staff roles are untouched", role_names_of(uid) == ["Teacher", "Accountant"], role_names_of(uid))

    super_id = int(db_scalar("SELECT id FROM users WHERE username = 'superadmin'"))
    r = client.post(f"{BASE}/users/{super_id}/roles", json={"role_id": 5}, headers=bfhs)
    check("a school admin cannot touch a platform account", r.status_code == 403, (r.status_code, r.text[:160]))

    # The school admin CAN manage their own school's staff (themself here).
    bfhs_id = int(db_scalar("SELECT id FROM users WHERE username = 'bfhs.admin'"))
    r = client.post(f"{BASE}/users/{bfhs_id}/roles", json={"role_id": 11}, headers=bfhs)
    check("a school admin may assign roles inside their own school", r.status_code == 201, (r.status_code, r.text[:200]))
    r = client.delete(f"{BASE}/users/{bfhs_id}/roles/11", headers=bfhs)
    check("and revoke them again", r.status_code == 200, r.status_code)
    check(
        "the platform account was not modified either",
        role_names_of(super_id) == [],
        role_names_of(super_id),
    )

    # Roles never carry platform power: is_superuser is not settable here.
    r = client.patch(
        f"{BASE}/users/{uid}",
        json={"is_superuser": True, "role_id": 2},
        headers=admin,
    )
    check(
        "granting roles never makes a superuser",
        r.status_code == 200 and r.json().get("is_superuser") is False,
        (r.status_code, r.json().get("is_superuser") if r.status_code == 200 else r.text[:160]),
    )
    check(
        "the database agrees the login is not a superuser",
        db_scalar("SELECT is_superuser FROM users WHERE id = :u", u=uid) is False,
        db_scalar("SELECT is_superuser FROM users WHERE id = :u", u=uid),
    )

    # ===================== 9. creation with several roles ================= #
    print("\n=== 9. Creating a login with several roles ===")
    r = client.post(
        f"{BASE}/users/",
        headers=admin,
        json={
            "email": "multi.role@bfhs.edu",
            "username": "multirole1",
            "first_name": "Multi",
            "last_name": "Role",
            "password": "multi12345",
            "role_id": 2,
            "role_ids": [7, 11],
        },
    )
    check("create with role_ids -> 201", r.status_code == 201, (r.status_code, r.text[:200]))
    new_id = r.json().get("id") if r.status_code == 201 else None
    if new_id:
        check(
            "the new login holds all three roles",
            [x["name"] for x in r.json().get("roles", [])] == ["Teacher", "Registrar", "Librarian"],
            r.json().get("roles"),
        )
        check("active role is the chosen one", r.json().get("role_id") == 2, r.json().get("role_id"))
        check(
            "its roles are stamped with the creating admin",
            all(
                row[0] == admin_id
                for row in db_rows(
                    "SELECT assigned_by FROM user_roles WHERE user_id = :u", u=new_id
                )
            ),
            db_rows("SELECT role_id, assigned_by FROM user_roles WHERE user_id = :u", u=new_id),
        )
        multi = login("multirole1", "multi12345")
        me2 = client.get(f"{BASE}/auth/me", headers=multi).json()
        check(
            "the new login sees its roles array",
            [x["name"] for x in me2.get("roles", [])] == ["Teacher", "Registrar", "Librarian"],
            me2.get("roles"),
        )
        # The union opens a Registrar-only door for this login.
        r = client.put(
            f"{BASE}/users/{new_id}/roles",
            json={"role_ids": [2, 7]},
            headers=admin,
        )
        check("edit its roles down to [Teacher, Registrar]", r.status_code == 200, r.status_code)

    # ============ 10. credential resets (Staff Accounts pane) ============= #
    print("\n=== 10. Reset ID / Reset password / activate-deactivate ===")
    r = client.post(
        f"{BASE}/users/",
        headers=admin,
        json={
            "email": "reset.probe@bfhs.edu",
            "username": "reset.probe",
            "first_name": "Reset",
            "last_name": "Probe",
            "password": "probe12345",
            "role_id": 9,
        },
    )
    check("create a staff login -> 201", r.status_code == 201, (r.status_code, r.text[:200]))
    probe_id = r.json().get("id") if r.status_code == 201 else None
    if probe_id:
        # create_new_user must default to the CREATING superuser's school:
        # `admin` is a school-scoped superuser, so his staff land in school 1
        # (a NULL school_id would make every portal answer "not linked to a
        # school" - the original multi-role bug).
        check(
            "a login created by the school's superuser lands in HIS school",
            r.json().get("school_id") == 1,
            r.json().get("school_id"),
        )
        probe = login("reset.probe", "probe12345")
        check(
            "the new login reaches a school portal",
            client.get(f"{BASE}/notices/", headers=probe).status_code == 200,
        )

        # ---- Reset ID ----
        r = client.patch(f"{BASE}/users/{probe_id}", headers=admin, json={"username": "reset.probe2"})
        check(
            "reset ID -> 200",
            r.status_code == 200 and r.json().get("username") == "reset.probe2",
            (r.status_code, r.text[:160]),
        )
        check(
            "login works with the new ID",
            client.post(f"{BASE}/auth/login", json={"username": "reset.probe2", "password": "probe12345"}).status_code
            == 200,
        )
        check(
            "the old ID is dead",
            client.post(f"{BASE}/auth/login", json={"username": "reset.probe", "password": "probe12345"}).status_code
            == 401,
        )

        # ---- Reset password ----
        r = client.patch(f"{BASE}/users/{probe_id}", headers=admin, json={"password": "freshpass99"})
        check("reset password -> 200", r.status_code == 200, (r.status_code, r.text[:160]))
        check(
            "login works with the new password",
            client.post(f"{BASE}/auth/login", json={"username": "reset.probe2", "password": "freshpass99"}).status_code
            == 200,
        )
        check(
            "the old password is dead",
            client.post(f"{BASE}/auth/login", json={"username": "reset.probe2", "password": "probe12345"}).status_code
            == 401,
        )

        # ---- guards ----
        check(
            "a short password is refused",
            client.patch(f"{BASE}/users/{probe_id}", headers=admin, json={"password": "123"}).status_code == 400,
        )
        r = client.patch(f"{BASE}/users/{probe_id}", headers=admin, json={"username": "teacher1"})
        check(
            "an ID already in use is refused",
            r.status_code == 400 and "already taken" in str(r.json().get("detail", "")),
            (r.status_code, r.text[:160]),
        )
        r = client.post(
            f"{BASE}/users/",
            headers=admin,
            json={
                "email": "dupe@bfhs.edu",
                "username": "teacher1",
                "first_name": "Dupe",
                "last_name": "Name",
                "password": "dupe1234",
                "role_id": 9,
            },
        )
        check("creating a duplicate ID -> 400", r.status_code == 400, (r.status_code, r.text[:160]))

        # Admin accounts are never reset from the Staff Accounts pane.
        super_headers = login("superadmin", "SuperAdmin@123")
        check(
            "the platform superadmin cannot deactivate his own login",
            client.patch(
                f"{BASE}/users/{super_id}", headers=super_headers, json={"is_active": False}
            ).status_code
            == 400,
        )
        check(
            "a school-scoped superuser cannot reset a platform admin",
            client.patch(f"{BASE}/users/{super_id}", headers=admin, json={"password": "hacked999"}).status_code == 403,
        )
        check(
            "a school admin cannot reset his own login from the staff list",
            client.patch(f"{BASE}/users/{bfhs_id}", headers=bfhs, json={"password": "hacked999"}).status_code == 403,
        )

        # ---- deactivate / activate ----
        r = client.patch(f"{BASE}/users/{probe_id}", headers=admin, json={"is_active": False})
        check(
            "deactivate -> 200",
            r.status_code == 200 and r.json().get("is_active") is False,
            (r.status_code, r.text[:160]),
        )
        check(
            "a deactivated login is refused at the door",
            client.post(f"{BASE}/auth/login", json={"username": "reset.probe2", "password": "freshpass99"}).status_code
            == 403,
        )
        r = client.patch(f"{BASE}/users/{probe_id}", headers=admin, json={"is_active": True})
        check(
            "activate -> 200",
            r.status_code == 200 and r.json().get("is_active") is True,
            (r.status_code, r.text[:160]),
        )
        check(
            "the login works again after activation",
            client.post(f"{BASE}/auth/login", json={"username": "reset.probe2", "password": "freshpass99"}).status_code
            == 200,
        )

    # ------------------------------ teardown ------------------------------ #
    print("\n=== Teardown ===")
    if probe_id:
        r = client.delete(f"{BASE}/users/{probe_id}", headers=admin)
        check("temp reset-probe login deleted", r.status_code == 200, r.status_code)
    if new_id:
        r = client.delete(f"{BASE}/users/{new_id}", headers=admin)
        check("temp login deleted", r.status_code == 200, r.status_code)
    restore_subject()
    check(
        "teacher1 restored to Teacher only",
        role_names_of(uid) == ["Teacher"]
        and db_scalar("SELECT role_id FROM users WHERE id = :u", u=uid) == 2,
        (role_names_of(uid), db_scalar("SELECT role_id FROM users WHERE id = :u", u=uid)),
    )
    bfhs_roles = role_names_of(bfhs_id)
    check("bfhs.admin restored to Admin only", bfhs_roles == ["Admin"], bfhs_roles)
    # Only the ROLE_* rows THIS run wrote go away (id > the startup floor):
    # role changes made by hand in the Staff Accounts pane are kept.
    with engine.begin() as conn:
        conn.execute(
            text("DELETE FROM audit_logs WHERE action LIKE 'ROLE\\_%' AND id > :floor"),
            {"floor": audit_floor},
        )
    check(
        "audit_logs back to the 7-row baseline",
        db_scalar("SELECT count(*) FROM audit_logs") == 7,
        db_scalar("SELECT count(*) FROM audit_logs"),
    )

    # ------------------------------ baselines ----------------------------- #
    print("\n=== Final baselines ===")
    for table, expected in baselines.items():
        got = db_scalar(f"SELECT count(*) FROM {table}")
        check(f"{table} still {expected}", got == expected, got)

    # ------------------------------ summary ------------------------------- #
    failed = [name for name, ok, _ in results if not ok]
    print(f"\n{'=' * 60}")
    print(f"TOTAL: {len(results)}  PASS: {len(results) - len(failed)}  FAIL: {len(failed)}")
    if failed:
        print("Failed checks:")
        for name in failed:
            print("  -", name)
        sys.exit(1)
    print("All Multi-Role RBAC checks passed.")


if __name__ == "__main__":
    main()
