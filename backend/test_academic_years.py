"""Academic years are PER SCHOOL: each campus sets its own start and end dates.

The data model already supports this - `academic_years.school_id` is NOT NULL
and `uq_academic_year_name_school` is unique over `(name, school_id)`, so two
schools may both run a year called "2026-2027" while one runs Apr->Mar and the
other runs Jan->Dec. Every query in `app/crud/academic_year.py` and every
consumer (billing, admissions, attendance, exams, dashboard) passes
`school_id`, and `_unset_current_academic_year` is scoped the same way, so
flipping "current" for one campus must never disturb the other.

What this pins down:

  1. **Independent calendars.** School 3 gets a year with dates that differ
     from school 1's, created through the real API by that school's own admin.
  2. **Name uniqueness is per school.** The same name may exist in both
     schools; the same name twice in ONE school is a 400.
  3. **Tenant isolation on the id routes.** GET/PATCH/DELETE by id return 404
     across the school boundary, in both directions.
  4. **`is_current` is per school.** Marking school 3's year current leaves
     school 1's year current - two current years, one per campus.
  5. **Date validation.** `end_date <= start_date` is rejected on create
     (422, from the schema) and on a partial PATCH (400, checked against the
     merged row, because a lone end_date cannot see the stored start_date).
  6. **The billing guard reads the right calendar.** `_expired_year_message`
     reports school 1's year as expired while school 3's fresh year passes.
  7. **RBAC.** An Accountant (view only) may read but not write; a school-less
     superadmin cannot create a year (NOT NULL school_id) and leaks no rows.

Guards: anonymous is 401. Everything this suite creates is deleted, and the
single baseline year is restored with `is_current=True` and its original
`end_date` - `test_registrar_portal.py` asserts `count(*) == 1`.

Run: .venv/Scripts/python.exe test_academic_years.py
"""

import sys

sys.path.insert(0, ".")

from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.main import app
from app.services.fee_billing import _expired_year_message

client = TestClient(app)
BASE = "/api/v1"
DB_URL = "postgresql+psycopg://postgres:Kviram$123@localhost:5432/sms_db"
engine = create_engine(DB_URL)

results: list[tuple[str, bool, object]] = []

#: Ids this run created, so cleanup can always find them.
created_ids: list[int] = []

#: The baseline row, captured before anything is touched.
BASELINE = {}

#: School 3's listing before any change - starts empty. Declared outside the
#: try so the finally block can read it even if a check raises early.
list3: list = []


def check(name: str, cond: bool, detail: object = "") -> None:
    results.append((name, bool(cond), detail))
    shown = str(detail)[:300]
    print(("PASS" if cond else "FAIL"), "-", name, ("| " + shown) if shown else "")


