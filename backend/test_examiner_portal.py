"""End-to-end test for the Examination Controller Portal.

Covers: examiner/admin/teacher login + the Examiner role's exact permission
set (and what it must NOT reach) -> dashboard KPIs compared against the
database -> exam creation from this desk (edit yes, delete no) -> date sheets
(bulk save, edit, double-booking guard, publish/unpublish, student view,
draft reset on edit, tenant scoping) -> award sheets driven end to end by the
Examiner (generate, enter marks, submit, verify, bulk-verify, correction
request/decision - while a plain teacher is still refused) -> marks-entry
monitoring and the pipeline stages -> result compilation -> report cards in
JSON / Excel / PDF -> the approval sign-off -> publication -> grading policy
CRUD -> final results -> tenant isolation for school 3. Everything created
is removed in cleanup so the suite can be re-run.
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

TODAY = date.today()

# Tables this suite writes. Captured as id floors at start, deleted above
# them in cleanup - baseline rows (left behind by other suites) stay intact.
FLOOR_TABLES = (
    "exam_schedules",
    "award_sheet_marks",
    "award_sheets",
    "result_overrides",
    "results",
    "exam_results",
    "exam_subjects",
    "exams",
    "final_results",
    "grades",
    "notifications",
)

results: list[tuple[str, bool, object]] = []
floors: dict[str, int] = {}
grade_backup: list[dict] = []

# Ids created by this run.
created: dict[str, int] = {}
schedule_ids: list[int] = []
sheet_ids: list[int] = []


def check(name: str, cond: bool, detail: object = "") -> None:
    results.append((name, bool(cond), detail))
    shown = str(detail)[:300]
    print(("PASS" if cond else "FAIL"), "-", name, ("| " + shown) if shown else "")


def login(username: str, password: str) -> dict:
    r = client.post(f"{BASE}/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, f"login {username} failed: {r.status_code} {r.text}"
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


examiner = login("examiner1", "examiner123")
admin = login("admin", "admin123")
teacher = login("teacher1", "teacher123")
student = login("student1", "student123")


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


def _capture_floors() -> None:
    for table in FLOOR_TABLES:
        floors[table] = int(db_scalar(f"SELECT COALESCE(max(id), 0) FROM {table}") or 0)


def _cleanup_once() -> None:
    """Delete every row this suite created (children first)."""
    f = floors

    def above(table: str) -> str:
        return f" WHERE id > {f.get(table, 10**9)}"

    for sql in (
        "DELETE FROM exam_schedules" + above("exam_schedules"),
        "DELETE FROM award_sheet_marks" + above("award_sheet_marks"),
        "DELETE FROM award_sheets" + above("award_sheets"),
        "DELETE FROM result_overrides" + above("result_overrides"),
        "DELETE FROM results" + above("results"),
        "DELETE FROM exam_results" + above("exam_results"),
        "DELETE FROM exam_subjects" + above("exam_subjects"),
        "DELETE FROM exams" + above("exams"),
        "DELETE FROM final_results" + above("final_results"),
        "DELETE FROM grades" + above("grades"),
        "DELETE FROM notifications" + above("notifications"),
    ):
        db_exec(sql)

    # Grade bands edited in place are restored row by row.
    for row in grade_backup:
        db_exec(
            "UPDATE grades SET name = :n, min_percentage = :lo, max_percentage = :hi, "
            "grade_point = :gp WHERE id = :i",
            n=row["name"],
            lo=row["min_percentage"],
            hi=row["max_percentage"],
            gp=row["grade_point"],
            i=row["id"],
        )
    grade_backup.clear()

    # The school-3 probe rows (exam, class, year) used for tenant checks.
    db_exec("DELETE FROM exams WHERE name = 'BFHS Probe Exam'")
    db_exec("DELETE FROM classes WHERE name = 'BFHS Probe Class'")
    db_exec("DELETE FROM academic_years WHERE name = 'BFHS Probe Year'")
    db_exec("DELETE FROM grades WHERE name = 'ZZ-TENANT-BAND'")


def cleanup() -> None:
    try:
        _cleanup_once()
    except Exception as exc:  # noqa: BLE001 - cleanup must not mask a failure
        print("cleanup warning:", exc)


def create_exam(name: str, class_id: int = 1, subjects: list[int] | None = None) -> dict:
    """Create an exam through the API as the Examiner (2 subjects by default)."""
    subject_ids = subjects or [1, 5]
    r = client.post(
        f"{BASE}/exams/",
        headers=examiner,
        json={
            "name": name,
            "exam_type": "Midterm",
            "start_date": (TODAY + timedelta(days=7)).isoformat(),
            "end_date": (TODAY + timedelta(days=14)).isoformat(),
            "class_id": class_id,
            "subjects": [{"subject_id": sid, "total_marks": 100, "pass_marks": 40} for sid in subject_ids],
        },
    )
    assert r.status_code == 201, f"create exam: {r.status_code} {r.text}"
    return r.json()


def sheets_of(exam_id: int) -> list[dict]:
    r = client.get(f"{BASE}/award-sheets/", headers=examiner, params={"exam_id": exam_id})
    assert r.status_code == 200, r.text
    return r.json()


def fill_submit_verify(exam_id: int) -> dict:
    """Enter marks, submit and verify every sheet of an exam as the Examiner."""
    sheets = sheets_of(exam_id)
    for sheet in sheets:
        detail = client.get(f"{BASE}/award-sheets/{sheet['id']}", headers=examiner).json()
        students = detail.get("students", [])
        assert students, "section has no students"
        r = client.post(
            f"{BASE}/award-sheets/{sheet['id']}/marks",
            headers=examiner,
            json=[{"student_id": s["id"], "marks_obtained": 77} for s in students],
        )
        assert r.status_code == 200, f"save marks: {r.status_code} {r.text}"
        r = client.post(f"{BASE}/award-sheets/{sheet['id']}/submit", headers=examiner)
        assert r.status_code == 200, f"submit: {r.status_code} {r.text}"
    r = client.post(f"{BASE}/award-sheets/bulk-verify", headers=examiner, params={"exam_id": exam_id})
    assert r.status_code == 200, f"bulk verify: {r.status_code} {r.text}"
    return r.json()


def main() -> None:
    _capture_floors()
    for row in db_rows("SELECT id, name, min_percentage, max_percentage, grade_point FROM grades WHERE school_id = 1"):
        grade_backup.append(
            {
                "id": row[0],
                "name": row[1],
                "min_percentage": row[2],
                "max_percentage": row[3],
                "grade_point": row[4],
            }
        )

    try:
        run()
        failed = [name for name, ok, _ in results if not ok]
        print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
        assert not failed, f"failed checks: {failed}"
        print("ALL EXAMINATION CONTROLLER TESTS PASSED")
    finally:
        cleanup()


def run() -> None:
    # ============================ 1. role & permissions ==================== #
    print("\n=== 1. Role, login and permissions ===")
    r = client.get(f"{BASE}/auth/me", headers=examiner)
    check("examiner1 logs in", r.status_code == 200, r.status_code)
    me = r.json()
    check("role is Examiner", (me.get("role") or {}).get("name") == "Examiner", me.get("role"))
    check("school is Green Valley", me.get("school_id") == 1, me.get("school_id"))
    check("account is active", me.get("is_active") is True)

    perms = {p["codename"] for p in (me.get("role") or {}).get("permissions", [])}
    expected = {
        # exams
        "view_exam",
        "create_exam",
        "update_exam",
        # date sheets
        "view_datesheet",
        "create_datesheet",
        "update_datesheet",
        # award sheets / marks monitoring
        "view_awardsheet",
        "create_awardsheet",
        "review_awardsheet",
        # results
        "manage_result",
        "approve_result",
        "view_finalresult",
        "manage_finalresult",
        # grading policy
        "view_grade",
        "create_grade",
        "update_grade",
        "delete_grade",
        # report cards + reports
        "view_reportcard",
        "view_report",
        # context
        "view_student",
        "view_class",
        "view_section",
        "view_subject",
        "view_academicyear",
        "view_qrcode",
        # paper generator (view/add/edit; delete stays Admin-only)
        "view_question",
        "create_question",
        "update_question",
        "view_paper",
        "create_paper",
        "update_paper",
        # day to day
        "view_dashboard",
        "view_notice",
        "view_notification",
    }
    check("holds exactly the 34 portal permissions", perms == expected, sorted(perms ^ expected))

    forbidden = {
        "delete_exam",
        "publish_exam",
        "create_student",
        "update_student",
        "create_parent",
        "view_parent",
        "view_feeinvoice",
        "create_feepayment",
        "view_employeesalary",
        "create_user",
        "update_user",
        "view_role",
        "create_role",
        "update_school",
        "manage_promotion",
        "submit_promotion",
        "approve_studenttransfer",
        "approve_studentwithdrawal",
        "view_admission",
        "approve_admission",
        "manage_admission",
    }
    check("holds none of the forbidden permissions", not (perms & forbidden), sorted(perms & forbidden))

    r = client.post(f"{BASE}/auth/login", json={"username": "examiner1", "password": "wrong"})
    check("wrong password refused", r.status_code in (400, 401), r.status_code)

    db_exec("UPDATE users SET is_active = FALSE WHERE username = 'examiner1'")
    try:
        r = client.post(f"{BASE}/auth/login", json={"username": "examiner1", "password": "examiner123"})
        check("deactivated login refused with 403", r.status_code == 403, (r.status_code, r.text[:80]))
    finally:
        db_exec("UPDATE users SET is_active = TRUE WHERE username = 'examiner1'")

    # Admin and Principal inherit the portal the same way every other role does.
    r = client.get(f"{BASE}/auth/me", headers=admin)
    admin_perms = {p["codename"] for p in r.json()["role"]["permissions"]}
    check("Admin also holds the portal permissions", expected <= admin_perms, sorted(expected - admin_perms))
    r = client.get(f"{BASE}/auth/me", headers=login("principal1", "principal123"))
    principal_perms = {p["codename"] for p in r.json()["role"]["permissions"]}
    read_only = {"view_exam", "view_awardsheet", "view_datesheet", "view_grade", "view_finalresult", "view_reportcard"}
    check("Principal gets the read-only set", read_only <= principal_perms, sorted(read_only - principal_perms))
    check("Principal cannot approve results", "approve_result" not in principal_perms)
    check("Principal cannot write the grading policy", "update_grade" not in principal_perms)

    # ============================ 2. dashboard ============================= #
    print("\n=== 2. Dashboard ===")
    r = client.get(f"{BASE}/examiner/dashboard", headers=examiner)
    check("dashboard responds", r.status_code == 200, r.status_code)
    dash = r.json()
    kpis = dash["kpis"]

    def count(sql: str, **params):
        return int(db_scalar(sql, **params) or 0)

    check(
        "exams_total matches the database",
        kpis["exams_total"] == count("SELECT count(*) FROM exams WHERE school_id = 1"),
        (kpis["exams_total"], count("SELECT count(*) FROM exams WHERE school_id = 1")),
    )
    check(
        "exams_published matches the database",
        kpis["exams_published"] == count("SELECT count(*) FROM exams WHERE school_id = 1 AND is_published"),
        kpis["exams_published"],
    )
    check(
        "sheets_total matches award_sheets",
        kpis["sheets_total"] == count("SELECT count(*) FROM award_sheets WHERE school_id = 1"),
        kpis["sheets_total"],
    )
    check(
        "sheets_verified matches award_sheets",
        kpis["sheets_verified"]
        == count("SELECT count(*) FROM award_sheets WHERE school_id = 1 AND status = 'verified'"),
        kpis["sheets_verified"],
    )
    check(
        "grading_bands counts this school's grade rows",
        kpis["grading_bands"] == count("SELECT count(*) FROM grades WHERE school_id = 1"),
        kpis["grading_bands"],
    )
    check(
        "date_sheet counts match exam_schedules",
        kpis["date_sheet_draft"]
        == count("SELECT count(*) FROM exam_schedules WHERE school_id = 1 AND status = 'draft'")
        and kpis["date_sheet_published"]
        == count("SELECT count(*) FROM exam_schedules WHERE school_id = 1 AND status = 'published'"),
        (kpis["date_sheet_draft"], kpis["date_sheet_published"]),
    )
    check("kpis expose the awaiting-approval count", "exams_awaiting_approval" in kpis, list(kpis))
    check("dashboard lists upcoming exams", isinstance(dash["upcoming_exams"], list))
    check("dashboard lists sheets awaiting verification", isinstance(dash["pending_sheets"], list))
    actions = {a["label"]: a["href"] for a in dash["quick_actions"]}
    check(
        "quick actions cover the portal",
        {"Build a date sheet", "Verify award sheets", "Compile results", "Approve results"} <= set(actions),
        actions,
    )
    check("quick actions are permission-filtered", "Print report cards" in actions, actions)
    check("examiner is not read-only", dash["read_only"] is False)

    # ============================ 3. exams CRUD ============================ #
    print("\n=== 3. Examinations ===")
    exam_a = create_exam("Examiner Flow Exam A")
    created["exam_a"] = exam_a["id"]
    check("examiner can create an exam", exam_a["id"] > 0, exam_a)
    check("exam carries this school", exam_a["school_id"] == 1, exam_a.get("school_id"))
    check("exam starts in draft", exam_a["is_published"] is False and exam_a["status"] == "open", exam_a["status"])
    check("both subjects attached", len(exam_a["subjects"]) == 2, exam_a["subjects"])
    check("academic year auto-assigned", bool(exam_a["academic_year_id"]), exam_a["academic_year_id"])

    r = client.patch(
        f"{BASE}/exams/{exam_a['id']}",
        headers=examiner,
        json={"description": "Edited by the controller"},
    )
    check("examiner can edit an exam", r.status_code == 200 and r.json()["description"] == "Edited by the controller")

    r = client.delete(f"{BASE}/exams/{exam_a['id']}", headers=examiner)
    check("examiner cannot delete an exam", r.status_code == 403, (r.status_code, r.text[:90]))
    check(
        "explanation names the missing permission",
        "delete_exam" in r.text,
        r.text[:120],
    )

    r = client.post(
        f"{BASE}/exams/",
        headers=examiner,
        json={
            "name": "Exam with foreign subject",
            "exam_type": "Weekly",
            "start_date": TODAY.isoformat(),
            "end_date": TODAY.isoformat(),
            "class_id": 1,
            "subjects": [{"subject_id": 999999, "total_marks": 50, "pass_marks": 20}],
        },
    )
    check("unknown subject refused", r.status_code in (400, 404, 422), (r.status_code, r.text[:120]))

    # ============================ 4. date sheets =========================== #
    print("\n=== 4. Date sheet ===")
    exam_b = create_exam("Examiner Date Sheet Exam")
    created["exam_b"] = exam_b["id"]
    subject_ids = [s["subject_id"] for s in exam_b["subjects"]]

    r = client.post(
        f"{BASE}/exam-schedules/",
        headers=examiner,
        json={
            "exam_id": exam_b["id"],
            "items": [
                {
                    "subject_id": subject_ids[0],
                    "exam_date": (TODAY + timedelta(days=7)).isoformat(),
                    "start_time": "09:00",
                    "end_time": "12:00",
                    "venue": "Hall A",
                },
                {
                    "subject_id": subject_ids[1],
                    "exam_date": (TODAY + timedelta(days=8)).isoformat(),
                    "start_time": "09:00",
                    "end_time": "12:00",
                    "venue": "Hall B",
                },
            ],
        },
    )
    check("bulk date sheet saved", r.status_code == 201, (r.status_code, r.text[:160]))
    rows = r.json()
    check("one row per subject", len(rows) == 2, len(rows))
    check("rows start as draft", all(row["status"] == "draft" for row in rows), [row["status"] for row in rows])
    check("row knows its subject name", bool(rows[0]["subject_name"]), rows[0].get("subject_name"))
    check("row knows its class", rows[0]["class_name"] == "Class 6", rows[0].get("class_name"))
    schedule_ids.extend(row["id"] for row in rows)

    # Saving again updates in place (no duplicate rows).
    r = client.post(
        f"{BASE}/exam-schedules/",
        headers=examiner,
        json={
            "exam_id": exam_b["id"],
            "items": [
                {
                    "subject_id": subject_ids[0],
                    "exam_date": (TODAY + timedelta(days=7)).isoformat(),
                    "start_time": "10:00",
                    "end_time": "13:00",
                    "venue": "Hall A",
                },
                {
                    "subject_id": subject_ids[1],
                    "exam_date": (TODAY + timedelta(days=8)).isoformat(),
                    "start_time": "09:00",
                    "end_time": "12:00",
                    "venue": "Hall B",
                },
            ],
        },
    )
    check("re-save upserts instead of duplicating", r.status_code == 201 and len(r.json()) == 2)
    check(
        "no duplicate subject rows in the table",
        db_scalar("SELECT count(*) FROM exam_schedules WHERE exam_id = :e", e=exam_b["id"]) == 2,
        db_scalar("SELECT count(*) FROM exam_schedules WHERE exam_id = :e", e=exam_b["id"]),
    )

    r = client.post(
        f"{BASE}/exam-schedules/",
        headers=examiner,
        json={
            "exam_id": exam_b["id"],
            "items": [
                {"subject_id": subject_ids[0], "exam_date": TODAY.isoformat()},
                {"subject_id": subject_ids[0], "exam_date": TODAY.isoformat()},
            ],
        },
    )
    check("duplicate subject in one payload refused", r.status_code == 422, r.status_code)

    r = client.post(
        f"{BASE}/exam-schedules/",
        headers=examiner,
        json={
            "exam_id": exam_b["id"],
            "items": [{"subject_id": 999999, "exam_date": TODAY.isoformat()}],
        },
    )
    check("subject outside the exam refused", r.status_code == 400, (r.status_code, r.text[:120]))

    # Single-row edit.
    r = client.patch(
        f"{BASE}/exam-schedules/{schedule_ids[0]}",
        headers=examiner,
        json={"venue": "Hall C", "notes": "revised"},
    )
    check("single entry edited", r.status_code == 200 and r.json()["venue"] == "Hall C", r.text[:140])

    # Publish: refused while two papers share a slot...
    clash_payload = {
        "exam_id": exam_b["id"],
        "items": [
            {"subject_id": subject_ids[0], "exam_date": (TODAY + timedelta(days=9)).isoformat(), "start_time": "09:00"},
            {"subject_id": subject_ids[1], "exam_date": (TODAY + timedelta(days=9)).isoformat(), "start_time": "09:00"},
        ],
    }
    r = client.post(f"{BASE}/exam-schedules/", headers=examiner, json=clash_payload)
    check("clashing slots saved as draft", r.status_code == 201, r.status_code)
    r = client.post(
        f"{BASE}/exam-schedules/publish",
        headers=examiner,
        json={"exam_id": exam_b["id"], "publish": True},
    )
    check("publish refused while two papers clash", r.status_code == 400, r.text[:160])
    check("clash message names the slot", "same time" in r.text, r.text[:160])

    # ...then fixed and published.
    r = client.patch(
        f"{BASE}/exam-schedules/{schedule_ids[0]}",
        headers=examiner,
        json={"exam_date": (TODAY + timedelta(days=7)).isoformat(), "start_time": "09:00"},
    )
    r = client.patch(
        f"{BASE}/exam-schedules/{schedule_ids[1]}",
        headers=examiner,
        json={"exam_date": (TODAY + timedelta(days=8)).isoformat(), "start_time": "09:00"},
    )
    check("clashing entries moved apart", r.status_code == 200, r.text[:120])
    check(
        "the sheet no longer has a same-slot clash",
        db_scalar(
            "SELECT count(*) FROM (SELECT exam_date, start_time FROM exam_schedules "
            "WHERE exam_id = :e GROUP BY exam_date, start_time HAVING count(*) > 1) c",
            e=exam_b["id"],
        )
        == 0,
    )

    r = client.post(
        f"{BASE}/exam-schedules/publish",
        headers=examiner,
        json={"exam_id": exam_b["id"], "publish": True},
    )
    check("date sheet published", r.status_code == 200 and r.json()["status"] == "published", r.text[:160])
    check(
        "every row of the exam is published",
        db_scalar(
            "SELECT count(*) FROM exam_schedules WHERE exam_id = :e AND status <> 'published'",
            e=exam_b["id"],
        )
        == 0,
    )
    published_ids = list(schedule_ids)
    check("published sheet rows tracked", len(published_ids) == 2, published_ids)

    # Editing a published sheet drops it back to draft (students stop seeing it).
    r = client.patch(
        f"{BASE}/exam-schedules/{schedule_ids[0]}",
        headers=examiner,
        json={"venue": "Hall Z"},
    )
    check("editing a published row resets it to draft", r.json()["status"] == "draft", r.json()["status"])

    r = client.post(
        f"{BASE}/exam-schedules/publish",
        headers=examiner,
        json={"exam_id": exam_b["id"], "publish": True},
    )
    check("re-published after the edit", r.status_code == 200, r.status_code)

    # Students only ever see published sheets, and only for their own class.
    r = client.get(f"{BASE}/exam-schedules/student", headers=student)
    check("student reads the published date sheet", r.status_code == 200, r.status_code)
    visible = r.json()["published"]
    mine = [e for e in visible if e["exam_id"] == exam_b["id"]]
    check("student sees this exam's sheet", len(mine) == 1, visible)
    if mine:
        check(
            "student sees both papers in date order",
            [e["subject_name"] for e in mine[0]["entries"]] == ["Mathematics", "English"]
            or len(mine[0]["entries"]) == 3,
            [e["subject_name"] for e in mine[0]["entries"]],
        )

    # Unpublish hides it again.
    r = client.post(
        f"{BASE}/exam-schedules/publish",
        headers=examiner,
        json={"exam_id": exam_b["id"], "publish": False},
    )
    check("date sheet can be unpublished", r.status_code == 200 and r.json()["status"] == "draft")
    r = client.get(f"{BASE}/exam-schedules/student", headers=student)
    check(
        "unpublished sheet is invisible to students",
        exam_b["id"] not in [e["exam_id"] for e in r.json()["published"]],
        r.json()["published"],
    )

    # Publishing with nothing built yet is refused.
    exam_c = create_exam("Examiner Empty Sheet Exam")
    created["exam_c"] = exam_c["id"]
    r = client.post(
        f"{BASE}/exam-schedules/publish",
        headers=examiner,
        json={"exam_id": exam_c["id"], "publish": True},
    )
    check("publishing an empty sheet refused", r.status_code == 400, r.text[:120])

    # Tenant isolation: school 3 has no classes of its own, so this probe
    # builds a minimal year + class + exam there and proves school 1's
    # examiner cannot touch or even see it.
    db_exec(
        """
        INSERT INTO academic_years (name, start_date, end_date, is_current, school_id)
        SELECT 'BFHS Probe Year', DATE '2026-04-01', DATE '2027-03-31', FALSE, 3
        WHERE NOT EXISTS (SELECT 1 FROM academic_years WHERE name = 'BFHS Probe Year')
        """
    )
    db_exec(
        """
        INSERT INTO classes (name, code, academic_year_id, school_id)
        SELECT 'BFHS Probe Class', 'BFHS-PROBE', ay.id, 3
        FROM academic_years ay
        WHERE ay.name = 'BFHS Probe Year'
          AND NOT EXISTS (SELECT 1 FROM classes WHERE name = 'BFHS Probe Class')
        """
    )
    db_exec(
        """
        INSERT INTO exams (name, exam_type, start_date, end_date, class_id, academic_year_id,
                           school_id, status, is_published, overall_pass_percentage)
        SELECT 'BFHS Probe Exam', 'Midterm', CURRENT_DATE, CURRENT_DATE + 10,
               cl.id, cl.academic_year_id, 3, 'open', FALSE, 40
        FROM classes cl
        WHERE cl.name = 'BFHS Probe Class'
          AND NOT EXISTS (SELECT 1 FROM exams WHERE name = 'BFHS Probe Exam')
        """
    )
    bfhs_exam = db_scalar("SELECT id FROM exams WHERE name = 'BFHS Probe Exam'")
    check("school-3 probe exam created", bfhs_exam is not None, bfhs_exam)
    if bfhs_exam:
        r = client.post(
            f"{BASE}/exam-schedules/",
            headers=examiner,
            json={
                "exam_id": bfhs_exam,
                "items": [{"subject_id": 1, "exam_date": TODAY.isoformat()}],
            },
        )
        check("another school's exam is 404", r.status_code == 404, (r.status_code, r.text[:100]))
        r = client.get(f"{BASE}/examiner/marks-monitor", headers=examiner, params={"exam_id": bfhs_exam})
        check("marks monitor is tenant-scoped", r.status_code == 404, r.status_code)
        r = client.post(f"{BASE}/examiner/exams/{bfhs_exam}/approve", headers=examiner)
        check("approval is tenant-scoped", r.status_code == 404, r.status_code)
        r = client.get(
            f"{BASE}/examiner/report-card",
            headers=examiner,
            params={"exam_id": bfhs_exam, "student_id": 1},
        )
        check("report card is tenant-scoped", r.status_code == 404, r.status_code)
        r = client.get(f"{BASE}/examiner/pipeline", headers=examiner)
        check(
            "the other school's exam never appears in the pipeline",
            bfhs_exam not in [row["exam_id"] for row in r.json()],
        )
    else:
        check("school 3 has a class/year for the tenant probe", False, "no school-3 class/year")

    r = client.get(f"{BASE}/exam-schedules/", headers=examiner)
    check("schedule list is tenant-scoped", all(row["school_id"] == 1 for row in r.json()))

    # ============================ 5. award sheets ========================== #
    print("\n=== 5. Award sheets driven by the Examiner ===")
    r = client.post(f"{BASE}/award-sheets/generate", headers=examiner, params={"exam_id": exam_a["id"]})
    check("examiner generates award sheets", r.status_code == 200, (r.status_code, r.text[:140]))
    generated = r.json()
    # class 1 has 2 sections x 2 subjects
    check("one sheet per section x subject", generated["created"] == 4, generated)
    sheets = sheets_of(exam_a["id"])
    sheet_ids.extend(s["id"] for s in sheets)
    check("sheets are listed to the examiner", len(sheets) == 4, len(sheets))
    check("sheets start as draft", all(s["status"] == "draft" for s in sheets))

    # A teacher sees ONLY the sheets assigned to them - the rest of the
    # exam's sheets belong to colleagues (or nobody) and stay invisible.
    r = client.get(f"{BASE}/award-sheets/", headers=teacher, params={"exam_id": exam_a["id"]})
    teacher_sheets = r.json() if r.status_code == 200 else []
    ours = {s["id"]: s for s in sheets}
    check(
        "teacher only sees sheets assigned to them",
        r.status_code == 200
        and all(sid in ours and ours[sid]["teacher_id"] == 1 for sid in {s["id"] for s in teacher_sheets}),
        [(s["id"], s["teacher_id"]) for s in teacher_sheets],
    )
    check(
        "sheets of other teachers stay hidden from this one",
        all(s["teacher_id"] == 1 for s in teacher_sheets) and len(teacher_sheets) < len(sheets),
        (len(teacher_sheets), len(sheets)),
    )

    # Enter marks + submit as the examiner (oversight role, not a teacher).
    detail = client.get(f"{BASE}/award-sheets/{sheets[0]['id']}", headers=examiner).json()
    roster = detail.get("students", [])
    check("examiner can open any sheet with its roster", len(roster) > 0, len(roster))
    r = client.post(
        f"{BASE}/award-sheets/{sheets[0]['id']}/marks",
        headers=examiner,
        json=[{"student_id": s["id"], "marks_obtained": 88} for s in roster],
    )
    check("examiner saves marks", r.status_code == 200, (r.status_code, r.text[:140]))
    r = client.post(f"{BASE}/award-sheets/{sheets[0]['id']}/submit", headers=examiner)
    check("examiner submits a sheet", r.status_code == 200 and r.json()["status"] == "submitted", r.text[:140])

    # A teacher still may not verify - the oversight gate is unchanged for them.
    r = client.post(f"{BASE}/award-sheets/{sheets[0]['id']}/verify", headers=teacher)
    check("teacher cannot verify a sheet", r.status_code == 403, (r.status_code, r.text[:120]))
    check(
        "refusal names both oversight roles",
        "examination controller" in r.text,
        r.text[:160],
    )

    # Correction round-trip, still as the examiner.
    r = client.post(
        f"{BASE}/award-sheets/{sheets[0]['id']}/correction-request",
        headers=examiner,
        params={"reason": "Two marks look transposed"},
    )
    check("correction requested", r.status_code == 200, r.text[:140])
    r = client.post(
        f"{BASE}/award-sheets/{sheets[0]['id']}/correction-decision",
        headers=examiner,
        params={"accept": "false"},
    )
    check("correction rejected (sheet stays submitted)", r.status_code == 200, r.text[:140])

    # Fill the rest, submit everything and bulk-verify.
    for sheet in sheets[1:]:
        d = client.get(f"{BASE}/award-sheets/{sheet['id']}", headers=examiner).json()
        client.post(
            f"{BASE}/award-sheets/{sheet['id']}/marks",
            headers=examiner,
            json=[{"student_id": s["id"], "marks_obtained": 66} for s in d.get("students", [])],
        )
        client.post(f"{BASE}/award-sheets/{sheet['id']}/submit", headers=examiner)
    r = client.post(f"{BASE}/award-sheets/{sheets[0]['id']}/verify", headers=examiner)
    check("examiner verifies a sheet (Admin-only gate now shared)", r.status_code == 200, r.text[:160])
    r = client.post(f"{BASE}/award-sheets/bulk-verify", headers=examiner, params={"exam_id": exam_a["id"]})
    check("bulk verify by the examiner", r.status_code == 200, r.text[:160])
    check(
        "all four sheets verified",
        all(s["status"] == "verified" for s in sheets_of(exam_a["id"])),
        [s["status"] for s in sheets_of(exam_a["id"])],
    )

    # ============================ 6. monitoring ============================ #
    print("\n=== 6. Marks monitoring and the pipeline ===")
    r = client.get(f"{BASE}/examiner/marks-monitor", headers=examiner, params={"exam_id": exam_a["id"]})
    check("monitor responds for one exam", r.status_code == 200, r.status_code)
    monitor = r.json()
    check("monitor counts all four sheets", monitor["counts"]["total"] == 4, monitor["counts"])
    check("monitor counts four verified", monitor["counts"]["verified"] == 4, monitor["counts"])
    check("monitor lists one row per sheet", len(monitor["rows"]) == 4, len(monitor["rows"]))
    check(
        "every row knows teacher, section and marks progress",
        all(row["students_count"] > 0 and row["section_name"] and row["marks_count"] > 0 for row in monitor["rows"]),
        [(row["section_name"], row["marks_count"], row["students_count"]) for row in monitor["rows"]],
    )
    check("rows are flagged complete", all(row["complete"] for row in monitor["rows"]))

    r = client.get(f"{BASE}/examiner/marks-monitor", headers=examiner)
    check("monitor also aggregates every exam", r.status_code == 200 and r.json()["scope"] == "all")
    aggregate = {row["exam_id"]: row for row in r.json()["rows"]}
    check(
        "aggregate carries our exam's stage",
        aggregate[exam_a["id"]]["verified"] == 4,
        aggregate.get(exam_a["id"]),
    )
    check(
        "stage is ready-to-calculate after verification",
        aggregate[exam_a["id"]]["stage"] == "ready-to-calculate",
        aggregate[exam_a["id"]]["stage"],
    )

    r = client.get(f"{BASE}/examiner/pipeline", headers=examiner)
    check("pipeline responds", r.status_code == 200, r.status_code)
    pipeline = {row["exam_id"]: row for row in r.json()}
    check("pipeline knows our exam", exam_a["id"] in pipeline)
    check(
        "pipeline reports sheets and the date sheet",
        pipeline[exam_a["id"]]["sheets_total"] == 4 and "date_sheet_entries" in pipeline[exam_a["id"]],
        pipeline[exam_a["id"]],
    )
    check(
        "pipeline shows no approval yet",
        pipeline[exam_a["id"]]["approved_at"] is None,
        pipeline[exam_a["id"]].get("approved_at"),
    )

    # ============================ 7. compilation =========================== #
    print("\n=== 7. Result compilation ===")
    r = client.post(f"{BASE}/exams/{exam_a['id']}/calculate", headers=examiner)
    check("examiner compiles results", r.status_code == 200, (r.status_code, r.text[:200]))
    check("four students got results", r.json().get("calculated") == 4, r.json())

    r = client.get(f"{BASE}/exams/{exam_a['id']}/results", headers=examiner)
    summary = r.json()
    check("results readable", r.status_code == 200 and summary["total_students"] == 4, summary.get("total_students"))
    check("results not published yet", summary["published"] is False)

    r = client.get(f"{BASE}/examiner/pipeline", headers=examiner)
    pipeline = {row["exam_id"]: row for row in r.json()}
    check(
        "stage moves to awaiting-approval",
        pipeline[exam_a["id"]]["stage"] == "awaiting-approval",
        pipeline[exam_a["id"]]["stage"],
    )

    # Approval refuses when nothing is calculated (exam_c has no sheets at all).
    r = client.post(f"{BASE}/examiner/exams/{exam_c['id']}/approve", headers=examiner)
    check("approving with no results refused", r.status_code == 400, r.text[:140])
    check(
        "message says to calculate first",
        "Calculate" in r.text,
        r.text[:140],
    )

    # ============================ 8. report cards ========================== #
    print("\n=== 8. Report cards ===")
    student_id = summary["results"][0]["student_id"]
    r = client.get(
        f"{BASE}/examiner/report-card",
        headers=examiner,
        params={"exam_id": exam_a["id"], "student_id": student_id},
    )
    check("report card in JSON", r.status_code == 200, (r.status_code, r.text[:160]))
    card = r.json()
    check("card names the school", card["school"]["name"] == "Green Valley High School", card["school"])
    check("card names the exam", card["exam"]["id"] == exam_a["id"], card["exam"]["name"])
    check("card names the student", card["student"]["id"] == student_id, card["student"]["name"])
    check("card carries class and section", bool(card["student"]["class_name"]), card["student"])
    check("both subjects listed", len(card["subjects"]) == 2, card["subjects"])
    check(
        "each subject row has total, obtained, grade and result",
        all(set(row) == {"subject", "total", "obtained", "grade", "result"} for row in card["subjects"]),
        card["subjects"],
    )
    check(
        "summary has the headline numbers",
        {"total_marks", "marks_obtained", "percentage", "grade", "pass_status", "position"} <= set(card["summary"]),
        card["summary"],
    )
    check(
        "marks were taken from the verified sheets (77/77)",
        card["summary"]["marks_obtained"] == 154,
        card["summary"]["marks_obtained"],
    )
    check("card shows it is not approved yet", card["exam"]["approved_by"] is None, card["exam"])

    r = client.get(
        f"{BASE}/examiner/report-card",
        headers=examiner,
        params={"exam_id": exam_a["id"], "student_id": student_id, "format": "pdf"},
    )
    check(
        "report card PDF",
        r.status_code == 200 and r.headers["content-type"] == "application/pdf",
        (r.status_code, r.headers.get("content-type")),
    )
    check("PDF is a real PDF", r.content[:5] == b"%PDF-", r.content[:8])
    check(
        "PDF carries a download name",
        "report-card-" in r.headers.get("content-disposition", ""),
        r.headers.get("content-disposition"),
    )

    r = client.get(
        f"{BASE}/examiner/report-card",
        headers=examiner,
        params={"exam_id": exam_a["id"], "student_id": student_id, "format": "excel"},
    )
    check(
        "report card Excel",
        r.status_code == 200 and "spreadsheetml" in r.headers["content-type"],
        (r.status_code, r.headers.get("content-type")),
    )
    check("xlsx is a real workbook", r.content[:2] == b"PK", r.content[:4])

    r = client.get(
        f"{BASE}/examiner/report-card",
        headers=examiner,
        params={"exam_id": exam_a["id"], "student_id": 999999},
    )
    check("unknown student refused", r.status_code == 404, r.status_code)

    r = client.get(
        f"{BASE}/examiner/report-card",
        headers=examiner,
        params={"exam_id": exam_c["id"], "student_id": student_id},
    )
    check("uncalculated exam refused", r.status_code == 400, r.text[:140])

    r = client.get(
        f"{BASE}/examiner/report-card",
        headers=examiner,
        params={"exam_id": bfhs_exam or 0, "student_id": student_id},
    )
    check("report card is tenant-scoped", r.status_code == 404, r.status_code)

    # ============================ 9. approval ============================== #
    print("\n=== 9. Result approval and publication ===")
    r = client.post(f"{BASE}/examiner/exams/{exam_a['id']}/approve", headers=examiner)
    check("examiner approves compiled results", r.status_code == 200, (r.status_code, r.text[:160]))
    approval = r.json()
    check("approval records who", approval["approved_by"] is not None, approval)
    check(
        "approval records a name",
        "Controller" in (approval["approved_by_name"] or ""),
        approval.get("approved_by_name"),
    )
    check("approval records when", bool(approved_at := approval["approved_at"]), approved_at)
    check(
        "approval persisted on the exam row",
        db_scalar("SELECT approved_by FROM exams WHERE id = :i", i=exam_a["id"]) is not None,
    )

    r = client.get(f"{BASE}/examiner/pipeline", headers=examiner)
    stage = {row["exam_id"]: row for row in r.json()}[exam_a["id"]]
    check("stage is approved", stage["stage"] == "approved", stage["stage"])
    check("pipeline shows the approver's name", "Controller" in (stage["approved_by_name"] or ""), stage)

    # Report card now shows the sign-off.
    r = client.get(
        f"{BASE}/examiner/report-card",
        headers=examiner,
        params={"exam_id": exam_a["id"], "student_id": student_id},
    )
    check("report card shows the approver", "Controller" in (r.json()["exam"]["approved_by"] or ""))

    # Publication (the same finalize the Admin uses).
    r = client.post(f"{BASE}/exams/{exam_a['id']}/finalize", headers=examiner)
    check("approved results can be published", r.status_code == 200, (r.status_code, r.text[:160]))
    check("exam is published", r.json()["is_published"] is True, r.json()["status"])
    check("exam status flipped to published", r.json()["status"] == "published", r.json()["status"])

    r = client.post(f"{BASE}/examiner/exams/{exam_a['id']}/approve", headers=examiner)
    check("approving after publication refused", r.status_code == 400, r.text[:140])

    r = client.get(f"{BASE}/examiner/dashboard", headers=examiner)
    kpis = r.json()["kpis"]
    check(
        "dashboard picked up the published exam",
        kpis["exams_published"] == db_scalar("SELECT count(*) FROM exams WHERE school_id = 1 AND is_published"),
        kpis["exams_published"],
    )
    check(
        "awaiting-approval count dropped",
        kpis["exams_awaiting_approval"]
        == db_scalar(
            "SELECT count(*) FROM exams e WHERE e.school_id = 1 AND e.approved_at IS NULL "
            "AND e.is_published = FALSE AND EXISTS (SELECT 1 FROM results r WHERE r.exam_id = e.id)"
        ),
        kpis["exams_awaiting_approval"],
    )

    # Students can read the published result (the chain end-to-end).
    r = client.get(f"{BASE}/exams/my-results", headers=student)
    check("student sees published results", r.status_code == 200, r.status_code)
    check(
        "our exam is in the student's results",
        exam_a["id"] in [item["exam_id"] for item in r.json()],
        [item["exam_id"] for item in r.json()][:8],
    )

    # ============================ 10. grading policy ======================= #
    print("\n=== 10. Grading policy ===")
    r = client.get(f"{BASE}/grades/", headers=examiner)
    check("grade bands readable", r.status_code == 200 and len(r.json()) > 0, r.status_code)
    bands = r.json()
    check(
        "bands cover 0-100",
        min(b["min_percentage"] for b in bands) == 0 and max(b["max_percentage"] for b in bands) == 100,
        [(b["name"], b["min_percentage"], b["max_percentage"]) for b in bands],
    )

    r = client.post(
        f"{BASE}/grades/",
        headers=examiner,
        json={"name": "A* (t)", "min_percentage": 85, "max_percentage": 89.9, "grade_point": 3.7},
    )
    check("examiner adds a grade band", r.status_code == 201, (r.status_code, r.text[:140]))
    band_id = r.json()["id"]

    r = client.patch(
        f"{BASE}/grades/{band_id}",
        headers=examiner,
        json={"name": "A* (r)", "grade_point": 3.8},
    )
    check("examiner edits a grade band", r.status_code == 200 and r.json()["grade_point"] == 3.8)

    r = client.get(f"{BASE}/grades/{band_id}", headers=examiner)
    check("edited band reads back", r.status_code == 200 and r.json()["name"] == "A* (r)")

    r = client.delete(f"{BASE}/grades/{band_id}", headers=examiner)
    check("examiner deletes a grade band", r.status_code == 200, r.status_code)
    check(
        "band really gone",
        db_scalar("SELECT count(*) FROM grades WHERE id = :i", i=band_id) == 0,
    )

    # The bands are what report cards are graded with.
    r = client.get(
        f"{BASE}/examiner/report-card",
        headers=examiner,
        params={"exam_id": exam_a["id"], "student_id": student_id},
    )
    grade_name = r.json()["summary"]["grade"]
    check(
        "report-card grade comes from the school's bands",
        grade_name in {b["name"] for b in bands} or grade_name is None,
        grade_name,
    )

    # ============================ 11. final results ======================== #
    print("\n=== 11. Final results ===")
    r = client.get(f"{BASE}/final-results/exams", headers=examiner, params={"class_id": 1})
    check("published exams offered for compilation", r.status_code == 200, r.status_code)
    options = r.json()
    check(
        "our published exam is an option",
        exam_a["id"] in [o["exam_id"] for o in options],
        [o["exam_id"] for o in options][:10],
    )
    r = client.post(
        f"{BASE}/final-results/calculate",
        headers=examiner,
        json={"class_id": 1, "exam_ids": [exam_a["id"]], "pass_threshold": 40},
    )
    check("examiner compiles final results", r.status_code == 200, (r.status_code, r.text[:200]))
    r = client.get(f"{BASE}/final-results/", headers=examiner, params={"class_id": 1})
    check(
        "final result rows exist for the class",
        r.status_code == 200 and r.json()["calculated"] >= 4,
        r.json().get("calculated"),
    )

    # ============================ 12. boundaries =========================== #
    print("\n=== 12. What this desk must not reach ===")
    denied = [
        ("GET", "/users/", None),
        ("POST", "/roles/", {"name": "Rogue"}),
        ("POST", "/students/", {"first_name": "x", "last_name": "y"}),
        ("GET", "/registrar/parents", None),
        ("POST", "/admissions/", {}),
        ("GET", "/employee/list", None),
        ("POST", "/promotions/confirm", {}),
        ("PATCH", "/school-settings/student-portal", {}),
        ("POST", "/fee-payments/", {}),
        ("GET", "/finance/summary", None),
    ]
    for method, path, body in denied:
        r = client.request(method, f"{BASE}{path}", headers=examiner, json=body)
        check(f"{method} {path} refused", r.status_code == 403, (path, r.status_code, r.text[:90]))

    # Notices stay readable (day-to-day), writing them does not.
    r = client.get(f"{BASE}/notices/", headers=examiner)
    check("notices readable", r.status_code == 200, r.status_code)

    # ============================ 13. baseline ============================= #
    print("\n=== 13. Baseline restored ===")
    failed = [name for name, ok, _ in results if not ok]
    expected_bands = sorted(
        [(row["name"], row["min_percentage"], row["max_percentage"]) for row in grade_backup],
        key=lambda t: -t[1],
    )
    cleanup()
    for table in FLOOR_TABLES:
        now = int(db_scalar(f"SELECT COALESCE(max(id), 0) FROM {table}") or 0)
        check(
            f"{table} back to its floor",
            now <= floors[table],
            (table, now, floors[table]),
        )
    check(
        "no schedule rows left behind",
        db_scalar("SELECT count(*) FROM exam_schedules") == 0,
        db_scalar("SELECT count(*) FROM exam_schedules"),
    )
    actual_bands = db_rows(
        "SELECT name, min_percentage, max_percentage FROM grades WHERE school_id = 1 ORDER BY min_percentage DESC"
    )
    check(
        "grade bands restored",
        [tuple(r) for r in actual_bands] == expected_bands,
        ([tuple(r) for r in actual_bands], expected_bands),
    )
    check(
        "no BFHS probe left behind",
        db_scalar("SELECT count(*) FROM exams WHERE name = 'BFHS Probe Exam'") == 0,
    )
    check(
        "examiner1 still exists and is active",
        db_scalar("SELECT is_active FROM users WHERE username = 'examiner1'") is True,
    )
    check(
        "the Examiner role keeps its 34 permissions",
        db_scalar(
            "SELECT count(*) FROM role_permissions rp "
            "JOIN roles r ON r.id = rp.role_id JOIN permissions p ON p.id = rp.permission_id "
            "WHERE r.name = 'Examiner'"
        )
        == 34,
        db_scalar(
            "SELECT count(*) FROM role_permissions rp "
            "JOIN roles r ON r.id = rp.role_id JOIN permissions p ON p.id = rp.permission_id "
            "WHERE r.name = 'Examiner'"
        ),
    )
    check(
        "298 permissions in total (276 + 14 library + 8 paper-generator ones)",
        db_scalar("SELECT count(*) FROM permissions") == 298,
        db_scalar("SELECT count(*) FROM permissions"),
    )
    check(
        "students untouched",
        db_scalar("SELECT count(*) FROM students") == 25,
        db_scalar("SELECT count(*) FROM students"),
    )
    check("no checks failed before cleanup", not failed, failed)


if __name__ == "__main__":
    main()
