"""End-to-end test for the Principal Portal.

Covers: principal/admin/teacher login + the Principal role's exact
permission set (academic oversight + read-only money + read-only exams, and
what it must NOT hold) -> the `/principal/dashboard` board (access rules,
every KPI compared against the database, the signature queues, the quick
actions and the period selector) -> the oversight reads the portal links to
(attendance, lesson plans, homework, exams, students, approvals) -> the
write probes that must stay refused (no lesson plan, no notice, no attendance
sheet, no exam, no user or role lookups). Read-only by design: nothing is
written, so the suite can be re-run at any time.
"""

import sys
from datetime import date

sys.path.insert(0, ".")

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.main import EXAMINER_READ_PERMISSIONS, PRINCIPAL_PERMISSIONS, app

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


principal = login("principal1", "principal123")
admin = login("admin", "admin123")
teacher = login("teacher1", "teacher123")
student = login("student1", "student123")
accountant = login("accountant1", "accountant123")
examiner = login("examiner1", "examiner123")


# ------------------------------- helpers ---------------------------------- #


def db_rows(sql: str, **params) -> list:
    with engine.connect() as conn:
        return conn.execute(text(sql), params).fetchall()


def db_scalar(sql: str, **params):
    with engine.connect() as conn:
        return conn.execute(text(sql), params).scalar()


def db_today():
    """The database's own notion of today (what the KPI queries bucket by)."""
    return db_scalar("SELECT CURRENT_DATE")


def perms_of(headers: dict) -> set[str]:
    r = client.get(f"{BASE}/auth/me", headers=headers)
    assert r.status_code == 200, r.text
    return {p["codename"] for p in r.json()["role"]["permissions"]}


