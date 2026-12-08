"""Lesson plans publish homework, and it lands on one student To-Do list.

The flow under test, end to end:

    teacher plans the year -> ticks a lesson as covered -> its homework is
    handed to the class -> every student sees it in /homeworks/todo alongside
    the work their other subjects set.

Also pins the permission split introduced with it: any teacher of a school may
EDIT any of that school's homework, but deleting it and marking submissions
stay with the author/admin.

Self-restoring: every row this file creates is removed in `finally`, and the
notification rows that publishing creates go with the homework (the column is
ON DELETE CASCADE), so the counts below are the ones the next run must see.
"""

import sys
from datetime import date, timedelta

sys.path.insert(0, ".")

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.core.config import settings
from app.main import app

client = TestClient(app)
engine = create_engine(settings.DATABASE_URL)

FAILED: list[str] = []


def check(name: str, cond: bool, detail="") -> None:
    if cond:
        print("PASS -", name)
    else:
        print("FAIL -", name, ("| " + str(detail) if detail else ""))
        FAILED.append(name)


def auth(username: str, password: str) -> dict:
    r = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, f"login {username}: {r.status_code} {r.text}"
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def scalar(sql: str, **params):
    with engine.connect() as conn:
        return conn.execute(text(sql), params).scalar()


def rows(sql: str, **params) -> list:
    with engine.connect() as conn:
        return conn.execute(text(sql), params).all()


def execute(sql: str, **params) -> None:
    with engine.begin() as conn:
        conn.execute(text(sql), params)


admin = auth("admin", "admin123")            # school 1
teacher1 = auth("teacher1", "teacher123")    # school 1, owns nothing yet
teacher2 = auth("teacher2", "teacher123")    # school 1, a colleague
bfhs = auth("bfhs.admin", "admin123")        # school 3 - other tenant
student1 = auth("student1", "student123")    # school 1, class 1 section 1
student3 = auth("student3", "student123")    # school 1, class 1 section 2

BASELINE: dict = {}
created_plans: list[int] = []
created_homeworks: list[int] = []
created_submissions: list[int] = []
notification_floor = 0

# teacher1's first assignment, used for the section-specific plan
COMBO = rows(
    "SELECT class_id, section_id, subject_id FROM teacher_subject_assignments "
    "WHERE teacher_id = 1 ORDER BY class_id, section_id, subject_id LIMIT 1"
)[0]
CLASS_ID, SECTION_ID, SUBJECT_ID = int(COMBO[0]), int(COMBO[1]), int(COMBO[2])
# A subject teacher1 also teaches but in a different subject - for numbering
OTHER_SUBJECT = int(
    rows(
        "SELECT subject_id FROM teacher_subject_assignments "
        "WHERE teacher_id = 1 AND subject_id <> :s ORDER BY subject_id LIMIT 1",
        s=SUBJECT_ID,
    )[0][0]
)

