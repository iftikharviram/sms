"""End-to-end: a school admin creates IDs + passwords for his OWN school's
students, families, teachers and employees, then resets / deactivates /
activates them - and a family login sees ALL of its children.

IDs are derived from the person's code, exactly like the requirement says:
    admission number 2026-XXX-1001 -> 2026xxx1001
    family code       FAM-1-1001    -> fam11001
    employee code     TCH001        -> tch001

Self-cleaning: schools, users and rows created here are removed at the end.
"""

import re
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
    "name": "Accounts Flow School",
    "code": f"ACS{SUFFIX}",
    "admin_username": f"acs.admin{SUFFIX}",
    "admin_password": "SchoolPass1",
}
SCHOOL_B = {
    "name": "Accounts Other School",
    "code": f"AOS{SUFFIX}",
    "admin_username": f"aos.admin{SUFFIX}",
    "admin_password": "SchoolPass2",
}

created_school_ids = []


def login(username, password):
    return requests.post(f"{BASE}/auth/login", json={"username": username, "password": password}, timeout=15)


def auth(username, password):
    r = login(username, password)
    if r.status_code != 200:
        return None, {}
    return r, {"Authorization": f"Bearer {r.json()['access_token']}"}


def derive(code):
    """The rule the UI shows: drop everything that is not a letter/digit, lowercase."""
    base = re.sub(r"[^A-Za-z0-9]+", "", code).lower()
    return base if len(base) >= 3 else (base + "000000")[:3]


# --- 0. two schools, each with its own school-admin login ---------------------
r = login("superadmin", "SuperAdmin@123")
check("login as platform superadmin", r.status_code == 200, r.status_code)
HS = {"Authorization": f"Bearer {r.json()['access_token']}"}

for school in (SCHOOL_A, SCHOOL_B):
    r = requests.post(f"{BASE}/schools/", json=school, headers=HS, timeout=15)
    check(f"create school {school['code']} with admin login", r.status_code == 201, f"{r.status_code} {r.text[:160]}")
    if r.status_code == 201:
        created_school_ids.append(r.json()["id"])

if not created_school_ids:
    print("cannot continue without schools")
    raise SystemExit(1)

school_a, school_b = created_school_ids[0], created_school_ids[-1]

r, HA = auth(SCHOOL_A["admin_username"], SCHOOL_A["admin_password"])
check("school A admin logs in", r is not None, r.status_code if r else "login failed")
r, HB = auth(SCHOOL_B["admin_username"], SCHOOL_B["admin_password"])
check("school B admin logs in", r is not None, r.status_code if r else "login failed")

# --- 1. school A's own people --------------------------------------------------
student1 = requests.post(
    f"{BASE}/students/",
    json={"first_name": "AccountsKid", "last_name": f"One{SUFFIX}"},
    headers=HA,
    timeout=15,
)
check("school A admin creates a student", student1.status_code == 201, f"{student1.status_code} {student1.text[:160]}")
student1 = student1.json() if student1.status_code == 201 else None

family = requests.post(
    f"{BASE}/families/",
    json={"family_name": f"Accounts Family {SUFFIX}", "primary_contact": "0300-0000000"},
    headers=HA,
    timeout=15,
)
check("school A admin creates a family", family.status_code == 201, f"{family.status_code} {family.text[:160]}")
family = family.json() if family.status_code == 201 else None

employee = requests.post(
    f"{BASE}/employee/",
    json={"employee_id": f"E{SUFFIX}", "first_name": "Accounts", "last_name": f"Staff{SUFFIX}"},
    headers=HA,
    timeout=15,
)
check(
    "school A admin creates an employee", employee.status_code == 201, f"{employee.status_code} {employee.text[:160]}"
)
employee = employee.json() if employee.status_code == 201 else None

if not (student1 and family and employee):
    print("cannot continue without the school's people")
    raise SystemExit(1)

# --- 2. listing shows derived IDs ---------------------------------------------
r = requests.get(f"{BASE}/school-accounts/", params={"entity_type": "student"}, headers=HA, timeout=15)
check("admin lists student accounts", r.status_code == 200, r.status_code)
students_list = r.json()["accounts"] if r.status_code == 200 else []
mine = next((a for a in students_list if a["entity_id"] == student1["id"]), None)
check("the new student shows up WITHOUT an ID", mine is not None and not mine["has_account"], mine)
check(
    "suggested ID is derived from the admission number",
    mine is not None
    and mine["suggested_username"] == derive(student1["student_id"])
    and mine["suggested_username"] not in ("", None),
    f"{student1['student_id']} -> {mine['suggested_username'] if mine else None}",
)

