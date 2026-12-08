"""End-to-end test for the Portal directory (`GET /api/v1/portals/`).

Answers "who can sign in where?" for a school admin: every portal of the
school, which roles open it, how broad those roles are, and the actual
logins holding them. The suite proves the four properties that make the
screen trustworthy:

  * guarded       - anonymous is 401, a login WITHOUT `view_user` is 403
                    (`view_user` belongs to Admin alone, so only a school
                    admin / superuser ever reaches the directory);
  * authoritative - every user listed under a portal really holds one of
                    that portal's roles (the list is derived from
                    `user_roles`, not from a copy that can drift);
  * scoped        - a school admin sees ONLY their own school and never
                    the platform portal; only the platform superadmin
                    (the login with no school) widens to every school and
                    gets the platform portal;
  * read-only     - the baselines (users, user_roles, roles, audit_logs)
                    are untouched, because handing out logins stays in
                    Staff Accounts.

Plus the multi-role proof: `saad` holds Receptionist AND Librarian, so he
must appear under BOTH portals while being counted ONCE in the totals.

Run: .venv/Scripts/python.exe test_portals_api.py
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


def get(headers: dict | None = None, params: dict | None = None):
    return client.get(f"{BASE}/portals/", headers=headers, params=params)


def portals_of(payload: dict, key: str) -> dict | None:
    return next((p for p in payload["portals"] if p["key"] == key), None)


def usernames(portal: dict) -> set[str]:
    return {u["username"] for u in portal["users"]}


def main() -> None:
    # Capture the baselines BEFORE any request; nothing here writes, so the
    # teardown is simply proving they still hold.
    baselines = {
        table: db_scalar(f"SELECT count(*) FROM {table}")
        for table in ("users", "user_roles", "roles", "audit_logs")
    }
    audit_floor = db_scalar("SELECT coalesce(max(id), 0) FROM audit_logs")

    admin = login("admin", "admin123")  # superuser + Admin role, school 1
    bfhs = login("bfhs.admin", "admin123")  # school admin, school 3
    superadmin = login("superadmin", "SuperAdmin@123")  # platform, no school
    teacher = login("teacher1", "teacher123")  # Teacher: NO view_user

    # ------------------------------ guarded ------------------------------ #
    print("\n=== Guard ===")
    check("anonymous -> 401", get().status_code == 401, get().status_code)
    r = get(teacher)
    check(
        "a Teacher (no view_user) -> 403",
        r.status_code == 403,
        (r.status_code, str(r.json().get("detail", ""))[:160]),
    )
    r = get(admin)
    check("a school admin -> 200", r.status_code == 200, (r.status_code, r.text[:160]))

    body = r.json()
    keys = [p["key"] for p in body["portals"]]

    # ---------------------------- shape ---------------------------------- #
    print("\n=== Shape ===")
    check(
        "11 school portals, no platform portal",
        len(keys) == 11 and "platform" not in keys,
        keys,
    )
    check(
        "every portal carries a name, description and href",
        all(p["name"] and p["description"] and p["href"] for p in body["portals"]),
    )
    check(
        "totals add up to the school's logins",
        body["total_users"] == db_scalar(
            "SELECT count(*) FROM users WHERE school_id = (SELECT id FROM schools WHERE id = 1)"
        ),
        body["total_users"],
    )
    check(
        "active + locked = total",
        body["active_users"] + body["locked_users"] == body["total_users"],
        (body["active_users"], body["locked_users"], body["total_users"]),
    )
    check(
        "scope names the school being shown",
        body["scope_school_id"] == 1 and bool(body["scope_school_name"]),
        (body["scope_school_id"], body["scope_school_name"]),
    )

    # ------------------------- authoritative ----------------------------- #
    print("\n=== Authoritative ===")
    # Every listed login must really hold one of the portal's roles.
    drift = []
    for p in body["portals"]:
        for u in p["users"]:
            if p["roles"] and not (set(u["roles"]) & set(p["roles"])):
                drift.append((p["key"], u["username"], u["roles"]))
    check("no login listed under a portal it cannot open", not drift, drift)

    # A portal's own counts must describe its own user list.
    bad_counts = [
        (p["key"], p["user_count"], len(p["users"]))
        for p in body["portals"]
        if p["user_count"] != len(p["users"])
        or p["active_count"] != sum(1 for u in p["users"] if u["is_active"])
    ]
    check("user_count / active_count match the list", not bad_counts, bad_counts)

    # Every login the DB says holds a portal's role must be in that portal.
    missing = []
    for p in body["portals"]:
        for role_name in p["roles"]:
            held = {u["username"] for u in p["users"]}
            for row in db_rows(
                "SELECT u.username FROM users u "
                "JOIN user_roles ur ON ur.user_id = u.id "
                "JOIN roles r ON r.id = ur.role_id "
                "WHERE u.school_id = :sid AND r.name = :rn",
                sid=body["scope_school_id"],
                rn=role_name,
            ):
                if row[0] not in held:
                    missing.append((p["key"], role_name, row[0]))
    check("every DB holder appears in the right portal", not missing, missing)

    # --------------------------- multi-role ------------------------------ #
    print("\n=== Multi-role ===")
    rec = portals_of(body, "receptionist")
    lib = portals_of(body, "librarian")
    check("Receptionist portal exists", rec is not None)
    check("Librarian portal exists", lib is not None)
    if rec and lib:
        check("saad is listed under the Receptionist portal", "saad" in usernames(rec))
        check("saad is listed under the Librarian portal", "saad" in usernames(lib))
        check(
            "saad shows BOTH roles under each portal",
            all(u["roles"] == ["Librarian", "Receptionist"] for u in rec["users"] if u["username"] == "saad")
            and all(u["roles"] == ["Librarian", "Receptionist"] for u in lib["users"] if u["username"] == "saad"),
            [u["roles"] for u in rec["users"] if u["username"] == "saad"],
        )
    check(
        "a multi-role login is counted ONCE in the totals",
        body["multi_role_users"] == db_scalar(
            "SELECT count(*) FROM (SELECT user_id FROM user_roles GROUP BY user_id HAVING count(*) > 1) t"
        ),
        body["multi_role_users"],
    )

    # ----------------------------- scoping ------------------------------- #
    print("\n=== Scoping ===")
    r = get(bfhs)
    check("the other school admin -> 200", r.status_code == 200, r.status_code)
    bfhs_body = r.json()
    bfhs_keys = [p["key"] for p in bfhs_body["portals"]]
    check(
        "school 3 sees its own scope, no platform portal",
        bfhs_body["scope_school_id"] == 3 and "platform" not in bfhs_keys,
        (bfhs_body["scope_school_id"], bfhs_keys),
    )
    check(
        "school 3 sees ONLY its own login",
        bfhs_body["total_users"] == 1
        and all(
            u["school_id"] == 3 for p in bfhs_body["portals"] for u in p["users"]
        ),
        bfhs_body["total_users"],
    )
    check(
        "school 1 logins never leak into school 3",
        "admin" not in {u["username"] for p in bfhs_body["portals"] for u in p["users"]},
    )

    r = get(superadmin)
    check("the platform superadmin -> 200", r.status_code == 200, r.status_code)
    plat_body = r.json()
    plat_keys = [p["key"] for p in plat_body["portals"]]
    check(
        "platform superadmin sees 12 portals incl. the platform one",
        len(plat_keys) == 12 and "platform" in plat_keys,
        plat_keys,
    )
    check(
        "platform scope is every school (no school filter)",
        plat_body["scope_school_id"] is None,
        plat_body["scope_school_id"],
    )
    check(
        "platform portal lists exactly the platform superusers",
        usernames(portals_of(plat_body, "platform")) == {"superadmin"},
        sorted(usernames(portals_of(plat_body, "platform"))),
    )
    plat = portals_of(plat_body, "platform")
    check(
        "the platform portal is flagged platform_only",
        plat is not None and plat["platform_only"] is True,
    )
    check(
        "a school admin can focus one school with ?school_id=3",
        (r := get(superadmin, {"school_id": 3})).status_code == 200
        and r.json()["scope_school_id"] == 3,
        (r.status_code, r.json().get("scope_school_id")),
    )
    # A school admin must NOT be able to widen their own scope.
    r = get(admin, {"school_id": 3})
    check(
        "a school admin cannot widen the scope with ?school_id=",
        r.status_code == 200 and r.json()["scope_school_id"] == 1,
        (r.status_code, r.json().get("scope_school_id")),
    )

    # --------------------------- read-only ------------------------------- #
    print("\n=== Read-only ===")
    for table, expected in baselines.items():
        got = db_scalar(f"SELECT count(*) FROM {table}")
        check(f"{table} untouched ({expected})", got == expected, got)
    check(
        "no audit row written by a read",
        db_scalar("SELECT coalesce(max(id), 0) FROM audit_logs") == audit_floor,
        db_scalar("SELECT coalesce(max(id), 0) FROM audit_logs"),
    )

    # ------------------------------ summary ------------------------------ #
    failed = [name for name, ok, _ in results if not ok]
    print(f"\n{'=' * 60}")
    print(f"TOTAL: {len(results)}  PASS: {len(results) - len(failed)}  FAIL: {len(failed)}")
    if failed:
        print("Failed checks:")
        for name in failed:
            print("  -", name)
        sys.exit(1)
    print("All Portal directory checks passed.")


if __name__ == "__main__":
    main()
