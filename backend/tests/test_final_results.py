"""Tests for the multi-exam final result feature (checklist -> average -> positions).

Run from backend/:
    python -m pytest tests/test_final_results.py -v

Covers:
- exam checklist options (only this class's published exams, with result counts);
- averaging any number of ticked exams per student;
- class-wise positions, section-wise ranks, pass/fail from the average;
- recalculation with a different ticked set replaces the previous result;
- validation (empty selection, unpublished exam, exam of another class);
- RBAC (schooladmin only) and multi-tenant isolation;
- clearing a class's final result.
"""

from datetime import date, timedelta
import uuid

import pytest
from fastapi.testclient import TestClient

from app.core.database import SessionLocal
from app.main import _ensure_permissions, app
from app.models.academic_year import AcademicYear
from app.models.award_sheet import AwardSheet, AwardSheetMark
from app.models.exam import Exam, ExamSubject
from app.models.exam_result import ExamResult
from app.models.final_result import FinalResult
from app.models.result import Result
from app.models.school import School
from app.models.school_class import SchoolClass
from app.models.section import Section
from app.models.student import Student
from app.models.subject import Subject
from app.models.user import User

BASE = "/api/v1"
client = TestClient(app)

TODAY = date.today()

# Subjects created by the per-paper tests; removed with the fixture's exams.
_paper_subject_ids: list[int] = []


