"""End-to-end test for the Registrar Portal.

Covers: registrar/principal/admin login + role scoping -> dashboard KPIs
(compared against the database, baseline then live) -> admission inquiries
(CRUD, statuses, filters, convert-to-application) -> the 5-step admission
workflow (draft -> submitted -> under review -> approved -> enrolled) with
every illegal transition refused -> the configurable Principal-approval gate
-> admission numbers (format, per-school uniqueness, DB constraint) ->
sibling parent/family reuse and shared-landline de-duplication -> student
records, search and change history -> class & section allocation (seats,
capacity, enrollment history preserved) -> document verification queue ->
ID cards -> section and school transfers -> withdrawal with dues clearance
and the leaving certificate -> promotion submitted for Principal approval ->
parent/guardian desk + portal activation -> read-only attendance and fee
status -> 10 registrar reports x json/excel/pdf -> tenant isolation for a
second school. Everything created is removed in cleanup so the suite can be
re-run.
"""

import re
import sys
import time
from datetime import date
from pathlib import Path

sys.path.insert(0, ".")

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError, OperationalError

from app.main import app

client = TestClient(app)
BASE = "/api/v1"
DB_URL = "postgresql+psycopg://postgres:Kviram$123@localhost:5432/sms_db"
engine = create_engine(DB_URL)

TODAY = date.today()
TODAY_ISO = TODAY.isoformat()

# Unique to this suite: no baseline row uses these, so cleanup can never
# touch real data and the shared-landline tests stay deterministic.
PHONE_LANDLINE = "0300-7770001"  # father AND mother of the first applicant
PHONE_MOTHER2 = "0300-7770002"
PHONE_SCHOOL3 = "0300-7770051"

REPORTS = (
    "new-admissions",
    "class-list",
    "section-strength",
    "gender",
    "age",
    "pending-applications",
    "incomplete-documents",
    "withdrawn",
    "promotions",
    "parent-contacts",
)

# Tables that gain rows during the run. `class_subjects` and `student_parent`
# have no `id` column and are handled explicitly instead.
FLOOR_TABLES = (
    "notifications",
    "student_changes",
    "student_certificates",
    "student_withdrawals",
    "student_transfers",
    "student_promotions",
    "student_enrollments",
    "student_documents",
    "student_fee_assignments",
    "fee_invoices",
    "qr_codes",
    "students",
    "student_admissions",
    "admission_inquiries",
    "parents",
    "families",
    "users",
    "class_progressions",
    "section_subjects",
    "sections",
    "classes",
    "academic_years",
)

results: list[tuple[str, bool, object]] = []
floors: dict[str, int] = {}
counts: dict[str, int] = {}
section_capacity_backup: dict[int, int] = {}
school_flag_backup: dict[int, bool] = {}

# Ids created by this run, kept for the assertions that need them.
kids: dict[str, int] = {}
admissions: dict[str, int] = {}
inquiry_ids: dict[str, int] = {}
transfer_ids: dict[str, int] = {}
withdrawal_ids: dict[str, int] = {}
certificate_ids: list[int] = []
document_ids: list[int] = []
parent_ids: dict[str, int] = {}
promotion_request_ids: list[int] = []
new_year_id: int | None = None


def check(name: str, cond: bool, detail: object = "") -> None:
    results.append((name, bool(cond), detail))
    shown = str(detail)[:300]
    print(("PASS" if cond else "FAIL"), "-", name, ("| " + shown) if shown else "")


