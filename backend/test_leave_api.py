"""End-to-end test for the leave applications flow.

Covers: parent applies -> overlapping rejected -> student applies for their own
leave (but not for anyone else, and never sees the school-wide list) ->
teacher queue scoping -> approve marks attendance as LEAVE -> reject requires
remarks and does not touch attendance -> notifications -> cancel rules. Uses
free date ranges so it can be re-run safely.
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

# The exact reasons this suite applies with - used to prune the rows earlier
# runs left behind (nothing else in the project files leave with these).
RESIDUE_REASONS = (
    "Scheduled medical checkup at hospital",
    "Student self-service: feeling unwell",
    "Family function",
)


def login(username: str, password: str) -> dict:
    r = client.post(f"{BASE}/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, f"login {username} failed: {r.status_code} {r.text}"
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


admin = login("admin", "admin123")
teacher1 = login("teacher1", "teacher123")  # assigned Class 6 & 7
teacher4 = login("teacher4", "teacher123")  # assigned Class 8 & 10 only
student1 = login("student1", "student123")
parent1 = login("parent1", "parent123")


def my_first_child(headers: dict) -> dict:
    r = client.get(f"{BASE}/students/my-children", headers=headers)
    assert r.status_code == 200, r.text
    children = r.json()
    assert children, "no children linked to this account"
    return children[0]


def current_academic_year() -> dict:
    r = client.get(f"{BASE}/academic-years", headers=admin)
    assert r.status_code == 200, r.text
    return next((a for a in r.json() if a.get("is_current")), r.json()[0])


def blocked_dates(student_id: int) -> set[date]:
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
    return blocked


def free_range(student_id: int, days: int = 3) -> tuple[date, date]:
    """Return a contiguous block of free days inside the academic year.

    Walks back from near the end of the year as far as the year itself
    allows: earlier versions searched a fixed 60-day window, which this
    suite's own approved blocks eventually filled to the brim (the suite
    resolves every application but never deletes it). The residue is pruned
    at startup; the wider walk covers leftover rows from other sources too.
    """
    ay = current_academic_year()
    ay_start = date.fromisoformat(ay["start_date"])
    anchor = date.fromisoformat(ay["end_date"]) - timedelta(days=10)
    blocked = blocked_dates(student_id)
    offsets = max(1, (anchor - ay_start).days - days + 1)
    for offset in range(0, offsets):
        start = anchor - timedelta(days=offset)
        span = [start + timedelta(days=i) for i in range(days)]
        if not any(d in blocked for d in span):
            return start, span[-1]
    raise AssertionError("no free date range found for student")


def prune_residue() -> None:
    """Delete the leave rows every earlier run of this suite left standing.

    Each run approves a 3-day block near the end of the academic year and
    keeps it (that approved row is asserted against through section 13).
    Over enough runs those blocks chained into one solid wall across the
    search window and `free_range` had nowhere left to go. Exact-reason
    matching keeps any real school leave untouched.

    Approving also stamps attendance as `leave` with `Approved leave #<id>`.
    Those marks outlive the leave row, and the search walks back into the
    same dates every run (section 8 then asserts the day reads `present`),
    so marks whose leave no longer exists are restored alongside.
    """
    marks = ", ".join(f"'{reason}'" for reason in RESIDUE_REASONS)
    with engine.begin() as conn:
        conn.execute(text(f"DELETE FROM leave_applications WHERE reason IN ({marks})"))
        conn.execute(
            text(
                "UPDATE attendance_details SET status = 'present', remarks = NULL "
                "WHERE status = 'leave' "
                "AND remarks ~ '^Approved leave #[0-9]+$' "
                "AND NOT EXISTS ("
                "SELECT 1 FROM leave_applications la "
                "WHERE la.id = substring(attendance_details.remarks from '#([0-9]+)')::int"
                ")"
            )
        )


def apply(headers: dict, student_id: int, from_date: date, to_date: date, reason: str) -> dict:
    r = client.post(
        f"{BASE}/leave-applications/",
        headers=headers,
        json={
            "student_id": student_id,
            "from_date": from_date.isoformat(),
            "to_date": to_date.isoformat(),
            "reason": reason,
        },
    )
    assert r.status_code == 201, f"apply failed: {r.status_code} {r.text}"
    return r.json()


def marks_row(section_id: int, day: date, student_id: int) -> dict:
    r = client.get(
        f"{BASE}/attendance/section/{section_id}/marks",
        params={"date": day.isoformat()},
        headers=teacher1,
    )
    assert r.status_code == 200, r.text
    return next(row for row in r.json()["rows"] if row["student_id"] == student_id)


def student_report(student_id: int) -> dict:
    r = client.get(f"{BASE}/attendance/reports/student/{student_id}", headers=teacher1)
    assert r.status_code == 200, r.text
    return r.json()


def main():
    prune_residue()
    child = my_first_child(parent1)
    print(
        f"== parent's child: {child['first_name']} {child['last_name']} / {child['class_name']}-{child['section_name']}"
    )
    assert child["class_name"] == "Class 6", "parent1 should be linked to a Class 6 student"

    ay = current_academic_year()
    print(f"== current academic year: {ay['name']} ({ay['start_date']} to {ay['end_date']})")

    # ---- 1. parent applies for a leave -> pending ----
    from1, to1 = free_range(child["id"])
    print(f"== parent applies leave {from1} -> {to1}")
    app_parent = apply(parent1, child["id"], from1, to1, "Scheduled medical checkup at hospital")
    assert app_parent["status"] == "pending" and app_parent["applicant_type"] == "parent"
    print("created:", app_parent["id"], "status:", app_parent["status"], "applicant:", app_parent["applicant_type"])

    # ---- 2. duplicate/overlapping application -> 409 ----
    r = client.post(
        f"{BASE}/leave-applications/",
        headers=parent1,
        json={"student_id": child["id"], "from_date": from1.isoformat(), "to_date": to1.isoformat(), "reason": "again"},
    )
    assert r.status_code == 409, r.text
    print("ok, overlapping application rejected with 409")

    # ---- 3. a student applies for their OWN leave; other doors stay shut ----
    from3, to3 = free_range(child["id"], days=1)
    r = client.post(
        f"{BASE}/leave-applications/",
        headers=student1,
        json={
            "student_id": child["id"],
            "from_date": from3.isoformat(),
            "to_date": to3.isoformat(),
            "reason": "Student self-service: feeling unwell",
        },
    )
    assert r.status_code == 201, r.text
    app_self = r.json()
    assert app_self["applicant_type"] == "student" and app_self["status"] == "pending", app_self
    print("ok, student applied for own leave:", app_self["id"], app_self["applicant_type"])

    # ...but not for another student's leave.
    r = client.post(
        f"{BASE}/leave-applications/",
        headers=student1,
        json={
            "student_id": 2,
            "from_date": from3.isoformat(),
            "to_date": to3.isoformat(),
            "reason": "not mine",
        },
    )
    assert r.status_code == 403, r.text
    print("ok, student gets 403 applying for another student")

    # The school-wide list and the review queue stay out of reach.
    r = client.get(f"{BASE}/leave-applications/", headers=student1)
    assert r.status_code == 403 and "my" in r.json()["detail"], r.text
    r = client.get(f"{BASE}/leave-applications/pending", headers=student1)
    assert r.status_code == 403, r.text
    print("ok, student is pointed at /my and barred from the review queue")

    # Reading own applications works and only ever contains their own rows.
    r = client.get(f"{BASE}/leave-applications/my", headers=student1)
    assert r.status_code == 200, r.text
    mine = r.json()
    assert app_self["id"] in {a["id"] for a in mine}, "own application missing from /my"
    assert all(a["student_id"] == child["id"] for a in mine), "another student's leave leaked into /my"
    print("ok, /my lists only the student's own applications")

    # ---- 4. parent applies for a second, non-overlapping leave -> pending ----
    from2, to2 = free_range(child["id"], days=1)
    app_student = apply(parent1, child["id"], from2, to2, "Family function")
    assert app_student["applicant_type"] == "parent"
    print("second application:", app_student["id"], app_student["status"])

    # ---- 5. teacher1 (Class 6) sees pending; teacher4 (Class 8/10) does not ----
    r = client.get(f"{BASE}/leave-applications/pending", headers=teacher1)
    pending_ids = {a["id"] for a in r.json()}
    assert (
        app_parent["id"] in pending_ids and app_student["id"] in pending_ids
    ), f"teacher1 missing pending apps: {pending_ids}"
    r4 = client.get(f"{BASE}/leave-applications/pending", headers=teacher4)
    ids4 = {a["id"] for a in r4.json()}
    assert app_parent["id"] not in ids4 and app_student["id"] not in ids4, f"teacher4 wrong scope: {ids4}"
    print("ok, pending queue scoped correctly per teacher section")

    # ---- 6. teacher4 cannot approve Class 6 leave (403) ----
    r = client.put(f"{BASE}/leave-applications/{app_parent['id']}/approve", headers=teacher4, json={"remarks": "nice"})
    assert r.status_code == 403, r.text
    print("ok, out-of-section teacher gets 403")

    # ---- 7. reject without remarks -> 400 ----
    r = client.put(f"{BASE}/leave-applications/{app_student['id']}/reject", headers=teacher1, json={"remarks": ""})
    assert r.status_code == 400, r.text
    print("ok, rejection without remarks gets 400")

    # ---- 8. reject student's leave -> rejected, attendance untouched ----
    r = client.put(
        f"{BASE}/leave-applications/{app_student['id']}/reject",
        headers=teacher1,
        json={"remarks": "Not covered by school leave policy"},
    )
    assert r.status_code == 200 and r.json()["status"] == "rejected", r.text
    assert r.json()["review_remarks"] == "Not covered by school leave policy"
    print("ok, student leave rejected")

    row = marks_row(child["id"], from2, child["id"])
    assert row["status"] == "present", f"rejection must not touch attendance, got {row['status']}"
    assert row["approved_leave"] is False
    print("ok: rejected leave did not mark attendance leave")

    # ---- 9. approve parent's leave -> attendance marked LEAVE ----
    r = client.put(
        f"{BASE}/leave-applications/{app_parent['id']}/approve",
        headers=teacher1,
        json={"remarks": "Approved, get well soon"},
    )
    assert r.status_code == 200, r.text
    approved = r.json()
    assert approved["status"] == "approved" and approved["reviewer_name"], approved
    print("ok: approved by:", approved["reviewer_name"])

    r = client.get(f"{BASE}/school-days", headers=admin)
    assert r.status_code == 200, r.text
    working_names = {d["day_name"] for d in r.json() if d["is_working"]}

    day = from1
    marked = []
    while day <= to1:
        row = marks_row(child["id"], day, child["id"])
        if day.strftime("%A") not in working_names:
            assert row["status"] != "leave", f"{day}: leave must not apply to a non-working day"
        else:
            assert row["status"] == "leave", f"{day}: expected leave, got {row['status']}"
            assert row["approved_leave"] is True
            assert row["remarks"] and "Approved leave" in row["remarks"]
            marked.append(str(day))
        day += timedelta(days=1)
    print("ok: attendance marked as LEAVE for:", ", ".join(marked))

    report = student_report(child["id"])
    expected = sum(
        1 for i in range(0, (to1 - from1).days + 1) if (from1 + timedelta(days=i)).strftime("%A") in working_names
    )
    assert report["leave"] >= expected, f"report leave={report['leave']}, expected >= {expected}"
    print(f"ok: student report shows leave={report['leave']} (total={report['total_days']})")

    # ---- 10. parent gets approval notification ----
    r = client.get(f"{BASE}/notifications/", headers=parent1)
    titles = [n["title"] for n in r.json()["items"]]
    assert any("leave approved" in t.lower() for t in titles), titles
    print("ok: parent got leave-approved notification")

    # ---- 11. cancel after approval/rejection -> 400 ----
    for app_id in (app_parent["id"], app_student["id"]):
        r = client.post(f"{BASE}/leave-applications/{app_id}/cancel", headers=parent1)
        assert r.status_code == 400, r.text
    print("ok: only pending applications can be cancelled")

    # ---- 12. student cannot review (403) ----
    r = client.put(f"{BASE}/leave-applications/{app_parent['id']}/approve", headers=student1, json={"remarks": "self"})
    assert r.status_code == 403, r.text
    print("ok: student cannot review leaves")

    # ---- 13. history list with status filter ----
    r = client.get(f"{BASE}/leave-applications/", headers=teacher1, params={"status": "approved"})
    assert any(a["id"] == app_parent["id"] for a in r.json()), r.text
    print("ok: history filter returns approved applications")

    # ---- 14. student cancels their own pending application (cleanup) ----
    r = client.post(f"{BASE}/leave-applications/{app_self['id']}/cancel", headers=student1)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "cancelled", r.text
    print("ok: student cancelled their own application")

    print("\nALL LEAVE API TESTS PASSED")


if __name__ == "__main__":
    main()
