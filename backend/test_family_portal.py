"""Family portal: everything a family / parent login may reach.

A family login (role Parent) gets the same eight areas as the student portal -
profile + children, notifications, homework, apply leave, attendance, results,
timetable and fees - scoped to THEIR children only, read-only wherever the
school staff works. Uses free leave dates so it can be re-run safely.

Run: .venv/Scripts/python.exe test_family_portal.py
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
    assert r.status_code == 200, f"login {username} failed: {r.status_code} {r.text[:160]}"
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def check(label: str, ok: bool, detail="") -> None:
    print(f"  {'ok ' if ok else 'FAIL'} - {label}" + (f" [{detail}]" if not ok else ""))
    assert ok, f"{label}: {detail}"


def get(headers: dict, path: str, **kwargs) -> "tuple[int, object]":
    r = client.get(f"{BASE}{path}", headers=headers, **kwargs)
    return r.status_code, (r.json() if r.status_code < 400 else r.text[:200])


admin = auth("admin", "admin123")
parent = auth("parent1", "parent123")
teacher = auth("teacher1", "teacher123")

temp_family_id: int | None = None
temp_user_id: int | None = None


def cleanup() -> None:
    if temp_user_id:
        client.delete(f"{BASE}/users/{temp_user_id}", headers=admin)
    if temp_family_id:
        client.delete(f"{BASE}/families/{temp_family_id}", headers=admin)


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


def main() -> None:
    global temp_family_id, temp_user_id

    # ---- who is this family -------------------------------------------------
    code, me = get(parent, "/auth/me")
    check("family logs in and /auth/me answers", code == 200, code)
    check("it holds the Parent role", me["role"]["name"] == "Parent", me["role"])

    code, children = get(parent, "/students/my-children")
    check("profile: /students/my-children -> 200", code == 200, code)
    assert isinstance(children, list) and children, "parent1 must have at least one child"
    child = children[0]
    child_id = child["id"]
    other_ids = [c["id"] for c in children[1:]]
    print(
        f"   family under test: {child['first_name']} {child['last_name']} ({child['class_name']}-{child['section_name']})"
    )

    try:
        print("\n== 1. the same eight areas a student sees ==")
        code, items = get(parent, "/notices/")
        check("Notifications /notices/", code == 200, code)
        code, items = get(parent, "/notifications/")
        check("notification bell still works", code == 200, code)

        code, hw = get(parent, "/homeworks/my-children")
        check("My Homework /homeworks/my-children", code == 200, code)

        code, report = get(parent, f"/attendance/reports/student/{child_id}")
        check("My Attendance (child report)", code == 200, code)

        code, results = get(parent, "/exams/my-results")
        check("My Results /exams/my-results", code == 200, code)

        code, entries = get(parent, f"/timetable/student/{child_id}")
        check("My Timetable (child)", code == 200, code)

        code, ledger = get(parent, f"/fee-invoices/students/{child_id}/ledger")
        check("My Fees (child ledger)", code == 200, code)

        print("\n== 2. Apply Leave works for the child ==")
        from_date, to_date = free_leave_day(child_id)
        r = client.post(
            f"{BASE}/leave-applications/",
            headers=parent,
            json={
                "student_id": child_id,
                "from_date": from_date,
                "to_date": to_date,
                "reason": "Family portal check",
            },
        )
        check("family applies leave for the child -> 201", r.status_code == 201, f"{r.status_code} {r.text[:200]}")
        app_id = r.json()["id"] if r.status_code == 201 else None
        check(
            "recorded as a parent application",
            r.status_code == 201 and r.json()["applicant_type"] == "parent",
            r.json() if r.status_code == 201 else "",
        )
        code, mine = get(parent, "/leave-applications/my")
        check("it shows up in /leave-applications/my", code == 200 and app_id in [a["id"] for a in mine], code)
        if app_id:
            r = client.post(f"{BASE}/leave-applications/{app_id}/cancel", headers=parent)
            check("and can be cancelled again -> 200", r.status_code == 200, r.status_code)

        print("\n== 3. scoping: only THEIR children ==")
        # A student nobody in this login is linked to.
        r = client.get(f"{BASE}/students/", headers=admin, params={"limit": 100})
        assert r.status_code == 200, r.text
        stranger = next(s for s in r.json() if s["id"] not in {child_id, *other_ids})
        check(
            "my-children never lists someone else's child",
            all(c["id"] != stranger["id"] for c in children),
            stranger["id"],
        )
        check(
            "another student's attendance -> 403",
            get(parent, f"/attendance/reports/student/{stranger['id']}")[0] == 403,
        )
        check("another student's timetable -> 403", get(parent, f"/timetable/student/{stranger['id']}")[0] == 403)
        check(
            "another student's fee ledger -> 403",
            get(parent, f"/fee-invoices/students/{stranger['id']}/ledger")[0] == 403,
        )
        # Homework comes back grouped per child: only their own children, and
        # only each child's own class + section.
        own_ids = {child_id, *other_ids}
        groups = hw if isinstance(hw, list) else []
        foreign = [g.get("student_id") for g in groups if g.get("student_id") not in own_ids]
        check("homework only covers their own children", not foreign, foreign[:5])
        by_id = {c["id"]: c for c in children}
        wrong = [
            item["id"]
            for g in groups
            for item in g.get("items", [])
            if g["student_id"] in by_id
            and (
                item["class_id"] != by_id[g["student_id"]]["class_id"]
                or item["section_id"] != by_id[g["student_id"]]["section_id"]
            )
        ]
        check("homework stays inside each child's class + section", not wrong, wrong[:5])

        print("\n== 4. read-only: the staff side stays closed ==")
        checks = [
            ("post a notice", client.post(f"{BASE}/notices/", headers=parent, json={"title": "mine"}).status_code),
            ("edit a notice", client.put(f"{BASE}/notices/1", headers=parent, json={"title": "mine"}).status_code),
            ("delete a notice", client.delete(f"{BASE}/notices/1", headers=parent).status_code),
            ("mark attendance", client.post(f"{BASE}/attendance/mark", headers=parent, json={}).status_code),
            ("create homework", client.post(f"{BASE}/homeworks/", headers=parent, json={}).status_code),
            (
                "open the leave review queue",
                client.get(f"{BASE}/leave-applications/pending", headers=parent).status_code,
            ),
            ("list the whole school's students", client.get(f"{BASE}/students/", headers=parent).status_code),
        ]
        for label, code in checks:
            check(f"{label} -> 403", code == 403, code)

        # The full leave list IS open to a family - but only over its own children.
        code, body = get(parent, "/leave-applications/")
        check("family can read the leave list", code == 200, code)
        outside = (
            [a["id"] for a in body if a["student_id"] not in own_ids] if isinstance(body, list) else ["not a list"]
        )
        check("and it only contains their children's applications", not outside, outside[:5])

        print("\n== 5. a family ID created by the school admin behaves the same ==")
        r = client.post(
            f"{BASE}/families",
            headers=admin,
            json={"family_name": "Portal Test Family", "primary_contact": "0300-1112223", "address": "Test road"},
        )
        check("family created", r.status_code == 201, f"{r.status_code} {r.text[:160]}")
        temp_family_id = r.json()["id"]
        r = client.post(f"{BASE}/school-accounts/family/{temp_family_id}", headers=admin, json={})
        check("family ID + password created", r.status_code == 201, f"{r.status_code} {r.text[:160]}")
        facc = r.json()
        family = auth(facc["account"]["username"], facc["password"])
        temp_user_id = client.get(f"{BASE}/auth/me", headers=family).json()["id"]

        for label, path in (
            ("profile children", "/students/my-children"),
            ("notifications", "/notices/"),
            ("homework", "/homeworks/my-children"),
            ("leave", "/leave-applications/my"),
            ("results", "/exams/my-results"),
        ):
            code, body = get(family, path)
            check(f"family login reads {label}", code == 200, f"{code} {body}")
        check("empty family has no children yet", get(family, "/students/my-children")[1] == [])
        # No children -> nothing of anyone else's may be opened either.
        check(
            "it cannot read a student it is not linked to -> 403",
            get(family, f"/timetable/student/{child_id}")[0] == 403,
        )
        check(
            "it cannot post a notice -> 403",
            client.post(f"{BASE}/notices/", headers=family, json={"title": "mine"}).status_code == 403,
        )

        print("\n== 6. staff are unaffected ==")
        check("teacher homework list still 200", get(teacher, "/homeworks/")[0] == 200)
        check("admin leave list still 200", get(admin, "/leave-applications/")[0] == 200)

        print("\nALL FAMILY PORTAL TESTS PASSED")
    finally:
        cleanup()


if __name__ == "__main__":
    main()