r = requests.get(f"{BASE}/school-accounts/", params={"entity_type": "family"}, headers=HA, timeout=15)
check("admin lists family accounts", r.status_code == 200, r.status_code)
fam_row = next((a for a in r.json()["accounts"] if a["entity_id"] == family["id"]), None)
check("the new family shows up WITHOUT an ID", fam_row is not None and not fam_row["has_account"], fam_row)

r = requests.get(f"{BASE}/school-accounts/", params={"entity_type": "teacher"}, headers=HA, timeout=15)
check("admin lists teacher/employee accounts", r.status_code == 200, r.status_code)
staff_rows = r.json()["accounts"] if r.status_code == 200 else []
check(
    "employees are managed under Teachers & Employees",
    any(a["entity_id"] == employee["id"] for a in staff_rows),
    [a["code"] for a in staff_rows][:5],
)

# --- 3. student account -------------------------------------------------------
r = requests.post(f"{BASE}/school-accounts/student/{student1['id']}", json={}, headers=HA, timeout=15)
check("create student ID + password", r.status_code == 201, f"{r.status_code} {r.text[:200]}")
sacc = r.json() if r.status_code == 201 else None
if sacc:
    check(
        "student ID equals the admission number-derived ID",
        sacc["account"]["username"] == derive(student1["student_id"])
        or sacc["account"]["username"].startswith(derive(student1["student_id"])),
        sacc["account"]["username"],
    )
    check("a password is returned exactly once", len(sacc["password"]) >= 6, sacc["password"])

    r, HS_STUDENT = auth(sacc["account"]["username"], sacc["password"])
    check("student can log in with the new ID", r is not None, r.status_code if r else "login failed")
    if r is not None:
        me = requests.get(f"{BASE}/auth/me", headers=HS_STUDENT, timeout=15).json()
        check("student login has the Student role", (me.get("role") or {}).get("name") == "Student", me.get("role"))
        check(
            "student sees his own profile",
            requests.get(f"{BASE}/students/me", headers=HS_STUDENT, timeout=15).status_code == 200,
        )

r = requests.post(f"{BASE}/school-accounts/student/{student1['id']}", json={}, headers=HA, timeout=15)
check("cannot create a second ID for the same student", r.status_code == 400, r.status_code)

# --- 4. family account sees ALL children ---------------------------------------
kid_a = requests.post(
    f"{BASE}/students/",
    json={"first_name": "AccountsKid", "last_name": f"KidA{SUFFIX}", "family_id": family["id"]},
    headers=HA,
    timeout=15,
)
kid_b = requests.post(
    f"{BASE}/students/",
    json={"first_name": "AccountsKid", "last_name": f"KidB{SUFFIX}", "family_id": family["id"]},
    headers=HA,
    timeout=15,
)
check(
    "two children are linked to the family",
    kid_a.status_code == 201 and kid_b.status_code == 201,
    f"{kid_a.status_code}/{kid_b.status_code}",
)
kid_a = kid_a.json() if kid_a.status_code == 201 else None
kid_b = kid_b.json() if kid_b.status_code == 201 else None

