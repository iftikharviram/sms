"""Tests for AI attendance & student risk prediction.

Run from the backend directory:

    python -m pytest tests/test_risk.py -v

Covers:
- pure scoring rules (offline, no DB);
- English narrative templates + Roman Urdu chat prompt (offline);
- multi-tenant isolation: one school's data/AI never sees another school's
  alerts, students or attendance (DB gatherer, AI tools, and HTTP API);
- parent access (own children only) and controlled notifications;
- staff scan / review workflow.

Set ``AI_LIVE_TESTS=1`` to also exercise a real Gemini narrative call.
"""

from __future__ import annotations

import os
import uuid
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app.ai.prompts import build_system_prompt
from app.ai.risk_narrative import build_risk_summaries
from app.ai.tools import ToolContext, build_tools
from app.core.config import settings
from app.core.database import SessionLocal
from app.core.security import hash_password
from app.main import _ensure_permissions, app
from app.models.academic_year import AcademicYear
from app.models.attendance import Attendance, AttendanceDetail
from app.models.parent import Parent, student_parent
from app.models.role import Role
from app.models.school import School
from app.models.school_class import SchoolClass
from app.models.section import Section
from app.models.student import Student
from app.models.student_risk_alert import StudentRiskAlert
from app.models.user import User
from app.services.risk_prediction import (
    AttendanceRecord,
    GradeRecord,
    attendance_percentage,
    gather_assessments,
    score_student,
)

BASE = "/api/v1"
client = TestClient(app)

TODAY = date.today()
ABSENT_DAY = TODAY - timedelta(days=1)  # shared cross-tenant probe date


