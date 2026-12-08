"""Tests for the student promotion / academic-year closing workflow.

Run from backend/:
    python -m pytest tests/test_promotion.py -v

Covers:
- next-year setup copies classes/sections/curriculum and derives the mapping;
- the same class code may exist in two academic years;
- promotion criteria: subject-wise pass/fail, missing final result, graduating
  class, and admin overrides of the suggestion;
- capacity enforcement plus all-or-nothing rollback of a bulk confirmation;
- confirm: closed/opened enrollments, moved student, audit row, history;
- duplicate promotion for the same destination year is refused;
- RBAC and school (tenant) isolation.

Everything runs inside a dedicated throwaway school so the seeded demo school
(and the tests that depend on it) is left untouched.
"""

from datetime import date
import uuid

import pytest
from fastapi.testclient import TestClient

from app.core.database import SessionLocal
from app.core.security import hash_password
from app.main import app
from app.models.academic_year import AcademicYear
from app.models.exam import Exam, ExamSubject
from app.models.exam_result import ExamResult
from app.models.final_result import FinalResult
from app.models.role import Role
from app.models.school import School
from app.models.school_class import SchoolClass
from app.models.section import Section
from app.models.student import Student
from app.models.student_enrollment import StudentEnrollment
from app.models.student_promotion import StudentPromotion
from app.models.subject import Subject
from app.models.user import User
from app.schemas.promotion import PromotionItem

BASE = "/api/v1"


@pytest.fixture(scope="module")
def client():
    # Context manager runs the lifespan: create_all + schema migrations + permissions.
    with TestClient(app) as test_client:
        yield test_client


