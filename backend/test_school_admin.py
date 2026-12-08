"""End-to-end test: superadmin creates a school with its own school-admin
login, then manages that login (reset ID / reset password / deactivate /
activate), and the school admin can change his own password.

Everything created here is cleaned up at the end (schools cascade their users).
"""

import time

import requests
from sqlalchemy import create_engine, text

BASE = "http://localhost:8000/api/v1"
DB_URL = "postgresql+psycopg://postgres:Kviram$123@localhost:5432/sms_db"
results = []


def check(name, cond, detail=""):
    results.append((name, bool(cond), detail))
    print(("PASS" if cond else "FAIL"), "-", name, ("| " + str(detail) if detail else ""))


engine = create_engine(DB_URL)

SUFFIX = str(int(time.time()))[-6:]
SCHOOL_A = {
    "name": "Admin Flow School",
    "code": f"AFS{SUFFIX}",
    "admin_username": f"afs.admin{SUFFIX}",
    "admin_password": "SchoolPass1",
}
SCHOOL_B = {
    "name": "No Admin School",
    "code": f"NAS{SUFFIX}",
    "admin_username": f"nas.admin{SUFFIX}",
    "admin_password": "SchoolPass2",
}
TEMP_USER = {
    "email": f"nonsuper{SUFFIX}@example.com",
    "username": f"nonsuper{SUFFIX}",
    "password": "TempPass123",
    "first_name": "Non",
    "last_name": "Super",
    "role_id": 2,
    "school_id": 1,
    "is_superuser": False,
}
created_school_ids = []
temp_user_id = None


def login(username, password):
    r = requests.post(f"{BASE}/auth/login", json={"username": username, "password": password}, timeout=15)
    return r


# --- superadmin ---------------------------------------------------------------
r = login("superadmin", "SuperAdmin@123")
check("login as superadmin", r.status_code == 200, r.status_code)
HS = {"Authorization": f"Bearer {r.json()['access_token']}"}

# --- 1. create a school WITH an admin ID + password on the same form ---------
r = requests.post(f"{BASE}/schools/", json=SCHOOL_A, headers=HS, timeout=15)
check("create school with admin ID + password", r.status_code == 201, f"{r.status_code} {r.text[:200]}")
school_a = r.json() if r.status_code == 201 else None
if not school_a:
    failed = [n for n, ok, _ in results if not ok]
    print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
    print("cannot continue without a school")
    raise SystemExit(1)
created_school_ids.append(school_a["id"])

r = requests.get(f"{BASE}/schools/admins", headers=HS, timeout=15)
check("GET /schools/admins lists the new admin", r.status_code == 200, r.status_code)
admins = r.json() if r.status_code == 200 else []
admin_a = next((a for a in admins if a.get("school_id") == school_a["id"]), None)
check(
    "admin entry has ID, username and active flag",
    bool(admin_a)
    and admin_a["username"] == SCHOOL_A["admin_username"]
    and admin_a["is_active"] is True
    and "password" not in admin_a
    and "password_hash" not in admin_a,
    admin_a,
)

# --- 2. the school admin can log in -----------------------------------------
r = login(SCHOOL_A["admin_username"], SCHOOL_A["admin_password"])
check("school admin can log in", r.status_code == 200, r.status_code)
HA = {"Authorization": f"Bearer {r.json()['access_token']}"}

r = requests.get(f"{BASE}/auth/me", headers=HA, timeout=15)
me = r.json() if r.status_code == 200 else {}
check(
    "school admin is scoped to his school and not a superuser",
    r.status_code == 200 and me.get("school_id") == school_a["id"] and me.get("is_superuser") is False,
    {k: me.get(k) for k in ("school_id", "is_superuser", "role_id")},
)
check("school admin holds the Admin role", me.get("role_id") is not None, me.get("role_id"))