def login(username: str, password: str) -> dict:
    r = client.post(f"{BASE}/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, f"login {username} failed: {r.status_code} {r.text}"
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def db_scalar(sql: str, **params):
    with engine.connect() as conn:
        return conn.execute(text(sql), params).scalar()


def db_row(sql: str, **params):
    with engine.connect() as conn:
        return conn.execute(text(sql), params).first()


def db_rows(sql: str, **params) -> list:
    with engine.connect() as conn:
        return conn.execute(text(sql), params).all()


def db_exec(sql: str, **params) -> None:
    with engine.begin() as conn:
        conn.execute(text(sql), params)


def year_payload(name: str, start: str, end: str, current: bool = False) -> dict:
    return {"name": name, "start_date": start, "end_date": end, "is_current": current}


# --------------------------------------------------------------- fixtures
admin = login("admin", "admin123")          # school 1, all academicyear perms
bfhs = login("bfhs.admin", "admin123")      # school 3, all academicyear perms
accountant = login("accountant1", "accountant123")  # view only
anon: dict = {}

SCHOOL1_NAME = "2025-2026"
# Deliberately a DIFFERENT calendar from school 1's Apr 1 -> Mar 31.
SCHOOL3_NAME = "2026-2027"
SCHOOL3_START = "2026-01-01"
SCHOOL3_END = "2026-12-31"

# Both baselines are captured BEFORE the try: cleanup in `finally` has to know
# what the database looked like even when a check raises early, and school 3
# starts with no year at all - that is the case the UI must handle.
row = db_row(
    "SELECT id, name, start_date::text, end_date::text, is_current "
    "FROM academic_years WHERE school_id = 1"
)
if row:
    BASELINE.update(id=row[0], name=row[1], start=row[2], end=row[3], is_current=row[4])
list3 = [
    dict(zip(("id", "name", "school_id"), r))
    for r in db_rows(
        "SELECT id, name, school_id FROM academic_years WHERE school_id = 3"
    )
]

try:
    # ---------------------------------------------------------- baseline
    check("baseline captured", BASELINE.get("id") is not None, BASELINE)
    check(
        "baseline end_date captured",
        BASELINE.get("end") == "2026-03-31",
        BASELINE.get("end"),
    )

    # ------------------------------------------------------- RBAC / auth
    r = client.get(f"{BASE}/academic-years/", headers=anon)
    check("anonymous is 401", r.status_code == 401, r.status_code)

    r = client.post(
        f"{BASE}/academic-years/",
        headers=accountant,
        json=year_payload("Nope Year", "2026-04-01", "2027-03-31"),
    )
    check("Accountant (view only) cannot create", r.status_code == 403, r.status_code)

    r = client.patch(
        f"{BASE}/academic-years/{BASELINE['id']}",
        headers=accountant,
        json={"end_date": "2027-03-31"},
    )
    check("Accountant (view only) cannot update", r.status_code == 403, r.status_code)

    # ------------------------------------------------- per-school listing
    r1 = client.get(f"{BASE}/academic-years/", headers=admin)
    r3 = client.get(f"{BASE}/academic-years/", headers=bfhs)
    check("school 1 can list", r1.status_code == 200, r1.status_code)
    check("school 3 can list", r3.status_code == 200, r3.status_code)
    list1 = r1.json() if r1.status_code == 200 else []
    # Named separately from `list3` (the DB baseline captured before the try):
    # the finally sweep must be driven by what the DATABASE held, never by an
    # API response that could have failed and yielded a misleading [].
    api_list3 = r3.json() if r3.status_code == 200 else []
    check(
        "school 1 sees only its own years",
        all(y["school_id"] == 1 for y in list1) and len(list1) == 1,
        [(y["name"], y["school_id"]) for y in list1],
    )
    check(
        "school 3 starts with no year of its own",
        api_list3 == [],
        [(y["name"], y["school_id"]) for y in api_list3],
    )

    # ------------------------------------- school 3 gets its OWN calendar
    r = client.post(
        f"{BASE}/academic-years/",
        headers=bfhs,
        json=year_payload(SCHOOL3_NAME, SCHOOL3_START, SCHOOL3_END, current=True),
    )
    check("school 3 creates its own year", r.status_code == 201, (r.status_code, r.text[:200]))
    school3_year = r.json() if r.status_code == 201 else {}
    if school3_year.get("id"):
        created_ids.append(school3_year["id"])

    check(
        "school 3 year stored under school 3",
        school3_year.get("school_id") == 3,
        school3_year.get("school_id"),
    )
    check(
        "school 3 year keeps its OWN dates",
        school3_year.get("start_date") == SCHOOL3_START
        and school3_year.get("end_date") == SCHOOL3_END,
        (school3_year.get("start_date"), school3_year.get("end_date")),
    )
    check(
        "dates differ from school 1's calendar",
        (school3_year.get("start_date"), school3_year.get("end_date"))
        != (BASELINE["start"], BASELINE["end"]),
        (BASELINE["start"], BASELINE["end"]),
    )

    # --------------------------------- same NAME allowed across schools
    r = client.post(
        f"{BASE}/academic-years/",
        headers=bfhs,
        json=year_payload(SCHOOL1_NAME, "2026-04-01", "2027-03-31"),
    )
    # Unique is (name, school_id), so reusing school 1's name here is legal...
    check("same year name allowed in the OTHER school", r.status_code == 201, r.status_code)
    if r.status_code == 201:
        created_ids.append(r.json()["id"])
        dup_id = r.json()["id"]
        # ...and must be removable again so the count returns to baseline.
        d = client.delete(f"{BASE}/academic-years/{dup_id}", headers=bfhs)
        check("duplicate-name probe cleaned up", d.status_code == 200, d.status_code)
        created_ids.remove(dup_id)

    # ...but NOT twice in the same school.
    r = client.post(
        f"{BASE}/academic-years/",
        headers=bfhs,
        json=year_payload(SCHOOL3_NAME, "2026-01-01", "2026-12-31"),
    )
    check(
        "same year name rejected WITHIN one school",
        r.status_code == 400,
        (r.status_code, r.text[:160]),
    )

    # ------------------------------------------------- tenant isolation
    other_id = school3_year.get("id") or 0
    for label, method, path, body in (
        ("GET", "get", f"{BASE}/academic-years/{other_id}", None),
        ("PATCH", "patch", f"{BASE}/academic-years/{other_id}", {"name": "Stolen"}),
        ("DELETE", "delete", f"{BASE}/academic-years/{other_id}", None),
    ):
        if method == "get":
            resp = client.get(path, headers=admin)
        elif method == "patch":
            resp = client.patch(path, headers=admin, json=body)
        else:
            resp = client.delete(path, headers=admin)
        check(f"school 1 {label} of school 3's year is 404", resp.status_code == 404, resp.status_code)

    r = client.get(f"{BASE}/academic-years/{BASELINE['id']}", headers=bfhs)
    check("school 3 GET of school 1's year is 404", r.status_code == 404, r.status_code)
    r = client.patch(
        f"{BASE}/academic-years/{BASELINE['id']}",
        headers=bfhs,
        json={"end_date": "2030-01-01"},
    )
    check("school 3 PATCH of school 1's year is 404", r.status_code == 404, r.status_code)
    r = client.delete(f"{BASE}/academic-years/{BASELINE['id']}", headers=bfhs)
    check("school 3 DELETE of school 1's year is 404", r.status_code == 404, r.status_code)

    # The rejected PATCH must not have moved school 1's end date.
    check(
        "school 1 end_date untouched by cross-tenant PATCH",
        db_scalar(
            "SELECT end_date::text FROM academic_years WHERE id = :i", i=BASELINE["id"]
        )
        == BASELINE["end"],
        db_scalar("SELECT end_date::text FROM academic_years WHERE id = :i", i=BASELINE["id"]),
    )

    # ------------------------------------------- is_current is PER SCHOOL
    with engine.connect() as conn:
        current_pairs = conn.execute(
            text("SELECT school_id, name FROM academic_years WHERE is_current ORDER BY school_id")
        ).all()
    check(
        "TWO current years, one per campus",
        [tuple(p) for p in current_pairs] == [(1, SCHOOL1_NAME), (3, SCHOOL3_NAME)],
        [tuple(p) for p in current_pairs],
    )
    check(
        "school 1's year is still current",
        db_scalar(
            "SELECT is_current FROM academic_years WHERE id = :i", i=BASELINE["id"]
        )
        is True,
        "",
    )

    # ------------------------------- date validation: create (schema 422)
    for label, payload in (
        ("end before start", year_payload("Bad Year A", "2026-04-01", "2025-03-31")),
        ("end equals start", year_payload("Bad Year B", "2026-04-01", "2026-04-01")),
    ):
        r = client.post(f"{BASE}/academic-years/", headers=bfhs, json=payload)
        check(
            f"create rejected: {label}",
            r.status_code == 422,
            (r.status_code, r.text[:200]),
        )

    # --------------------- date validation: partial PATCH (400, merged row)
    # Only end_date is sent, so the schema never sees start_date - the check
    # has to merge over the stored row to catch this.
    r = client.patch(
        f"{BASE}/academic-years/{BASELINE['id']}",
        headers=admin,
        json={"end_date": "2020-01-01"},
    )
    check(
        "PATCH rejected when new end_date precedes stored start_date",
        r.status_code == 400,
        (r.status_code, r.text[:200]),
    )
    check(
        "rejected PATCH left end_date unchanged",
        db_scalar("SELECT end_date::text FROM academic_years WHERE id = :i", i=BASELINE["id"])
        == BASELINE["end"],
        db_scalar("SELECT end_date::text FROM academic_years WHERE id = :i", i=BASELINE["id"]),
    )

    # A PATCH that only MOVES the end date forward is fine.
    r = client.patch(
        f"{BASE}/academic-years/{BASELINE['id']}",
        headers=admin,
        json={"end_date": "2026-06-30"},
    )
    check("PATCH moving end_date forward succeeds", r.status_code == 200, r.status_code)
    check(
        "end_date actually moved",
        db_scalar("SELECT end_date::text FROM academic_years WHERE id = :i", i=BASELINE["id"])
        == "2026-06-30",
        "",
    )

    # -------------------------------- the billing guard reads EACH calendar
    # Pin both schools to a clearly-past / clearly-future range so these two
    # assertions hold whenever the suite is run rather than only during the
    # window where the stored dates happen to straddle today. Both dates move
    # together: end must stay after start, or the new validation rejects the
    # patch - which is exactly the silent failure this status check catches.
    r = client.patch(
        f"{BASE}/academic-years/{BASELINE['id']}",
        headers=admin,
        json={"start_date": "2000-01-01", "end_date": "2000-06-30"},
    )
    check("pin school 1 to a past range", r.status_code == 200, (r.status_code, r.text[:160]))
    r = client.patch(
        f"{BASE}/academic-years/{school3_year['id']}",
        headers=bfhs,
        json={"end_date": "2099-12-31"},
    )
    check("pin school 3 to a future end", r.status_code == 200, (r.status_code, r.text[:160]))

    with engine.connect() as conn:
        y1 = conn.execute(
            text("SELECT name, start_date, end_date FROM academic_years WHERE school_id = 1 AND is_current")
        ).first()
        y3 = conn.execute(
            text("SELECT name, start_date, end_date FROM academic_years WHERE school_id = 3 AND is_current")
        ).first()

    class _Year:
        def __init__(self, t):
            self.name, self.start_date, self.end_date = t[0], t[1], t[2]

    today = date.today()
    msg1 = _expired_year_message(_Year(y1), today)
    msg3 = _expired_year_message(_Year(y3), today)
    check(
        "school 1's year reads as expired (ended 2000-06-30)",
        msg1 is not None and "2000-06-30" in msg1 and SCHOOL1_NAME in msg1,
        msg1,
    )
    check(
        "school 3's fresh year reads as billable",
        msg3 is None,
        msg3,
    )
    check(
        "guard names the RIGHT school's year, not the other's",
        msg1 is not None and SCHOOL3_NAME not in (msg1 or ""),
        msg1,
    )

    # ------------------------------------- school-less superadmin cannot
    super_h = login("superadmin", "SuperAdmin@123")
    r = client.post(
        f"{BASE}/academic-years/",
        headers=super_h,
        json=year_payload("Superadmin Orphan", "2026-04-01", "2027-03-31"),
    )
    check(
        "school-less superadmin cannot create a year",
        r.status_code in (400, 403, 409),
        (r.status_code, r.text[:160]),
    )
    check(
        "no orphan row leaked from that attempt",
        db_scalar("SELECT count(*) FROM academic_years WHERE name = 'Superadmin Orphan'") == 0,
        "",
    )

    # --------------------------------------------- hard-delete guard
    # School 1's baseline year has classes attached, so it must refuse.
    r = client.delete(f"{BASE}/academic-years/{BASELINE['id']}", headers=admin)
    check(
        "deleting a year that still has classes is 409",
        r.status_code == 409,
        (r.status_code, r.text[:200]),
    )
    check(
        "baseline year survived that delete",
        db_scalar("SELECT count(*) FROM academic_years WHERE id = :i", i=BASELINE["id"]) == 1,
        "",
    )

finally:
    # --------------------------------------------------------- cleanup
    for yid in created_ids:
        try:
            client.delete(f"{BASE}/academic-years/{yid}", headers=bfhs)
        except Exception as exc:  # pragma: no cover - cleanup must not raise
            print("cleanup delete failed:", yid, exc)

    # Sweep by the exact names this run uses, scoped to school 3 - never a
    # blanket DELETE, so a failed precondition cannot destroy someone else's
    # rows. `test_examiner_portal.py` owns 'BFHS Probe Year' and is untouched.
    db_exec(
        "DELETE FROM academic_years WHERE school_id = 3 AND name IN (:a, :b, :c)",
        a=SCHOOL3_NAME,
        b=SCHOOL1_NAME,
        c="Superadmin Orphan",
    )
    # School 3 began with no year at all; if the list probe failed it may have
    # gained one. Only remove school 3 rows when we observed that empty start.
    if not list3:
        db_exec("DELETE FROM academic_years WHERE school_id = 3")

    # Restore the baseline row exactly as found.
    db_exec(
        "UPDATE academic_years SET name = :n, start_date = :s, end_date = :e, "
        "is_current = :c WHERE id = :i",
        n=BASELINE.get("name", SCHOOL1_NAME),
        s=BASELINE.get("start", "2025-04-01"),
        e=BASELINE.get("end", "2026-03-31"),
        c=True,
        i=BASELINE.get("id", 1),
    )

# ---------------------------------------------------------------- report
passed = sum(1 for _, ok, _ in results if ok)
failed = [(n, d) for n, ok, d in results if not ok]
print()
print("=" * 60)
print(f"TOTAL: {len(results)}  PASS: {passed}  FAIL: {len(failed)}")
if failed:
    print("Failed checks:")
    for name, detail in failed:
        print(f"  - {name} | {str(detail)[:200]}")
else:
    print("All academic-year checks passed.")

print()
print("Post-run state:")
print("  academic_years :", db_scalar("SELECT count(*) FROM academic_years"))
print("  rows           :", db_scalar(
    "SELECT count(*) FROM academic_years WHERE school_id = 3"
), "(school 3, expected 0)")
print("  current year   :", db_scalar("SELECT name FROM academic_years WHERE is_current"))
print("  end_date       :", db_scalar(
    "SELECT end_date::text FROM academic_years WHERE id = :i", i=BASELINE.get("id", 1)
))

sys.exit(0 if not failed else 1)