def _login(username: str, password: str) -> dict:
    response = client.post(f"{BASE}/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, f"login {username} failed: {response.status_code} {response.text}"
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture(scope="module", autouse=True)
def permissions_ready():
    """Create new tables + idempotently install risk-alert permissions on the dev DB."""
    from app.core.database import Base, engine

    Base.metadata.create_all(bind=engine)
    _ensure_permissions()


@pytest.fixture(scope="module")
def schooladmin() -> dict:
    return _login("schooladmin", "school123")


@pytest.fixture(scope="module")
def teacher() -> dict:
    return _login("teacher1", "teacher123")


@pytest.fixture(scope="module")
def parent() -> dict:
    return _login("parent1", "parent123")


# --------------------------------------------------------------------------- #
# fixtures: seeded school A risky student (with attendance + parent link)
# --------------------------------------------------------------------------- #
@pytest.fixture(scope="module")
def risky_student_a():
    """A brand-new active student in the seeded school with real absence records."""
    db = SessionLocal()
    tag = uuid.uuid4().hex[:8]
    school = db.query(School).filter(School.code == "GVHS001").first()
    assert school is not None, "seed data missing school GVHS001"
    section = db.query(Section).filter(Section.school_id == school.id).first()
    academic_year = db.query(AcademicYear).filter(AcademicYear.school_id == school.id).first()
    student = Student(
        student_id=f"RISK-A-{tag}",
        first_name=f"RiskA{tag}",
        last_name="Test",
        enrollment_status="active",
        school_id=school.id,
        class_id=section.class_id,
        section_id=section.id,
    )
    db.add(student)
    db.flush()
    # 6 recent unexcused absences -> repeated + consecutive + decline + low attendance
    created_attendance_ids: list[int] = []
    statuses = ["absent"] * 6 + ["present"] * 4
    for offset, status in enumerate(statuses):
        day = ABSENT_DAY - timedelta(days=offset)
        attendance = Attendance(
            date=day, section_id=section.id, academic_year_id=academic_year.id, school_id=school.id
        )
        db.add(attendance)
        db.flush()
        created_attendance_ids.append(attendance.id)
        db.add(AttendanceDetail(attendance_id=attendance.id, student_id=student.id, status=status))
    db.commit()
    student_id, school_id, section_id = student.id, school.id, section.id
    db.close()
    yield {
        "student_id": student_id,
        "school_id": school_id,
        "section_id": section_id,
        "name": f"RiskA{tag} Test",
        "attendance_ids": created_attendance_ids,
    }
    db = SessionLocal()
    db.query(StudentRiskAlert).filter(StudentRiskAlert.student_id == student_id).delete()
    db.query(AttendanceDetail).filter(AttendanceDetail.student_id == student_id).delete()
    for attendance_id in created_attendance_ids:
        db.query(AttendanceDetail).filter(AttendanceDetail.attendance_id == attendance_id).delete()
        db.query(Attendance).filter(Attendance.id == attendance_id).delete()
    db.query(student_parent).filter(student_parent.c.student_id == student_id).delete()
    db.query(Student).filter(Student.id == student_id).delete()
    db.commit()
    db.close()


@pytest.fixture(scope="module")
def parent_link(risky_student_a):
    """Link the risky school-A student to the seeded parent1 user."""
    db = SessionLocal()
    parent_row = (
        db.query(Parent)
        .join(User, User.id == Parent.user_id)
        .filter(User.username == "parent1")
        .first()
    )
    assert parent_row is not None
    db.execute(student_parent.insert().values(student_id=risky_student_a["student_id"], parent_id=parent_row.id))
    db.commit()
    parent_user_id = parent_row.user_id
    parent_row_id = parent_row.id
    db.close()
    yield {"parent_user_id": parent_user_id, "parent_row_id": parent_row_id}
    db = SessionLocal()
    db.query(student_parent).filter(student_parent.c.student_id == risky_student_a["student_id"]).delete()
    db.commit()
    db.close()


# --------------------------------------------------------------------------- #
# fixtures: fully isolated second school (tenant B)
# --------------------------------------------------------------------------- #
@pytest.fixture(scope="module")
def tenant_b():
    """A completely separate school with an admin, a risky student and attendance."""
    db = SessionLocal()
    tag = uuid.uuid4().hex[:8]
    school = School(name=f"Cross School {tag}", code=f"XS{tag[:8]}", campus_code=None, is_active=True)
    db.add(school)
    db.flush()
    year = AcademicYear(
        name=f"2026-{tag[:4]}",
        start_date=date(2026, 1, 1),
        end_date=date(2026, 12, 31),
        is_current=True,
        school_id=school.id,
    )
    db.add(year)
    db.flush()
    klass = SchoolClass(name="XClass", code=f"XC{tag[:6]}", academic_year_id=year.id, school_id=school.id)
    db.add(klass)
    db.flush()
    section = Section(name="A", capacity=30, class_id=klass.id, school_id=school.id)
    db.add(section)
    db.flush()
    student = Student(
        student_id=f"RISK-B-{tag}",
        first_name=f"RiskB{tag}",
        last_name="Cross",
        enrollment_status="active",
        school_id=school.id,
        class_id=klass.id,
        section_id=section.id,
    )
    db.add(student)
    db.flush()
    admin_role = db.query(Role).filter(Role.name == "Admin").first()
    admin_user = User(
        email=f"admin{tag}@cross.test",
        username=f"xadmin{tag[:8]}",
        password_hash=hash_password("xpass123"),
        first_name="Cross",
        last_name="Admin",
        is_active=True,
        is_superuser=False,
        school_id=school.id,
        role_id=admin_role.id,
    )
    db.add(admin_user)
    # absent on the shared probe day and the 5 days before
    for offset in range(6):
        day = ABSENT_DAY - timedelta(days=offset)
        attendance = Attendance(
            date=day, section_id=section.id, academic_year_id=year.id, school_id=school.id, created_by=admin_user.id
        )
        db.add(attendance)
        db.flush()
        db.add(AttendanceDetail(attendance_id=attendance.id, student_id=student.id, status="absent"))
    db.commit()
    data = {
        "school_id": school.id,
        "student_id": student.id,
        "student_name": f"RiskB{tag} Cross",
        "section_id": section.id,
        "admin_username": admin_user.username,
        "admin_password": "xpass123",
    }
    db.close()
    yield data
    db = SessionLocal()
    sid = data["school_id"]
    db.query(StudentRiskAlert).filter(StudentRiskAlert.school_id == sid).delete()
    for att in db.query(Attendance).filter(Attendance.school_id == sid).all():
        db.query(AttendanceDetail).filter(AttendanceDetail.attendance_id == att.id).delete()
        db.delete(att)
    db.query(student_parent).filter(student_parent.c.student_id == data["student_id"]).delete()
    db.query(Student).filter(Student.school_id == sid).delete()
    db.query(Section).filter(Section.school_id == sid).delete()
    db.query(SchoolClass).filter(SchoolClass.school_id == sid).delete()
    db.query(AcademicYear).filter(AcademicYear.school_id == sid).delete()
    db.query(User).filter(User.school_id == sid).delete()
    school_row = db.query(School).filter(School.id == sid).first()
    if school_row:
        db.delete(school_row)
    db.commit()
    db.close()


@pytest.fixture()
def scan_env(monkeypatch, risky_student_a):
    """Offline AI + notification bookkeeping for one scan test.

    Teardown removes alerts/notifications created during the test, except the
    risky student's own alert which later tests (parent view, review) depend on;
    that alert is cleaned up by the risky_student_a fixture at module teardown.
    """
    monkeypatch.setattr(settings, "AI_ENABLED", False)
    db = SessionLocal()
    from app.models.notification import Notification

    pre_notifications = (
        db.query(Notification.id)
        .filter(Notification.user_id == db.query(User.id).filter(User.username == "schooladmin").scalar())
        .order_by(Notification.id.desc())
        .first()
    )
    pre_max_notification_id = pre_notifications[0] if pre_notifications else 0
    pre_alert_ids = {row[0] for row in db.query(StudentRiskAlert.id).all()}
    db.close()
    yield {"pre_max_notification_id": pre_max_notification_id, "pre_alert_ids": pre_alert_ids}
    db = SessionLocal()

    new_alert_ids = {row[0] for row in db.query(StudentRiskAlert.id).all()} - pre_alert_ids
    if new_alert_ids:
        db.query(StudentRiskAlert).filter(
            StudentRiskAlert.id.in_(new_alert_ids),
            StudentRiskAlert.student_id != risky_student_a["student_id"],
        ).delete(synchronize_session=False)
    db.query(Notification).filter(
        Notification.id > pre_max_notification_id, Notification.title.like("AI Risk Alert%")
    ).delete()
    db.commit()
    db.close()


# --------------------------------------------------------------------------- #
# pure scoring (offline)
# --------------------------------------------------------------------------- #
def _records(
    present: int = 0,
    absent: int = 0,
    late: int = 0,
    leave: int = 0,
    excused: int = 0,
    start: date | None = None,
):
    start = start or TODAY
    out: list[AttendanceRecord] = []
    day = start
    for _ in range(absent):
        out.append(AttendanceRecord(day, "absent"))
        day -= timedelta(days=1)
    for _ in range(late):
        out.append(AttendanceRecord(day, "late"))
        day -= timedelta(days=1)
    for _ in range(present):
        out.append(AttendanceRecord(day, "present"))
        day -= timedelta(days=1)
    for _ in range(leave):
        out.append(AttendanceRecord(day, "leave"))
        day -= timedelta(days=1)
    for _ in range(excused):
        out.append(AttendanceRecord(day, "excused"))
        day -= timedelta(days=1)
    return out


def test_healthy_student_not_flagged():
    assessment = score_student(_records(present=40), [], as_of=TODAY)
    assert assessment.level is None
    assert assessment.score == 0
    assert assessment.factors == []


def test_attendance_percentage_excludes_leave_and_excused():
    records = _records(present=5, absent=1, leave=2, excused=2)
    assert attendance_percentage(records) == pytest.approx(83.3, abs=0.1)  # 5/6 counted


def test_repeated_absences_flagged_with_evidence():
    records = _records(absent=5, present=10)
    assessment = score_student(records, [], as_of=TODAY)
    codes = {f["code"] for f in assessment.factors}
    assert "repeated_absences" in codes
    factor = next(f for f in assessment.factors if f["code"] == "repeated_absences")
    assert len(factor["evidence"]) == 5
    assert all(e["type"] == "absence" for e in factor["evidence"])
    assert assessment.level in ("medium", "high")


def test_attendance_decline_detected():
    previous_window = [AttendanceRecord(TODAY - timedelta(days=35 + i), "present") for i in range(30)]
    recent_window = _records(absent=6, present=10)
    assessment = score_student(previous_window + recent_window, [], as_of=TODAY)
    codes = {f["code"] for f in assessment.factors}
    assert "attendance_decline" in codes
    assert "low_attendance" in codes


def test_consecutive_absences_detected():
    records = _records(absent=4, present=10)  # 4 consecutive absent days
    assessment = score_student(records, [], as_of=TODAY)
    assert "consecutive_absences" in {f["code"] for f in assessment.factors}


def test_repeated_lates_detected():
    records = _records(late=3, present=20)
    assessment = score_student(records, [], as_of=TODAY)
    assert "repeated_lates" in {f["code"] for f in assessment.factors}


def test_grade_decline_and_failure_detected():
    records = _records(present=30)
    grades = [
        GradeRecord("Midterm", TODAY - timedelta(days=70), 80.0, "A", "pass"),
        GradeRecord("Final", TODAY - timedelta(days=10), 55.0, "D", "fail"),
    ]
    assessment = score_student(records, grades, as_of=TODAY)
    codes = {f["code"] for f in assessment.factors}
    assert "grade_decline" in codes
    assert "failing_grade" in codes
    decline = next(f for f in assessment.factors if f["code"] == "grade_decline")
    assert any("Midterm" in e["label"] for e in decline["evidence"])
    assert any("Final" in e["label"] for e in decline["evidence"])


def test_level_thresholds():
    from app.services.risk_prediction import classify

    assert classify(settings.RISK_HIGH_SCORE) == "high"
    assert classify(settings.RISK_HIGH_SCORE - 0.1) == "medium"
    assert classify(settings.RISK_MEDIUM_SCORE) == "medium"
    assert classify(settings.RISK_MEDIUM_SCORE - 0.1) is None


def test_leave_covered_absences_are_not_scored():
    """gather() rewrites approved-leave absences to "leave"; simulate the same input here."""
    records = [AttendanceRecord(TODAY - timedelta(days=i), "leave") for i in range(10)]
    assessment = score_student(records, [], as_of=TODAY)
    assert assessment.level is None


# --------------------------------------------------------------------------- #
# English narrative templates + Roman Urdu chat (offline)
# --------------------------------------------------------------------------- #
def test_template_summaries_are_english_and_framed_as_warnings():
    factors = [
        {"code": "repeated_absences", "detail": "5 unexcused absence(s) in the last 30 days."},
        {"code": "grade_decline", "detail": "Marks dropped from 80% to 55%."},
    ]
    summary, used_ai = build_risk_summaries("Ali Raza", factors, use_ai=False)
    assert used_ai is False
    assert "Ali Raza" in summary
    assert "human review" in summary.lower()
    assert "not a final decision" in summary.lower()
    assert not any(ord(ch) >= 0x0600 and ord(ch) <= 0x06FF for ch in summary), "no Urdu script in summaries"


def test_system_prompt_supports_roman_urdu_chat():
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.username == "schooladmin").first()
        prompt = build_system_prompt(user)
        assert "Roman Urdu" in prompt
        assert "English" in prompt
    finally:
        db.close()