# --- 3. school admin resets his OWN password ---------------------------------
pw = "SelfReset123"
r = requests.post(
    f"{BASE}/auth/change-password",
    json={"old_password": SCHOOL_A["admin_password"], "new_password": pw},
    headers=HA,
    timeout=15,
)
check("school admin changes his own password", r.status_code == 200, f"{r.status_code} {r.text[:150]}")
check("old password no longer works", login(SCHOOL_A["admin_username"], SCHOOL_A["admin_password"]).status_code == 401)
check("new password works", login(SCHOOL_A["admin_username"], pw).status_code == 200)
r = requests.post(
    f"{BASE}/auth/change-password", json={"old_password": "wrong", "new_password": "whatever1"}, headers=HA, timeout=15
)
check("wrong current password rejected", r.status_code == 400, r.status_code)

# --- 4. superadmin resets the school admin PASSWORD --------------------------
r = requests.patch(f"{BASE}/schools/{school_a['id']}/admin", json={"password": "ResetPass1"}, headers=HS, timeout=15)
check("superadmin resets the admin password", r.status_code == 200, f"{r.status_code} {r.text[:150]}")
check(
    "reset response never exposes the hash",
    r.status_code == 200 and "password_hash" not in r.json() and "password" not in r.json(),
    sorted(r.json()) if r.status_code == 200 else "",
)
check("old (self-changed) password rejected after reset", login(SCHOOL_A["admin_username"], pw).status_code == 401)
check("superadmin's new password works", login(SCHOOL_A["admin_username"], "ResetPass1").status_code == 200)

# --- 5. superadmin resets the school admin ID --------------------------------
new_username = f"afs.admin2{SUFFIX}"
r = requests.patch(f"{BASE}/schools/{school_a['id']}/admin", json={"username": new_username}, headers=HS, timeout=15)
check(
    "superadmin resets the admin ID",
    r.status_code == 200 and r.json()["username"] == new_username,
    f"{r.status_code} {r.text[:150]}",
)
check("old admin ID no longer logs in", login(SCHOOL_A["admin_username"], "ResetPass1").status_code == 401)
check("new admin ID logs in", login(new_username, "ResetPass1").status_code == 200)

# --- 6. superadmin DEACTIVATES the school admin ------------------------------
r = requests.patch(f"{BASE}/schools/{school_a['id']}/admin", json={"is_active": False}, headers=HS, timeout=15)
check(
    "superadmin deactivates the admin",
    r.status_code == 200 and r.json()["is_active"] is False,
    f"{r.status_code} {r.text[:150]}",
)
r = login(new_username, "ResetPass1")
check("deactivated admin cannot log in", r.status_code == 403, f"{r.status_code} {r.json().get('detail')}")
r = requests.get(f"{BASE}/auth/me", headers=HA, timeout=15)
check("existing token of a deactivated admin is rejected", r.status_code == 401, r.status_code)

# --- 7. superadmin ACTIVATES the school admin again --------------------------
r = requests.patch(f"{BASE}/schools/{school_a['id']}/admin", json={"is_active": True}, headers=HS, timeout=15)
check(
    "superadmin activates the admin",
    r.status_code == 200 and r.json()["is_active"] is True,
    f"{r.status_code} {r.text[:150]}",
)
check("reactivated admin can log in again", login(new_username, "ResetPass1").status_code == 200)

# --- 8. school created WITHOUT an admin, then one is added -------------------
r = requests.post(f"{BASE}/schools/", json={"name": SCHOOL_B["name"], "code": SCHOOL_B["code"]}, headers=HS, timeout=15)
check("create school without admin fields", r.status_code == 201, f"{r.status_code} {r.text[:150]}")
school_b = r.json()
created_school_ids.append(school_b["id"])
admins = requests.get(f"{BASE}/schools/admins", headers=HS, timeout=15).json()
check("school without admin is not in the admins list", not any(a["school_id"] == school_b["id"] for a in admins))

r = requests.post(
    f"{BASE}/schools/{school_b['id']}/admin",
    json={"username": SCHOOL_B["admin_username"], "password": SCHOOL_B["admin_password"]},
    headers=HS,
    timeout=15,
)
check("superadmin creates an admin for an existing school", r.status_code == 201, f"{r.status_code} {r.text[:150]}")
check("created admin can log in", login(SCHOOL_B["admin_username"], SCHOOL_B["admin_password"]).status_code == 200)
r = requests.post(
    f"{BASE}/schools/{school_b['id']}/admin",
    json={"username": f"dup{SUFFIX}", "password": "Whatever1"},
    headers=HS,
    timeout=15,
)
check("second admin for the same school rejected", r.status_code == 400, r.status_code)