r = requests.post(f"{BASE}/school-accounts/family/{family['id']}", json={}, headers=HA, timeout=15)
check("create family ID + password", r.status_code == 201, f"{r.status_code} {r.text[:200]}")
facc = r.json() if r.status_code == 201 else None
if facc:
    check(
        "family ID is derived from the family code",
        facc["account"]["username"].startswith(derive(family["family_code"])),
        f"{family['family_code']} -> {facc['account']['username']}",
    )
    check(
        "family row reports its children count",
        facc["account"]["children_count"] >= 2,
        facc["account"]["children_count"],
    )

    r, HS_FAMILY = auth(facc["account"]["username"], facc["password"])
    check("parent logs in with the FAMILY id + password", r is not None, r.status_code if r else "login failed")
    if r is not None:
        me = requests.get(f"{BASE}/auth/me", headers=HS_FAMILY, timeout=15).json()
        check("family login has the Parent role", (me.get("role") or {}).get("name") == "Parent", me.get("role"))

        r = requests.get(f"{BASE}/students/my-children", headers=HS_FAMILY, timeout=15)
        check("family sees ALL children", r.status_code == 200, r.status_code)
        if r.status_code == 200:
            ids = {c["id"] for c in r.json()}
            check("child A is visible to the family", kid_a is not None and kid_a["id"] in ids, sorted(ids))
            check("child B is visible to the family", kid_b is not None and kid_b["id"] in ids, sorted(ids))

        check(
            "family can open homework for the children",
            requests.get(f"{BASE}/homeworks/my-children", headers=HS_FAMILY, timeout=15).status_code == 200,
        )
        check(
            "family can open its leave applications",
            requests.get(f"{BASE}/leave-applications/my", headers=HS_FAMILY, timeout=15).status_code == 200,
        )

        # self-service password change
        r = requests.post(
            f"{BASE}/auth/change-password",
            json={"old_password": facc["password"], "new_password": f"FamNew{SUFFIX}"},
            headers=HS_FAMILY,
            timeout=15,
        )
        check("family changes its own password", r.status_code == 200, f"{r.status_code} {r.text[:120]}")
        r, _ = auth(facc["account"]["username"], f"FamNew{SUFFIX}")
        check("family logs in with the self-changed password", r is not None, r.status_code if r else "login failed")

# --- 5. teacher/employee account: reset ID, reset password, deactivate ---------
r = requests.post(
    f"{BASE}/school-accounts/teacher/{employee['id']}",
    json={"username": f"emp{SUFFIX}", "password": f"EmpPass{SUFFIX}"},
    headers=HA,
    timeout=15,
)
check("create employee ID + password", r.status_code == 201, f"{r.status_code} {r.text[:200]}")
eacc = r.json() if r.status_code == 201 else None
if eacc:
    r, HS_STAFF = auth("emp" + SUFFIX, f"EmpPass{SUFFIX}")
    check("employee logs in", r is not None, r.status_code if r else "login failed")
    if r is not None:
        me = requests.get(f"{BASE}/auth/me", headers=HS_STAFF, timeout=15).json()
        check("employee login has the Teacher role", (me.get("role") or {}).get("name") == "Teacher", me.get("role"))

    # deactivate -> login blocked; activate -> login back
    r = requests.patch(
        f"{BASE}/school-accounts/teacher/{employee['id']}",
        json={"is_active": False},
        headers=HA,
        timeout=15,
    )
    check("deactivate the employee account", r.status_code == 200 and r.json()["is_active"] is False, r.status_code)
    r = login("emp" + SUFFIX, f"EmpPass{SUFFIX}")
    check("deactivated ID cannot log in", r.status_code in (400, 401, 403), f"{r.status_code} {r.json().get('detail')}")
    r = requests.patch(
        f"{BASE}/school-accounts/teacher/{employee['id']}",
        json={"is_active": True},
        headers=HA,
        timeout=15,
    )
    check("activate the employee account again", r.status_code == 200 and r.json()["is_active"] is True, r.status_code)
    r, _ = auth("emp" + SUFFIX, f"EmpPass{SUFFIX}")
    check("activated ID logs in again", r is not None, r.status_code if r else "login failed")

    # reset password
    r = requests.patch(
        f"{BASE}/school-accounts/teacher/{employee['id']}",
        json={"password": f"NewEmp{SUFFIX}"},
        headers=HA,
        timeout=15,
    )
    check("reset the employee password", r.status_code == 200, r.status_code)
    r, _ = auth("emp" + SUFFIX, f"EmpPass{SUFFIX}")
    check("old password no longer works", r is None, r.status_code if r else "rejected")
    r, _ = auth("emp" + SUFFIX, f"NewEmp{SUFFIX}")
    check("new password works", r is not None, r.status_code if r else "login failed")

    # reset ID (derived from the employee code)
    r = requests.patch(
        f"{BASE}/school-accounts/teacher/{employee['id']}",
        json={"username": f"staff{SUFFIX}"},
        headers=HA,
        timeout=15,
    )
    check("reset the employee ID", r.status_code == 200, r.status_code)
    r, _ = auth("emp" + SUFFIX, f"NewEmp{SUFFIX}")
    check("old ID no longer works", r is None, r.status_code if r else "rejected")
    r, HS_STAFF = auth(f"staff{SUFFIX}", f"NewEmp{SUFFIX}")
    check("new ID works", r is not None, r.status_code if r else "login failed")