# --------------------------------------------------------------------------- #
# multi-tenant isolation (per-phase proof)
# --------------------------------------------------------------------------- #
def test_gather_assessments_never_crosses_schools(risky_student_a, tenant_b):
    db = SessionLocal()
    try:
        school_a = gather_assessments(db, risky_student_a["school_id"], as_of=TODAY)
        school_a_ids = {student.id for student, _ in school_a}
        assert risky_student_a["student_id"] in school_a_ids
        assert tenant_b["student_id"] not in school_a_ids, "school B student leaked into school A scan"

        school_b = gather_assessments(db, tenant_b["school_id"], as_of=TODAY)
        school_b_ids = {student.id for student, _ in school_b}
        assert tenant_b["student_id"] in school_b_ids
        assert risky_student_a["student_id"] not in school_b_ids, "school A student leaked into school B scan"
    finally:
        db.close()


def test_ai_tools_never_leak_other_school_students(risky_student_a, tenant_b):
    """The AI assistant's attendance tools hard-filter on the caller's school."""
    db = SessionLocal()
    try:
        tools = {
            t.name: t
            for t in build_tools(
                ToolContext(db=db, school_id=risky_student_a["school_id"], permissions={"view_attendance"})
            )
        }
        payload = tools["get_absent_students"].invoke({"date": ABSENT_DAY.isoformat(), "limit": 50})
        assert risky_student_a["name"] in payload
        assert tenant_b["student_name"] not in payload, "school B student leaked via the AI tool"
    finally:
        db.close()