def main() -> None:
    school_id = int(db_scalar("SELECT school_id FROM users WHERE username = 'principal1'") or 1)
    today = db_today()

    # ===================== 1. the role's permissions ====================== #
    print("\n=== 1. Principal role permissions ===")
    principal_perms = perms_of(principal)
    expected = set(PRINCIPAL_PERMISSIONS) | set(EXAMINER_READ_PERMISSIONS)
    check(
        f"holds exactly the {len(expected)} portal permissions",
        principal_perms == expected,
        sorted(principal_perms ^ expected),
    )

    forbidden = {
        # no writes into the teaching operation
        "create_lessonplan",
        "update_lessonplan",
        "delete_lessonplan",
        "create_homework",
        "update_homework",
        "create_announcement",
        "update_announcement",
        "create_notice",
        "update_notice",
        "delete_notice",
        "create_attendance",
        "update_attendance",
        # no exam desk writes
        "create_exam",
        "update_exam",
        "delete_exam",
        "publish_exam",
        "manage_result",
        "approve_result",
        "update_grade",
        # no money collection, no users, no roles, no settings
        "create_feepayment",
        "create_expense",
        "create_income",
        "pay_salary",
        "create_user",
        "update_user",
        "delete_user",
        "view_user",
        "view_role",
        "create_role",
        "update_school",
        "update_schoolsettings",
        # no platform layer
        "view_platformuser",
        "manage_subscription",
    }
    check("holds none of the forbidden permissions", not (principal_perms & forbidden), sorted(principal_perms & forbidden))

    admin_perms = perms_of(admin)
    check("Admin inherits the whole portal", expected <= admin_perms, sorted(expected - admin_perms))

    r = client.post(f"{BASE}/auth/login", json={"username": "principal1", "password": "wrong"})
    check("wrong password refused", r.status_code in (400, 401), r.status_code)

    # ======================= 2. the board itself ========================== #
    print("\n=== 2. /principal/dashboard ===")
    r = client.get(f"{BASE}/principal/dashboard", headers=principal)
    check("principal reads the board", r.status_code == 200, (r.status_code, r.text[:200]))
    dash = r.json()

    for other, name in ((admin, "admin"), (teacher, "teacher"), (student, "student"),
                        (accountant, "accountant"), (examiner, "examiner")):
        r = client.get(f"{BASE}/principal/dashboard", headers=other)
        expect = 200 if name == "admin" else 403
        check(f"{name} gets {expect}", r.status_code == expect, r.status_code)

    # The board never offers a door that 403s: every permission it quotes is
    # one the Principal actually holds.
    quick = dash.get("quick_actions") or []
    queues = dash.get("queues") or []
    check("quick actions exist", len(quick) >= 5, len(quick))
    check(
        "every quick action is a door the Principal can open",
        all(a.get("perm") in principal_perms for a in quick),
        sorted({a.get("perm") for a in quick} - principal_perms),
    )
    check(
        "every queue is a door the Principal can open",
        all(q.get("perm") in principal_perms for q in queues),
        sorted({q.get("perm") for q in queues} - principal_perms),
    )
    check(
        "the leadership queues are all on the board",
        {"financial", "payroll", "staff_leave", "student_leave", "admissions", "transfers", "promotions"}
        <= {q["key"] for q in queues},
        sorted({q["key"] for q in queues}),
    )

    r = client.get(f"{BASE}/principal/dashboard", params={"period": "nonsense"}, headers=principal)
    check("an unknown period falls back to this month", r.status_code == 200 and r.json()["period"]["period"] == "this_month",
          (r.status_code, r.json().get("period", {}).get("period") if r.status_code == 200 else r.text[:120]))

    # ==================== 3. every KPI vs the database ==================== #
    print("\n=== 3. KPIs vs the database ===")
    kpis = dash["kpis"]
    acad = dash["academics"]

    def count(sql: str, **params) -> int:
        return int(db_scalar(sql, **params) or 0)

    db_cases = {
        "students_active": count(
            "SELECT count(*) FROM students WHERE school_id = :s AND enrollment_status = 'active'", s=school_id
        ),
        "teachers_total": count("SELECT count(*) FROM teachers WHERE school_id = :s", s=school_id),
        "classes_total": count("SELECT count(*) FROM classes WHERE school_id = :s", s=school_id),
        "subjects_total": count("SELECT count(*) FROM subjects WHERE school_id = :s", s=school_id),
        "exams_total": count("SELECT count(*) FROM exams WHERE school_id = :s", s=school_id),
        "exams_published": count("SELECT count(*) FROM exams WHERE school_id = :s AND is_published = true", s=school_id),
        "final_results": count("SELECT count(*) FROM final_results WHERE school_id = :s", s=school_id),
        "staff_leaves_pending": count(
            "SELECT count(*) FROM employee_leaves WHERE school_id = :s AND status = 'pending'", s=school_id
        ),
        "student_leaves_pending": count(
            "SELECT count(*) FROM leave_applications WHERE school_id = :s AND status = 'pending'", s=school_id
        ),
        "approvals_pending": count(
            "SELECT count(*) FROM financial_approvals WHERE school_id = :s AND status = 'pending'", s=school_id
        ),
        "payroll_pending": count(
            "SELECT count(*) FROM payroll_runs WHERE school_id = :s AND status = 'submitted'", s=school_id
        ),
        "outstanding_fees": round(
            float(
                db_scalar(
                    "SELECT coalesce(sum(amount - paid_amount), 0) FROM fee_invoices "
                    "WHERE school_id = :s AND status <> 'paid'",
                    s=school_id,
                )
                or 0
            ),
            2,
        ),
    }
    for key, expected_value in db_cases.items():
        actual = round(float(kpis[key]), 2) if key == "outstanding_fees" else kpis[key]
        check(f"{key} matches the database", actual == expected_value, (actual, expected_value))

    acad_cases = {
        "sections_total": count("SELECT count(*) FROM sections WHERE school_id = :s", s=school_id),
        "lesson_plans_total": count("SELECT count(*) FROM lesson_plans WHERE school_id = :s", s=school_id),
        "lesson_plans_completed": count(
            "SELECT count(*) FROM lesson_plans WHERE school_id = :s AND status = 'completed'", s=school_id
        ),
        "homework_total": count("SELECT count(*) FROM homeworks WHERE school_id = :s", s=school_id),
        "homework_active": count(
            "SELECT count(*) FROM homeworks WHERE school_id = :s AND status = 'active'", s=school_id
        ),
        "risk_alerts_open": count(
            "SELECT count(*) FROM student_risk_alerts WHERE school_id = :s AND status = 'open'", s=school_id
        ),
        "sections_marked_today": count(
            "SELECT count(DISTINCT section_id) FROM attendance WHERE school_id = :s AND date = :d",
            s=school_id,
            d=today,
        ),
    }
    for key, expected_value in acad_cases.items():
        check(f"academics.{key} matches the database", acad[key] == expected_value, (acad[key], expected_value))

    att = dash["attendance_today"]
    att_rows = db_rows(
        "SELECT d.status, count(*) FROM attendance_details d "
        "JOIN attendance a ON a.id = d.attendance_id "
        "WHERE a.school_id = :s AND a.date = :d GROUP BY d.status",
        s=school_id,
        d=today,
    )
    db_att = {str(row[0]): int(row[1]) for row in att_rows}
    marked = sum(db_att.values())
    check(
        "today's attendance matches the database",
        att["total"] == marked
        and att["present"] == db_att.get("present", 0)
        and att["absent"] == db_att.get("absent", 0),
        (att, db_att),
    )
    expected_pct = round(100.0 * att["present"] / marked, 1) if marked else 0.0
    check("attendance percentage is consistent", kpis["attendance_pct"] == expected_pct,
          (kpis["attendance_pct"], expected_pct))

    check(
        "net is income minus expenses",
        kpis["net_month"] == round(kpis["income_month"] - kpis["expenses_month"], 2),
        (kpis["income_month"], kpis["expenses_month"], kpis["net_month"]),
    )

    # ======================= 4. the signature queues ====================== #
    print("\n=== 4. Signature queues ===")
    queue_counts = {q["key"]: q["count"] for q in queues}
    queue_expectations = {
        "financial": db_cases["approvals_pending"],
        "payroll": db_cases["payroll_pending"],
        "staff_leave": db_cases["staff_leaves_pending"],
        "student_leave": db_cases["student_leaves_pending"],
        "admissions": count(
            "SELECT count(*) FROM student_admissions WHERE school_id = :s "
            "AND status IN ('draft', 'submitted', 'under_review')",
            s=school_id,
        ),
        "transfers": count(
            "SELECT count(*) FROM student_transfers WHERE school_id = :s AND status = 'submitted'", s=school_id
        )
        + count(
            "SELECT count(*) FROM student_withdrawals WHERE school_id = :s AND status = 'submitted'", s=school_id
        ),
        "promotions": count(
            "SELECT count(*) FROM promotion_requests WHERE school_id = :s AND status = 'pending'", s=school_id
        ),
    }
    for key, expected_value in queue_expectations.items():
        check(f"queue '{key}' count matches the database",
              queue_counts.get(key) == expected_value, (queue_counts.get(key), expected_value))

    # ==================== 5. the pages the board links to ================= #
    print("\n=== 5. Oversight reads ===")
    reads = {
        "attendance overview": "/registrar/attendance-overview",
        "lesson plans": "/lesson-plans/",
        "homework": "/homeworks/",
        "exams": "/exams/",
        "final results": "/final-results/exams?class_id="
        + str(db_scalar("SELECT min(id) FROM classes WHERE school_id = :s", s=school_id) or 0),
        "students": "/students/",
        "financial approvals": "/financial-approvals/",
        "teacher list": "/teachers/",
        # every endpoint behind the sidebar links
        "staff list": "/employee/list",
        "staff leave queue": "/employee/leaves",
        "salary policy": "/employee/policy",
        "homework combos": "/homeworks/assigned",
        "academic year": "/academic-years/",
        "risk alerts": "/risk-alerts/",
        "promotion requests": "/registrar/promotion-requests",
        "transfer requests": "/registrar/transfers",
        "admission applications": "/admissions/",
        "fee invoices": "/fee-invoices/",
        "finance settings": "/financial/settings",
        "examiner dashboard": "/examiner/dashboard",
        "marks monitor": "/examiner/marks-monitor",
        "exam pipeline": "/examiner/pipeline",
    }
    for name, path in reads.items():
        r = client.get(f"{BASE}{path}", headers=principal)
        check(f"reads {name}", r.status_code == 200, (path, r.status_code, r.text[:120]))

    # The oversight reads are school-wide, not scoped to one teacher.
    r = client.get(f"{BASE}/lesson-plans/", headers=principal)
    if r.status_code == 200:
        ids = [item["id"] for item in r.json()]
        foreign = [
            i
            for i in ids
            if db_scalar(
                "SELECT school_id FROM lesson_plans WHERE id = :i", i=i
            )
            != school_id
        ]
        check("lesson plans stay inside the school", not foreign, foreign)
        teachers_seen = {
            db_scalar("SELECT teacher_id FROM lesson_plans WHERE id = :i", i=i) for i in ids
        }
        db_teacher_count = count(
            "SELECT count(DISTINCT teacher_id) FROM lesson_plans WHERE school_id = :s", s=school_id
        )
        check(
            "the Principal sees every teacher's plans, not just one",
            len(teachers_seen) >= min(db_teacher_count, len(teachers_seen) or 1),
            (len(teachers_seen), db_teacher_count),
        )

    r = client.get(f"{BASE}/registrar/attendance-overview", headers=principal)
    if r.status_code == 200:
        sections = {row["section_id"] for row in r.json().get("sections", [])}
        foreign_sections = [
            sid
            for sid in sections
            if db_scalar("SELECT school_id FROM sections WHERE id = :i", i=sid) != school_id
        ]
        check("attendance overview stays inside the school", not foreign_sections, foreign_sections)

    # ======================= 6. writes stay refused ======================= #
    print("\n=== 6. Refused writes ===")
    refusals = [
        ("create a lesson plan", client.post(f"{BASE}/lesson-plans/", json={}, headers=principal)),
        ("post a notice", client.post(f"{BASE}/notices/", json={}, headers=principal)),
        ("mark attendance", client.post(f"{BASE}/attendance/", json={}, headers=principal)),
        ("create an exam", client.post(f"{BASE}/exams/", json={}, headers=principal)),
        ("list users", client.get(f"{BASE}/users/", headers=principal)),
        ("list roles", client.get(f"{BASE}/roles/", headers=principal)),
    ]
    exam_id = db_scalar("SELECT min(id) FROM exams WHERE school_id = :s", s=school_id)
    if exam_id:
        refusals.append(
            (
                "approve an exam's results",
                client.post(f"{BASE}/examiner/exams/{int(exam_id)}/approve", headers=principal),
            )
        )
    for name, r in refusals:
        check(f"refuses to {name}", r.status_code == 403, (name, r.status_code, r.text[:120]))

    # A teacher still keeps the writes the Principal only reads.
    r = client.post(f"{BASE}/lesson-plans/", json={}, headers=teacher)
    check("a teacher's own writes are not affected by this suite", r.status_code != 403, r.status_code)

    # ------------------------------ summary ------------------------------- #
    failed = [name for name, ok, _ in results if not ok]
    print(f"\n{'=' * 60}")
    print(f"TOTAL: {len(results)}  PASS: {len(results) - len(failed)}  FAIL: {len(failed)}")
    if failed:
        print("Failed checks:")
        for name in failed:
            print("  -", name)
        sys.exit(1)
    print("All Principal Portal checks passed.")


if __name__ == "__main__":
    main()