# --- 6. validation -------------------------------------------------------------
if kid_b and sacc:
    r = requests.post(
        f"{BASE}/school-accounts/student/{kid_b['id']}",
        json={"username": sacc["account"]["username"]},
        headers=HA,
        timeout=15,
    )
    check("an ID already used anywhere is rejected", r.status_code == 400, f"{r.status_code} {r.json().get('detail')}")
    r = requests.post(
        f"{BASE}/school-accounts/student/{kid_b['id']}",
        json={"username": "ab"},
        headers=HA,
        timeout=15,
    )
    check("IDs shorter than 3 characters are rejected", r.status_code == 422, r.status_code)

# --- 7. only admins may manage these IDs ---------------------------------------
r, _ = auth(f"staff{SUFFIX}", f"NewEmp{SUFFIX}")
if r is not None:
    r2 = requests.get(f"{BASE}/school-accounts/", params={"entity_type": "student"}, headers=HS_STAFF, timeout=15)
    check("a teacher cannot open the accounts module", r2.status_code == 403, r2.status_code)

if sacc:
    r, HS_STU2 = auth(sacc["account"]["username"], sacc["password"])
    if r is not None:
        r2 = requests.get(f"{BASE}/school-accounts/", params={"entity_type": "student"}, headers=HS_STU2, timeout=15)
        check("a student cannot open the accounts module", r2.status_code == 403, r2.status_code)

# --- 8. school B cannot touch school A's people --------------------------------
if kid_a:
    r = requests.post(
        f"{BASE}/school-accounts/student/{kid_a['id']}",
        json={},
        headers=HB,
        timeout=15,
    )
    check("school B cannot create an ID for school A's student", r.status_code in (403, 404), r.status_code)

    r = requests.post(
        f"{BASE}/school-accounts/student/{kid_a['id']}",
        json={},
        params={"school_id": school_a},
        headers=HB,
        timeout=15,
    )
    check("school B cannot reach school A by passing school_id", r.status_code == 403, r.status_code)

r = requests.get(f"{BASE}/school-accounts/", params={"entity_type": "student"}, headers=HB, timeout=15)
if r.status_code == 200:
    school_b_ids = {a["entity_id"] for a in r.json()["accounts"]}
    check(
        "school B's list contains none of school A's students",
        not ({student1["id"]} & school_b_ids),
        sorted(school_b_ids),
    )

# --- 9. platform superadmin -----------------------------------------------------
r = requests.get(f"{BASE}/school-accounts/", params={"entity_type": "student"}, headers=HS, timeout=15)
check("superadmin must name a school", r.status_code == 400, r.status_code)
r = requests.get(
    f"{BASE}/school-accounts/",
    params={"entity_type": "student", "school_id": school_a},
    headers=HS,
    timeout=15,
)
check("superadmin can inspect a school's accounts", r.status_code == 200, r.status_code)

# --- cleanup --------------------------------------------------------------------
r = requests.get(f"{BASE}/users/", params={"limit": 500}, headers=HS, timeout=15)
doomed = [u["id"] for u in (r.json() if r.status_code == 200 else []) if u.get("school_id") in created_school_ids]
for uid in doomed:
    requests.delete(f"{BASE}/users/{uid}", headers=HS, timeout=15)
check(f"removed {len(doomed)} test users", True, doomed)

for sid in created_school_ids:
    r = requests.delete(f"{BASE}/schools/{sid}", headers=HS, timeout=15)
    check(f"cleanup: delete test school {sid}", r.status_code in (200, 404), r.status_code)

with engine.connect() as conn:
    left = conn.execute(
        text("SELECT COUNT(*) FROM users WHERE username LIKE :pat"),
        {"pat": f"%{SUFFIX}%"},
    ).scalar()
    id_list = ", ".join(str(i) for i in created_school_ids)
    schools_left = conn.execute(text(f"SELECT COUNT(*) FROM schools WHERE id IN ({id_list})")).scalar()
check("no test users remain", left == 0, left)
check("no test schools remain", schools_left == 0, schools_left)

failed = [n for n, ok, _ in results if not ok]
print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
if failed:
    print("FAILED:", *failed, sep="\n  - ")
    raise SystemExit(1)