try:
    # ---------------------------------------------------------- baseline
    BASELINE["homeworks"] = scalar("SELECT count(*) FROM homeworks")
    BASELINE["lesson_plans"] = scalar("SELECT count(*) FROM lesson_plans")
    BASELINE["submissions"] = scalar("SELECT count(*) FROM homework_submissions")
    notification_floor = int(scalar("SELECT COALESCE(MAX(id), 0) FROM notifications") or 0)
    BASELINE["sections_class1"] = rows("SELECT id FROM sections WHERE class_id = 1 ORDER BY id")

    check("baseline homeworks = 15", BASELINE["homeworks"] == 15, BASELINE["homeworks"])
    check("baseline lesson_plans = 0", BASELINE["lesson_plans"] == 0, BASELINE["lesson_plans"])
    check(
        "class 1 has two sections to fan out to",
        len(BASELINE["sections_class1"]) == 2,
        BASELINE["sections_class1"],
    )

    # ------------------------------------- 1. numbering on create
    payload = {
        "class_id": CLASS_ID,
        "section_id": SECTION_ID,
        "subject_id": SUBJECT_ID,
        "chapter": "Chapter 1 - Real Numbers",
        "topic": "Rational numbers",
        "planned_date": "2026-01-10",
        "teacher_id": 1,
        "planned_homework": "Questions 1-3",
    }
    r = client.post("/api/v1/lesson-plans/", headers=teacher1, json=payload)
    check("teacher creates a plan", r.status_code == 201, (r.status_code, r.text[:200]))
    plan_a = r.json()
    created_plans.append(plan_a["id"])
    check("first lesson auto-numbers to 1", plan_a["lesson_no"] == 1, plan_a["lesson_no"])
    check("planned_homework stored", plan_a["planned_homework"] == "Questions 1-3", plan_a["planned_homework"])
    check("nothing published while planned", plan_a["homework_published"] is False, plan_a)
    check("homework_id null while planned", plan_a["homework_id"] is None, plan_a["homework_id"])

    r = client.post(
        "/api/v1/lesson-plans/",
        headers=teacher1,
        json={**payload, "chapter": "Chapter 2", "planned_homework": "Exercise 1"},
    )
    check("second plan created", r.status_code == 201, r.text[:200])
    plan_b = r.json()
    created_plans.append(plan_b["id"])
    check("second lesson auto-numbers to 2", plan_b["lesson_no"] == 2, plan_b["lesson_no"])

    r = client.post(
        "/api/v1/lesson-plans/",
        headers=teacher1,
        json={**payload, "subject_id": OTHER_SUBJECT, "chapter": "Ch 1", "planned_homework": ""},
    )
    check("other subject plan created", r.status_code == 201, r.text[:200])
    plan_c = r.json()
    created_plans.append(plan_c["id"])
    check(
        "numbering restarts at 1 for a different subject",
        plan_c["lesson_no"] == 1,
        plan_c["lesson_no"],
    )
    check("blank homework normalises to null", plan_c["planned_homework"] is None, plan_c["planned_homework"])

    # class-wide (section NULL) is its own sequence. No teacher in this school
    # holds a section-less assignment, so only an admin can create one - which
    # is exactly how a coordinator plans work for a whole class.
    r = client.post(
        "/api/v1/lesson-plans/",
        headers=admin,
        json={
            "class_id": CLASS_ID,
            "section_id": None,
            "subject_id": SUBJECT_ID,
            "chapter": "Revision",
            "planned_date": "2026-01-20",
            "teacher_id": 1,
            "planned_homework": "Q1-Q5",
        },
    )
    check("admin creates a class-wide plan", r.status_code == 201, (r.status_code, r.text[:200]))
    plan_wide = r.json()
    created_plans.append(plan_wide["id"])
    check(
        "class-wide numbering is separate from section-specific",
        plan_wide["lesson_no"] == 1,
        plan_wide["lesson_no"],
    )
    # a teacher still may not sneak a class-wide plan past their assignments
    r = client.post(
        "/api/v1/lesson-plans/",
        headers=teacher1,
        json={
            "class_id": CLASS_ID,
            "section_id": None,
            "subject_id": SUBJECT_ID,
            "chapter": "Sneaky",
            "planned_date": "2026-01-21",
            "planned_homework": "Q1",
        },
    )
    check("teacher cannot create an unassigned class-wide plan", r.status_code == 403, r.status_code)

    # explicit number is honoured
    r = client.post(
        "/api/v1/lesson-plans/",
        headers=teacher1,
        json={**payload, "chapter": "Ch 9", "lesson_no": 42, "planned_homework": "Q9"},
    )
    check("explicit lesson_no honoured", r.status_code == 201 and r.json()["lesson_no"] == 42, r.text[:200])
    created_plans.append(r.json()["id"])

    # ------------------------------------- 2. the tick publishes
    before_hw = scalar("SELECT count(*) FROM homeworks")
    r = client.patch(f"/api/v1/lesson-plans/{plan_a['id']}", headers=teacher1, json={"status": "completed"})
    check("tick marks completed", r.status_code == 200, (r.status_code, r.text[:200]))
    after = r.json()
    check("response reports published", after["homework_published"] is True, after)
    check("response carries homework_id", isinstance(after["homework_id"], int), after.get("homework_id"))
    check("completed_date defaulted to today", after["completed_date"] == date.today().isoformat(), after["completed_date"])

    published = rows(
        "SELECT id, title, description, due_date, status, section_id, subject_id, teacher_id, "
        "academic_year_id, school_id, lesson_plan_id FROM homeworks WHERE lesson_plan_id = :p",
        p=plan_a["id"],
    )
    check("exactly one homework published", len(published) == 1, len(published))
    hw = published[0]
    created_homeworks.append(int(hw[0]))
    check("title carries the lesson number", hw[1] == "Lesson 1: Questions 1-3", hw[1])
    check("description carries chapter and topic", hw[2] == "Chapter 1 - Real Numbers - Rational numbers", hw[2])
    check("due in 7 days", str(hw[3]) == (date.today() + timedelta(days=7)).isoformat(), hw[3])
    check("published as active", hw[4] == "active", hw[4])
    check("goes to the plan's section", int(hw[5]) == SECTION_ID, hw[5])
    check("keeps the plan's subject", int(hw[6]) == SUBJECT_ID, hw[6])
    check("keeps the plan's teacher", int(hw[7]) == 1, hw[7])
    check("keeps school 1", int(hw[9]) == 1, hw[9])
    check("count grew by exactly one", scalar("SELECT count(*) FROM homeworks") == before_hw + 1, scalar("SELECT count(*) FROM homeworks"))

    # ------------------------------------- 3. ticking twice cannot duplicate
    r = client.patch(f"/api/v1/lesson-plans/{plan_a['id']}", headers=teacher1, json={"status": "completed"})
    check("re-tick accepted", r.status_code == 200, r.status_code)
    check(
        "re-tick publishes no second copy",
        scalar("SELECT count(*) FROM homeworks WHERE lesson_plan_id = :p", p=plan_a["id"]) == 1,
        scalar("SELECT count(*) FROM homeworks WHERE lesson_plan_id = :p", p=plan_a["id"]),
    )

    # The database must refuse a duplicate even if application logic is bypassed.
    dup_rejected = False
    try:
        execute(
            "INSERT INTO homeworks (title, assigned_date, due_date, status, academic_year_id, school_id, "
            "teacher_id, class_id, section_id, subject_id, lesson_plan_id, created_at, updated_at) "
            "SELECT 'dup', :d, :d, 'active', academic_year_id, school_id, teacher_id, class_id, section_id, "
            "subject_id, lesson_plan_id, NOW(), NOW() FROM homeworks WHERE lesson_plan_id = :p LIMIT 1",
            d=date.today().isoformat(),
            p=plan_a["id"],
        )
    except Exception as exc:  # unique violation is the expected outcome
        dup_rejected = "uq_homeworks_lesson_plan_section" in str(exc) or "duplicate key" in str(exc)
    check("unique index blocks a duplicate row", dup_rejected, "insert succeeded - index missing")

    # ------------------------------------- 4. class-wide fans out per section
    r = client.patch(f"/api/v1/lesson-plans/{plan_wide['id']}", headers=teacher1, json={"status": "completed"})
    check("class-wide tick published", r.status_code == 200 and r.json()["homework_published"] is True, r.text[:200])
    wide_rows = rows(
        "SELECT section_id FROM homeworks WHERE lesson_plan_id = :p ORDER BY section_id",
        p=plan_wide["id"],
    )
    created_homeworks.extend(int(x[0]) for x in rows("SELECT id FROM homeworks WHERE lesson_plan_id = :p", p=plan_wide["id"]))
    check(
        "class-wide plan reaches every section",
        [int(x[0]) for x in wide_rows] == [int(s[0]) for s in BASELINE["sections_class1"]],
        wide_rows,
    )

    # ------------------------------------- 5. nothing to publish, nothing published
    r = client.patch(f"/api/v1/lesson-plans/{plan_c['id']}", headers=teacher1, json={"status": "completed"})
    check(
        "completing a plan with no homework publishes nothing",
        r.status_code == 200 and r.json()["homework_published"] is False,
        r.text[:200],
    )

    # ------------------------------------- 6. untick withdraws
    r = client.patch(f"/api/v1/lesson-plans/{plan_b['id']}", headers=teacher1, json={"status": "completed"})
    check("plan B completed", r.status_code == 200, r.status_code)
    created_homeworks.extend(
        int(x[0]) for x in rows("SELECT id FROM homeworks WHERE lesson_plan_id = :p", p=plan_b["id"])
    )
    check(
        "plan B published",
        scalar("SELECT count(*) FROM homeworks WHERE lesson_plan_id = :p", p=plan_b["id"]) == 1,
        "",
    )
    r = client.patch(f"/api/v1/lesson-plans/{plan_b['id']}", headers=teacher1, json={"status": "planned"})
    check("untick accepted", r.status_code == 200, r.status_code)
    check("response reports unpublished", r.json()["homework_published"] is False, r.json())
    check(
        "untick withdraws the homework",
        scalar("SELECT count(*) FROM homeworks WHERE lesson_plan_id = :p", p=plan_b["id"]) == 0,
        scalar("SELECT count(*) FROM homeworks WHERE lesson_plan_id = :p", p=plan_b["id"]),
    )

    # ...but NOT once a student has submitted it
    r = client.patch(f"/api/v1/lesson-plans/{plan_b['id']}", headers=teacher1, json={"status": "completed"})
    check("plan B re-completed", r.status_code == 200, r.status_code)
    hw_b = int(scalar("SELECT id FROM homeworks WHERE lesson_plan_id = :p", p=plan_b["id"]))
    created_homeworks.append(hw_b)
    r = client.post(
        f"/api/v1/homeworks/{hw_b}/submit",
        headers=student1,
        files={"file": ("work.pdf", b"%PDF-1.4 fake", "application/pdf")},
    )
    check("student submits", r.status_code in (200, 201), (r.status_code, r.text[:200]))
    sub_id = r.json().get("id") if r.status_code in (200, 201) else None
    if sub_id:
        created_submissions.append(int(sub_id))
    r = client.patch(f"/api/v1/lesson-plans/{plan_b['id']}", headers=teacher1, json={"status": "planned"})
    check("untick accepted after submission", r.status_code == 200, r.status_code)
    check(
        "homework with a submission is kept, not destroyed",
        scalar("SELECT count(*) FROM homeworks WHERE lesson_plan_id = :p", p=plan_b["id"]) == 1,
        scalar("SELECT count(*) FROM homeworks WHERE lesson_plan_id = :p", p=plan_b["id"]),
    )
    # put it back to completed so the To-Do list below has it, then clean up
    client.patch(f"/api/v1/lesson-plans/{plan_b['id']}", headers=teacher1, json={"status": "completed"})

    # ------------------------------------- 7. publishing notifies the class
    new_notifs = scalar(
        "SELECT count(*) FROM notifications WHERE id > :f AND title = 'New Homework'", f=notification_floor
    )
    check("students and parents were notified", new_notifs > 0, new_notifs)

    # ------------------------------------- 8. the student To-Do list
    r = client.get("/api/v1/homeworks/todo", headers=student1)
    check("student To-Do 200", r.status_code == 200, (r.status_code, r.text[:200]))
    todo = r.json()
    check("To-Do is not empty", len(todo) > 0, len(todo))
    todo_ids = {h["id"] for h in todo}
    check("published homework is on the To-Do", hw_b in todo_ids, (hw_b, sorted(todo_ids)))
    check(
        "every To-Do row belongs to the student's class",
        all(h["class_id"] == CLASS_ID for h in todo),
        {h["class_id"] for h in todo},
    )
    check(
        "every To-Do row belongs to the student's section",
        all(h["section_id"] == SECTION_ID for h in todo),
        {h["section_id"] for h in todo},
    )
    dues = [h["due_date"] for h in todo]
    check("To-Do is sorted soonest-first", dues == sorted(dues), dues)
    subjects = {h["subject_name"] for h in todo}
    check("To-Do spans more than one subject", len(subjects) > 1, subjects)
    check(
        "To-Do carries the student's own submission status",
        all("my_status" in h for h in todo),
        "",
    )

    # a student in the other section sees their own copy, not section A's
    r = client.get("/api/v1/homeworks/todo", headers=student3)
    check("other-section student 200", r.status_code == 200, r.status_code)
    other_ids = {h["id"] for h in r.json()}
    check(
        "To-Do is scoped to the student's own section",
        all(h["section_id"] == int(SECTION_ID) + 1 or h["class_id"] != CLASS_ID for h in r.json())
        and hw_b not in other_ids,
        (sorted(other_ids), hw_b),
    )

    # staff must not have a To-Do list
    r = client.get("/api/v1/homeworks/todo", headers=teacher1)
    check("teacher has no To-Do list (403)", r.status_code == 403, r.status_code)
    r = client.get("/api/v1/homeworks/todo", headers=admin)
    check("admin has no To-Do list (403)", r.status_code == 403, r.status_code)

    # ------------------------------------- 9. teachers may edit any homework
    r = client.get("/api/v1/homeworks/", headers=teacher2, params={"scope": "all"})
    check("scope=all 200", r.status_code == 200, r.status_code)
    all_ids = {h["id"] for h in r.json()}
    check("scope=all reaches a colleague's homework", hw_b in all_ids, (hw_b, sorted(all_ids)))
    check(
        "scope=all spans several authors",
        len({h["teacher_id"] for h in r.json()}) > 1,
        {h["teacher_id"] for h in r.json()},
    )

    r = client.get("/api/v1/homeworks/", headers=teacher2)
    check("default list still 200", r.status_code == 200, r.status_code)
    check(
        "default list stays 'mine'",
        all(h["teacher_id"] == 2 for h in r.json()),
        {h["teacher_id"] for h in r.json()},
    )
    r = client.get("/api/v1/homeworks/", headers=teacher2, params={"scope": "everything"})
    check("bad scope rejected (400)", r.status_code == 400, r.status_code)

    r = client.get(f"/api/v1/homeworks/{hw_b}", headers=teacher2)
    check("teacher2 can open a colleague's homework", r.status_code == 200, r.status_code)

    original_title = rows("SELECT title FROM homeworks WHERE id = :i", i=hw_b)[0][0]
    r = client.patch(f"/api/v1/homeworks/{hw_b}", headers=teacher2, json={"title": "Edited by a colleague"})
    check("teacher2 can edit a colleague's homework", r.status_code == 200, (r.status_code, r.text[:200]))
    check("edit landed", rows("SELECT title FROM homeworks WHERE id = :i", i=hw_b)[0][0] == "Edited by a colleague", "")
    # a teacher still may not move work onto a subject they do not teach
    r = client.patch(f"/api/v1/homeworks/{hw_b}", headers=teacher2, json={"subject_id": 999999})
    check("edit to a bogus subject rejected", r.status_code in (400, 403, 404), r.status_code)
    r = client.patch(f"/api/v1/homeworks/{hw_b}", headers=teacher2, json={"title": original_title})
    check("title restored", r.status_code == 200, r.status_code)

    # ...but deletion and grading stay with the author/admin
    r = client.delete(f"/api/v1/homeworks/{hw_b}", headers=teacher2)
    check("teacher2 still cannot delete a colleague's homework", r.status_code == 404, r.status_code)
    check(
        "the homework survived that attempt",
        scalar("SELECT count(*) FROM homeworks WHERE id = :i", i=hw_b) == 1,
        "",
    )
    sub = rows("SELECT id FROM homework_submissions WHERE homework_id = :h LIMIT 1", h=hw_b)
    if sub:
        r = client.patch(
            f"/api/v1/homeworks/submissions/{int(sub[0][0])}",
            headers=teacher2,
            json={"status": "checked"},
        )
        check("teacher2 still cannot grade a colleague's submission", r.status_code == 404, r.status_code)

    # cross-tenant is untouched: a school 3 login sees nothing of school 1's
    r = client.patch(f"/api/v1/homeworks/{hw_b}", headers=bfhs, json={"title": "hijack"})
    check("cross-tenant edit is 404", r.status_code == 404, r.status_code)
    r = client.get(f"/api/v1/homeworks/{hw_b}", headers=bfhs)
    check("cross-tenant read is 404", r.status_code == 404, r.status_code)
    check(
        "cross-tenant edit changed nothing",
        rows("SELECT title FROM homeworks WHERE id = :i", i=hw_b)[0][0] == original_title,
        "",
    )

    # students still may not touch homework records at all
    r = client.patch(f"/api/v1/homeworks/{hw_b}", headers=student1, json={"title": "nope"})
    check("student cannot edit homework (403)", r.status_code == 403, r.status_code)

    # ------------------------------------- 10. RBAC on lesson plans
    r = client.post("/api/v1/lesson-plans/", headers=student1, json=payload)
    check("student cannot create a plan (403)", r.status_code == 403, r.status_code)
    r = client.get("/api/v1/lesson-plans/", headers=student1)
    check("student cannot list plans (403)", r.status_code == 403, r.status_code)

    # ------------------------------------- 11. editing the plan's homework text
    r = client.patch(
        f"/api/v1/lesson-plans/{plan_a['id']}",
        headers=teacher1,
        json={"planned_homework": "Questions 4-6"},
    )
    check("editing planned_homework accepted", r.status_code == 200, (r.status_code, r.text[:200]))
    check("still reports published", r.json()["homework_published"] is True, r.json())
    check(
        "published homework updated in place",
        rows("SELECT title FROM homeworks WHERE lesson_plan_id = :p", p=plan_a["id"])[0][0]
        == "Lesson 1: Questions 4-6",
        rows("SELECT title FROM homeworks WHERE lesson_plan_id = :p", p=plan_a["id"]),
    )
    check(
        "no second copy was created",
        scalar("SELECT count(*) FROM homeworks WHERE lesson_plan_id = :p", p=plan_a["id"]) == 1,
        "",
    )

    # ------------------------------------- 12. plan deletion keeps student work
    doomed = client.post(
        "/api/v1/lesson-plans/",
        headers=teacher1,
        json={**payload, "chapter": "Doomed", "planned_homework": "Q1"},
    ).json()
    created_plans.append(doomed["id"])
    client.patch(f"/api/v1/lesson-plans/{doomed['id']}", headers=teacher1, json={"status": "completed"})
    doomed_hw = rows("SELECT id FROM homeworks WHERE lesson_plan_id = :p", p=doomed["id"])
    created_homeworks.extend(int(x[0]) for x in doomed_hw)
    check("doomed plan published", len(doomed_hw) == 1, doomed_hw)
    r = client.delete(f"/api/v1/lesson-plans/{doomed['id']}", headers=teacher1)
    check("plan deleted", r.status_code == 200, (r.status_code, r.text[:200]))
    if doomed_hw:
        check(
            "deleting the plan leaves the students' homework intact",
            scalar("SELECT count(*) FROM homeworks WHERE id = :i", i=int(doomed_hw[0][0])) == 1,
            "",
        )
        check(
            "its lesson_plan_id is nulled, not dangling",
            rows("SELECT lesson_plan_id FROM homeworks WHERE id = :i", i=int(doomed_hw[0][0]))[0][0] is None,
            "",
        )

