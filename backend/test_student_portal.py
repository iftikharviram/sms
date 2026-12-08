"""Student portal restrictions.

A Student login may reach their own records only - profile, homework, their own
leave applications, attendance, exam results, timetable and fee information
(fees visible by default; a school may opt out in Settings) - plus the
school-wide notifications, which every role reads but only the school admin
writes. Everything else in the app answers 403.

Run: .venv/Scripts/python.exe test_student_portal.py
"""

import sys
from datetime import date, timedelta

sys.path.insert(0, ".")

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)
BASE = "/api/v1"


def auth(username: str, password: str) -> dict:
    r = client.post(f"{BASE}/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, f"login {username} failed: {r.status_code} {r.text}"
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def check(label: str, ok: bool, detail="") -> None:
    print(f"  {'ok ' if ok else 'FAIL'} - {label}" + (f" [{detail}]" if not ok else ""))
    assert ok, f"{label}: {detail}"


def status(headers: dict, path: str, **kwargs) -> int:
    return client.get(f"{BASE}{path}", headers=headers, **kwargs).status_code


def free_leave_day(student_id: int) -> tuple[str, str]:
    """One academic-year day with no pending/approved leave for this student."""
    r = client.get(f"{BASE}/leave-applications/", headers=admin, params={"limit": 500})
    assert r.status_code == 200, r.text
    blocked: set[date] = set()
    for app in r.json():
        if app["student_id"] != student_id or app["status"] not in ("pending", "approved"):
            continue
        d = date.fromisoformat(app["from_date"])
        end = date.fromisoformat(app["to_date"])
        while d <= end:
            blocked.add(d)
            d += timedelta(days=1)
    r = client.get(f"{BASE}/academic-years", headers=admin)
    assert r.status_code == 200, r.text
    ay = next((a for a in r.json() if a.get("is_current")), r.json()[0])
    d = date.fromisoformat(ay["end_date"]) - timedelta(days=10)
    while d >= date.fromisoformat(ay["start_date"]):
        if d not in blocked:
            return d.isoformat(), d.isoformat()
        d -= timedelta(days=1)
    raise AssertionError("no free leave day left in the academic year")


admin = auth("admin", "admin123")
student = auth("student1", "student123")
parent = auth("parent1", "parent123")

# --- who is the student, and who else is in the school ---------------------
r = client.get(f"{BASE}/students/me", headers=student)
assert r.status_code == 200, r.text
me = r.json()
my_id = me["id"]
print(f"student under test: {me['first_name']} {me['last_name']} (id {my_id})")

r = client.get(f"{BASE}/students/", headers=admin, params={"limit": 200})
assert r.status_code == 200, r.text
others = [s["id"] for s in r.json() if s["id"] != my_id]
assert others, "need a second student in this school to prove scoping"
other_id = others[0]
print(f"other student in the same school: id {other_id}")

print("\n== 1. allowed: their own records ==")
check("own profile /students/me", status(student, "/students/me") == 200)
check(
    "own attendance report",
    status(student, f"/attendance/reports/student/{my_id}") in (200, 404),
    status(student, f"/attendance/reports/student/{my_id}"),
)
check("own exam results /exams/my-results", status(student, "/exams/my-results") == 200)
check("own timetable", status(student, f"/timetable/student/{my_id}") == 200)
check("own homework /homeworks/my", status(student, "/homeworks/my") == 200)
check("own homework calendar", status(student, "/homeworks/calendar") == 200)
check("own leave /leave-applications/my", status(student, "/leave-applications/my") == 200)
check("school-wide notifications /notices/", status(student, "/notices/") == 200)
check("school portal setting is readable", status(student, "/school-settings/student-portal") == 200)

r = client.get(f"{BASE}/attendance/", headers=student, params={"limit": 200})
check("own attendance list", r.status_code == 200, r.status_code)
leaked = [d["student_id"] for rec in r.json() for d in rec.get("details", []) if d["student_id"] != my_id]
check("attendance list never exposes another student", not leaked, leaked[:5])

r = client.get(f"{BASE}/homeworks/my", headers=student)
hw_items = r.json()
wrong_section = [i["id"] for i in hw_items if i["section_id"] != me["section_id"]]
check("homework list stays in the student's own section", not wrong_section, wrong_section[:5])
print(f"   student sees {len(hw_items)} homework item(s)")

print("\n== 2. blocked: staff/parent modules ==")
blocked = [
    ("dashboard", "/dashboard/"),
    ("homework list", "/homeworks/"),
    ("homework stats", "/homeworks/stats"),
    ("homework assigned", "/homeworks/assigned"),
    ("homework my-children", "/homeworks/my-children"),
    ("leave list", "/leave-applications/"),
    ("leave pending", "/leave-applications/pending"),
    ("notifications", "/notifications/"),
    ("notifications unread", "/notifications/unread-count"),
    ("fee invoice list", "/fee-invoices/"),
]
for label, path in blocked:
    code = status(student, path)
    check(f"student {label} -> 403", code == 403, code)

# Homework detail/submit are open to students, but only for real homework in
# their own class - an unknown id is a 404, not a 403.
check("student homework detail of unknown id -> 404", status(student, "/homeworks/999999") == 404)
r = client.post(f"{BASE}/homeworks/999999/submit", headers=student, files={})
check("student homework submit of unknown id -> 404", r.status_code == 404, r.status_code)

# A student may apply for THEIR OWN leave, but never for someone else's.
r = client.post(
    f"{BASE}/leave-applications/",
    headers=student,
    json={"student_id": other_id, "from_date": "2030-01-01", "to_date": "2030-01-02", "reason": "not mine"},
)
check("student applying for another student -> 403", r.status_code == 403, r.status_code)

from_date, to_date = free_leave_day(my_id)
r = client.post(
    f"{BASE}/leave-applications/",
    headers=student,
    json={"student_id": my_id, "from_date": from_date, "to_date": to_date, "reason": "Student self-service check"},
)
check("student applies for own leave -> 201", r.status_code == 201, f"{r.status_code} {r.text[:160]}")
own_app = r.json() if r.status_code == 201 else None
if own_app:
    check(
        "application is recorded as the student's own",
        own_app["applicant_type"] == "student" and own_app["status"] == "pending",
        own_app,
    )
    check(
        "it shows up in /leave-applications/my",
        own_app["id"] in [a["id"] for a in client.get(f"{BASE}/leave-applications/my", headers=student).json()],
        own_app["id"],
    )
    # Student cannot review it, and only the owner may cancel it.
    r = client.put(f"{BASE}/leave-applications/{own_app['id']}/approve", headers=student, json={"remarks": "self"})
    check("student cannot approve their own leave", r.status_code == 403, r.status_code)
    r = client.post(f"{BASE}/leave-applications/{own_app['id']}/cancel", headers=student)
    check("student cancels their own leave -> 200", r.status_code == 200, r.status_code)

r = client.delete(f"{BASE}/homeworks/999999", headers=student)
check("student homework delete -> 403", r.status_code == 403, r.status_code)

# Notifications are read-only for a student: they can list them, never post.
r = client.post(f"{BASE}/notices/", headers=student, json={"title": "mine", "message": "x"})
check("student cannot post a notice -> 403", r.status_code == 403, r.status_code)
r = client.put(f"{BASE}/notices/1", headers=student, json={"title": "mine"})
check("student cannot edit a notice -> 403", r.status_code == 403, r.status_code)

print("\n== 3. a student is not a parent: /students/my-children ==")
r = client.get(f"{BASE}/students/my-children", headers=student)
check("student my-children -> 403", r.status_code == 403, r.status_code)
r = client.get(f"{BASE}/students/my-children", headers=parent)
check("parent my-children still 200", r.status_code == 200 and len(r.json()) >= 1, r.status_code)

print("\n== 4. scoping: another student's records are closed ==")
check(
    "other student's attendance -> 403",
    status(student, f"/attendance/reports/student/{other_id}") == 403,
    status(student, f"/attendance/reports/student/{other_id}"),
)
check("other student's timetable -> 403", status(student, f"/timetable/student/{other_id}") == 403)

print("\n== 5. every student sees their own fees (on by default) ==")
r = client.get(f"{BASE}/school-settings/student-portal", headers=student)
assert r.status_code == 200, r.text
check("flag is ON by default", r.json()["show_fees_to_students"] is True, r.json())

r = client.get(f"{BASE}/fee-invoices/students/{my_id}/ledger", headers=student)
check("student ledger -> 200", r.status_code == 200, r.status_code)
r = client.get(f"{BASE}/fee-invoices/students/{my_id}/fee-slip", headers=student)
check("student fee slip -> 200", r.status_code == 200, r.status_code)
r = client.get(f"{BASE}/fee-invoices/students/{my_id}/ledger", headers=parent)
check("parent ledger -> 200", r.status_code == 200, r.status_code)

r = client.get(f"{BASE}/fee-invoices/students/{other_id}/ledger", headers=student)
check("cannot read another student's ledger", r.status_code == 403, r.status_code)

r = client.patch(f"{BASE}/school-settings/student-portal", headers=student, json={"show_fees_to_students": False})
check("student cannot flip the switch", r.status_code == 403, r.status_code)

# A school may still opt out - then only the student side goes dark.
r = client.patch(f"{BASE}/school-settings/student-portal", headers=admin, json={"show_fees_to_students": False})
check("school admin can opt out", r.status_code == 200 and r.json()["show_fees_to_students"] is False, r.text)

r = client.get(f"{BASE}/fee-invoices/students/{my_id}/ledger", headers=student)
check("student ledger -> 403 while opted out", r.status_code == 403, r.status_code)
r = client.get(f"{BASE}/fee-invoices/students/{my_id}/fee-slip", headers=student)
check("student fee slip -> 403 while opted out", r.status_code == 403, r.status_code)
r = client.get(f"{BASE}/fee-invoices/students/{my_id}/ledger", headers=parent)
check("parent ledger unaffected by the opt-out", r.status_code == 200, r.status_code)

# --- restore the default so no other suite sees an opted-out school ---------
r = client.patch(f"{BASE}/school-settings/student-portal", headers=admin, json={"show_fees_to_students": True})
assert r.status_code == 200 and r.json()["show_fees_to_students"] is True, r.text
r = client.get(f"{BASE}/fee-invoices/students/{my_id}/ledger", headers=student)
check("ledger back to 200 after restore", r.status_code == 200, r.status_code)

print("\n== 6. everyone else keeps working ==")
check("teacher homework list", status(auth("teacher1", "teacher123"), "/homeworks/") == 200)
check("teacher dashboard", status(admin, "/dashboard/") == 200)
check("parent notifications", status(parent, "/notifications/") == 200)
check("parent leave my", status(parent, "/leave-applications/my") == 200)
check("parent homework my-children", status(parent, "/homeworks/my-children") == 200)

print("\nALL STUDENT PORTAL TESTS PASSED")