def _login(test_client: TestClient, username: str, password: str) -> dict:
    response = test_client.post(f"{BASE}/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, f"login {username} failed: {response.text}"
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture(scope="module")
def teacher(client) -> dict:
    return _login(client, "teacher1", "teacher123")


@pytest.fixture(scope="module")
def promotion_env(client) -> dict:
    """Its own school: source year 2024-2025 (Class 9 + Class 10) and the
    structural copy created through the setup-next-year endpoint."""
    db = SessionLocal()
    tag = uuid.uuid4().hex[:8]
    role = db.query(Role).filter(Role.name == "Admin").first()
    assert role is not None, "seed data missing the Admin role"

    school = School(name=f"Promo School {tag}", code=f"PMS{tag}", campus_code=None, is_active=True)
    db.add(school)
    db.flush()
    username = f"promo{tag[:6]}"
    admin_user = User(
        email=f"{username}@promo.test",
        username=username,
        password_hash=hash_password("promo123"),
        first_name="Promo",
        last_name="Admin",
        is_active=True,
        school_id=school.id,
        role_id=role.id,
    )
    db.add(admin_user)
    db.flush()

    subject_a = Subject(name=f"Promo Maths {tag[:4]}", code=f"PM{tag[:6]}", school_id=school.id)
    subject_b = Subject(name=f"Promo Science {tag[:4]}", code=f"PS{tag[:6]}", school_id=school.id)
    source_year = AcademicYear(
        name=f"SRC-{tag}",
        start_date=date(2024, 4, 1),
        end_date=date(2025, 3, 31),
        is_current=False,
        school_id=school.id,
    )
    db.add_all([subject_a, subject_b, source_year])
    db.flush()

    class_9 = SchoolClass(name="Class 9", code="CLS09", academic_year_id=source_year.id, school_id=school.id)
    class_10 = SchoolClass(name="Class 10", code="CLS10", academic_year_id=source_year.id, school_id=school.id)
    db.add_all([class_9, class_10])
    db.flush()

    sec_9a = Section(name="A", capacity=2, class_id=class_9.id, school_id=school.id)
    sec_9b = Section(name="B", class_id=class_9.id, school_id=school.id)
    sec_10a = Section(name="A", capacity=3, class_id=class_10.id, school_id=school.id)
    db.add_all([sec_9a, sec_9b, sec_10a])
    db.flush()

    students: dict[str, Student] = {}
    for key, first_name, school_class, section, roll in [
        ("ali", "Ali", class_9, sec_9a, 1),
        ("ahmed", "Ahmed", class_9, sec_9a, 2),
        ("dana", "Dana", class_9, sec_9a, 3),
        ("sara", "Sara", class_9, sec_9b, 1),
        ("hamza", "Hamza", class_10, sec_10a, 1),
    ]:
        student = Student(
            student_id=f"PM-{tag[:4]}-{key}",
            first_name=first_name,
            last_name="PromoTest",
            enrollment_status="active",
            school_id=school.id,
            class_id=school_class.id,
            section_id=section.id,
            roll_number=roll,
        )
        db.add(student)
        students[key] = student
    db.flush()

    # A published exam with two subjects (33 pass marks each) for Class 9.
    exam = Exam(
        name=f"Promo Final {tag[:4]}",
        exam_type="final",
        start_date=date(2025, 2, 1),
        end_date=date(2025, 2, 5),
        is_published=True,
        status="published",
        class_id=class_9.id,
        academic_year_id=source_year.id,
        school_id=school.id,
    )
    db.add(exam)
    db.flush()
    exam_subject_a = ExamSubject(exam_id=exam.id, subject_id=subject_a.id, total_marks=100, pass_marks=33)
    exam_subject_b = ExamSubject(exam_id=exam.id, subject_id=subject_b.id, total_marks=100, pass_marks=33)
    db.add_all([exam_subject_a, exam_subject_b])
    db.flush()

    for (key, exam_subject), marks in {
        ("ali", exam_subject_a): 80,
        ("ali", exam_subject_b): 75,
        ("ahmed", exam_subject_a): 80,
        ("ahmed", exam_subject_b): 20,  # below pass marks -> Repeated
        ("dana", exam_subject_a): 70,
        ("dana", exam_subject_b): 65,
    }.items():
        db.add(
            ExamResult(
                exam_subject_id=exam_subject.id,
                student_id=students[key].id,
                marks_obtained=float(marks),
            )
        )

    # Final results: ali/dana pass outright, ahmed passes on average but fails a
    # subject, hamza passes but sits in the school's final class. Sara has none.
    for key, cls, average, pass_status in [
        ("ali", class_9, 77.5, "pass"),
        ("ahmed", class_9, 50.0, "pass"),
        ("dana", class_9, 67.5, "pass"),
        ("hamza", class_10, 80.0, "pass"),
    ]:
        db.add(
            FinalResult(
                school_id=school.id,
                class_id=cls.id,
                section_id=students[key].section_id,
                student_id=students[key].id,
                exam_ids=[exam.id],
                exams_included=1,
                average_percentage=average,
                pass_status=pass_status,
                pass_threshold=33.0,
                calculated_at=None,
            )
        )
    db.commit()

    env = {
        "school_id": school.id,
        "source_year_id": source_year.id,
        "class_9": class_9.id,
        "class_10": class_10.id,
        "students": {key: s.id for key, s in students.items()},
        "tag": tag,
    }
    db.close()

    # Destination year = a structural copy of the source year.
    headers = _login(client, username, "promo123")
    response = client.post(
        f"{BASE}/promotions/setup-next-year",
        headers=headers,
        json={
            "from_academic_year_id": env["source_year_id"],
            "name": f"DST-{tag}",
            "start_date": "2025-04-01",
            "end_date": "2026-03-31",
            "set_current": False,
        },
    )
    assert response.status_code == 200, response.text
    setup = response.json()
    assert setup["classes_created"] == 2
    assert setup["sections_created"] == 3
    env["dest_year_id"] = setup["academic_year"]["id"]
    env["headers"] = headers

    db = SessionLocal()
    try:
        dest_classes = {
            c.name: c
            for c in db.query(SchoolClass).filter(SchoolClass.academic_year_id == env["dest_year_id"]).all()
        }
        dest_sections = {
            (s.class_id, s.name): s
            for s in db.query(Section)
            .filter(Section.class_id.in_([c.id for c in dest_classes.values()]))
            .all()
        }
        env["dest_class_9"] = dest_classes["Class 9"].id
        env["dest_class_10"] = dest_classes["Class 10"].id
        env["dest_sec_9a"] = dest_sections[(dest_classes["Class 9"].id, "A")].id
        env["dest_sec_9b"] = dest_sections[(dest_classes["Class 9"].id, "B")].id
        env["dest_sec_10a"] = dest_sections[(dest_classes["Class 10"].id, "A")].id
    finally:
        db.close()

    yield env

    # Remove the throwaway school. FK order matters: student_promotions
    # RESTRICTs students and academic_years (and student_enrollments /
    # final_results hold NO ACTION refs on academic_years / sections), so the
    # bridge rows go first instead of relying on the school cascade.
    db = SessionLocal()
    try:
        school_id = env["school_id"]
        student_ids = [
            row[0] for row in db.query(Student.id).filter(Student.school_id == school_id).all()
        ]
        if student_ids:
            db.query(ExamResult).filter(ExamResult.student_id.in_(student_ids)).delete(
                synchronize_session=False
            )
            db.query(FinalResult).filter(FinalResult.student_id.in_(student_ids)).delete(
                synchronize_session=False
            )
        db.query(StudentPromotion).filter(StudentPromotion.school_id == school_id).delete(
            synchronize_session=False
        )
        db.query(StudentEnrollment).filter(StudentEnrollment.school_id == school_id).delete(
            synchronize_session=False
        )
        db.query(Exam).filter(Exam.school_id == school_id).delete(synchronize_session=False)
        db.query(Student).filter(Student.school_id == school_id).delete(synchronize_session=False)
        db.query(Section).filter(Section.school_id == school_id).delete(synchronize_session=False)
        db.query(SchoolClass).filter(SchoolClass.school_id == school_id).delete(
            synchronize_session=False
        )
        db.query(Subject).filter(Subject.school_id == school_id).delete(synchronize_session=False)
        db.query(AcademicYear).filter(AcademicYear.school_id == school_id).delete(
            synchronize_session=False
        )
        db.query(User).filter(User.school_id == school_id).delete(synchronize_session=False)
        db.query(School).filter(School.id == school_id).delete(synchronize_session=False)
        db.commit()
    finally:
        db.close()


def test_setup_copies_codes_and_derives_mapping(client, promotion_env):
    """Same class code in two years + 'Class 9' -> 'Class 10', 'Class 10' -> graduating."""
    response = client.get(
        f"{BASE}/promotions/mapping",
        params={
            "from_academic_year_id": promotion_env["source_year_id"],
            "to_academic_year_id": promotion_env["dest_year_id"],
        },
        headers=promotion_env["headers"],
    )
    assert response.status_code == 200, response.text
    body = response.json()
    rows = {row["from_class_id"]: row for row in body["rows"]}
    assert len(rows) == 2

    class_9 = rows[promotion_env["class_9"]]
    # Class 9 of the old year moves into Class 10 of the new year.
    assert class_9["to_class_id"] == promotion_env["dest_class_10"]
    assert class_9["suggested_to_class_id"] == promotion_env["dest_class_10"]
    assert class_9["student_count"] == 4

    class_10 = rows[promotion_env["class_10"]]
    assert class_10["to_class_id"] is None
    assert class_10["is_graduating"] is True
    assert class_10["student_count"] == 1

    # Destination sections are reported with occupancy/capacity for the UI.
    destination = {c["id"]: c for c in body["destination_classes"]}[promotion_env["dest_class_9"]]
    assert [s["name"] for s in destination["sections"]] == ["A", "B"]


def test_preview_suggests_from_final_result_and_subject_marks(client, promotion_env):
    response = client.get(
        f"{BASE}/promotions/preview",
        params={
            "from_academic_year_id": promotion_env["source_year_id"],
            "to_academic_year_id": promotion_env["dest_year_id"],
        },
        headers=promotion_env["headers"],
    )
    assert response.status_code == 200, response.text
    body = response.json()
    rows = {row["student_id"]: row for row in body["rows"]}
    students = promotion_env["students"]

    assert body["summary"] == {
        "total": 5,
        "promoted": 2,
        "repeated": 1,
        "graduated": 1,
        "withdrawn": 0,
        "review": 1,
    }

    ali = rows[students["ali"]]
    assert ali["student_id"] == students["ali"]
    assert ali["suggestion"] == "promoted" and ali["decision"] == "promoted"
    assert ali["to_class_id"] == promotion_env["dest_class_10"]
    assert ali["to_section_id"] == promotion_env["dest_sec_10a"]
    assert ali["average_percentage"] == 77.5

    ahmed = rows[students["ahmed"]]
    assert ahmed["suggestion"] == "repeated" and ahmed["decision"] == "repeated"
    assert ahmed["subject_fails"] and "Promo Science" in ahmed["subject_fails"][0]
    assert "Failed subject" in ahmed["reason"]
    # A repeat defaults to the SAME class level in the new year, not the next one.
    assert ahmed["to_class_id"] == promotion_env["dest_class_9"]
    assert ahmed["to_section_id"] == promotion_env["dest_sec_9a"]
    assert ahmed["next_class_id"] == promotion_env["dest_class_10"]

    assert rows[students["dana"]]["suggestion"] == "promoted"
    assert rows[students["dana"]]["to_class_id"] == promotion_env["dest_class_10"]
    assert rows[students["dana"]]["to_section_id"] == promotion_env["dest_sec_10a"]

    # No final result -> the system cannot decide; the admin has to choose.
    sara = rows[students["sara"]]
    assert sara["suggestion"] == "review" and sara["decision"] is None
    assert "No final result" in sara["reason"]
    assert sara["to_class_id"] == promotion_env["dest_class_10"]

    # Graduation wins even with a passing result: no next class for Class 10.
    hamza = rows[students["hamza"]]
    assert hamza["suggestion"] == "graduated" and hamza["decision"] == "graduated"
    assert hamza["to_class_id"] is None


def test_validation_rejects_wrong_destination(client, promotion_env):
    students = promotion_env["students"]
    # Class 10 of the SOURCE year is not a valid destination for a repeat.
    response = client.post(
        f"{BASE}/promotions/confirm",
        headers=promotion_env["headers"],
        json={
            "from_academic_year_id": promotion_env["source_year_id"],
            "to_academic_year_id": promotion_env["dest_year_id"],
            "items": [
                {"student_id": students["dana"], "decision": "repeated",
                 "to_class_id": promotion_env["class_10"], "to_section_id": promotion_env["dest_sec_9a"]},
            ],
        },
    )
    assert response.status_code == 400, response.text
    assert "does not belong to" in response.json()["detail"]

    # ...and nothing was written for that rejected run.
    db = SessionLocal()
    try:
        assert (
            db.query(StudentPromotion)
            .filter(StudentPromotion.to_academic_year_id == promotion_env["dest_year_id"])
            .count()
            == 0
        )
    finally:
        db.close()


def test_graduated_decision_drops_destination():
    """Graduated/withdrawn students keep no placement in the new year."""
    item = PromotionItem(student_id=1, decision="graduated", to_class_id=9, to_section_id=4)
    assert item.to_class_id is None and item.to_section_id is None
    promoted = PromotionItem(student_id=1, decision="promoted", to_class_id=9, to_section_id=4)
    assert promoted.to_class_id == 9 and promoted.to_section_id == 4


def test_capacity_violation_rolls_back_whole_batch(client, promotion_env):
    """Three students into a two-seat section must fail without partial writes."""
    students = promotion_env["students"]
    payload = {
        "from_academic_year_id": promotion_env["source_year_id"],
        "to_academic_year_id": promotion_env["dest_year_id"],
        "items": [
            {"student_id": students["ali"], "decision": "promoted",
             "to_class_id": promotion_env["dest_class_10"], "to_section_id": promotion_env["dest_sec_10a"]},
            {"student_id": students["ahmed"], "decision": "repeated",
             "to_class_id": promotion_env["dest_class_9"], "to_section_id": promotion_env["dest_sec_9a"]},
            {"student_id": students["dana"], "decision": "repeated",
             "to_class_id": promotion_env["dest_class_9"], "to_section_id": promotion_env["dest_sec_9a"]},
            {"student_id": students["sara"], "decision": "repeated",
             "to_class_id": promotion_env["dest_class_9"], "to_section_id": promotion_env["dest_sec_9a"]},
        ],
    }
    response = client.post(f"{BASE}/promotions/confirm", headers=promotion_env["headers"], json=payload)
    assert response.status_code == 400, response.text
    assert "is full" in response.json()["detail"]

    db = SessionLocal()
    try:
        assert (
            db.query(StudentPromotion)
            .filter(StudentPromotion.to_academic_year_id == promotion_env["dest_year_id"])
            .count()
            == 0
        )
        # Nothing moved, nothing enrolled: the failed run rolled back completely.
        db.expire_all()
        ali = db.get(Student, students["ali"])
        assert ali.class_id == promotion_env["class_9"]
        assert (
            db.query(StudentEnrollment)
            .filter(StudentEnrollment.academic_year_id == promotion_env["dest_year_id"])
            .count()
            == 0
        )
    finally:
        db.close()


def test_confirm_processes_batch_and_preserves_history(client, promotion_env):
    students = promotion_env["students"]
    payload = {
        "from_academic_year_id": promotion_env["source_year_id"],
        "to_academic_year_id": promotion_env["dest_year_id"],
        "items": [
            {"student_id": students["ali"], "decision": "promoted",
             "to_class_id": promotion_env["dest_class_10"], "to_section_id": promotion_env["dest_sec_10a"]},
            # Override: the criteria say Repeated (subject fail), admin promotes.
            {"student_id": students["ahmed"], "decision": "promoted",
             "to_class_id": promotion_env["dest_class_10"], "to_section_id": promotion_env["dest_sec_10a"],
             "remarks": "Remedial support agreed"},
            # Override the other way: criteria say Promoted, admin repeats him.
            {"student_id": students["dana"], "decision": "repeated",
             "to_class_id": promotion_env["dest_class_9"], "to_section_id": promotion_env["dest_sec_9a"]},
            # Resolves a "review" row (no final result).
            {"student_id": students["sara"], "decision": "promoted",
             "to_class_id": promotion_env["dest_class_10"], "to_section_id": promotion_env["dest_sec_10a"]},
            {"student_id": students["hamza"], "decision": "graduated"},
        ],
        "set_current_academic_year": True,
    }
    response = client.post(f"{BASE}/promotions/confirm", headers=promotion_env["headers"], json=payload)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body == {
        "processed": 5,
        "promoted": 3,
        "repeated": 1,
        "graduated": 1,
        "withdrawn": 0,
        "from_academic_year_id": promotion_env["source_year_id"],
        "to_academic_year_id": promotion_env["dest_year_id"],
        "current_academic_year_set": True,
    }

    db = SessionLocal()
    try:
        # The destination year became the current one, only for this school.
        dest_year = db.get(AcademicYear, promotion_env["dest_year_id"])
        assert dest_year.is_current is True

        promotions = (
            db.query(StudentPromotion)
            .filter(StudentPromotion.to_academic_year_id == promotion_env["dest_year_id"])
            .all()
        )
        assert len(promotions) == 5
        by_student = {p.student_id: p for p in promotions}

        ali = db.get(Student, students["ali"])
        assert ali.class_id == promotion_env["dest_class_10"]
        assert ali.section_id == promotion_env["dest_sec_10a"]
        assert ali.roll_number == 1  # roll kept when it is still free
        assert ali.enrollment_status == "active"

        ahmed = db.get(Student, students["ahmed"])
        assert ahmed.class_id == promotion_env["dest_class_10"]
        assert ahmed.section_id == promotion_env["dest_sec_10a"]
        assert by_student[students["ahmed"]].is_overridden is True
        assert by_student[students["ahmed"]].suggested_decision == "repeated"
        assert by_student[students["ahmed"]].remarks == "Remedial support agreed"

        dana = db.get(Student, students["dana"])
        assert dana.class_id == promotion_env["dest_class_9"]
        assert dana.section_id == promotion_env["dest_sec_9a"]
        assert by_student[students["dana"]].is_overridden is True
        assert by_student[students["dana"]].suggested_decision == "promoted"
        assert by_student[students["dana"]].decision == "repeated"

        sara = db.get(Student, students["sara"])
        assert sara.class_id == promotion_env["dest_class_10"]
        assert by_student[students["sara"]].suggested_decision == "review"
        assert by_student[students["sara"]].is_overridden is False

        # Graduated: out of the active roster, last placement untouched, records kept.
        hamza = db.get(Student, students["hamza"])
        assert hamza.enrollment_status == "inactive"
        assert hamza.class_id == promotion_env["class_10"]
        assert by_student[students["hamza"]].decision == "graduated"

        # Enrollments: one closed row per student for the source year, one
        # active row for the destination year (except the graduated student).
        def _enrollments(student_id):
            return (
                db.query(StudentEnrollment)
                .filter(StudentEnrollment.student_id == student_id)
                .order_by(StudentEnrollment.academic_year_id.asc())
                .all()
            )

        ali_enrollments = _enrollments(students["ali"])
        assert [e.academic_year_id for e in ali_enrollments] == [
            promotion_env["source_year_id"],
            promotion_env["dest_year_id"],
        ]
        assert ali_enrollments[0].status == "completed"
        assert ali_enrollments[0].class_id == promotion_env["class_9"]  # history untouched
        assert ali_enrollments[0].section_name == "A"
        assert ali_enrollments[1].status == "active"
        assert ali_enrollments[1].class_id == promotion_env["dest_class_10"]

        hamza_enrollments = _enrollments(students["hamza"])
        assert len(hamza_enrollments) == 1
        assert hamza_enrollments[0].status == "graduated"

        # Promotion history is readable for a student profile.
        history = client.get(
            f"{BASE}/promotions/student-history",
            params={"student_id": students["ali"]},
            headers=promotion_env["headers"],
        )
        assert history.status_code == 200, history.text
        history_body = history.json()
        assert len(history_body["enrollments"]) == 2
        assert len(history_body["promotions"]) == 1
        assert history_body["promotions"][0]["decision"] == "promoted"
        assert history_body["promotions"][0]["from_class"] == "Class 9"
        assert history_body["promotions"][0]["to_class"] == "Class 10"

        batch_history = client.get(
            f"{BASE}/promotions/history",
            params={"to_academic_year_id": promotion_env["dest_year_id"]},
            headers=promotion_env["headers"],
        )
        assert batch_history.status_code == 200
        assert len(batch_history.json()) == 5
    finally:
        db.close()


def test_duplicate_promotion_for_same_year_is_refused(client, promotion_env):
    students = promotion_env["students"]
    response = client.post(
        f"{BASE}/promotions/confirm",
        headers=promotion_env["headers"],
        json={
            "from_academic_year_id": promotion_env["source_year_id"],
            "to_academic_year_id": promotion_env["dest_year_id"],
            "items": [
                {"student_id": students["ali"], "decision": "promoted",
                 "to_class_id": promotion_env["dest_class_10"], "to_section_id": promotion_env["dest_sec_10a"]},
            ],
        },
    )
    assert response.status_code == 400, response.text
    assert "Already processed" in response.json()["detail"]


def test_promotion_requires_manage_permission(client, teacher, promotion_env):
    response = client.get(
        f"{BASE}/promotions/mapping",
        params={
            "from_academic_year_id": promotion_env["source_year_id"],
            "to_academic_year_id": promotion_env["dest_year_id"],
        },
        headers=teacher,
    )
    assert response.status_code == 403, response.text

    confirm = client.post(
        f"{BASE}/promotions/confirm",
        headers=teacher,
        json={
            "from_academic_year_id": promotion_env["source_year_id"],
            "to_academic_year_id": promotion_env["dest_year_id"],
            "items": [],
        },
    )
    assert confirm.status_code == 403, confirm.text


def test_student_history_is_scoped_to_the_school(client, promotion_env):
    """Another school's admin cannot read this school's student history."""
    db = SessionLocal()
    try:
        other = db.query(Student).filter(Student.school_id != promotion_env["school_id"]).first()
    finally:
        db.close()
    if other is None:
        pytest.skip("no second school in the database to test against")

    response = client.get(
        f"{BASE}/promotions/student-history",
        params={"student_id": other.id},
        headers=promotion_env["headers"],
    )
    assert response.status_code == 404, response.text