finally:
    # --------------------------------------------------------- cleanup
    # Submissions first: withdrawing would otherwise refuse to delete work a
    # student has already handed in, and that is deliberate behaviour we must
    # not fight here.
    for sid in created_submissions:
        execute("DELETE FROM homework_submissions WHERE id = :i", i=sid)
    for hid in created_homeworks:
        execute("DELETE FROM homeworks WHERE id = :i", i=hid)
    # Anything published by a plan this run created but that we did not catch.
    execute(
        "DELETE FROM homeworks WHERE lesson_plan_id IN (SELECT id FROM lesson_plans) "
        "AND lesson_plan_id IS NOT NULL"
    )
    for pid in created_plans:
        execute("DELETE FROM lesson_plans WHERE id = :i", i=pid)
    # Belt and braces: any plan row left behind by a failed run.
    execute("DELETE FROM lesson_plans")
    # notifications cascade with their homework; sweep any orphan left behind.
    execute(
        "DELETE FROM notifications WHERE homework_id IS NOT NULL "
        "AND NOT EXISTS (SELECT 1 FROM homeworks h WHERE h.id = notifications.homework_id)"
    )
    execute(
        "DELETE FROM notifications WHERE homework_id IS NOT NULL AND id > :f",
        f=notification_floor,
    )

print()
if FAILED:
    print("FAILED CHECKS:", FAILED)
    sys.exit(1)

print("ALL LESSON PLAN -> HOMEWORK TESTS PASSED")
print()
print("Post-run state:")
print("  homeworks        :", scalar("SELECT count(*) FROM homeworks"))
print("  lesson_plans     :", scalar("SELECT count(*) FROM lesson_plans"))
print("  notifications    :", scalar("SELECT count(*) FROM notifications"))
print("  submissions      :", scalar("SELECT count(*) FROM homework_submissions"))