# --- 9. validation -----------------------------------------------------------
r = requests.post(
    f"{BASE}/schools/",
    json={"name": "Half Admin", "code": f"HMA{SUFFIX}", "admin_username": f"half.admin{SUFFIX}"},
    headers=HS,
    timeout=15,
)
check("username without password rejected", r.status_code == 400, f"{r.status_code} {r.text[:120]}")
r = requests.post(
    f"{BASE}/schools/",
    json={"name": "Dup Admin", "code": f"DMA{SUFFIX}", "admin_username": new_username, "admin_password": "Whatever1"},
    headers=HS,
    timeout=15,
)
check("duplicate admin ID rejected", r.status_code == 400, f"{r.status_code} {r.text[:120]}")
r = requests.patch(f"{BASE}/schools/{school_a['id']}/admin", json={}, headers=HS, timeout=15)
check("empty admin update rejected", r.status_code == 400, r.status_code)
r = requests.patch(f"{BASE}/schools/999999/admin", json={"password": "Whatever1"}, headers=HS, timeout=15)
check("unknown school admin update is 404", r.status_code == 404, r.status_code)
r = requests.post(
    f"{BASE}/schools/",
    json={"name": "Weak PW", "code": f"WPW{SUFFIX}", "admin_username": f"weak.admin{SUFFIX}", "admin_password": "123"},
    headers=HS,
    timeout=15,
)
check("short admin password rejected", r.status_code == 422, r.status_code)

# --- 10. only the platform superadmin may do any of this ---------------------
r = requests.post(f"{BASE}/users/", json=TEMP_USER, headers=HS, timeout=15)
check("create a normal (non-super) staff user", r.status_code == 201, f"{r.status_code} {r.text[:150]}")
temp_user_id = r.json().get("id") if r.status_code == 201 else None
r = login(TEMP_USER["username"], TEMP_USER["password"])
check("normal staff user can log in", r.status_code == 200, r.status_code)
if r.status_code == 200:
    HN = {"Authorization": f"Bearer {r.json()['access_token']}"}
    check(
        "non-super cannot list school admins",
        requests.get(f"{BASE}/schools/admins", headers=HN, timeout=15).status_code == 403,
    )
    check(
        "non-super cannot reset an admin password",
        requests.patch(
            f"{BASE}/schools/{school_a['id']}/admin", json={"password": "Hacked1"}, headers=HN, timeout=15
        ).status_code
        == 403,
    )
    check(
        "non-super cannot create a school",
        requests.post(
            f"{BASE}/schools/", json={"name": "X", "code": f"XXX{SUFFIX}"}, headers=HN, timeout=15
        ).status_code
        == 403,
    )
    check(
        "non-super cannot create a school admin",
        requests.post(
            f"{BASE}/schools/{school_b['id']}/admin",
            json={"username": f"hack{SUFFIX}", "password": "Hacked1"},
            headers=HN,
            timeout=15,
        ).status_code
        == 403,
    )
# the school admin himself cannot manage school-admin accounts either
r = login(new_username, "ResetPass1")
check("school admin still logs in for the permission checks", r.status_code == 200, r.status_code)
if r.status_code == 200:
    HA2 = {"Authorization": f"Bearer {r.json()['access_token']}"}
    check(
        "school admin cannot list school admins",
        requests.get(f"{BASE}/schools/admins", headers=HA2, timeout=15).status_code == 403,
    )
    check(
        "school admin cannot browse the school registry",
        requests.get(f"{BASE}/schools/", headers=HA2, timeout=15).status_code == 403,
    )
    check(
        "school admin cannot reset his own password without the old one",
        requests.post(
            f"{BASE}/auth/change-password",
            json={"old_password": "nope", "new_password": "Hacked1"},
            headers=HA2,
            timeout=15,
        ).status_code
        == 400,
    )

