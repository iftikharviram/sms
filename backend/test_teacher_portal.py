"""End-to-end test for the Teacher Portal.

Covers: teacher dashboard (own scope, school dashboard blocked) -> my
profile/classes + colleague-salary masking -> lesson plans (CRUD, own-only,
syllabus progress, role blocks) -> class announcements (section scoping,
fan-out notifications, author-only edits) -> student performance watchlist ->
students list/detail scoping -> award-sheet scoping -> attendance section
scoping, duplicate guard and who-marked -> salary confidentiality ->
staff-leave self-only + admin-only review. Everything created is removed in
cleanup so the suite can be re-run.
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

TITLE = "Teacher Portal Announcement"
CHAPTER = "TP Test Chapter"
SALARY_MONTH, SALARY_YEAR = 1, 2030
LEAVE_FROM, LEAVE_TO = "2030-05-05", "2030-05-06"

results: list[tuple[str, bool, object]] = []
created_attendance: list[int] = []
original_salaries: dict[int, float] = {}


def check(name: str, cond: bool, detail: object = "") -> None:
    results.append((name, bool(cond), detail))
    print(("PASS" if cond else "FAIL"), "-", name, ("| " + str(detail) if cond else ""))


def login(username: str, password: str) -> dict:
    r = client.post(f"{BASE}/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, f"login {username} failed: {r.status_code} {r.text}"
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


admin = login("admin", "admin123")
teacher1 = login("teacher1", "teacher123")  # Class 6 A/B + Class 7 A/B (sections 1-4)
teacher4 = login("teacher4", "teacher123")  # Class 8 & 10 only
student1 = login("student1", "student123")  # section 1
parent1 = login("parent1", "parent123")  # child of student1


def cleanup() -> None:
    for attendance_id in created_attendance:
        client.delete(f"{BASE}/attendance/{attendance_id}", headers=admin)
    created_attendance.clear()
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM notifications WHERE title = :t"), {"t": TITLE})
        conn.execute(text("DELETE FROM class_announcements WHERE title = :t"), {"t": TITLE})
        conn.execute(text("DELETE FROM lesson_plans WHERE chapter = :ch"), {"ch": CHAPTER})
        conn.execute(
            text("DELETE FROM employee_salaries WHERE month = :m AND year = :y"),
            {"m": SALARY_MONTH, "y": SALARY_YEAR},
        )
        conn.execute(text("DELETE FROM employee_leaves WHERE from_date = :d"), {"d": LEAVE_FROM})
        for teacher_id, salary in original_salaries.items():
            conn.execute(
                text("UPDATE teachers SET base_salary = :s WHERE id = :t"),
                {"s": salary, "t": teacher_id},
            )
    original_salaries.clear()


def current_academic_year() -> dict:
    r = client.get(f"{BASE}/academic-years", headers=admin)
    assert r.status_code == 200, r.text
    return next((a for a in r.json() if a.get("is_current")), r.json()[0])


def free_attendance_date(section_id: int) -> str:
    """First academic-year date with no attendance ledger for this section."""
    r = client.get(f"{BASE}/attendance/", headers=admin, params={"section_id": section_id, "limit": 500})
    assert r.status_code == 200, r.text
    used = {row["date"] for row in r.json()}
    ay = current_academic_year()
    day = date.fromisoformat(ay["end_date"])
    start = date.fromisoformat(ay["start_date"])
    while day >= start:
        if day.isoformat() not in used:
            return day.isoformat()
        day -= timedelta(days=1)
    raise AssertionError("no free attendance date left in the academic year")


def main() -> None:
    cleanup()  # leftovers from an interrupted earlier run
    try:
        print("\n== 1. dashboard ==")
        r = client.get(f"{BASE}/dashboard/teacher", headers=teacher1)
        check("teacher dashboard 200", r.status_code == 200, r.text[:200])
        dash = r.json() if r.status_code == 200 else {}
        for key in (
            "today_classes",
            "attendance_pending",
            "total_students",
            "homework_pending",
            "upcoming_exams",
            "notices",
            "today_timetable",
        ):
            check(f"dashboard has {key}", key in dash)
        my_classes = client.get(f"{BASE}/teachers/my-classes", headers=teacher1).json()
        check(
            "dashboard student count == my-classes count",
            dash.get("total_students") == my_classes["total_students"],
            f"{dash.get('total_students')} vs {my_classes['total_students']}",
        )
        check("teacher has 4 assigned sections", my_classes["total_sections"] == 4)
        check(
            "admin has no teacher dashboard",
            client.get(f"{BASE}/dashboard/teacher", headers=admin).status_code == 403,
        )
        check(
            "student blocked from teacher dashboard",
            client.get(f"{BASE}/dashboard/teacher", headers=student1).status_code == 403,
        )
        check(
            "parent blocked from teacher dashboard",
            client.get(f"{BASE}/dashboard/teacher", headers=parent1).status_code == 403,
        )
        check(
            "teacher cannot read the school-wide dashboard",
            client.get(f"{BASE}/dashboard/", headers=teacher1).status_code == 403,
        )
        check(
            "admin still reads the school-wide dashboard",
            client.get(f"{BASE}/dashboard/", headers=admin).status_code == 200,
        )

        print("\n== 2. my profile, classes and salary masking ==")
        r = client.get(f"{BASE}/teachers/me", headers=teacher1)
        check("teacher profile 200", r.status_code == 200, r.text[:160])
        check("own employee id", r.json().get("employee_id") == "TCH001")
        check(
            "student has no teacher profile access",
            client.get(f"{BASE}/teachers/me", headers=student1).status_code == 403,
        )
        check(
            "parent has no teacher profile access",
            client.get(f"{BASE}/teachers/my-classes", headers=parent1).status_code == 403,
        )
        section_ids = {s["section_id"] for s in my_classes["sections"]}
        check("my classes are sections 1-4", section_ids == {1, 2, 3, 4}, section_ids)
        check(
            "class strength reported",
            all(s["student_count"] >= 1 for s in my_classes["sections"]),
        )

        # Salary masking: bump two salaries, teacher sees only his own.
        for tid in (1, 2):
            r = client.get(f"{BASE}/teachers/{tid}", headers=admin)
            original_salaries[tid] = r.json()["base_salary"]
        client.patch(f"{BASE}/teachers/1", headers=admin, json={"base_salary": 55555})
        client.patch(f"{BASE}/teachers/2", headers=admin, json={"base_salary": 77777})
        rows = client.get(f"{BASE}/teachers/", headers=teacher1).json()
        by_id = {row["id"]: row["base_salary"] for row in rows}
        check("teacher sees own base salary", by_id.get(1) == 55555, by_id.get(1))
        check("teacher cannot see colleague salary", by_id.get(2) == 0, by_id.get(2))
        r = client.get(f"{BASE}/teachers/2", headers=teacher1)
        check(
            "detail route masks colleague salary",
            r.status_code == 200 and r.json()["base_salary"] == 0,
            r.json().get("base_salary") if r.status_code == 200 else r.text[:120],
        )
        rows = client.get(f"{BASE}/teachers/", headers=admin).json()
        by_id = {row["id"]: row["base_salary"] for row in rows}
        check("admin still sees both salaries", by_id.get(1) == 55555 and by_id.get(2) == 77777, by_id)

        print("\n== 3. lesson planning ==")
        r = client.get(f"{BASE}/homeworks/assigned", headers=teacher1)
        check("assigned combos 200", r.status_code == 200, r.text[:160])
        combos = r.json() if r.status_code == 200 else []
        check("teacher has assigned combos", len(combos) >= 1, len(combos))
        combo = combos[0]
        payload = {
            "class_id": combo["class_id"],
            "section_id": combo["section_id"],
            "subject_id": combo["subject_id"],
            "chapter": CHAPTER,
            "topic": "Linear equations",
            "learning_objectives": "Solve one-variable equations",
            "planned_date": "2026-03-25",
        }
        r = client.post(f"{BASE}/lesson-plans/", headers=teacher1, json=payload)
        check("teacher creates lesson plan", r.status_code == 201, r.text[:200])
        plan_id = r.json().get("id") if r.status_code == 201 else None

        plans = client.get(f"{BASE}/lesson-plans/", headers=teacher1).json()
        check("plan in own list", any(p["id"] == plan_id for p in plans))
        check(
            "list only own plans",
            all(p["teacher_id"] == 1 for p in plans),
            {p["teacher_id"] for p in plans},
        )
        r = client.get(f"{BASE}/lesson-plans/progress", headers=teacher1)
        check("syllabus progress 200", r.status_code == 200, r.text[:160])
        entry = (
            next((e for e in r.json() if e["subject_id"] == combo["subject_id"]), None)
            if r.status_code == 200
            else None
        )
        check("progress covers the new plan", entry is not None and entry["planned"] >= 1, entry)

        r = client.patch(f"{BASE}/lesson-plans/{plan_id}", headers=teacher1, json={"status": "completed"})
        check("mark completed", r.status_code == 200, r.text[:160])
        check(
            "completed date recorded",
            r.status_code == 200 and r.json()["completed_date"] is not None,
        )
        entry = next(
            (
                e
                for e in client.get(f"{BASE}/lesson-plans/progress", headers=teacher1).json()
                if e["subject_id"] == combo["subject_id"]
            ),
            None,
        )
        check("progress now 100%", entry is not None and entry["percentage"] == 100.0, entry)

        check(
            "colleague cannot edit plan",
            client.patch(f"{BASE}/lesson-plans/{plan_id}", headers=teacher4, json={"chapter": "hijack"}).status_code
            == 403,
        )
        check(
            "colleague cannot delete plan",
            client.delete(f"{BASE}/lesson-plans/{plan_id}", headers=teacher4).status_code == 403,
        )
        check(
            "student cannot create plan",
            client.post(f"{BASE}/lesson-plans/", headers=student1, json=payload).status_code == 403,
        )
        check(
            "parent cannot list plans",
            client.get(f"{BASE}/lesson-plans/", headers=parent1).status_code == 403,
        )
        admin_plans = client.get(f"{BASE}/lesson-plans/", headers=admin).json()
        check(
            "admin monitors all plans",
            any(p["id"] == plan_id and p["teacher_name"] for p in admin_plans),
        )
        r = client.post(
            f"{BASE}/lesson-plans/",
            headers=teacher1,
            json={**payload, "class_id": 5, "section_id": 11},
        )
        check("plan outside assignments blocked", r.status_code == 403, r.text[:160])
        r = client.post(f"{BASE}/lesson-plans/", headers=teacher1, json={**payload, "teacher_id": 2})
        check("cannot plan for another teacher", r.status_code == 403, r.text[:160])
        r = client.delete(f"{BASE}/lesson-plans/{plan_id}", headers=teacher1)
        check("author deletes own plan", r.status_code == 200, r.text[:160])

        print("\n== 4. class announcements ==")
        note = {
            "class_id": 1,
            "section_id": 1,
            "title": TITLE,
            "message": "Unit test: bring calculators on Friday.",
            "audience": "both",
        }
        r = client.post(f"{BASE}/announcements/", headers=teacher1, json=note)
        check("teacher announces to own section", r.status_code == 201, r.text[:200])
        ann_id = r.json().get("id") if r.status_code == 201 else None

        with engine.connect() as conn:
            fanout = conn.execute(text("SELECT count(*) FROM notifications WHERE title = :t"), {"t": TITLE}).scalar()
        check("announcement fans out notifications", (fanout or 0) >= 2, fanout)

        ids = [a["id"] for a in client.get(f"{BASE}/announcements/", headers=teacher1).json()]
        check("author sees own announcement", ann_id in ids)
        ids = [a["id"] for a in client.get(f"{BASE}/announcements/", headers=student1).json()]
        check("student of the class sees it", ann_id in ids)
        ids = [a["id"] for a in client.get(f"{BASE}/announcements/", headers=parent1).json()]
        check("parent of the class sees it", ann_id in ids)
        ids = [a["id"] for a in client.get(f"{BASE}/announcements/", headers=teacher4).json()]
        check("other teacher does not see it", ann_id not in ids)

        check(
            "teacher cannot announce to a class he does not teach",
            client.post(
                f"{BASE}/announcements/",
                headers=teacher1,
                json={**note, "class_id": 3, "section_id": 5},
            ).status_code
            == 403,
        )
        check(
            "teacher cannot ask for someone else's section",
            client.get(f"{BASE}/announcements/?section_id=5", headers=teacher1).status_code == 403,
        )
        check(
            "other teacher cannot edit announcement",
            client.patch(f"{BASE}/announcements/{ann_id}", headers=teacher4, json={"message": "nope"}).status_code
            == 403,
        )
        check(
            "other teacher cannot delete announcement",
            client.delete(f"{BASE}/announcements/{ann_id}", headers=teacher4).status_code == 403,
        )
        check(
            "author may edit own announcement",
            client.patch(
                f"{BASE}/announcements/{ann_id}",
                headers=teacher1,
                json={"message": "Updated: bring calculators on Friday."},
            ).status_code
            == 200,
        )
        check(
            "student cannot post announcements",
            client.post(f"{BASE}/announcements/", headers=student1, json=note).status_code == 403,
        )
        check(
            "admin reads every announcement",
            any(a["id"] == ann_id for a in client.get(f"{BASE}/announcements/", headers=admin).json()),
        )
        r = client.delete(f"{BASE}/announcements/{ann_id}", headers=admin)
        check("admin deletes announcement", r.status_code == 200, r.text[:160])
        ids = [a["id"] for a in client.get(f"{BASE}/announcements/", headers=teacher1).json()]
        check("announcement gone after delete", ann_id not in ids)

        print("\n== 5. student performance watchlist ==")
        r = client.get(f"{BASE}/students/performance", headers=teacher1)
        check("teacher performance 200", r.status_code == 200, r.text[:160])
        rows = r.json() if r.status_code == 200 else []
        check("watchlist has the assigned students", len(rows) == my_classes["total_students"], len(rows))
        check(
            "watchlist stays in assigned sections",
            all(row["section_id"] in (1, 2, 3, 4) for row in rows),
            {row["section_id"] for row in rows},
        )
        check(
            "watchlist rows carry attendance data",
            all("attendance_percentage" in row and "homework_submitted" in row for row in rows),
        )
        check(
            "foreign section filter blocked",
            client.get(f"{BASE}/students/performance?section_id=5", headers=teacher1).status_code == 403,
        )
        check(
            "student has no watchlist",
            client.get(f"{BASE}/students/performance", headers=student1).status_code == 403,
        )
        admin_rows = client.get(f"{BASE}/students/performance", headers=admin).json()
        check("admin sees the whole school", len(admin_rows) > len(rows), len(admin_rows))

        print("\n== 6. students list/detail scoping ==")
        students = client.get(f"{BASE}/students/?limit=500", headers=teacher1).json()
        check(
            "teacher list only assigned sections",
            all(s["section_id"] in (1, 2, 3, 4) for s in students),
            {s["section_id"] for s in students},
        )
        check(
            "teacher list count == class strength",
            len(students) == my_classes["total_students"],
            len(students),
        )
        r = client.get(f"{BASE}/students/9", headers=teacher1)  # section 5 student
        check("foreign student detail blocked", r.status_code == 403, r.text[:160])
        check(
            "own student detail allowed",
            client.get(f"{BASE}/students/1", headers=teacher1).status_code == 200,
        )
        check(
            "admin reads any student",
            client.get(f"{BASE}/students/9", headers=admin).status_code == 200,
        )

        print("\n== 7. award sheets ==")
        r = client.get(f"{BASE}/award-sheets/", headers=teacher1)
        check("teacher award sheets 200", r.status_code == 200, r.text[:160])
        mine = r.json() if r.status_code == 200 else []
        check(
            "teacher lists only own sheets",
            all(s["teacher_id"] == 1 for s in mine),
            {s["teacher_id"] for s in mine},
        )
        others = client.get(f"{BASE}/award-sheets/", headers=teacher4).json()
        check(
            "colleague lists only own sheets",
            all(s["teacher_id"] == 4 for s in others),
            {s["teacher_id"] for s in others},
        )
        if mine:
            sheet_id = mine[0]["id"]
            check(
                "colleague cannot open my sheet",
                client.get(f"{BASE}/award-sheets/{sheet_id}", headers=teacher4).status_code == 403,
            )
            check(
                "colleague cannot enter my marks",
                client.post(
                    f"{BASE}/award-sheets/{sheet_id}/marks",
                    headers=teacher4,
                    json=[],
                ).status_code
                == 403,
            )
            check(
                "author opens own sheet",
                client.get(f"{BASE}/award-sheets/{sheet_id}", headers=teacher1).status_code == 200,
            )

        print("\n== 8. attendance ==")
        free_date = free_attendance_date(1)
        check(
            "mark sheet for assigned section",
            client.get(f"{BASE}/attendance/section/1/marks", headers=teacher1, params={"date": free_date}).status_code
            == 200,
        )
        check(
            "mark sheet for foreign section blocked",
            client.get(f"{BASE}/attendance/section/5/marks", headers=teacher1, params={"date": free_date}).status_code
            == 403,
        )
        students_in_section = client.get(f"{BASE}/students/?section_id=1", headers=teacher1).json()
        records = [{"student_id": s["id"], "status": "present"} for s in students_in_section]
        body = {"date": free_date, "section_id": 1, "records": records}
        check(
            "teacher cannot mark a foreign section",
            client.post(
                f"{BASE}/attendance/mark",
                headers=teacher1,
                json={**body, "section_id": 5},
            ).status_code
            == 403,
        )
        r = client.post(f"{BASE}/attendance/", headers=teacher1, json=body)
        check("teacher marks own section", r.status_code == 201, r.text[:200])
        if r.status_code == 201:
            attendance_id = r.json()["id"]
            created_attendance.append(attendance_id)
            check("marker recorded", r.json()["created_by"] == 3, r.json()["created_by"])
            r2 = client.post(f"{BASE}/attendance/", headers=teacher1, json=body)
            check("duplicate entry rejected", r2.status_code == 400, r2.text[:160])
            detail = client.get(f"{BASE}/attendance/{attendance_id}", headers=teacher1).json()
            check(
                "details know who marked",
                all(d["marked_by"] == 3 for d in detail["details"]),
                [d["marked_by"] for d in detail["details"]],
            )
            # Change one student's status (individual correction).
            changed = [
                dict(records[0], status="late", remarks="Bus delay"),
                *records[1:],
            ]
            r3 = client.put(
                f"{BASE}/attendance/{attendance_id}",
                headers=teacher1,
                json={"date": free_date, "section_id": 1, "records": changed},
            )
            check("individual status change", r3.status_code == 200, r3.text[:160])
            after = client.get(f"{BASE}/attendance/{attendance_id}", headers=teacher1).json()
            changed_row = next((d for d in after["details"] if d["student_id"] == records[0]["student_id"]), None)
            check(
                "change persisted",
                changed_row is not None and changed_row["status"] == "late",
                changed_row,
            )
            check(
                "correction records who changed it",
                changed_row is not None and changed_row["marked_by"] == 3,
                changed_row and changed_row["marked_by"],
            )
        check(
            "foreign section list blocked",
            client.get(f"{BASE}/attendance/", headers=teacher1, params={"section_id": 5}).status_code == 403,
        )
        own_list = client.get(f"{BASE}/attendance/", headers=teacher1, params={"section_id": 1}).json()
        check("own section history readable", isinstance(own_list, list) and len(own_list) >= 1)
        check(
            "foreign student report blocked",
            client.get(f"{BASE}/attendance/reports/student/9", headers=teacher1).status_code == 403,
        )
        check(
            "own student report allowed",
            client.get(f"{BASE}/attendance/reports/student/1", headers=teacher1).status_code == 200,
        )

        print("\n== 9. salary confidentiality ==")
        # Route order: these must not be swallowed by /{employee_id}.
        check("admin salary policy readable", client.get(f"{BASE}/employee/policy", headers=admin).status_code == 200)
        check("admin leave list readable", client.get(f"{BASE}/employee/leaves", headers=admin).status_code == 200)

        r = client.post(
            f"{BASE}/employee/salaries/calculate",
            headers=admin,
            json={"month": SALARY_MONTH, "year": SALARY_YEAR, "teacher_ids": [1, 2]},
        )
        check("admin calculates salaries", r.status_code == 200, r.text[:200])
        salary_ids = {s["teacher_id"]: s["id"] for s in r.json()} if r.status_code == 200 else {}

        mine = client.get(f"{BASE}/employee/salaries", headers=teacher1).json()
        check(
            "teacher reads only own payslips",
            all(s["teacher_id"] == 1 for s in mine),
            {s["teacher_id"] for s in mine},
        )
        check(
            "teacher_id spoofing ignored",
            all(
                s["teacher_id"] == 1
                for s in client.get(f"{BASE}/employee/salaries", headers=teacher1, params={"teacher_id": 2}).json()
            ),
        )
        theirs = client.get(f"{BASE}/employee/salaries", headers=teacher4).json()
        check(
            "colleague reads only own payslips",
            all(s["teacher_id"] == 4 for s in theirs),
            {s["teacher_id"] for s in theirs},
        )
        admin_rows = client.get(
            f"{BASE}/employee/salaries", headers=admin, params={"month": SALARY_MONTH, "year": SALARY_YEAR}
        ).json()
        check(
            "admin sees both payslips",
            {s["teacher_id"] for s in admin_rows} >= {1, 2},
            {s["teacher_id"] for s in admin_rows},
        )
        check(
            "teacher cannot calculate salaries",
            client.post(
                f"{BASE}/employee/salaries/calculate",
                headers=teacher1,
                json={"month": SALARY_MONTH, "year": SALARY_YEAR},
            ).status_code
            == 403,
        )
        if 1 in salary_ids:
            check(
                "teacher cannot finalize a payslip",
                client.post(f"{BASE}/employee/salaries/{salary_ids[1]}/finalize", headers=teacher1).status_code == 403,
            )
            check(
                "admin can finalize",
                client.post(f"{BASE}/employee/salaries/{salary_ids[1]}/finalize", headers=admin).status_code == 200,
            )
        check(
            "teacher cannot edit salary policy",
            client.patch(f"{BASE}/employee/policy", headers=teacher1, json={"working_days_per_month": 26}).status_code
            == 403,
        )
        check(
            "parent cannot read salaries",
            client.get(f"{BASE}/employee/salaries", headers=parent1).status_code == 403,
        )
        check(
            "student cannot read salaries",
            client.get(f"{BASE}/employee/salaries", headers=student1).status_code == 403,
        )
        check(
            "parent cannot read staff leave",
            client.get(f"{BASE}/employee/leaves", headers=parent1).status_code == 403,
        )

        print("\n== 10. staff leave self-service ==")
        r = client.post(
            f"{BASE}/employee/leaves",
            headers=teacher1,
            json={
                "teacher_id": 2,
                "from_date": LEAVE_FROM,
                "to_date": LEAVE_TO,
                "reason": "Unit test leave for a colleague",
            },
        )
        check("cannot file leave for a colleague", r.status_code == 403, r.text[:160])
        r = client.post(
            f"{BASE}/employee/leaves",
            headers=teacher1,
            json={
                "teacher_id": 1,
                "from_date": LEAVE_FROM,
                "to_date": LEAVE_TO,
                "reason": "Unit test personal leave",
            },
        )
        check("files own leave", r.status_code == 201, r.text[:200])
        leave_id = r.json().get("id") if r.status_code == 201 else None

        mine = client.get(f"{BASE}/employee/leaves", headers=teacher1).json()
        check(
            "reads only own staff leave",
            all(lv["teacher_id"] == 1 for lv in mine),
            {lv["teacher_id"] for lv in mine},
        )
        check(
            "leave_id spoofing ignored",
            all(
                lv["teacher_id"] == 1
                for lv in client.get(f"{BASE}/employee/leaves", headers=teacher1, params={"teacher_id": 2}).json()
            ),
        )
        if leave_id:
            check(
                "teacher cannot approve own staff leave",
                client.patch(
                    f"{BASE}/employee/leaves/{leave_id}",
                    headers=teacher1,
                    json={"status": "approved"},
                ).status_code
                == 403,
            )
            r = client.patch(
                f"{BASE}/employee/leaves/{leave_id}",
                headers=teacher1,
                json={"status": "rejected"},
            )
            check("not even rejecting is allowed", r.status_code == 403, r.text[:160])
        check(
            "student cannot read staff leave",
            client.get(f"{BASE}/employee/leaves", headers=student1).status_code == 403,
        )
        admin_leaves = client.get(f"{BASE}/employee/leaves", headers=admin, params={"teacher_id": 1}).json()
        check(
            "admin sees the filed leave",
            any(lv["id"] == leave_id for lv in admin_leaves),
        )
        if leave_id:
            r = client.patch(
                f"{BASE}/employee/leaves/{leave_id}",
                headers=admin,
                json={"status": "approved", "review_remarks": "Unit test approval"},
            )
            check("admin approves staff leave", r.status_code == 200, r.text[:160])
            check(
                "approval recorded",
                r.status_code == 200 and r.json()["status"] == "approved",
            )

        print("\n== 11. own timetable only ==")
        check("own timetable readable", client.get(f"{BASE}/timetable/teacher/1", headers=teacher1).status_code == 200)
        check(
            "colleague timetable blocked",
            client.get(f"{BASE}/timetable/teacher/2", headers=teacher1).status_code == 403,
        )

        failed = [name for name, ok, _ in results if not ok]
        print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
        assert not failed, f"failed checks: {failed}"
        print("ALL TEACHER PORTAL TESTS PASSED")
    finally:
        cleanup()


if __name__ == "__main__":
    main()