# --------------------------------------------------------------------------- #
# API: auth + RBAC
# --------------------------------------------------------------------------- #
def test_endpoints_require_auth():
    for method, path in [
        ("get", f"{BASE}/risk-alerts/"),
        ("get", f"{BASE}/risk-alerts/summary"),
        ("get", f"{BASE}/risk-alerts/my-children"),
        ("post", f"{BASE}/risk-alerts/scan"),
    ]:
        if method == "post":
            response = client.post(path, json={})
        else:
            response = client.get(path)
        assert response.status_code == 401, path


def test_parent_cannot_scan_or_list_school_wide(parent):
    assert client.post(f"{BASE}/risk-alerts/scan", json={}, headers=parent).status_code == 403
    assert client.get(f"{BASE}/risk-alerts/", headers=parent).status_code == 403
    assert client.get(f"{BASE}/risk-alerts/summary", headers=parent).status_code == 403


def test_student_has_no_risk_access():
    student = _login("student1", "student123")
    assert client.get(f"{BASE}/risk-alerts/my-children", headers=student).status_code == 403
    assert client.get(f"{BASE}/risk-alerts/", headers=student).status_code == 403


def test_teacher_can_list_but_not_scan(teacher):
    assert client.post(f"{BASE}/risk-alerts/scan", json={}, headers=teacher).status_code == 403
    response = client.get(f"{BASE}/risk-alerts/", headers=teacher)
    assert response.status_code == 200