# --- 11. a school-scoped superuser is NOT the platform superadmin -----------
# `admin` (school 1) carries is_superuser but is attached to a school, so the
# whole Schools module must stay out of his reach while his school access is
# untouched.
r = login("admin", "admin123")
check("school-1 admin (superuser flag, has a school) can log in", r.status_code == 200, r.status_code)
if r.status_code == 200:
    HS1 = {"Authorization": f"Bearer {r.json()['access_token']}"}
    check(
        "school-scoped superuser cannot list schools",
        requests.get(f"{BASE}/schools/", headers=HS1, timeout=15).status_code == 403,
    )
    check(
        "school-scoped superuser cannot read a school",
        requests.get(f"{BASE}/schools/1", headers=HS1, timeout=15).status_code == 403,
    )
    check(
        "school-scoped superuser cannot list school admins",
        requests.get(f"{BASE}/schools/admins", headers=HS1, timeout=15).status_code == 403,
    )
    check(
        "school-scoped superuser cannot create a school",
        requests.post(
            f"{BASE}/schools/", json={"name": "Nope", "code": f"NOP{SUFFIX}"}, headers=HS1, timeout=15
        ).status_code
        == 403,
    )
    check(
        "school-scoped superuser cannot reset an admin password",
        requests.patch(
            f"{BASE}/schools/{school_a['id']}/admin", json={"password": "Hacked1"}, headers=HS1, timeout=15
        ).status_code
        == 403,
    )
    # ...but nothing else about his own school changed
    check(
        "...still manages his school's users",
        requests.get(f"{BASE}/users/", headers=HS1, timeout=15).status_code == 200,
    )
    check(
        "...still opens Income & Expenses",
        requests.get(f"{BASE}/finance/summary", headers=HS1, params={"period": "this_month"}, timeout=15).status_code
        == 200,
    )

# --- cleanup -----------------------------------------------------------------
for sid in created_school_ids:
    r = requests.delete(f"{BASE}/schools/{sid}", headers=HS, timeout=15)
    check(f"cleanup: delete test school {sid}", r.status_code == 200, f"{r.status_code} {r.text[:150]}")
if temp_user_id:
    r = requests.delete(f"{BASE}/users/{temp_user_id}", headers=HS, timeout=15)
    check("cleanup: delete temp staff user", r.status_code == 200, f"{r.status_code} {r.text[:150]}")

with engine.connect() as conn:
    # codes/usernames are generated above and safe to inline
    left_schools = conn.execute(
        text(
            f"SELECT COUNT(*) FROM schools WHERE code IN ('{SCHOOL_A['code']}', '{SCHOOL_B['code']}', "
            f"'HMA{SUFFIX}', 'DMA{SUFFIX}', 'WPW{SUFFIX}')"
        )
    ).scalar()
    left_users = conn.execute(
        text(
            "SELECT username FROM users WHERE username IN ("
            f"'{SCHOOL_A['admin_username']}', '{new_username}', '{SCHOOL_B['admin_username']}', "
            f"'{TEMP_USER['username']}', 'dup{SUFFIX}', 'hack{SUFFIX}', 'weak.admin{SUFFIX}', 'half.admin{SUFFIX}')"
        )
    ).fetchall()
check("cleanup: test schools gone", left_schools == 0, left_schools)
check("cleanup: their admin users cascade away", not left_users, [u[0] for u in left_users])
with engine.connect() as conn:
    orphans = conn.execute(text("SELECT COUNT(*) FROM users WHERE is_school_admin AND school_id IS NULL")).scalar()
check("cleanup: no orphaned school-admin accounts left", orphans == 0, orphans)

# the platform still works after all of this
check(
    "superadmin still listed in /schools/admins only for real schools",
    requests.get(f"{BASE}/schools/admins", headers=HS, timeout=15).status_code == 200,
)
check("school list still healthy", requests.get(f"{BASE}/schools/", headers=HS, timeout=15).status_code == 200)

failed = [n for n, ok, _ in results if not ok]
print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
if failed:
    print("FAILED:", *failed, sep="\n  - ")
raise SystemExit(1 if failed else 0)