def _login(username: str, password: str) -> dict:
    response = client.post(f"{BASE}/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, f"login {username} failed: {response.text}"
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture(scope="module", autouse=True)
def permissions_ready():
    from app.core.database import Base, engine

    Base.metadata.create_all(bind=engine)
    _ensure_permissions()


@pytest.fixture(scope="module")
def admin() -> dict:
    return _login("schooladmin", "school123")


@pytest.fixture(scope="module")
def teacher() -> dict:
    return _login("teacher1", "teacher123")


@pytest.fixture(scope="module")
def student_user() -> dict:
    return _login("student1", "student123")


@pytest.fixture(scope="module")
def final_env():
    """Class A (4 students, 3 published exams + 1 draft), plus tenant B's class."""
    db = SessionLocal()
    tag = uuid.uuid4().hex[:8]
    school = db.query(School).filter(School.code == "GVHS001").first()
    assert school is not None, "seed data missing school GVHS001"
    year = db.query(AcademicYear).filter(AcademicYear.school_id == school.id).first()
    if year is None:
        year = AcademicYear(
            name=f"FY-{tag}",
            start_date=date(2026, 1, 1),
            end_date=date(2026, 12, 31),
            is_current=False,
            school_id=school.id,
        )
        db.add(year)
        db.flush()

    school_class = SchoolClass(name=f"FR Class {tag}", code=f"FRC{tag[:6]}",
                               academic_year_id=year.id, school_id=school.id)
    db.add(school_class)
    db.flush()
    section1 = Section(name="A1", capacity=30, class_id=school_class.id, school_id=school.id)
    section2 = Section(name="A2", capacity=30, class_id=school_class.id, school_id=school.id)
    db.add_all([section1, section2])
    db.flush()

    students = {}
    for key, name, section in [
        ("ada", "Ada", section1),
        ("bilal", "Bilal", section1),
        ("chen", "Chen", section2),
        ("dina", "Dina", section2),
    ]:
        s = Student(
            student_id=f"FR-{key}-{tag[:4]}",
            first_name=name,
            last_name="FRTest",
            enrollment_status="active",
            school_id=school.id,
            class_id=school_class.id,
            section_id=section.id,
        )
        db.add(s)
        students[key] = s
    db.flush()

    def make_exam(name: str, day: date, published: bool = True, cls=None):
        exam = Exam(
            name=name,
            exam_type="monthly",
            start_date=day,
            end_date=day + timedelta(days=1),
            is_published=published,
            status="published" if published else "open",
            class_id=(cls or school_class).id,
            academic_year_id=year.id,
            school_id=school.id,
        )
        db.add(exam)
        db.flush()
        return exam

    exam1 = make_exam(f"May Test {tag[:4]}", date(2026, 5, 1))
    exam2 = make_exam(f"June Test {tag[:4]}", date(2026, 6, 1))
    exam3 = make_exam(f"July Test {tag[:4]}", date(2026, 7, 1))
    draft = make_exam(f"Draft Test {tag[:4]}", date(2026, 8, 1), published=False)

    scores = {
        exam1.id: {"ada": 90, "bilal": 80, "chen": 70, "dina": 30},
        exam2.id: {"ada": 85, "bilal": 85, "chen": 60, "dina": 25},
        exam3.id: {"ada": 95, "bilal": 75, "chen": 50, "dina": 20},
        draft.id: {"ada": 50},
    }
    result_ids = []
    for exam_id, per_student in scores.items():
        for key, pct in per_student.items():
            row = Result(
                exam_id=exam_id,
                student_id=students[key].id,
                total_marks=100.0,
                marks_obtained=float(pct),
                percentage=float(pct),
                pass_status="pass" if pct >= 33 else "fail",
                school_id=school.id,
            )
            db.add(row)
            result_ids.append(row)
    db.commit()

    # Tenant B: a fully separate school with its own class + published exam.
    b_tag = uuid.uuid4().hex[:8]
    school_b = School(name=f"FR School {b_tag}", code=f"FRS{b_tag[:8]}", campus_code=None, is_active=True)
    db.add(school_b)
    db.flush()
    year_b = AcademicYear(name=f"2026-{b_tag[:4]}", start_date=date(2026, 1, 1),
                          end_date=date(2026, 12, 31), is_current=True, school_id=school_b.id)
    db.add(year_b)
    db.flush()
    class_b = SchoolClass(name=f"FR Class {b_tag}", code=f"FRBC{b_tag[:6]}",
                          academic_year_id=year_b.id, school_id=school_b.id)
    db.add(class_b)
    db.flush()
    section_b = Section(name="B1", capacity=30, class_id=class_b.id, school_id=school_b.id)
    db.add(section_b)
    db.flush()
    student_b = Student(
        student_id=f"FRB-{b_tag[:4]}",
        first_name="Bob",
        last_name="FRB",
        enrollment_status="active",
        school_id=school_b.id,
        class_id=class_b.id,
        section_id=section_b.id,
    )
    db.add(student_b)
    db.flush()
    exam_b = Exam(
        name=f"B Exam {b_tag[:4]}",
        exam_type="monthly",
        start_date=date(2026, 5, 2),
        end_date=date(2026, 5, 3),
        is_published=True,
        status="published",
        class_id=class_b.id,
        academic_year_id=year_b.id,
        school_id=school_b.id,
    )
    db.add(exam_b)
    db.flush()
    db.add(
        Result(
            exam_id=exam_b.id,
            student_id=student_b.id,
            total_marks=100.0,
            marks_obtained=88.0,
            percentage=88.0,
            pass_status="pass",
            school_id=school_b.id,
        )
    )
    db.commit()

    data = {
        "school_id": school.id,
        "class_id": school_class.id,
        "section1_id": section1.id,
        "section2_id": section2.id,
        "student_ids": {k: s.id for k, s in students.items()},
        "exam_ids": [exam1.id, exam2.id, exam3.id],
        "draft_exam_id": draft.id,
        "school_b_id": school_b.id,
        "class_b_id": class_b.id,
        "exam_b_id": exam_b.id,
        "b_student_id": student_b.id,
    }
    db.close()
    yield data

    db = SessionLocal()
    # Papers/award sheets the per-paper tests attached to the fixture exams.
    fixture_exam_ids = data["exam_ids"] + [data["draft_exam_id"]]
    sheet_ids = [r[0] for r in db.query(AwardSheet.id).filter(AwardSheet.exam_id.in_(fixture_exam_ids)).all()]
    if sheet_ids:
        db.query(AwardSheetMark).filter(AwardSheetMark.award_sheet_id.in_(sheet_ids)).delete(synchronize_session=False)
        db.query(AwardSheet).filter(AwardSheet.id.in_(sheet_ids)).delete(synchronize_session=False)
    es_ids = [r[0] for r in db.query(ExamSubject.id).filter(ExamSubject.exam_id.in_(fixture_exam_ids)).all()]
    if es_ids:
        db.query(ExamResult).filter(ExamResult.exam_subject_id.in_(es_ids)).delete(synchronize_session=False)
        db.query(ExamSubject).filter(ExamSubject.id.in_(es_ids)).delete(synchronize_session=False)
    if _paper_subject_ids:
        db.query(Subject).filter(Subject.id.in_(_paper_subject_ids)).delete(synchronize_session=False)
        _paper_subject_ids.clear()
    db.query(FinalResult).filter(FinalResult.school_id == data["school_id"]).delete()
    db.query(Result).filter(Result.exam_id.in_(data["exam_ids"] + [data["draft_exam_id"]])).delete()
    db.query(Exam).filter(Exam.id.in_(data["exam_ids"] + [data["draft_exam_id"]])).delete()
    db.query(Student).filter(Student.school_id == data["school_id"],
                             Student.id.in_(list(data["student_ids"].values()))).delete()
    db.query(Section).filter(Section.id.in_([data["section1_id"], data["section2_id"]])).delete()
    db.query(SchoolClass).filter(SchoolClass.id == data["class_id"]).delete()

    db.query(FinalResult).filter(FinalResult.school_id == data["school_b_id"]).delete()
    db.query(Result).filter(Result.exam_id == data["exam_b_id"]).delete()
    db.query(Exam).filter(Exam.id == data["exam_b_id"]).delete()
    db.query(Student).filter(Student.id == data["b_student_id"]).delete()
    db.query(Section).filter(Section.school_id == data["school_b_id"]).delete()
    db.query(SchoolClass).filter(SchoolClass.school_id == data["school_b_id"]).delete()
    db.query(AcademicYear).filter(AcademicYear.school_id == data["school_b_id"]).delete()
    db.query(User).filter(User.school_id == data["school_b_id"]).delete()
    db.query(School).filter(School.id == data["school_b_id"]).delete()
    db.commit()
    db.close()


def _calc(admin, env, exam_ids, class_id=None, threshold=33.0):
    return client.post(
        f"{BASE}/final-results/calculate",
        headers=admin,
        json={"class_id": class_id if class_id is not None else env["class_id"],
              "exam_ids": exam_ids, "pass_threshold": threshold},
    )


def _rows_by_student(response_json):
    return {r["student_id"]: r for r in response_json["rows"]}


# --------------------------------------------------------------------------- #
# checklist options
# --------------------------------------------------------------------------- #
def test_exam_options_only_published_exams_of_this_class(admin, final_env):
    response = client.get(
        f"{BASE}/final-results/exams",
        headers=admin,
        params={"class_id": final_env["class_id"]},
    )
    assert response.status_code == 200, response.text
    options = response.json()
    listed = {o["exam_id"] for o in options}
    assert listed == set(final_env["exam_ids"]), "only the 3 published exams of this class"
    assert final_env["draft_exam_id"] not in listed, "unpublished exam must not be offered"
    assert all(o["is_published"] for o in options)
    assert all(o["results_count"] == 4 for o in options), "every exam has 4 student results"
    assert options[0]["start_date"] <= options[-1]["start_date"], "ordered by date"


def test_list_before_any_calculation_is_empty(admin, final_env):
    response = client.get(
        f"{BASE}/final-results/",
        headers=admin,
        params={"class_id": final_env["class_id"]},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["calculated"] == 0 and body["rows"] == []


# --------------------------------------------------------------------------- #
# calculation: average, positions, pass/fail
# --------------------------------------------------------------------------- #
def test_calculate_averages_positions_and_pass_fail(admin, final_env):
    response = _calc(admin, final_env, final_env["exam_ids"])
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["calculated"] == 4
    assert body["passed"] == 3 and body["failed"] == 1
    assert body["exam_ids"] == final_env["exam_ids"]
    assert body["class_name"]

    rows = _rows_by_student(body)
    ids = final_env["student_ids"]

    assert rows[ids["ada"]]["average_percentage"] == 90.0
    assert rows[ids["bilal"]]["average_percentage"] == 80.0
    assert rows[ids["chen"]]["average_percentage"] == 60.0
    assert rows[ids["dina"]]["average_percentage"] == 25.0

    # class-wise positions (1 = best)
    assert rows[ids["ada"]]["position"] == 1
    assert rows[ids["bilal"]]["position"] == 2
    assert rows[ids["chen"]]["position"] == 3
    assert rows[ids["dina"]]["position"] == 4

    # section-wise ranks: Ada/Bilal in section1, Chen/Dina in section2
    assert rows[ids["ada"]]["section_rank"] == 1
    assert rows[ids["bilal"]]["section_rank"] == 2
    assert rows[ids["chen"]]["section_rank"] == 1
    assert rows[ids["dina"]]["section_rank"] == 2
    assert rows[ids["ada"]]["section_id"] == final_env["section1_id"]
    assert rows[ids["chen"]]["section_id"] == final_env["section2_id"]

    # pass/fail from the average vs the threshold (33)
    assert rows[ids["ada"]]["pass_status"] == "pass"
    assert rows[ids["bilal"]]["pass_status"] == "pass"
    assert rows[ids["chen"]]["pass_status"] == "pass"
    assert rows[ids["dina"]]["pass_status"] == "fail"

    # every row shows the evidence: one breakdown entry per ticked exam
    for row in body["rows"]:
        assert row["exams_included"] == 3
        assert len(row["breakdown"]) == 3
        assert {b["exam_id"] for b in row["breakdown"]} == set(final_env["exam_ids"])
        assert row["pass_threshold"] == 33.0


def test_higher_threshold_flips_marginal_students(admin, final_env):
    # Chen averages 60 -> passes at 33, fails at 65.
    response = _calc(admin, final_env, final_env["exam_ids"], threshold=65.0)
    assert response.status_code == 200, response.text
    rows = _rows_by_student(response.json())
    ids = final_env["student_ids"]
    assert rows[ids["chen"]]["pass_status"] == "fail"
    assert rows[ids["ada"]]["pass_status"] == "pass"
    assert rows[ids["dina"]]["pass_status"] == "fail"


def test_any_number_of_exams_can_be_ticked(admin, final_env):
    # Tick only the first two exams -> averages recalculate over those two.
    e1, e2, _ = final_env["exam_ids"]
    response = _calc(admin, final_env, [e1, e2])
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["exam_ids"] == [e1, e2]
    assert body["calculated"] == 4

    rows = _rows_by_student(body)
    ids = final_env["student_ids"]
    assert rows[ids["ada"]]["average_percentage"] == 87.5  # (90 + 85) / 2
    assert rows[ids["bilal"]]["average_percentage"] == 82.5  # (80 + 85) / 2
    assert rows[ids["chen"]]["average_percentage"] == 65.0  # (70 + 60) / 2
    assert rows[ids["dina"]]["average_percentage"] == 27.5  # (30 + 25) / 2
    assert rows[ids["ada"]]["exams_included"] == 2
    assert all(len(r["breakdown"]) == 2 for r in body["rows"])
    # rows are replaced, not duplicated
    assert {r["student_id"] for r in body["rows"]} == set(ids.values())

    # GET reflects the latest selection
    listed = client.get(
        f"{BASE}/final-results/",
        headers=admin,
        params={"class_id": final_env["class_id"]},
    ).json()
    assert listed["exam_ids"] == [e1, e2]
    assert listed["calculated"] == 4


def test_single_exam_selection_is_allowed(admin, final_env):
    e1, _, _ = final_env["exam_ids"]
    response = _calc(admin, final_env, [e1])
    assert response.status_code == 200, response.text
    rows = _rows_by_student(response.json())
    ids = final_env["student_ids"]
    assert rows[ids["ada"]]["average_percentage"] == 90.0
    assert rows[ids["ada"]]["exams_included"] == 1


# --------------------------------------------------------------------------- #
# validation
# --------------------------------------------------------------------------- #
def test_validation_rejects_bad_selections(admin, final_env):
    empty = client.post(
        f"{BASE}/final-results/calculate",
        headers=admin,
        json={"class_id": final_env["class_id"], "exam_ids": []},
    )
    assert empty.status_code == 422, "empty selection is rejected"

    unpublished = _calc(admin, final_env, [final_env["draft_exam_id"]])
    assert unpublished.status_code == 400
    assert "not published" in unpublished.json()["detail"]

    unknown = _calc(admin, final_env, [99999999])
    assert unknown.status_code == 400
    assert "not found" in unknown.json()["detail"]

    # exam from another class of the same school
    other_class_exam = client.get(
        f"{BASE}/exams/", headers=admin, params={"limit": 200}
    ).json()
    foreign = next(
        (e for e in other_class_exam
         if e["class_id"] != final_env["class_id"] and e["id"] not in final_env["exam_ids"]),
        None,
    )
    if foreign is not None:
        mixed = _calc(admin, final_env, [final_env["exam_ids"][0], foreign["id"]])
        assert mixed.status_code == 400
        assert "does not belong" in mixed.json()["detail"]


# --------------------------------------------------------------------------- #
# RBAC
# --------------------------------------------------------------------------- #
def test_staff_roles_without_permission_are_denied(teacher, student_user, final_env):
    for headers in (teacher, student_user):
        assert client.get(
            f"{BASE}/final-results/exams",
            headers=headers,
            params={"class_id": final_env["class_id"]},
        ).status_code == 403
        assert client.get(
            f"{BASE}/final-results/",
            headers=headers,
            params={"class_id": final_env["class_id"]},
        ).status_code == 403
        assert _calc(headers, final_env, final_env["exam_ids"]).status_code == 403

    assert client.post(f"{BASE}/final-results/calculate").status_code == 401


# --------------------------------------------------------------------------- #
# multi-tenant isolation
# --------------------------------------------------------------------------- #
def test_another_school_cannot_use_this_schools_class_or_exams(admin, final_env):
    options = client.get(
        f"{BASE}/final-results/exams",
        headers=admin,
        params={"class_id": final_env["class_b_id"]},
    )
    assert options.status_code == 404, "school A admin must not see school B's checklist"

    listed = client.get(
        f"{BASE}/final-results/",
        headers=admin,
        params={"class_id": final_env["class_b_id"]},
    )
    assert listed.status_code == 404

    foreign_class = _calc(admin, final_env, final_env["exam_ids"],
                          class_id=final_env["class_b_id"])
    assert foreign_class.status_code == 404

    # school B's exam ticked into school A's class -> rejected (wrong class + wrong school)
    mixed = _calc(admin, final_env, [final_env["exam_ids"][0], final_env["exam_b_id"]])
    assert mixed.status_code == 400

    # school B's results never leak into school A's rows
    listed = client.get(
        f"{BASE}/final-results/",
        headers=admin,
        params={"class_id": final_env["class_id"]},
    )
    assert listed.status_code == 200
    assert all(r["student_id"] != final_env["b_student_id"] for r in listed.json()["rows"])


# --------------------------------------------------------------------------- #
# clearing
# --------------------------------------------------------------------------- #
def test_clear_removes_class_final_result(admin, final_env):
    response = client.request(
        "DELETE",
        f"{BASE}/final-results/",
        headers=admin,
        params={"class_id": final_env["class_id"]},
    )
    assert response.status_code == 200, response.text
    assert response.json()["cleared"] >= 1

    listed = client.get(
        f"{BASE}/final-results/",
        headers=admin,
        params={"class_id": final_env["class_id"]},
    ).json()
    assert listed["calculated"] == 0 and listed["rows"] == []


# --------------------------------------------------------------------------- #
# per-paper averages across the ticked exams (read-only)
# --------------------------------------------------------------------------- #
def _add_papers(env):
    """Give the fixture exams real papers: Math on all 3 exams, English on 2.

    Math is set out of 100 / 50 / 100 across the three exams on purpose, so a
    correct per-paper average has to average PERCENTAGES, not raw marks.
    """
    db = SessionLocal()
    tag = uuid.uuid4().hex[:6]
    math = Subject(name=f"FR Math {tag}", code=f"FRM{tag}", school_id=env["school_id"])
    english = Subject(name=f"FR English {tag}", code=f"FRE{tag}", school_id=env["school_id"])
    db.add_all([math, english])
    db.flush()
    _paper_subject_ids.extend([math.id, english.id])

    e1, e2, e3 = env["exam_ids"]
    layout = [
        (e1, math, 100), (e1, english, 100),
        (e2, math, 50), (e2, english, 100),
        (e3, math, 100),
    ]
    es_ids = {}
    for exam_id, subject, total in layout:
        es = ExamSubject(exam_id=exam_id, subject_id=subject.id,
                         total_marks=total, pass_marks=int(total * 0.4))
        db.add(es)
        db.flush()
        es_ids[(exam_id, subject.id)] = es.id

    marks = {
        math.id: {
            e1: {"ada": 80, "bilal": 70, "chen": 60, "dina": 30},
            e2: {"ada": 45, "bilal": 40, "chen": 24, "dina": 10},
            e3: {"ada": 90, "bilal": 60, "chen": 55, "dina": 25},
        },
        english.id: {
            e1: {"ada": 88, "bilal": 72, "chen": 66, "dina": 40},
            e2: {"ada": 46, "bilal": 38, "chen": 30, "dina": 22},
        },
    }
    for subject_id, per_exam in marks.items():
        for exam_id, per_student in per_exam.items():
            for key, mark in per_student.items():
                db.add(ExamResult(
                    exam_subject_id=es_ids[(exam_id, subject_id)],
                    student_id=env["student_ids"][key],
                    marks_obtained=float(mark),
                ))
    db.commit()
    result = {"math": math.name, "english": english.name,
              "math_id": math.id, "english_id": english.id}
    db.close()
    return result


@pytest.fixture(scope="module")
def papers(final_env):
    return _add_papers(final_env)


@pytest.fixture(scope="module")
def fr_admin():
    """Admin login that exists in every environment.

    The file's other tests use the seeded ``schooladmin`` tenant account,
    which the local dev database does not have; these tests only need a
    school-linked user who may read final results, so they log in as the
    seeded superuser instead of erroring on the env gap.
    """
    return _login("admin", "admin123")


def _by_paper(admin, env, exam_ids=None, class_id=None):
    ids = env["exam_ids"] if exam_ids is None else exam_ids
    return client.get(
        f"{BASE}/final-results/by-paper",
        headers=admin,
        params={"class_id": env["class_id"] if class_id is None else class_id,
                "exam_ids": ",".join(str(i) for i in ids)},
    )


def test_by_paper_averages_each_paper_across_ticked_exams(fr_admin, final_env, papers):
    response = _by_paper(fr_admin, final_env)
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["exam_ids"] == final_env["exam_ids"]
    assert body["students"] == 4
    assert [s["subject_name"] for s in body["subjects"]] == [papers["math"], papers["english"]]
    assert [e["exam_id"] for e in body["exams"]] == final_env["exam_ids"]
    assert body["class_name"]

    rows = {r["student_id"]: r for r in body["rows"]}
    ids = final_env["student_ids"]

    def cell(row, subject_name):
        return next(c for c in row["subjects"] if c["subject_name"] == subject_name)

    # the overall column agrees with the single-exam pipeline's average
    assert rows[ids["ada"]]["average_percentage"] == 90.0
    assert rows[ids["ada"]]["exams_included"] == 3
    assert rows[ids["ada"]]["section_name"] == "A1"
    assert rows[ids["ada"]]["student_no"].startswith("FR-ada")

    # best overall first
    assert [r["student_id"] for r in body["rows"]] == [
        ids["ada"], ids["bilal"], ids["chen"], ids["dina"]
    ]

    # Math: 3 exams. Percentages averaged (80/90/90 -> 86.67), raw marks kept
    # per exam with their own totals (the middle paper is out of 50).
    ada_math = cell(rows[ids["ada"]], papers["math"])
    assert ada_math["exams_included"] == 3
    assert [m["exam_id"] for m in ada_math["marks"]] == final_env["exam_ids"]
    assert [m["total_marks"] for m in ada_math["marks"]] == [100.0, 50.0, 100.0]
    assert [m["percentage"] for m in ada_math["marks"]] == [80.0, 90.0, 90.0]
    assert ada_math["average_percentage"] == 86.67   # (80 + 90 + 90) / 3
    assert ada_math["average_marks"] == 71.67        # (80 + 45 + 90) / 3 - differs on purpose

    assert cell(rows[ids["bilal"]], papers["math"])["average_percentage"] == 70.0   # (70+80+60)/3
    assert cell(rows[ids["chen"]], papers["math"])["average_percentage"] == 54.33   # (60+48+55)/3
    assert cell(rows[ids["dina"]], papers["math"])["average_percentage"] == 25.0    # (30+20+25)/3

    # English exists in only 2 exams -> mean of those two, not padded with zeros
    ada_english = cell(rows[ids["ada"]], papers["english"])
    assert ada_english["exams_included"] == 2
    assert len(ada_english["marks"]) == 2
    assert ada_english["average_percentage"] == 67.0                    # (88 + 46) / 2
    assert cell(rows[ids["dina"]], papers["english"])["average_percentage"] == 31.0  # (40 + 22) / 2


def test_by_paper_writes_nothing(fr_admin, final_env, papers):
    def stored():
        return client.get(
            f"{BASE}/final-results/",
            headers=fr_admin,
            params={"class_id": final_env["class_id"]},
        ).json()

    before = stored()
    response = _by_paper(fr_admin, final_env)
    assert response.status_code == 200, response.text
    assert stored() == before, "the per-paper view must not store anything"


def test_by_paper_prefers_verified_award_sheet_marks(fr_admin, final_env, papers):
    # A verified award sheet for Math/section1 overrules the legacy row.
    db = SessionLocal()
    e1 = final_env["exam_ids"][0]
    es = (db.query(ExamSubject)
          .filter(ExamSubject.exam_id == e1, ExamSubject.subject_id == papers["math_id"])
          .one())
    sheet = AwardSheet(
        exam_id=e1,
        exam_subject_id=es.id,
        class_id=final_env["class_id"],
        section_id=final_env["section1_id"],
        school_id=final_env["school_id"],
        status="verified",
    )
    db.add(sheet)
    db.flush()
    db.add(AwardSheetMark(
        award_sheet_id=sheet.id,
        student_id=final_env["student_ids"]["ada"],
        marks_obtained=95.0,
    ))
    db.commit()
    db.close()

    response = _by_paper(fr_admin, final_env)
    assert response.status_code == 200, response.text
    rows = {r["student_id"]: r for r in response.json()["rows"]}
    ids = final_env["student_ids"]

    def math_cell(row):
        return next(c for c in row["subjects"] if c["subject_name"] == papers["math"])

    # Ada: sheet 95 replaces legacy 80 in exam 1 -> (95 + 90 + 90) / 3
    assert math_cell(rows[ids["ada"]])["marks"][0]["marks_obtained"] == 95.0
    assert math_cell(rows[ids["ada"]])["average_percentage"] == 91.67

    # Bilal sits in the same section but has no sheet mark -> legacy row stands
    assert math_cell(rows[ids["bilal"]])["marks"][0]["marks_obtained"] == 70.0
    assert math_cell(rows[ids["bilal"]])["average_percentage"] == 70.0


def test_by_paper_rejects_bad_selections(fr_admin, final_env, papers):
    draft = _by_paper(fr_admin, final_env, exam_ids=[final_env["draft_exam_id"]])
    assert draft.status_code == 400
    assert "not published" in draft.json()["detail"]

    unknown = _by_paper(fr_admin, final_env, exam_ids=[99999999])
    assert unknown.status_code == 400
    assert "not found" in unknown.json()["detail"]

    empty = client.get(
        f"{BASE}/final-results/by-paper",
        headers=fr_admin,
        params={"class_id": final_env["class_id"], "exam_ids": ""},
    )
    assert empty.status_code == 400
    assert "at least one" in empty.json()["detail"]

    junk = client.get(
        f"{BASE}/final-results/by-paper",
        headers=fr_admin,
        params={"class_id": final_env["class_id"], "exam_ids": "abc"},
    )
    assert junk.status_code == 400
    assert "comma-separated" in junk.json()["detail"]

    # an exam of another class of the same school
    other_class_exam = client.get(f"{BASE}/exams/", headers=fr_admin, params={"limit": 200}).json()
    foreign = next(
        (e for e in other_class_exam
         if e["class_id"] != final_env["class_id"] and e["id"] not in final_env["exam_ids"]),
        None,
    )
    if foreign is not None:
        mixed = _by_paper(fr_admin, final_env, exam_ids=[final_env["exam_ids"][0], foreign["id"]])
        assert mixed.status_code == 400
        assert "does not belong" in mixed.json()["detail"]

    wrong_class = _by_paper(fr_admin, final_env, class_id=99999999)
    assert wrong_class.status_code == 404


def test_by_paper_requires_permission_and_stays_in_school(teacher, student_user, fr_admin, final_env, papers):
    for headers in (teacher, student_user):
        assert _by_paper(headers, final_env).status_code == 403
    assert client.get(f"{BASE}/final-results/by-paper").status_code == 401

    # another school's class -> 404, nothing leaks across tenants
    assert _by_paper(fr_admin, final_env, class_id=final_env["class_b_id"]).status_code == 404