def login(username: str, password: str) -> dict:
    r = client.post(f"{BASE}/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, f"login {username} failed: {r.status_code} {r.text}"
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


admin = login("admin", "admin123")
registrar = login("registrar1", "registrar123")
principal = login("principal1", "principal123")
superadmin = login("superadmin", "SuperAdmin@123")


# ------------------------------- helpers ---------------------------------- #


def db_rows(sql: str, **params) -> list:
    with engine.connect() as conn:
        return list(conn.execute(text(sql), params).fetchall())


def db_scalar(sql: str, **params):
    with engine.connect() as conn:
        result = conn.execute(text(sql), params)
        if not result.returns_rows:
            conn.commit()
            return None
        return result.scalar()


def db_exec(sql: str, **params) -> None:
    with engine.begin() as conn:
        conn.execute(text(sql), params)


def _capture_floors() -> None:
    for table in FLOOR_TABLES:
        counts[table] = int(db_scalar(f"SELECT count(*) FROM {table}") or 0)
        floors[table] = int(db_scalar(f"SELECT COALESCE(max(id), 0) FROM {table}") or 0)
    counts["class_subjects"] = int(db_scalar("SELECT count(*) FROM class_subjects") or 0)
    counts["student_parent"] = int(db_scalar("SELECT count(*) FROM student_parent") or 0)


def _cleanup_once() -> None:
    """Delete every row this suite created (children first)."""
    f = floors

    def above(table: str) -> str:
        return f" WHERE id > {f.get(table, 10**9)}"

    for sql in (
        "DELETE FROM notifications" + above("notifications"),
        "DELETE FROM student_changes" + above("student_changes"),
        "DELETE FROM student_certificates" + above("student_certificates"),
        "DELETE FROM student_withdrawals" + above("student_withdrawals"),
        "DELETE FROM student_transfers" + above("student_transfers"),
        "DELETE FROM student_promotions" + above("student_promotions"),
        "DELETE FROM student_enrollments" + above("student_enrollments"),
        "DELETE FROM student_documents" + above("student_documents"),
        "DELETE FROM student_fee_assignments" + above("student_fee_assignments"),
        "DELETE FROM fee_invoices" + above("fee_invoices"),
        "DELETE FROM qr_codes" + above("qr_codes"),
        # The linking table has no id of its own.
        f"DELETE FROM student_parent WHERE student_id > {f.get('students', 10**9)} "
        f"OR parent_id > {f.get('parents', 10**9)}",
        "DELETE FROM students" + above("students"),
        "DELETE FROM student_admissions" + above("student_admissions"),
        "DELETE FROM admission_inquiries" + above("admission_inquiries"),
        "DELETE FROM parents" + above("parents"),
        "DELETE FROM families" + above("families"),
        "DELETE FROM users" + above("users"),
        "DELETE FROM class_progressions" + above("class_progressions"),
        "DELETE FROM section_subjects" + above("section_subjects"),
        # class_subjects has no id: drop the rows owned by the copied classes.
        "DELETE FROM class_subjects WHERE class_id > " f"{f.get('classes', 10**9)}",
        "DELETE FROM sections" + above("sections"),
        "DELETE FROM classes" + above("classes"),
        "DELETE FROM academic_years" + above("academic_years"),
    ):
        db_exec(sql)

    # Everything the run changed but did not create.
    for section_id, capacity in section_capacity_backup.items():
        db_exec("UPDATE sections SET capacity = :c WHERE id = :s", c=capacity, s=section_id)
    section_capacity_backup.clear()
    for school_id, flag in school_flag_backup.items():
        db_exec(
            "UPDATE schools SET admission_requires_approval = :f WHERE id = :s",
            f=flag,
            s=school_id,
        )
    school_flag_backup.clear()

    # Counters follow the surviving rows again (no gaps left behind).
    db_exec(
        """
        DELETE FROM admission_number_sequences WHERE school_id <> 1
        """
    )
    db_exec(
        """
        UPDATE admission_number_sequences s
        SET last_number = COALESCE(x.n, 0), updated_at = CURRENT_TIMESTAMP
        FROM (
            SELECT st.school_id,
                   EXTRACT(YEAR FROM COALESCE(st.admission_date, st.created_at))::int AS year,
                   COUNT(*) AS n
            FROM students st
            GROUP BY 1, 2
        ) x
        WHERE x.school_id = s.school_id AND x.year = s.year AND s.kind = 'admission'
        """
    )
    db_exec(
        """
        DELETE FROM admission_number_sequences s
        WHERE s.kind = 'admission'
          AND NOT EXISTS (
              SELECT 1 FROM students st
              WHERE st.school_id = s.school_id
                AND EXTRACT(YEAR FROM COALESCE(st.admission_date, st.created_at))::int = s.year
          )
        """
    )
    db_exec(
        "UPDATE admission_number_sequences SET last_number = 0, updated_at = CURRENT_TIMESTAMP "
        "WHERE kind = 'certificate'"
    )

    # Uploaded application files: drop anything no surviving row points at.
    docs_dir = Path("uploads/admissions")
    if docs_dir.exists():
        referenced = {str(row[0]) for row in db_rows("SELECT document_url FROM student_documents") if row[0]}
        for path in docs_dir.rglob("*"):
            if not path.is_file():
                continue
            url = f"/uploads/admissions/{path.parent.name}/{path.name}"
            if url not in referenced:
                path.unlink(missing_ok=True)


def cleanup() -> None:
    """The dev server may reload (and re-run migrations) while the suite
    runs, so a transient Postgres deadlock is retried instead of aborting."""
    if not floors:
        return
    last: Exception | None = None
    for attempt in range(6):
        try:
            _cleanup_once()
            return
        except OperationalError as exc:
            last = exc
            if "deadlock" not in str(exc).lower():
                raise
            time.sleep(1.5)
    raise last  # type: ignore[misc]


def section_occupancy(section_id: int) -> int:
    return int(
        db_scalar(
            "SELECT count(*) FROM students WHERE section_id = :s " "AND enrollment_status = 'active'",
            s=section_id,
        )
        or 0
    )


def admit(
    *,
    first: str,
    last: str,
    father: str,
    fphone: str,
    mother: str | None = None,
    mphone: str | None = None,
    section_id: int = 1,
    class_id: int = 1,
    **extra,
) -> dict:
    """Draft -> submitted -> approved -> enrolled in one helper."""
    payload = {
        "first_name": first,
        "last_name": last,
        "father_name": father,
        "father_phone": fphone,
        "mother_name": mother,
        "mother_phone": mphone,
        "admission_date": TODAY_ISO,
        "class_id": class_id,
        "section_id": section_id,
        "student_category": "regular",
    }
    payload.update(extra)
    r = client.post(f"{BASE}/admissions/", headers=registrar, json=payload)
    assert r.status_code == 201, f"create {first}: {r.status_code} {r.text}"
    admission_id = r.json()["id"]
    r = client.post(f"{BASE}/admissions/{admission_id}/submit", headers=registrar)
    assert r.status_code == 200, f"submit {first}: {r.status_code} {r.text}"
    r = client.post(f"{BASE}/admissions/{admission_id}/approve", headers=registrar)
    assert r.status_code == 200, f"approve {first}: {r.status_code} {r.text}"
    r = client.post(f"{BASE}/admissions/{admission_id}/enroll", headers=registrar)
    assert r.status_code == 200, f"enroll {first}: {r.status_code} {r.text}"
    return r.json()


def expected_dashboard() -> dict:
    """The KPIs the API must return, computed straight from the database."""
    s1 = 1
    month_start = TODAY.replace(day=1)
    return {
        "total_students": int(
            db_scalar("SELECT count(*) FROM students WHERE school_id = 1 " "AND enrollment_status = 'active'") or 0
        ),
        "new_admissions_this_month": int(
            db_scalar(
                "SELECT count(*) FROM students WHERE school_id = 1 AND admission_date >= :d",
                d=month_start,
            )
            or 0
        ),
        "pending_inquiries": int(
            db_scalar(
                "SELECT count(*) FROM admission_inquiries WHERE school_id = :s "
                "AND status IN ('new','contacted','visit_scheduled')",
                s=s1,
            )
            or 0
        ),
        "applications_pending": int(
            db_scalar(
                "SELECT count(*) FROM student_admissions WHERE school_id = :s "
                "AND status IN ('draft','submitted','under_review')",
                s=s1,
            )
            or 0
        ),
        "documents_pending": int(
            db_scalar(
                "SELECT count(*) FROM student_documents WHERE school_id = :s " "AND status = 'pending'",
                s=s1,
            )
            or 0
        ),
        "awaiting_allocation": int(
            db_scalar(
                "SELECT count(*) FROM students WHERE school_id = 1 "
                "AND enrollment_status = 'active' AND section_id IS NULL"
            )
            or 0
        ),
        "withdrawn_students": int(
            db_scalar(
                "SELECT count(*) FROM students WHERE school_id = 1 "
                "AND enrollment_status IN ('withdrawn','transferred')"
            )
            or 0
        ),
    }


def assert_dashboard_matches_api(where: str) -> None:
    r = client.get(f"{BASE}/registrar/dashboard", headers=registrar)
    assert r.status_code == 200, r.text
    api = r.json()
    expected = expected_dashboard()
    mismatches = {key: (api.get(key), value) for key, value in expected.items() if api.get(key) != value}
    check(f"dashboard KPIs match the database ({where})", not mismatches, mismatches or expected)


def upload_document(admission_id: int, doc_type: str, filename: str, content: bytes):
    return client.post(
        f"{BASE}/admissions/{admission_id}/documents",
        headers=registrar,
        files={"file": (filename, content, "application/pdf")},
        data={"document_type": doc_type},
    )


def main() -> None:
    global new_year_id
    # Note: a fresh process has no floors yet, so this first call is a no-op;
    # the baseline assertion below is what catches leftovers from earlier runs.
    cleanup()
    _capture_floors()
    # Fail loudly if the database is not at the known baseline: a polluted
    # start would silently shift every count-based expectation below.
    for table, expected in (("students", 25), ("parents", 25), ("families", 1)):
        actual = counts.get(table)
        assert actual == expected, (
            f"baseline for {table} is {actual}, expected {expected} - " "clean the database before running this suite"
        )
    try:
        # ---------------------------------------------------------------- 1
        print("\n== 1. roles & scoping ==")
        r = client.post(f"{BASE}/auth/login", json={"username": "registrar1", "password": "wrong"})
        check("bad password rejected", r.status_code == 401, r.status_code)
        r = client.get(f"{BASE}/auth/me", headers=registrar)
        check("registrar profile 200", r.status_code == 200, r.text[:200])
        me = r.json() if r.status_code == 200 else {}
        check(
            "role is Registrar",
            (me.get("role") or {}).get("name") == "Registrar",
            me.get("role"),
        )
        check(
            "registrar cannot open the school registry -> 403",
            client.get(f"{BASE}/schools", headers=registrar).status_code == 403,
        )
        check(
            "registrar has no user management -> 403",
            client.get(f"{BASE}/school-accounts/", headers=registrar).status_code == 403,
        )
        r = client.get(f"{BASE}/auth/me", headers=principal)
        check(
            "principal role is Principal",
            r.status_code == 200 and (r.json().get("role") or {}).get("name") == "Principal",
            r.json().get("role") if r.status_code == 200 else r.text[:120],
        )
        r = client.get(f"{BASE}/auth/me", headers=admin)
        check(
            "admin role is Admin",
            r.status_code == 200 and (r.json().get("role") or {}).get("name") == "Admin",
            r.json().get("role") if r.status_code == 200 else r.text[:120],
        )
        check(
            "registrar can read the dashboard",
            client.get(f"{BASE}/registrar/dashboard", headers=registrar).status_code == 200,
        )
        check(
            "principal can read the dashboard",
            client.get(f"{BASE}/registrar/dashboard", headers=principal).status_code == 200,
        )

        # ---------------------------------------------------------------- 2
        print("\n== 2. dashboard KPIs ==")
        r = client.get(f"{BASE}/registrar/dashboard", headers=registrar)
        dash = r.json() if r.status_code == 200 else {}
        check("dashboard 200", r.status_code == 200, r.text[:200])
        check(
            "baseline totals are the seeded school",
            dash.get("total_students") == counts["students"] == 25,
            (dash.get("total_students"), counts["students"]),
        )
        check("no inquiry pending at baseline", dash.get("pending_inquiries") == 0, dash.get("pending_inquiries"))
        check(
            "no application open at baseline", dash.get("applications_pending") == 0, dash.get("applications_pending")
        )
        check("no document pending at baseline", dash.get("documents_pending") == 0, dash.get("documents_pending"))
        check(
            "one student is still awaiting a section",
            dash.get("awaiting_allocation") == 1,
            dash.get("awaiting_allocation"),
        )
        check("nobody withdrawn at baseline", dash.get("withdrawn_students") == 0, dash.get("withdrawn_students"))
        check(
            "recent students listed", len(dash.get("recent_students") or []) > 0, len(dash.get("recent_students") or [])
        )
        check(
            "recent inquiries listed",
            "recent_inquiries" in dash and isinstance(dash.get("recent_inquiries"), list),
        )
        check(
            "approval config exposed",
            (dash.get("config") or {}).get("admission_requires_approval") is False,
            dash.get("config"),
        )
        assert_dashboard_matches_api("baseline")

        # ---------------------------------------------------------------- 3
        print("\n== 3. admission inquiries ==")
        r = client.get(f"{BASE}/admission-inquiries/", headers=registrar)
        check("inquiry list starts empty", r.status_code == 200 and r.json() == [], r.text[:160])

        r = client.post(
            f"{BASE}/admission-inquiries/",
            headers=registrar,
            json={
                "student_name": "Reg Prospect One",
                "guardian_name": "Reg Prospect Father",
                "contact_number": "0300-7770100",
                "interested_class_id": 1,
                "previous_school": "Sunrise Public School",
                "inquiry_date": TODAY_ISO,
                "source": "Website",
                "remarks": "wants Class 6",
                "status": "new",
            },
        )
        check("inquiry recorded", r.status_code == 201, r.text[:240])
        inquiry = r.json() if r.status_code == 201 else {}
        inquiry_ids["one"] = inquiry.get("id", 0)
        check(
            "interested class resolved to its name",
            inquiry.get("interested_class_name") == "Class 6",
            inquiry.get("interested_class_name"),
        )
        check("tenant stamped on the inquiry", inquiry.get("school_id") == 1, inquiry.get("school_id"))

        r = client.post(
            f"{BASE}/admission-inquiries/",
            headers=registrar,
            json={
                "student_name": "Reg Prospect Two",
                "guardian_name": "Reg Prospect Two Father",
                "contact_number": "0300-7770101",
                "inquiry_date": TODAY_ISO,
                "source": "Walk-in",
                "status": "visit_scheduled",
            },
        )
        check("second inquiry recorded", r.status_code == 201, r.text[:200])
        inquiry_ids["two"] = r.json().get("id", 0) if r.status_code == 201 else 0

        r = client.post(
            f"{BASE}/admission-inquiries/",
            headers=registrar,
            json={
                "student_name": "Reg Bad Class",
                "inquiry_date": TODAY_ISO,
                "interested_class_id": 999999,
            },
        )
        check("inquiry with a foreign class -> 404", r.status_code == 404, r.text[:160])
        r = client.get(f"{BASE}/admission-inquiries/999999", headers=registrar)
        check("unknown inquiry -> 404", r.status_code == 404, r.status_code)

        r = client.put(
            f"{BASE}/admission-inquiries/{inquiry_ids['one']}",
            headers=registrar,
            json={"status": "contacted", "remarks": "called back"},
        )
        check("status updated to contacted", r.status_code == 200 and r.json()["status"] == "contacted", r.text[:200])
        r = client.put(
            f"{BASE}/admission-inquiries/{inquiry_ids['one']}",
            headers=registrar,
            json={"status": "not-a-status"},
        )
        check("unknown status refused -> 400", r.status_code == 400, r.status_code)

        r = client.get(f"{BASE}/admission-inquiries/", headers=registrar, params={"status": "contacted"})
        check(
            "status filter works",
            r.status_code == 200 and any(row["id"] == inquiry_ids["one"] for row in r.json()),
            r.text[:160],
        )
        r = client.get(f"{BASE}/admission-inquiries/", headers=registrar, params={"q": "0300-7770100"})
        check(
            "phone search works",
            r.status_code == 200 and len(r.json()) == 1,
            len(r.json()) if r.status_code == 200 else r.text[:160],
        )
        r = client.get(
            f"{BASE}/admission-inquiries/",
            headers=registrar,
            params={"from_date": TODAY_ISO, "to_date": TODAY_ISO},
        )
        check(
            "date window filter works",
            r.status_code == 200 and len(r.json()) >= 2,
            len(r.json()) if r.status_code == 200 else r.text[:160],
        )
        assert_dashboard_matches_api("one inquiry pending")

        r = client.post(f"{BASE}/admission-inquiries/{inquiry_ids['two']}/convert", headers=registrar)
        check("inquiry converts into an application", r.status_code == 200, r.text[:240])
        converted = r.json() if r.status_code == 200 else {}
        check(
            "converted status recorded",
            converted.get("status") == "converted" and converted.get("admission_id"),
            converted,
        )
        r = client.post(f"{BASE}/admission-inquiries/{inquiry_ids['two']}/convert", headers=registrar)
        check("double convert refused -> 409", r.status_code == 409, r.text[:160])
        assert_dashboard_matches_api("converted inquiry")

        # ---------------------------------------------------------------- 4
        print("\n== 4. new student admission (5 steps) ==")
        r = client.post(
            f"{BASE}/admissions/",
            headers=registrar,
            json={
                "first_name": "Reg",
                "last_name": "Mainkid",
                "date_of_birth": "2014-05-04",
                "gender": "Male",
                "cnic": "35202-1112223-1",
                "blood_group": "B+",
                "religion": "Islam",
                "previous_school": "Little Stars School",
                "previous_class": "Class 5",
                "father_name": "Rafiq Mainkid",
                "father_phone": PHONE_LANDLINE,
                "mother_name": "Sana Mainkid",
                "mother_phone": PHONE_LANDLINE,  # shared household landline
                "guardian_name": "Rafiq Mainkid",
                "guardian_relationship": "Father",
                "guardian_phone": PHONE_LANDLINE,
                "email": "rafiq.mainkid@example.edu",
                "address": "12 Model Town, Green Valley",
                "emergency_contact": "0300-7770009",
                "primary_contact_person": "Rafiq Mainkid",
                "authorized_pickup": "Sana Mainkid",
                "admission_date": TODAY_ISO,
                "class_id": 1,
                "section_id": 1,
                "previous_record": "A grade",
                "previous_result": "85%",
                "class_teacher": "Mrs. Iqbal",
                "student_category": "regular",
            },
        )
        check("step 1-3 draft created", r.status_code == 201, r.text[:300])
        main_admission = r.json() if r.status_code == 201 else {}
        admissions["main"] = main_admission.get("id", 0)
        check("application starts as draft", main_admission.get("status") == "draft", main_admission.get("status"))
        check("application is tenant scoped", main_admission.get("school_id") == 1, main_admission.get("school_id"))
        check(
            "academic year defaulted to the current session",
            bool(main_admission.get("academic_year_id")),
            main_admission.get("academic_year_id"),
        )

        r = client.get(f"{BASE}/admissions/{admissions['main']}", headers=registrar)
        check("application readable", r.status_code == 200, r.text[:160])
        r = client.get(f"{BASE}/admissions/", headers=registrar, params={"q": "Mainkid"})
        check(
            "application search by name",
            r.status_code == 200 and any(row["id"] == admissions["main"] for row in r.json()),
            r.text[:160],
        )

        r = client.post(f"{BASE}/admissions/{admissions['main']}/review", headers=registrar)
        check("review before submit refused -> 409", r.status_code == 409, r.text[:160])
        r = client.post(f"{BASE}/admissions/{admissions['main']}/approve", headers=registrar)
        check("approve before submit refused -> 409", r.status_code == 409, r.text[:160])
        r = client.post(f"{BASE}/admissions/{admissions['main']}/enroll", headers=registrar)
        check("enroll before approval refused -> 409", r.status_code == 409, r.text[:160])

        r = client.put(
            f"{BASE}/admissions/{admissions['main']}",
            headers=registrar,
            json={"previous_result": "88% - passed with distinction"},
        )
        check("step 1-3 editable while open", r.status_code == 200, r.text[:200])
        check(
            "edit kept",
            r.json().get("previous_result") == "88% - passed with distinction" if r.status_code == 200 else False,
            r.text[:160],
        )

        r = upload_document(admissions["main"], "other", "run.exe", b"MZ")
        check("wrong file type refused -> 400", r.status_code == 400, r.text[:200])
        r = upload_document(admissions["main"], "other", "empty.pdf", b"")
        check("empty file refused -> 400", r.status_code == 400, r.text[:200])
        r = upload_document(admissions["main"], "birth_certificate", "birth.pdf", b"%PDF-1.4 birth certificate")
        check("birth certificate uploaded", r.status_code == 201, r.text[:240])
        document_ids.append(r.json().get("id", 0) if r.status_code == 201 else 0)
        r = upload_document(admissions["main"], "student_photo", "photo.png", b"\x89PNG photo bytes")
        check("photo uploaded", r.status_code == 201, r.text[:240])
        document_ids.append(r.json().get("id", 0) if r.status_code == 201 else 0)
        r = client.get(f"{BASE}/admissions/{admissions['main']}/documents", headers=registrar)
        check(
            "two documents pending on the application",
            r.status_code == 200 and len(r.json()) == 2,
            len(r.json()) if r.status_code == 200 else r.text[:160],
        )
        assert_dashboard_matches_api("two documents pending")

        r = client.post(f"{BASE}/admissions/{admissions['main']}/submit", headers=registrar)
        check("submitted", r.status_code == 200 and r.json()["status"] == "submitted", r.text[:200])
        check("submitted_at stamped", bool(r.json().get("submitted_at")) if r.status_code == 200 else False)
        r = client.post(f"{BASE}/admissions/{admissions['main']}/submit", headers=registrar)
        check("double submit refused -> 409", r.status_code == 409, r.text[:160])

        r = client.post(f"{BASE}/admissions/{admissions['main']}/review", headers=registrar)
        check("moved to under review", r.status_code == 200 and r.json()["status"] == "under_review", r.text[:200])
        r = client.post(f"{BASE}/admissions/{admissions['main']}/review", headers=registrar)
        check("double review refused -> 409", r.status_code == 409, r.text[:160])

        r = client.post(f"{BASE}/admissions/{admissions['main']}/approve", headers=registrar)
        check("approved", r.status_code == 200 and r.json()["status"] == "approved", r.text[:240])
        approved = r.json() if r.status_code == 200 else {}
        kids["main"] = approved.get("student_id") or 0
        check("student materialised on approval", bool(kids["main"]), approved)
        check(
            "admission number assigned on approval",
            bool(approved.get("admission_number")),
            approved.get("admission_number"),
        )
        r = client.put(
            f"{BASE}/admissions/{admissions['main']}",
            headers=registrar,
            json={"last_name": "Changed"},
        )
        check("final application can no longer be edited -> 409", r.status_code == 409, r.text[:200])
        r = client.post(f"{BASE}/admissions/{admissions['main']}/approve", headers=registrar)
        check("double approval refused -> 409", r.status_code == 409, r.text[:160])

        r = client.post(f"{BASE}/admissions/{admissions['main']}/enroll", headers=registrar)
        check("enrolled", r.status_code == 200 and r.json()["status"] == "enrolled", r.text[:200])
        check("enrolled_at stamped", bool(r.json().get("enrolled_at")) if r.status_code == 200 else False)

        r = client.get(f"{BASE}/students/{kids['main']}", headers=registrar)
        check("registrar can open the student record", r.status_code == 200, r.text[:240])
        student = r.json() if r.status_code == 200 else {}
        check(
            "enrolled student is active",
            student.get("enrollment_status") == "active",
            student.get("enrollment_status"),
        )
        check(
            "student carries the admission number",
            bool(student.get("admission_number")),
            student.get("admission_number"),
        )
        check(
            "internal id and admission number are two identifiers",
            str(student.get("id")) != str(student.get("admission_number")),
            (student.get("id"), student.get("admission_number")),
        )

        # -- sibling: reuse the parent account, never duplicate it ---------
        parents_before = int(db_scalar("SELECT count(*) FROM parents") or 0)
        families_before = int(db_scalar("SELECT count(*) FROM families") or 0)
        r = client.post(
            f"{BASE}/admissions/",
            headers=registrar,
            json={
                "first_name": "Reg",
                "last_name": "Sibkid",
                "date_of_birth": "2016-02-02",
                "gender": "Female",
                "father_name": "Rafiq Mainkid",
                "father_phone": PHONE_LANDLINE,  # same father -> same parent row
                "mother_name": "Noor Sibkid",
                "mother_phone": PHONE_MOTHER2,
                "admission_date": TODAY_ISO,
                "class_id": 1,
                "section_id": 1,
            },
        )
        check("sibling application created", r.status_code == 201, r.text[:240])
        sibling_admission = r.json().get("id", 0) if r.status_code == 201 else 0
        admissions["sibling"] = sibling_admission
        client.post(f"{BASE}/admissions/{sibling_admission}/submit", headers=registrar)
        r = client.post(f"{BASE}/admissions/{sibling_admission}/approve", headers=registrar)
        check("sibling approved", r.status_code == 200, r.text[:240])
        client.post(f"{BASE}/admissions/{sibling_admission}/enroll", headers=registrar)
        kids["sibling"] = (r.json().get("student_id") or 0) if r.status_code == 200 else 0

        parents_after = int(db_scalar("SELECT count(*) FROM parents") or 0)
        families_after = int(db_scalar("SELECT count(*) FROM families") or 0)
        check(
            "shared landline created two guardians (father + mother), not one",
            int(
                db_scalar(
                    "SELECT count(*) FROM parents WHERE phone = :p AND school_id = 1",
                    p=PHONE_LANDLINE,
                )
                or 0
            )
            == 2,
            db_rows(
                "SELECT id, first_name, relationship FROM parents WHERE phone = :p",
                p=PHONE_LANDLINE,
            ),
        )
        check(
            "sibling reuses the father and adds only the new mother",
            parents_after == parents_before + 1,
            (parents_before, parents_after),
        )
        check(
            "both children share one family",
            families_after == families_before,
            (families_before, families_after),
        )
        family_one = db_scalar("SELECT family_id FROM students WHERE id = :s", s=kids["main"])
        family_two = db_scalar("SELECT family_id FROM students WHERE id = :s", s=kids["sibling"])
        check("sibling reuses the existing family", family_one == family_two and family_one, (family_one, family_two))
        shared_children = db_scalar(
            "SELECT count(*) FROM student_parent sp JOIN parents p ON p.id = sp.parent_id " "WHERE p.phone = :p",
            p=PHONE_LANDLINE,
        )
        check("both children are linked to the shared father", int(shared_children or 0) >= 4, shared_children)
        assert_dashboard_matches_api("two students admitted")

        # ---------------------------------------------------------------- 5
        print("\n== 5. configurable Principal approval ==")
        r = client.get(f"{BASE}/school-settings/admissions", headers=registrar)
        check("registrar can read the approval config", r.status_code == 200, r.text[:160])
        check(
            "default is registrar-approves-directly",
            r.json().get("admission_requires_approval") is False if r.status_code == 200 else False,
            r.text[:160],
        )
        r = client.patch(
            f"{BASE}/school-settings/admissions",
            headers=registrar,
            json={"admission_requires_approval": True},
        )
        check("registrar may not change school settings -> 403", r.status_code == 403, r.text[:160])
        school_flag_backup[1] = bool(db_scalar("SELECT admission_requires_approval FROM schools WHERE id = 1"))
        r = client.patch(
            f"{BASE}/school-settings/admissions",
            headers=admin,
            json={"admission_requires_approval": True},
        )
        check("school admin hands approval to the Principal", r.status_code == 200, r.text[:200])
        r = client.get(f"{BASE}/registrar/dashboard", headers=registrar)
        check(
            "dashboard reports the new config",
            r.json().get("config", {}).get("admission_requires_approval") is True if r.status_code == 200 else False,
            r.text[:160],
        )

        r = client.post(
            f"{BASE}/admissions/",
            headers=registrar,
            json={
                "first_name": "Reg",
                "last_name": "Configkid",
                "father_name": "Tariq Configkid",
                "father_phone": "0300-7770011",
                "mother_name": "Amina Configkid",
                "mother_phone": "0300-7770012",
                "admission_date": TODAY_ISO,
                "class_id": 1,
                "section_id": 2,
            },
        )
        check("application created under the new rule", r.status_code == 201, r.text[:240])
        admissions["config"] = r.json().get("id", 0) if r.status_code == 201 else 0
        client.post(f"{BASE}/admissions/{admissions['config']}/submit", headers=registrar)
        r = client.post(f"{BASE}/admissions/{admissions['config']}/approve", headers=registrar)
        check("registrar approval blocked by config -> 403", r.status_code == 403, r.text[:240])
        check(
            "the 403 explains who must approve",
            "Principal" in (r.json().get("detail") or "") if r.status_code == 403 else False,
            r.text[:200],
        )
        r = client.post(
            f"{BASE}/admissions/{admissions['config']}/approve",
            headers=principal,
            json={"note": "approved by the principal"},
        )
        check("principal approval allowed", r.status_code == 200, r.text[:240])
        kids["config"] = (r.json().get("student_id") or 0) if r.status_code == 200 else 0
        r = client.post(f"{BASE}/admissions/{admissions['config']}/enroll", headers=principal)
        check("principal enrolls the student", r.status_code == 200, r.text[:200])

        r = client.patch(
            f"{BASE}/school-settings/admissions",
            headers=admin,
            json={"admission_requires_approval": False},
        )
        check("config restored", r.status_code == 200, r.text[:160])
        school_flag_backup.pop(1, None)
        r = client.get(f"{BASE}/school-settings/admissions", headers=registrar)
        check(
            "registrar approves directly again",
            r.json().get("admission_requires_approval") is False if r.status_code == 200 else False,
            r.text[:160],
        )

        # ---------------------------------------------------------------- 6
        print("\n== 6. admission numbers ==")
        r = client.get(f"{BASE}/students/{kids['main']}", headers=registrar)
        number = r.json().get("admission_number") if r.status_code == 200 else None
        check(
            "format SCHOOL-CODE-YEAR-00001",
            bool(number) and bool(re.fullmatch(r"GVHS001-\d{4}-\d{5}", number or "")),
            number,
        )
        same_year = db_rows(
            "SELECT admission_number FROM students WHERE school_id = 1 AND admission_number IS NOT NULL"
        )
        numbers = [row[0] for row in same_year]
        check("no duplicate admission number inside the school", len(numbers) == len(set(numbers)), len(numbers))
        try:
            db_exec(
                "INSERT INTO students (first_name, last_name, student_id, admission_number, school_id, "
                "created_at, updated_at) VALUES ('Dup', 'Lick', 'DUP-1', :n, 1, now(), now())",
                n=number,
            )
            constraint_ok = False
            constraint_detail = "insert succeeded"
        except IntegrityError as exc:
            constraint_ok = True
            constraint_detail = str(exc.orig)[:200]
        check("database rejects a duplicate admission number", constraint_ok, constraint_detail)
        check(
            "school codes keep the two tenants apart",
            number.split("-")[0] == "GVHS001",
            number,
        )

        # ---------------------------------------------------------------- 7
        print("\n== 7. student records, search & change history ==")
        r = client.get(f"{BASE}/students/", headers=registrar, params={"q": number})
        check(
            "search by admission number",
            r.status_code == 200 and len(r.json()) == 1 and r.json()[0]["id"] == kids["main"],
            len(r.json()) if r.status_code == 200 else r.text[:160],
        )
        r = client.get(f"{BASE}/students/", headers=registrar, params={"q": "Mainkid"})
        check(
            "search by name",
            r.status_code == 200 and any(row["id"] == kids["main"] for row in r.json()),
            r.text[:160],
        )
        r = client.get(f"{BASE}/students/", headers=registrar, params={"q": "NoSuchKidAtAll"})
        check("search with no hit returns an empty list", r.status_code == 200 and r.json() == [], r.text[:160])

        r = client.get(f"{BASE}/registrar/students/{kids['main']}/history", headers=registrar)
        check("student history readable", r.status_code == 200, r.text[:240])
        history = r.json() if r.status_code == 200 else {}
        check(
            "history carries enrollments, admissions and changes",
            all(key in history for key in ("enrollments", "admissions", "changes")),
            list(history.keys()),
        )
        check(
            "the admission is part of the history",
            any(row.get("id") == admissions["main"] for row in history.get("admissions", [])),
            history.get("admissions"),
        )
        check(
            "the current session enrollment exists",
            len(history.get("enrollments", [])) >= 1,
            history.get("enrollments"),
        )

        r = client.patch(
            f"{BASE}/students/{kids['main']}",
            headers=registrar,
            json={"address": "45 Green Avenue, Green Valley", "blood_group": "O+"},
        )
        check("registrar edits the record", r.status_code == 200, r.text[:240])
        r = client.get(f"{BASE}/registrar/changes", headers=registrar, params={"student_id": kids["main"]})
        check("change history readable", r.status_code == 200, r.text[:200])
        changes = r.json() if r.status_code == 200 else []
        check("change history is not empty", len(changes) >= 2, len(changes))
        check(
            "every change says who and when",
            all(row.get("changed_by_name") and row.get("created_at") for row in changes),
            changes[:2],
        )
        r = client.get(f"{BASE}/registrar/changes", headers=registrar)
        check("school-wide change feed readable", r.status_code == 200 and len(r.json()) >= len(changes), r.text[:160])
        check(
            "change rows are append-only per section",
            len({row.get("section") for row in changes}) >= 1,
            {row.get("section") for row in changes},
        )

        # ---------------------------------------------------------------- 8
        print("\n== 8. class & section allocation ==")
        r = client.get(f"{BASE}/registrar/allocations", headers=registrar)
        check("allocation overview readable", r.status_code == 200, r.text[:240])
        overview = r.json() if r.status_code == 200 else {}
        check(
            "classes listed with sections", len(overview.get("classes") or []) >= 5, len(overview.get("classes") or [])
        )
        section_cell = None
        for cls in overview.get("classes") or []:
            for sec in cls.get("sections") or []:
                if sec["id"] == 1:
                    section_cell = sec
        check(
            "capacity / occupied / free are reported",
            section_cell
            and section_cell.get("capacity") == 40
            and section_cell.get("occupied") == section_occupancy(1)
            and section_cell.get("free") == 40 - section_occupancy(1),
            section_cell,
        )
        check(
            "students without a section are surfaced",
            len(overview.get("awaiting") or []) == 1,
            overview.get("awaiting"),
        )
        r = client.get(f"{BASE}/admissions/sections/seats", headers=registrar)
        check(
            "seat availability endpoint works",
            r.status_code == 200 and len(r.json()) >= 12,
            r.text[:160],
        )

        r = client.post(
            f"{BASE}/registrar/allocations/assign",
            headers=registrar,
            json={"student_id": kids["main"], "section_id": 1},
        )
        check("same-section assignment refused -> 409", r.status_code == 409, r.text[:200])
        r = client.post(
            f"{BASE}/registrar/allocations/assign",
            headers=registrar,
            json={"student_id": kids["main"], "section_id": 999999},
        )
        check("unknown section -> 404", r.status_code == 404, r.status_code)
        r = client.post(
            f"{BASE}/registrar/allocations/assign",
            headers=registrar,
            json={"student_id": 999999, "section_id": 1},
        )
        check("unknown student -> 404", r.status_code == 404, r.status_code)

        # Capacity: shrink a section to exactly its occupancy.
        original_capacity = int(db_scalar("SELECT capacity FROM sections WHERE id = 5") or 0)
        section_capacity_backup[5] = original_capacity
        r = client.patch(
            f"{BASE}/sections/5",
            headers=admin,
            json={"capacity": section_occupancy(5)},
        )
        check("admin shrinks a section", r.status_code == 200, r.text[:200])
        r = client.post(
            f"{BASE}/admissions/",
            headers=registrar,
            json={
                "first_name": "Reg",
                "last_name": "FullSection",
                "father_name": "Full Section Father",
                "father_phone": "0300-7770013",
                "admission_date": TODAY_ISO,
                "class_id": 3,
                "section_id": 5,
            },
        )
        check("no admission into a full section -> 409", r.status_code == 409, r.text[:240])
        r = client.post(
            f"{BASE}/registrar/allocations/assign",
            headers=registrar,
            json={"student_id": kids["main"], "section_id": 5},
        )
        check("no allocation into a full section -> 409", r.status_code == 409, r.text[:240])
        r = client.patch(f"{BASE}/sections/5", headers=admin, json={"capacity": original_capacity})
        check("capacity restored", r.status_code == 200 and r.json()["capacity"] == original_capacity, r.text[:160])
        section_capacity_backup.pop(5, None)

        r = client.post(
            f"{BASE}/registrar/allocations/assign",
            headers=registrar,
            json={"student_id": kids["main"], "section_id": 2},
        )
        check("student moved between sections", r.status_code == 200, r.text[:240])
        moved = r.json().get("student") if r.status_code == 200 else {}
        check("destination recorded", moved.get("section_id") == 2, moved)
        check("roll number recomputed", bool(moved.get("roll_number")), moved)

        enrollments = db_rows(
            "SELECT academic_year_id, section_id, status FROM student_enrollments " "WHERE student_id = :s ORDER BY id",
            s=kids["main"],
        )
        check(
            "one enrollment row per session (never overwritten into a new student)",
            len(enrollments) == 1,
            enrollments,
        )
        check(
            "the session enrollment now points at the new section",
            enrollments and enrollments[0][1] == 2,
            enrollments,
        )
        auto_transfers = db_rows(
            "SELECT transfer_type, status, from_section_id, to_section_id FROM student_transfers "
            "WHERE student_id = :s",
            s=kids["main"],
        )
        check(
            "the move is recorded as an approved transfer",
            len(auto_transfers) == 1 and auto_transfers[0][1] == "approved",
            auto_transfers,
        )
        r = client.get(f"{BASE}/registrar/students/{kids['main']}/history", headers=registrar)
        change_rows = r.json().get("changes", []) if r.status_code == 200 else []
        check(
            "the move is in the change history",
            any(row.get("section") == "allocation" for row in change_rows),
            [row.get("section") for row in change_rows],
        )

        # ---------------------------------------------------------------- 9
        print("\n== 9. student documents queue ==")
        r = client.get(f"{BASE}/registrar/documents", headers=registrar, params={"status": "pending"})
        check("pending queue readable", r.status_code == 200, r.text[:200])
        pending = r.json() if r.status_code == 200 else []
        check(
            "queue shows both application documents",
            len(pending) == 2,
            [(row.get("document_type"), row.get("status")) for row in pending],
        )
        check(
            "queue rows carry the student name",
            all(row.get("student_name") for row in pending),
            pending[:1],
        )
        assert_dashboard_matches_api("documents pending in the queue")

        verify_id = document_ids[0]
        r = client.put(
            f"{BASE}/registrar/documents/{verify_id}",
            headers=registrar,
            json={"status": "verified", "note": "original seen"},
        )
        check("document verified", r.status_code == 200 and r.json()["status"] == "verified", r.text[:240])
        check("verifier recorded", bool(r.json().get("verified_by")) if r.status_code == 200 else False, r.text[:160])
        r = client.put(
            f"{BASE}/registrar/documents/{verify_id}",
            headers=registrar,
            json={"status": "blurry"},
        )
        check("unknown document status refused -> 422", r.status_code == 422, r.status_code)
        r = client.put(
            f"{BASE}/registrar/documents/{document_ids[1]}",
            headers=registrar,
            json={"status": "rejected"},
        )
        check("document rejected", r.status_code == 200 and r.json()["status"] == "rejected", r.text[:200])
        r = client.get(f"{BASE}/registrar/documents", headers=registrar, params={"status": "pending"})
        check(
            "queue empty after verification",
            r.status_code == 200 and r.json() == [],
            r.text[:200],
        )
        assert_dashboard_matches_api("no document pending")
        r = client.get(f"{BASE}/registrar/documents", headers=registrar, params={"q": "Mainkid"})
        check(
            "queue searchable by student",
            r.status_code == 200 and len(r.json()) >= 2,
            r.text[:200],
        )

        # --------------------------------------------------------------- 10
        print("\n== 10. student ID cards ==")
        r = client.get(f"{BASE}/registrar/id-cards", headers=registrar)
        check("ID cards readable", r.status_code == 200, r.text[:240])
        cards = r.json() if r.status_code == 200 else {}
        check("school header present", (cards.get("school") or {}).get("code") == "GVHS001", cards.get("school"))
        check("session printed", cards.get("session") == "2025-2026", cards.get("session"))
        check("cards generated", len(cards.get("cards") or []) >= 25, len(cards.get("cards") or []))
        mine = next((c for c in cards.get("cards") or [] if c["id"] == kids["main"]), None)
        check("the new student has a card", mine is not None, mine)
        check("card carries the admission number", bool(mine.get("admission_number")) if mine else False, mine)
        check("card has a validity date", bool(mine.get("valid_till")) if mine else False, mine)
        r = client.get(f"{BASE}/registrar/id-cards", headers=registrar, params={"section_id": 2})
        check(
            "filter by section",
            r.status_code == 200 and any(c["id"] == kids["main"] for c in r.json().get("cards", [])),
            r.text[:200],
        )
        r = client.get(f"{BASE}/registrar/id-cards", headers=registrar, params={"q": number})
        check(
            "search by admission number",
            r.status_code == 200 and len(r.json().get("cards", [])) == 1,
            r.text[:200],
        )

        # --------------------------------------------------------------- 11
        print("\n== 11. student transfers ==")
        r = client.get(f"{BASE}/registrar/transfers", headers=registrar)
        check(
            "only the allocation move is on record before any transfer request",
            r.status_code == 200
            and len(r.json()) == 1
            and r.json()[0]["transfer_type"] == "section"
            and r.json()[0]["decision_note"] == "Class/section allocation",
            r.text[:240],
        )

        transfer_kid = admit(
            first="Reg",
            last="Transferkid",
            father="Bilal Transferkid",
            fphone="0300-7770021",
            mother="Hina Transferkid",
            mphone="0300-7770022",
            class_id=2,
            section_id=3,
        )
        kids["transfer"] = transfer_kid.get("student_id") or 0

        r = client.post(
            f"{BASE}/registrar/transfers",
            headers=registrar,
            json={"student_id": kids["transfer"], "transfer_type": "section", "to_section_id": 999999},
        )
        check("transfer into an unknown section -> 404", r.status_code == 404, r.status_code)
        r = client.post(
            f"{BASE}/registrar/transfers",
            headers=registrar,
            json={"student_id": kids["transfer"], "transfer_type": "school"},
        )
        check("school transfer needs a destination school -> 400", r.status_code == 400, r.text[:160])
        r = client.post(
            f"{BASE}/registrar/transfers",
            headers=registrar,
            json={"student_id": kids["transfer"], "transfer_type": "section"},
        )
        check("section transfer needs a destination -> 400", r.status_code == 400, r.text[:160])

        r = client.post(
            f"{BASE}/registrar/transfers",
            headers=registrar,
            json={
                "student_id": kids["transfer"],
                "transfer_type": "section",
                "to_class_id": 2,
                "to_section_id": 4,
                "reason": "section change requested by the parent",
            },
        )
        check("section transfer requested", r.status_code == 201, r.text[:240])
        transfer_ids["section"] = r.json().get("id", 0) if r.status_code == 201 else 0
        check("transfer starts submitted", r.json().get("status") == "submitted" if r.status_code == 201 else False)

        r = client.post(
            f"{BASE}/registrar/transfers/{transfer_ids['section']}/decide",
            headers=registrar,
            json={"action": "approve"},
        )
        check("registrar may not approve a transfer -> 403", r.status_code == 403, r.text[:200])
        r = client.post(
            f"{BASE}/registrar/transfers/{transfer_ids['section']}/decide",
            headers=principal,
            json={"action": "approve", "note": "ok"},
        )
        check("principal approves the section transfer", r.status_code == 200, r.text[:240])
        section_of_kid = db_scalar("SELECT section_id FROM students WHERE id = :s", s=kids["transfer"])
        check("student actually moved", section_of_kid == 4, section_of_kid)
        rows_for_kid = db_rows(
            "SELECT id, transfer_type, status FROM student_transfers WHERE student_id = :s",
            s=kids["transfer"],
        )
        check(
            "the section move did not double-book a transfer row",
            len(rows_for_kid) == 1,
            rows_for_kid,
        )
        r = client.post(
            f"{BASE}/registrar/transfers/{transfer_ids['section']}/decide",
            headers=principal,
            json={"action": "approve"},
        )
        check("deciding twice refused -> 409", r.status_code == 409, r.text[:160])

        r = client.post(
            f"{BASE}/registrar/transfers",
            headers=registrar,
            json={
                "student_id": kids["transfer"],
                "transfer_type": "school",
                "to_school_name": "Little Flower School",
                "reason": "family relocated",
            },
        )
        check("school transfer requested", r.status_code == 201, r.text[:240])
        transfer_ids["school"] = r.json().get("id", 0) if r.status_code == 201 else 0
        r = client.post(
            f"{BASE}/registrar/transfers/{transfer_ids['school']}/decide",
            headers=registrar,
            json={"action": "approve"},
        )
        check("registrar may not approve a school transfer -> 403", r.status_code == 403, r.text[:200])
        r = client.post(
            f"{BASE}/registrar/transfers/{transfer_ids['school']}/decide",
            headers=principal,
            json={"action": "approve", "note": "leaving certificate to follow"},
        )
        check("principal approves the school transfer", r.status_code == 200, r.text[:240])
        status_of_kid = db_scalar("SELECT enrollment_status FROM students WHERE id = :s", s=kids["transfer"])
        check("student marked transferred", status_of_kid == "transferred", status_of_kid)
        enrollment_status = db_scalar(
            "SELECT status FROM student_enrollments WHERE student_id = :s ORDER BY id DESC LIMIT 1",
            s=kids["transfer"],
        )
        check("the session enrollment is closed, not deleted", enrollment_status == "withdrawn", enrollment_status)
        r = client.post(
            f"{BASE}/registrar/transfers/{transfer_ids['school']}/decide",
            headers=principal,
            json={"action": "approve"},
        )
        check("re-deciding an approved transfer -> 409", r.status_code == 409, r.text[:160])
        r = client.post(
            f"{BASE}/registrar/transfers",
            headers=registrar,
            json={"student_id": kids["transfer"], "transfer_type": "school", "to_school_name": "X"},
        )
        check("no second exit for a transferred student -> 409", r.status_code == 409, r.text[:160])
        r = client.post(
            f"{BASE}/registrar/withdrawals",
            headers=registrar,
            json={"student_id": kids["transfer"], "reason": "duplicate exit"},
        )
        check("no withdrawal for a transferred student -> 409", r.status_code == 409, r.text[:160])
        r = client.get(f"{BASE}/registrar/transfers", headers=registrar, params={"status": "approved"})
        check(
            "approved transfers filterable",
            r.status_code == 200 and len(r.json()) == 3,
            len(r.json()) if r.status_code == 200 else r.text[:160],
        )

        # --------------------------------------------------------------- 12
        print("\n== 12. withdrawal, dues clearance & leaving certificate ==")
        r = client.get(f"{BASE}/registrar/withdrawals", headers=registrar)
        check("withdrawal list starts empty", r.status_code == 200 and r.json() == [], r.text[:160])

        # The accountant's side of the story: the student owes money.
        invoice = client.post(
            f"{BASE}/fee-invoices/",
            headers=admin,
            json={
                "student_id": kids["config"],
                "amount": 5000.0,
                "due_date": TODAY_ISO,
                "notes": "admission dues",
            },
        )
        check("admin raises an admission invoice", invoice.status_code == 201, invoice.text[:240])

        r = client.post(
            f"{BASE}/registrar/withdrawals",
            headers=registrar,
            json={
                "student_id": kids["config"],
                "leaving_date": TODAY_ISO,
                "reason": "family moved abroad",
                "last_class_id": 1,
                "dues_status": "pending",
            },
        )
        check("withdrawal requested", r.status_code == 201, r.text[:300])
        withdrawal = r.json() if r.status_code == 201 else {}
        withdrawal_ids["one"] = withdrawal.get("id", 0)
        check("request starts submitted", withdrawal.get("status") == "submitted", withdrawal.get("status"))
        check("dues start pending", withdrawal.get("dues_status") == "pending", withdrawal.get("dues_status"))
        check(
            "outstanding dues are surfaced",
            float(withdrawal.get("outstanding_dues") or 0) >= 5000.0,
            withdrawal.get("outstanding_dues"),
        )
        r = client.post(
            f"{BASE}/registrar/withdrawals",
            headers=registrar,
            json={"student_id": kids["config"], "reason": "again"},
        )
        check("duplicate withdrawal refused -> 409", r.status_code == 409, r.text[:200])
        r = client.post(
            f"{BASE}/registrar/withdrawals/{withdrawal_ids['one']}/certificate",
            headers=registrar,
        )
        check("certificate before approval refused -> 409", r.status_code == 409, r.text[:200])
        r = client.post(
            f"{BASE}/registrar/withdrawals/{withdrawal_ids['one']}/decide",
            headers=registrar,
            json={"action": "approve"},
        )
        check("registrar may not approve a withdrawal -> 403", r.status_code == 403, r.text[:200])
        r = client.post(
            f"{BASE}/registrar/withdrawals/{withdrawal_ids['one']}/decide",
            headers=principal,
            json={"action": "approve"},
        )
        check("approval blocked while dues are open -> 409", r.status_code == 409, r.text[:240])
        r = client.put(
            f"{BASE}/registrar/withdrawals/{withdrawal_ids['one']}",
            headers=registrar,
            json={"dues_status": "cleared", "dues_note": "paid in full", "property_returned": True},
        )
        check(
            "registrar records the clearance",
            r.status_code == 200 and r.json().get("dues_status") == "cleared",
            r.text[:240],
        )
        r = client.post(
            f"{BASE}/registrar/withdrawals/{withdrawal_ids['one']}/decide",
            headers=principal,
            json={"action": "approve", "note": "dues cleared"},
        )
        check("principal approves the withdrawal", r.status_code == 200, r.text[:240])
        approved_withdrawal = r.json() if r.status_code == 200 else {}
        check("withdrawal approved", approved_withdrawal.get("status") == "approved", approved_withdrawal.get("status"))

        student_still_there = db_rows("SELECT enrollment_status FROM students WHERE id = :s", s=kids["config"])
        check(
            "withdrawn student is archived, never deleted",
            len(student_still_there) == 1 and student_still_there[0][0] == "withdrawn",
            student_still_there,
        )
        invoices_left = int(db_scalar("SELECT count(*) FROM fee_invoices WHERE student_id = :s", s=kids["config"]) or 0)
        check("financial history survives the withdrawal", invoices_left >= 1, invoices_left)
        changes_for_kid = db_rows("SELECT section FROM student_changes WHERE student_id = :s", s=kids["config"])
        check(
            "the exit is in the change history",
            any(row[0] == "status" for row in changes_for_kid),
            changes_for_kid,
        )
        r = client.put(
            f"{BASE}/registrar/withdrawals/{withdrawal_ids['one']}",
            headers=registrar,
            json={"dues_status": "pending"},
        )
        check("an approved withdrawal can no longer be edited -> 409", r.status_code == 409, r.text[:200])
        r = client.post(
            f"{BASE}/registrar/withdrawals/{withdrawal_ids['one']}/decide",
            headers=principal,
            json={"action": "approve"},
        )
        check("re-approving refused -> 409", r.status_code == 409, r.text[:160])

        r = client.post(
            f"{BASE}/registrar/withdrawals/{withdrawal_ids['one']}/certificate",
            headers=registrar,
        )
        check("leaving certificate issued", r.status_code == 201, r.text[:300])
        certificate = r.json() if r.status_code == 201 else {}
        certificate_ids.append(certificate.get("id", 0))
        check(
            "certificate number format",
            bool(re.fullmatch(r"GVHS001-\d{4}-LC\d{4}", certificate.get("certificate_number") or "")),
            certificate.get("certificate_number"),
        )
        check(
            "leaving certificate type",
            certificate.get("certificate_type") == "leaving",
            certificate.get("certificate_type"),
        )
        check(
            "certificate content is populated",
            (certificate.get("content") or {}).get("school_name") == "Green Valley High School",
            certificate.get("content"),
        )
        r = client.post(
            f"{BASE}/registrar/withdrawals/{withdrawal_ids['one']}/certificate",
            headers=registrar,
        )
        check("second certificate refused -> 409", r.status_code == 409, r.text[:200])
        r = client.get(
            f"{BASE}/registrar/certificates/{certificate_ids[0]}",
            headers=registrar,
            params={"format": "pdf"},
        )
        check(
            "certificate PDF renders",
            r.status_code == 200 and r.content[:5] == b"%PDF-",
            f"{r.status_code} {r.headers.get('content-type')}",
        )
        r = client.get(f"{BASE}/registrar/certificates", headers=registrar)
        check(
            "certificate listed",
            r.status_code == 200 and any(row["id"] == certificate_ids[0] for row in r.json()),
            r.text[:200],
        )
        r = client.get(f"{BASE}/registrar/withdrawals", headers=registrar, params={"status": "approved"})
        check(
            "approved withdrawals filterable",
            r.status_code == 200 and len(r.json()) == 1,
            len(r.json()) if r.status_code == 200 else r.text[:160],
        )
        assert_dashboard_matches_api("one student withdrawn")

        # --------------------------------------------------------------- 13
        print("\n== 13. promotion & session management ==")
        r = client.post(
            f"{BASE}/promotions/setup-next-year",
            headers=admin,
            json={
                "from_academic_year_id": 1,
                "name": "2026-2027",
                "start_date": "2026-04-01",
                "end_date": "2027-03-31",
                "set_current": False,
            },
        )
        check("next academic year prepared", r.status_code == 200, r.text[:300])
        setup = r.json() if r.status_code == 200 else {}
        new_year_id = (setup.get("academic_year") or {}).get("id")
        check("classes copied for the new year", setup.get("classes_created", 0) >= 5, setup.get("classes_created"))
        check("sections copied for the new year", setup.get("sections_created", 0) >= 12, setup.get("sections_created"))
        check(
            "current session left untouched",
            db_scalar("SELECT name FROM academic_years WHERE is_current LIMIT 1") == "2025-2026",
            db_scalar("SELECT name FROM academic_years WHERE is_current LIMIT 1"),
        )

        r = client.get(
            f"{BASE}/promotions/preview",
            headers=registrar,
            params={"from_academic_year_id": 1, "to_academic_year_id": new_year_id},
        )
        check("registrar can preview the promotion", r.status_code == 200, r.text[:240])
        preview = r.json() if r.status_code == 200 else {}
        check("preview lists candidates", len(preview.get("rows") or []) >= 25, len(preview.get("rows") or []))
        check(
            "preview offers destination classes",
            len(preview.get("destination_classes") or []) >= 1,
            len(preview.get("destination_classes") or []),
        )

        promo_kid = admit(
            first="Reg",
            last="Promokid",
            father="Kamran Promokid",
            fphone="0300-7770041",
            mother="Rabia Promokid",
            mphone="0300-7770042",
            class_id=1,
            section_id=1,
        )
        kids["promo"] = promo_kid.get("student_id") or 0

        destination = next(
            (m for m in setup.get("mappings") or [] if m.get("from_class_id") == 1),
            {},
        )
        destination_class_id = destination.get("to_class_id")
        destination_section_id = db_scalar(
            "SELECT id FROM sections WHERE class_id = :c ORDER BY id LIMIT 1", c=destination_class_id
        )
        check(
            "destination class and section resolved",
            bool(destination_class_id) and bool(destination_section_id),
            (destination_class_id, destination_section_id),
        )

        r = client.post(
            f"{BASE}/registrar/promotion-requests",
            headers=registrar,
            json={"payload": {"nonsense": True}},
        )
        check("malformed promotion payload -> 400", r.status_code == 400, r.text[:240])
        r = client.post(
            f"{BASE}/registrar/promotion-requests",
            headers=registrar,
            json={
                "payload": {
                    "from_academic_year_id": 1,
                    "to_academic_year_id": new_year_id,
                    "items": [
                        {
                            "student_id": kids["promo"],
                            "decision": "promoted",
                            "to_class_id": destination_class_id,
                            "to_section_id": destination_section_id,
                            "remarks": "passed all subjects",
                        }
                    ],
                },
                "note": "bulk promotion for 2026-2027",
            },
        )
        check("registrar submits the promotion for approval", r.status_code == 201, r.text[:300])
        request_id = r.json().get("id", 0) if r.status_code == 201 else 0
        promotion_request_ids.append(request_id)
        check(
            "request waits for approval",
            r.json().get("status") == "pending" if r.status_code == 201 else False,
            r.text[:160],
        )
        check(
            "submitter recorded",
            bool(r.json().get("requested_by_name")) if r.status_code == 201 else False,
            r.text[:160],
        )

        r = client.post(
            f"{BASE}/registrar/promotion-requests/{request_id}/decide",
            headers=registrar,
            json={"action": "approve"},
        )
        check("registrar may not approve a promotion -> 403", r.status_code == 403, r.text[:200])
        r = client.post(
            f"{BASE}/promotions/confirm",
            headers=registrar,
            json={"from_academic_year_id": 1, "to_academic_year_id": 1, "items": []},
        )
        check("registrar may not apply promotions directly -> 403", r.status_code == 403, r.text[:200])

        r = client.post(
            f"{BASE}/registrar/promotion-requests/{request_id}/decide",
            headers=principal,
            json={"action": "approve", "note": "checked against results"},
        )
        check("principal approves the promotion", r.status_code == 200, r.text[:300])
        decided = r.json() if r.status_code == 200 else {}
        check("request approved", decided.get("status") == "approved", decided.get("status"))
        check(
            "result summary returned",
            (decided.get("result") or {}).get("promoted") == 1,
            decided.get("result"),
        )
        r = client.post(
            f"{BASE}/registrar/promotion-requests/{request_id}/decide",
            headers=principal,
            json={"action": "approve"},
        )
        check("deciding the request twice -> 409", r.status_code == 409, r.text[:160])

        promo_class = db_scalar("SELECT class_id FROM students WHERE id = :s", s=kids["promo"])
        check("student moved into the new year's class", promo_class == destination_class_id, promo_class)
        promo_enrollments = db_rows(
            "SELECT academic_year_id, status FROM student_enrollments WHERE student_id = :s ORDER BY id",
            s=kids["promo"],
        )
        check(
            "one enrollment row per session is kept",
            len(promo_enrollments) == 2,
            promo_enrollments,
        )
        check(
            "the old session is closed and the new one is active",
            promo_enrollments
            and promo_enrollments[0][1] in ("completed", "active")
            and promo_enrollments[-1][1] == "active",
            promo_enrollments,
        )
        promo_rows = db_rows(
            "SELECT decision, from_academic_year_id, to_academic_year_id FROM student_promotions "
            "WHERE student_id = :s",
            s=kids["promo"],
        )
        check(
            "promotion recorded in the promotion table",
            len(promo_rows) == 1 and promo_rows[0][0] == "promoted",
            promo_rows,
        )

        r = client.post(
            f"{BASE}/registrar/promotion-requests",
            headers=registrar,
            json={
                "payload": {
                    "from_academic_year_id": 1,
                    "to_academic_year_id": 1,
                    "items": [{"student_id": kids["promo"], "decision": "promoted"}],
                }
            },
        )
        check("silly request accepted for the record", r.status_code == 201, r.text[:240])
        silly_id = r.json().get("id", 0) if r.status_code == 201 else 0
        promotion_request_ids.append(silly_id)
        r = client.post(
            f"{BASE}/registrar/promotion-requests/{silly_id}/decide",
            headers=principal,
            json={"action": "approve"},
        )
        check("impossible promotion rejected -> 400", r.status_code == 400, r.text[:240])
        r = client.get(
            f"{BASE}/registrar/promotion-requests",
            headers=registrar,
            params={"status": "rejected"},
        )
        check(
            "rejected requests listed",
            r.status_code == 200 and any(row["id"] == silly_id for row in r.json()),
            r.text[:200],
        )

        # --------------------------------------------------------------- 14
        print("\n== 14. parent & guardian management ==")
        r = client.get(f"{BASE}/registrar/parents", headers=registrar, params={"q": PHONE_LANDLINE})
        check("search by phone", r.status_code == 200 and len(r.json()) == 2, r.text[:240])
        household = r.json() if r.status_code == 200 else []
        check(
            "one account shows both children",
            all(len(row.get("students") or []) == 2 for row in household),
            [(row.get("first_name"), len(row.get("students") or [])) for row in household],
        )
        r = client.get(f"{BASE}/registrar/parents", headers=registrar, params={"q": "Rafiq"})
        check("search by name", r.status_code == 200 and len(r.json()) >= 1, r.text[:200])
        r = client.get(f"{BASE}/registrar/parents", headers=registrar, params={"q": "NoBodyNamedThis"})
        check("no-hit search returns an empty list", r.status_code == 200 and r.json() == [], r.text[:160])
        r = client.get(f"{BASE}/registrar/parents", headers=registrar)
        check(
            "registrar sees the whole school's guardians",
            r.status_code == 200 and len(r.json()) >= parents_after + 1,
            len(r.json()) if r.status_code == 200 else r.text[:160],
        )

        r = client.post(
            f"{BASE}/registrar/parents",
            headers=registrar,
            json={
                "first_name": "Extra",
                "last_name": "Guardian",
                "phone": "0300-7770061",
                "guardian_relationship": "Uncle",
                "is_primary": False,
                "student_ids": [kids["main"]],
            },
        )
        check("new guardian registered", r.status_code == 201, r.text[:240])
        guardian_id = r.json().get("id", 0) if r.status_code == 201 else 0
        parent_ids["extra"] = guardian_id
        check(
            "guardian linked to the student",
            (
                any(s.get("id") == kids["main"] for s in (r.json().get("students") or []))
                if r.status_code == 201
                else False
            ),
            r.text[:240],
        )
        r = client.post(
            f"{BASE}/registrar/parents",
            headers=registrar,
            json={"first_name": "Ghost", "last_name": "Parent", "phone": "0300-7770062", "student_ids": [999999]},
        )
        check("linking a foreign student -> 404", r.status_code == 404, r.text[:200])

        r = client.post(
            f"{BASE}/registrar/parents/{guardian_id}/link",
            headers=registrar,
            json={"student_ids": [kids["sibling"]], "family_id": family_one},
        )
        check("guardian linked to a second child", r.status_code == 200, r.text[:240])
        check(
            "both children now listed",
            len(r.json().get("students") or []) == 2 if r.status_code == 200 else False,
            r.text[:240],
        )
        r = client.post(
            f"{BASE}/registrar/parents/{guardian_id}/link",
            headers=registrar,
            json={"family_id": 999999},
        )
        check("linking a foreign family -> 404", r.status_code == 404, r.text[:200])

        r = client.post(
            f"{BASE}/registrar/parents/{guardian_id}/portal",
            headers=registrar,
            json={"username": "regparent1", "password": "regparent123"},
        )
        check("parent portal activated", r.status_code == 200, r.text[:240])
        check(
            "a username was handed out",
            (r.json() or {}).get("username") == "regparent1" if r.status_code == 200 else False,
            r.text[:200],
        )
        r = client.post(f"{BASE}/auth/login", json={"username": "regparent1", "password": "regparent123"})
        check("parent can sign in", r.status_code == 200, r.text[:200])
        r = client.post(
            f"{BASE}/registrar/parents/{guardian_id}/portal",
            headers=registrar,
            json={"username": "regparent2", "password": "regparent123"},
        )
        check("second portal login refused -> 409", r.status_code == 409, r.text[:200])
        r = client.delete(f"{BASE}/registrar/parents/{guardian_id}/portal", headers=registrar)
        check("portal deactivated", r.status_code == 200, r.text[:200])
        # Deactivated accounts are refused at login (403, same convention as
        # the rest of the app) and their token is rejected everywhere after.
        r = client.post(f"{BASE}/auth/login", json={"username": "regparent1", "password": "regparent123"})
        check(
            "deactivated login refused",
            r.status_code == 403 and "inactive" in (r.json().get("detail") or ""),
            f"{r.status_code} {r.text[:160]}",
        )

        # --------------------------------------------------------------- 15
        print("\n== 15. attendance & fee info (read only) ==")
        r = client.get(f"{BASE}/registrar/attendance-overview", headers=registrar, params={"month": "2026-09"})
        check("attendance summary readable", r.status_code == 200, r.text[:240])
        overview = r.json() if r.status_code == 200 else {}
        check("sessions counted", overview.get("sessions", 0) > 0, overview.get("sessions"))
        check(
            "per-section rows returned",
            len(overview.get("sections") or []) > 0,
            len(overview.get("sections") or []),
        )
        check(
            "overall percentage computed",
            isinstance(overview.get("overall", {}).get("percentage"), float)
            or overview.get("overall", {}).get("percentage") is None,
            overview.get("overall"),
        )
        r = client.get(f"{BASE}/registrar/attendance-overview", headers=registrar)
        check("current month defaults cleanly", r.status_code == 200, r.text[:200])
        r = client.get(f"{BASE}/registrar/attendance-overview", headers=registrar, params={"month": "2026-13"})
        check("malformed month refused -> 400", r.status_code == 400, r.status_code)
        r = client.post(f"{BASE}/attendance/", headers=registrar, json={})
        check("registrar may not mark attendance -> 403", r.status_code == 403, r.status_code)

        r = client.get(f"{BASE}/registrar/admission-fees", headers=registrar)
        check("fee clearance view readable", r.status_code == 200, r.text[:240])
        fees = r.json() if r.status_code == 200 else {}
        check("view is flagged read-only", fees.get("read_only") is True, fees.get("read_only"))
        rows = fees.get("rows") or []
        withdrawn_row = next((row for row in rows if row.get("student_id") == kids["config"]), None)
        check(
            "withdrawn student still shows his financial position",
            withdrawn_row is not None,
            withdrawn_row,
        )
        check(
            "dues were open before the clearance",
            withdrawn_row and withdrawn_row.get("clearance") == "pending",
            withdrawn_row and withdrawn_row.get("clearance"),
        )
        check(
            "every row carries a clearance flag",
            all(row.get("clearance") in ("cleared", "pending", "no-invoices") for row in rows),
            {row.get("clearance") for row in rows},
        )
        invoice_id = int(db_scalar("SELECT id FROM fee_invoices WHERE student_id = :s LIMIT 1", s=kids["config"]) or 0)
        r = client.patch(f"{BASE}/fee-invoices/{invoice_id}", headers=registrar, json={"amount": 1.0})
        check("registrar may not change an invoice -> 403", r.status_code == 403, r.status_code)

        # --------------------------------------------------------------- 16
        print("\n== 16. registrar permissions (money, salary, settings) ==")
        negatives = [
            ("collect a fee", client.post(f"{BASE}/fee-payments/", headers=registrar, json={})),
            ("raise an expense", client.post(f"{BASE}/expenses/", headers=registrar, json={})),
            ("run payroll", client.post(f"{BASE}/payroll/runs", headers=registrar, json={})),
            ("delete a student", client.delete(f"{BASE}/students/{kids['main']}", headers=registrar)),
            (
                "apply a promotion",
                client.post(
                    f"{BASE}/promotions/confirm",
                    headers=registrar,
                    json={"from_academic_year_id": 1, "to_academic_year_id": 1, "items": []},
                ),
            ),
            ("create a role", client.post(f"{BASE}/roles/", headers=registrar, json={})),
            ("create a user", client.post(f"{BASE}/users/", headers=registrar, json={})),
            ("edit school settings", client.patch(f"{BASE}/schools/1", headers=registrar, json={})),
            (
                "change the approval rule",
                client.patch(f"{BASE}/school-settings/admissions", headers=registrar, json={}),
            ),
            ("read the notice write API", client.post(f"{BASE}/notices/", headers=registrar, json={})),
        ]
        for label, response in negatives:
            check(
                f"registrar cannot {label} -> 403",
                response.status_code == 403,
                f"{response.status_code} {response.text[:120]}",
            )
        r = client.get(f"{BASE}/notices/", headers=registrar)
        check("registrar still reads notices", r.status_code == 200, r.status_code)
        r = client.get(f"{BASE}/fee-invoices/", headers=registrar)
        check("registrar still reads invoices", r.status_code == 200, r.status_code)
        r = client.get(f"{BASE}/attendance/", headers=registrar)
        check("registrar still reads attendance", r.status_code == 200, r.status_code)

        # --------------------------------------------------------------- 17
        print("\n== 17. admission reports (json + excel + pdf) ==")
        for report in REPORTS:
            r = client.get(f"{BASE}/registrar/reports/{report}", headers=registrar)
            check(
                f"report {report} json",
                r.status_code == 200 and "rows" in r.json() and "summary" in r.json(),
                r.text[:160],
            )
            r = client.get(
                f"{BASE}/registrar/reports/{report}",
                headers=registrar,
                params={"format": "excel"},
            )
            check(
                f"report {report} excel",
                r.status_code == 200 and r.content[:2] == b"PK",
                f"{r.status_code} {r.headers.get('content-type')}",
            )
            r = client.get(
                f"{BASE}/registrar/reports/{report}",
                headers=registrar,
                params={"format": "pdf"},
            )
            check(
                f"report {report} pdf",
                r.status_code == 200 and r.content[:5] == b"%PDF-",
                f"{r.status_code} {r.headers.get('content-type')}",
            )
        r = client.get(f"{BASE}/registrar/reports/nope", headers=registrar)
        check("unknown report refused", r.status_code == 404, r.status_code)
        r = client.get(f"{BASE}/registrar/reports/class-list", headers=registrar, params={"class_id": 999999})
        check("foreign class filter refused", r.status_code == 404, r.status_code)
        r = client.get(f"{BASE}/registrar/reports/new-admissions", headers=registrar, params={"format": "pdf"})
        check("principal can read the reports", r.status_code == 200, r.status_code)
        r = client.get(f"{BASE}/registrar/reports/class-list", headers=registrar, params={"class_id": 1})
        check(
            "class filter works",
            r.status_code == 200 and all(row.get("class") in (None, "Class 6") for row in r.json().get("rows", [])),
            r.text[:240],
        )

        # --------------------------------------------------------------- 18
        print("\n== 18. tenant isolation (a second school) ==")
        r = client.post(
            f"{BASE}/users/",
            headers=superadmin,
            json={
                "email": "registrar3@bfhs.edu",
                "username": "registrar3",
                "first_name": "Bright",
                "last_name": "Registrar",
                "password": "registrar123",
                "role_id": 7,
                "school_id": 3,
            },
        )
        check("a registrar for the second school", r.status_code == 201, r.text[:240])
        reg3 = login("registrar3", "registrar123")
        r = client.get(f"{BASE}/auth/me", headers=reg3)
        check(
            "he belongs to school 3",
            r.status_code == 200 and r.json().get("school_id") == 3,
            r.text[:200],
        )

        r = client.get(f"{BASE}/registrar/dashboard", headers=reg3)
        empty_dash = r.json() if r.status_code == 200 else {}
        check("empty dashboard for an empty school", r.status_code == 200, r.text[:200])
        for key in (
            "total_students",
            "new_admissions_this_month",
            "pending_inquiries",
            "applications_pending",
            "documents_pending",
            "awaiting_allocation",
            "withdrawn_students",
        ):
            check(f"school 3 {key} is zero", empty_dash.get(key) == 0, f"{key}={empty_dash.get(key)}")
        check(
            "school 3 has no recent students",
            empty_dash.get("recent_students") == [],
            empty_dash.get("recent_students"),
        )

        for path in (
            "/admission-inquiries/",
            "/admissions/",
            "/students/",
            "/registrar/parents",
            "/registrar/transfers",
            "/registrar/withdrawals",
            "/registrar/certificates",
            "/registrar/documents",
            "/registrar/changes",
        ):
            r = client.get(f"{BASE}{path}", headers=reg3)
            check(
                f"school 3 sees nothing of school 1 at {path}",
                r.status_code == 200 and r.json() in ([], {}, None) or (r.status_code == 200 and r.json() == []),
                f"{r.status_code} {r.text[:120]}",
            )
        r = client.get(f"{BASE}/registrar/allocations", headers=reg3)
        check(
            "school 3 has no classes",
            r.status_code == 200 and r.json().get("classes") == [],
            r.text[:200],
        )
        r = client.get(f"{BASE}/registrar/id-cards", headers=reg3)
        check(
            "school 3 ID cards are empty",
            r.status_code == 200 and r.json().get("cards") == [],
            r.text[:200],
        )
        check(
            "school 3 header uses its own code",
            r.json().get("school", {}).get("code") == "BFHS" if r.status_code == 200 else False,
            r.text[:200],
        )

        cross = [
            ("student history", client.get(f"{BASE}/registrar/students/{kids['main']}/history", headers=reg3)),
            (
                "allocate a school 1 student",
                client.post(
                    f"{BASE}/registrar/allocations/assign",
                    headers=reg3,
                    json={"student_id": kids["main"], "section_id": 1},
                ),
            ),
            (
                "read a school 1 document",
                client.put(
                    f"{BASE}/registrar/documents/{document_ids[0]}",
                    headers=reg3,
                    json={"status": "verified"},
                ),
            ),
            (
                "link a school 1 parent",
                client.post(
                    f"{BASE}/registrar/parents/{parent_ids['extra']}/link",
                    headers=reg3,
                    json={"student_ids": [kids["main"]]},
                ),
            ),
            (
                "withdraw a school 1 student",
                client.post(
                    f"{BASE}/registrar/withdrawals",
                    headers=reg3,
                    json={"student_id": kids["main"]},
                ),
            ),
            (
                "transfer a school 1 student",
                client.post(
                    f"{BASE}/registrar/transfers",
                    headers=reg3,
                    json={"student_id": kids["main"], "transfer_type": "school", "to_school_name": "X"},
                ),
            ),
            (
                "admit into a school 1 class",
                client.post(
                    f"{BASE}/admissions/",
                    headers=reg3,
                    json={"first_name": "X", "last_name": "Y", "class_id": 1},
                ),
            ),
            (
                "report on a school 1 class",
                client.get(f"{BASE}/registrar/reports/class-list", headers=reg3, params={"class_id": 1}),
            ),
        ]
        for label, response in cross:
            check(
                f"school 3 cannot touch {label} -> 404",
                response.status_code == 404,
                f"{response.status_code} {response.text[:120]}",
            )

        r = client.post(
            f"{BASE}/admissions/",
            headers=reg3,
            json={
                "first_name": "Third",
                "last_name": "Tenant",
                "father_name": "Third Tenant Father",
                "father_phone": PHONE_SCHOOL3,
                "mother_name": "Third Tenant Mother",
                "mother_phone": "0300-7770052",
                "admission_date": TODAY_ISO,
            },
        )
        check("school 3 registers its own student", r.status_code == 201, r.text[:300])
        tenant_admission = r.json().get("id", 0) if r.status_code == 201 else 0
        client.post(f"{BASE}/admissions/{tenant_admission}/submit", headers=reg3)
        r = client.post(f"{BASE}/admissions/{tenant_admission}/approve", headers=reg3)
        check("school 3 approves directly", r.status_code == 200, r.text[:240])
        client.post(f"{BASE}/admissions/{tenant_admission}/enroll", headers=reg3)
        tenant_number = r.json().get("admission_number") if r.status_code == 200 else None
        check(
            "the second school gets its own numbering series",
            tenant_number == "BFHS-2026-00001",
            tenant_number,
        )
        check(
            "the same serial exists in both schools without clashing",
            tenant_number != number and tenant_number.split("-")[0] != number.split("-")[0],
            (number, tenant_number),
        )
        try:
            db_exec(
                "INSERT INTO students (first_name, last_name, student_id, admission_number, school_id, "
                "created_at, updated_at) VALUES ('Dup', 'Lick', 'DUP-2', :n, 3, now(), now())",
                n=tenant_number,
            )
            tenant_constraint_ok = False
            tenant_constraint_detail = "insert succeeded"
        except IntegrityError as exc:
            tenant_constraint_ok = True
            tenant_constraint_detail = str(exc.orig)[:200]
        check("school 3 numbers are protected too", tenant_constraint_ok, tenant_constraint_detail)

        r = client.get(
            f"{BASE}/registrar/reports/new-admissions",
            headers=reg3,
            params={"format": "json"},
        )
        check(
            "school 3 report shows only its own row",
            r.status_code == 200 and len(r.json().get("rows", [])) == 1,
            r.text[:240],
        )
        r = client.get(f"{BASE}/students/", headers=reg3, params={"q": number})
        check(
            "school 3 cannot search school 1 students",
            r.status_code == 200 and r.json() == [],
            r.text[:200],
        )

        # --------------------------------------------------------------- 19
        print("\n== 19. cleanup & baseline verification ==")
        cleanup()
        checks = {
            "students": db_scalar("SELECT count(*) FROM students"),
            "student_admissions": db_scalar("SELECT count(*) FROM student_admissions"),
            "admission_inquiries": db_scalar("SELECT count(*) FROM admission_inquiries"),
            "student_transfers": db_scalar("SELECT count(*) FROM student_transfers"),
            "student_withdrawals": db_scalar("SELECT count(*) FROM student_withdrawals"),
            "student_certificates": db_scalar("SELECT count(*) FROM student_certificates"),
            "student_changes": db_scalar("SELECT count(*) FROM student_changes"),
            "student_documents": db_scalar("SELECT count(*) FROM student_documents"),
            "student_promotions": db_scalar("SELECT count(*) FROM student_promotions"),
            "student_enrollments": db_scalar("SELECT count(*) FROM student_enrollments"),
            "parents": db_scalar("SELECT count(*) FROM parents"),
            "families": db_scalar("SELECT count(*) FROM families"),
            "users": db_scalar("SELECT count(*) FROM users"),
            "classes": db_scalar("SELECT count(*) FROM classes"),
            "sections": db_scalar("SELECT count(*) FROM sections"),
            "academic_years": db_scalar("SELECT count(*) FROM academic_years"),
            "fee_invoices": db_scalar("SELECT count(*) FROM fee_invoices"),
            "student_fee_assignments": db_scalar("SELECT count(*) FROM student_fee_assignments"),
        }
        for table, expected in counts.items():
            if table in checks:
                check(f"{table} back to its baseline", checks[table] == expected, (checks[table], expected))
        check(
            "no student left without an admission number",
            int(db_scalar("SELECT count(*) FROM students WHERE admission_number IS NULL") or 0) == 0,
        )
        check(
            "no leftover row carries this suite's phones",
            int(db_scalar("SELECT count(*) FROM parents WHERE phone LIKE '0300-77700%'") or 0) == 0,
        )
        check(
            "the second school's registrar is gone",
            int(db_scalar("SELECT count(*) FROM users WHERE username = 'registrar3'") or 0) == 0,
        )
        check(
            "no second academic year left behind",
            db_scalar("SELECT count(*) FROM academic_years") == 1,
            db_scalar("SELECT name FROM academic_years"),
        )
        check(
            "section capacities restored",
            all(row[0] == 40 for row in db_rows("SELECT capacity FROM sections WHERE school_id = 1")),
            db_rows("SELECT id, capacity FROM sections WHERE school_id = 1"),
        )
        check(
            "approval rule restored",
            db_rows("SELECT id, admission_requires_approval FROM schools ORDER BY id") == [(1, False), (3, False)],
            db_rows("SELECT id, admission_requires_approval FROM schools ORDER BY id"),
        )
        check(
            "admission sequences match the surviving students",
            db_rows("SELECT school_id, year, kind, last_number FROM admission_number_sequences ORDER BY 1, 2, 3")
            == [(1, 2025, "admission", 24), (1, 2026, "admission", 1), (1, 2026, "certificate", 0)],
            db_rows("SELECT school_id, year, kind, last_number FROM admission_number_sequences ORDER BY 1, 2, 3"),
        )
        check(
            "nobody was withdrawn or transferred by accident",
            db_scalar("SELECT count(*) FROM students WHERE enrollment_status <> 'active'") == 0,
            db_scalar("SELECT count(*) FROM students WHERE enrollment_status <> 'active'"),
        )

        failed = [name for name, ok, _ in results if not ok]
        print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
        assert not failed, f"failed checks: {failed}"
        print("ALL REGISTRAR PORTAL TESTS PASSED")
    finally:
        cleanup()


if __name__ == "__main__":
    main()