# --------------------------------------------------------------------------- #
# API: scan + notifications + parent access (school A)
# --------------------------------------------------------------------------- #
def test_schooladmin_scan_flags_risky_student_and_notifies_staff(schooladmin, risky_student_a, parent_link, scan_env):
    response = client.post(f"{BASE}/risk-alerts/scan", json={}, headers=schooladmin)
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["scanned"] >= 1
    assert data["ai_used"] is False  # AI disabled for this test
    names = {a["student_name"] for a in data["alerts"]}
    assert risky_student_a["name"] in names

    ours = next(a for a in data["alerts"] if a["student_id"] == risky_student_a["student_id"])
    assert ours["risk_level"] in ("medium", "high")
    assert ours["factors"], "alert must show the reasons behind the prediction"
    assert ours["ai_summary"], "template narrative must be present even when AI is off"
    assert ours["status"] == "open"

    # staff alert: schooladmin received an in-app notification
    from app.models.notification import Notification

    db = SessionLocal()
    try:
        admin_user = db.query(User).filter(User.username == "schooladmin").first()
        note = (
            db.query(Notification)
            .filter(
                Notification.user_id == admin_user.id,
                Notification.title.like(f"AI Risk Alert%{risky_student_a['name']}%"),
                Notification.id > scan_env["pre_max_notification_id"],
            )
            .first()
        )
        assert note is not None, "staff should be notified about a new risk alert"
        assert "human review" in (note.message or "").lower()
    finally:
        db.close()


def test_parent_my_children_scoped_and_read_only(parent, risky_student_a, parent_link):
    response = client.get(f"{BASE}/risk-alerts/my-children", headers=parent)
    assert response.status_code == 200
    db = SessionLocal()
    try:
        parent_row = db.query(Parent).filter(Parent.id == parent_link["parent_row_id"]).first()
        child_ids = {s.id for s in parent_row.students}
    finally:
        db.close()
    alerts = response.json()
    assert alerts, "parent should see at least the risky child's alert"
    assert all(a["student_id"] in child_ids for a in alerts), "parent must never see another family's alerts"
    assert any(a["student_id"] == risky_student_a["student_id"] for a in alerts)


def test_review_and_controlled_parent_notification(schooladmin, parent, risky_student_a, parent_link):
    # find the alert created by the scan
    listed = client.get(
        f"{BASE}/risk-alerts/", headers=schooladmin, params={"limit": 500}
    ).json()
    ours = next(a for a in listed if a["student_id"] == risky_student_a["student_id"])

    before = client.get(f"{BASE}/notifications/", headers=parent).json()["items"]
    before_ids = {n["id"] for n in before}

    response = client.post(
        f"{BASE}/risk-alerts/{ours['id']}/review",
        headers=schooladmin,
        json={"status": "acknowledged", "note": "Will call the family", "notify_parents": True},
    )
    assert response.status_code == 200, response.text
    detail = response.json()
    assert detail["status"] == "acknowledged"
    assert detail["review_note"] == "Will call the family"
    assert detail["parents_notified_at"], "explicit staff action should notify parents"

    after = client.get(f"{BASE}/notifications/", headers=parent).json()["items"]
    new_for_parent = [n for n in after if n["id"] not in before_ids]
    assert any(n["title"] == "School Support Alert" for n in new_for_parent), (
        "notify_parents=True must create a new parent notification"
    )

    # parent can now read the detail of their own child's alert
    detail_response = client.get(f"{BASE}/risk-alerts/{ours['id']}", headers=parent)
    assert detail_response.status_code == 200
    assert detail_response.json()["student_id"] == risky_student_a["student_id"]
    assert detail_response.json()["disclaimer"]


def test_parent_cannot_review(parent, risky_student_a):
    listed = client.get(f"{BASE}/risk-alerts/my-children", headers=parent).json()
    ours = next(a for a in listed if a["student_id"] == risky_student_a["student_id"])
    response = client.post(
        f"{BASE}/risk-alerts/{ours['id']}/review",
        headers=parent,
        json={"status": "dismissed"},
    )
    assert response.status_code == 403


# --------------------------------------------------------------------------- #
# API: cross-school isolation
# --------------------------------------------------------------------------- #
def test_cross_school_api_isolation(schooladmin, tenant_b):
    db = SessionLocal()
    try:
        alert = StudentRiskAlert(
            school_id=tenant_b["school_id"],
            student_id=tenant_b["student_id"],
            section_id=tenant_b["section_id"],
            risk_level="high",
            risk_score=88.0,
            factors=[
                {
                    "code": "repeated_absences",
                    "label": "Repeated absences",
                    "detail": "6 absences",
                    "score": 25,
                    "evidence": [],
                }
            ],
            status="open",
        )
        db.add(alert)
        db.commit()
        b_alert_id = alert.id
    finally:
        db.close()

    # school A admin cannot see school B's alert by id
    assert client.get(f"{BASE}/risk-alerts/{b_alert_id}", headers=schooladmin).status_code == 404
    # nor in the list
    listed = client.get(f"{BASE}/risk-alerts/", headers=schooladmin, params={"limit": 500}).json()
    assert b_alert_id not in {a["id"] for a in listed}

    # school B's own admin sees exactly their alert
    b_admin = _login(tenant_b["admin_username"], tenant_b["admin_password"])
    b_listed = client.get(f"{BASE}/risk-alerts/", headers=b_admin, params={"limit": 500}).json()
    assert {a["id"] for a in b_listed} == {b_alert_id}
    b_detail = client.get(f"{BASE}/risk-alerts/{b_alert_id}", headers=b_admin)
    assert b_detail.status_code == 200
    assert b_detail.json()["student_name"] == tenant_b["student_name"]
    # school A admin cannot review school B's alert either
    assert (
        client.post(
            f"{BASE}/risk-alerts/{b_alert_id}/review",
            headers=schooladmin,
            json={"status": "dismissed"},
        ).status_code
        == 404
    )


def test_cross_school_scan_only_returns_own_students(schooladmin, risky_student_a, tenant_b, scan_env):
    response = client.post(f"{BASE}/risk-alerts/scan", json={}, headers=schooladmin)
    assert response.status_code == 200
    for alert in response.json()["alerts"]:
        assert alert["student_id"] != tenant_b["student_id"], "scan must never flag another school's students"


# --------------------------------------------------------------------------- #
# live Gemini (opt-in)
# --------------------------------------------------------------------------- #
@pytest.mark.skipif(os.getenv("AI_LIVE_TESTS") != "1", reason="set AI_LIVE_TESTS=1 to run a live Gemini call")
def test_live_narrative_is_grounded():
    factors = [
        {"code": "repeated_absences", "detail": "5 unexcused absence(s) in the last 30 days."},
        {"code": "low_attendance", "detail": "Attendance is 60% over the last 30 days."},
    ]
    summary, used_ai = build_risk_summaries("Test Student", factors, use_ai=True)
    assert used_ai is True
    assert summary
    assert "human review" in summary.lower()
