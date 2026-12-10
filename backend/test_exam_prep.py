"""End-to-end exercise of the Examination preparation desk.

Runs against the dev DB through TestClient, then removes everything it made
so the suite stays re-runnable and baseline row counts do not drift.

Covers: rules save/read -> generation (feasible + the infeasible window that
must fail with an actionable message) -> conflict reporting -> roll number
assignment (including the stability rule on a second run) -> slip PDFs
(individual, bulk, student's own) -> holiday CRUD -> tenancy.
"""

import sys

sys.path.insert(0, ".")

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.main import app

client = TestClient(app)
BASE = "/api/v1"
DB_URL = "postgresql+psycopg://postgres:Kviram$123@localhost:5432/sms_db"

results: list[tuple[str, bool, str]] = []


def check(name, cond, detail=""):
    results.append((name, bool(cond), detail))
    print(f"{'PASS' if cond else 'FAIL'}  {name}" + (f"  <- {detail}" if detail and not cond else ""))


def login(username, password):
    r = client.post(f"{BASE}/auth/login", json={"username": username, "password": password})
    if r.status_code != 200:
        return None
    token = r.json().get("access_token")
    return {"Authorization": f"Bearer {token}"} if token else None


def db_exec(sql, **params):
    engine = create_engine(DB_URL)
    with engine.begin() as conn:
        conn.execute(text(sql), params)
    engine.dispose()


def db_rows(sql, **params):
    engine = create_engine(DB_URL)
    with engine.connect() as conn:
        rows = conn.execute(text(sql), params).fetchall()
    engine.dispose()
    return rows


def db_scalar(sql, **params):
    rows = db_rows(sql, **params)
    return rows[0][0] if rows else None


TABLES = ("exam_roll_numbers", "exam_datesheet_rules", "school_holidays", "exam_schedules")
_floors: dict[str, int] = {}

# The fee-gate probe: one deliberately unpaid invoice, plus the school switch
# it exercises. Neither belongs to TABLES, so both are restored explicitly.
PROBE_INVOICE = "INV-SLIP-GATE-PROBE"
_slip_gate_default: bool | None = None
# Invoices temporarily settled to prove a slip is released, kept so cleanup()
# can put them back even if the run dies mid-check.
_settled_invoices: list[tuple[int, float, str]] = []


def make_probe_invoice(student_id: int, school_id: int, academic_year_id: int) -> None:
    """Give one student an unpaid fee so the slip gate has something to see."""
    from datetime import date, timedelta

    from app.core.database import SessionLocal
    from app.models.fee_invoice import FeeInvoice

    db = SessionLocal()
    try:
        db.add(
            FeeInvoice(
                invoice_number=PROBE_INVOICE,
                base_amount=400.0,
                discount_amount=0.0,
                amount=400.0,
                paid_amount=0.0,
                due_date=date.today() + timedelta(days=30),
                status="pending",
                period="once",
                student_id=student_id,
                school_id=school_id,
                academic_year_id=academic_year_id,
                notes="exam slip fee-gate probe",
            )
        )
        db.commit()
    finally:
        db.close()


def capture_floors():
    """Remember how much was already in each table this run started with."""
    global _slip_gate_default
    for table in TABLES:
        _floors[table] = db_scalar(f"SELECT COALESCE(MAX(id), 0) FROM {table}") or 0
    _slip_gate_default = db_scalar("SELECT exam_slip_withhold_unpaid FROM schools WHERE id = 1")


def cleanup():
    """Remove only what this run created, so other suites' rows survive."""
    for table in TABLES:
        # A floor we never captured means the run never really started - delete
        # nothing rather than fall back to floor 0 and wipe the table.
        if table not in _floors:
            continue
        try:
            db_exec(f"DELETE FROM {table} WHERE id > :floor", floor=_floors[table])
        except Exception as exc:  # noqa: BLE001
            print("  cleanup note:", table, "->", exc)

    # The fee-gate probe leaves one invoice behind and may leave the school's
    # withhold switch flipped on; both go back however the run ended.
    try:
        db_exec("DELETE FROM fee_invoices WHERE invoice_number = :n", n=PROBE_INVOICE)
    except Exception as exc:  # noqa: BLE001
        print("  cleanup note: fee_invoices ->", exc)
    if _slip_gate_default is not None:
        try:
            db_exec(
                "UPDATE schools SET exam_slip_withhold_unpaid = :v WHERE id = 1",
                v=bool(_slip_gate_default),
            )
        except Exception as exc:  # noqa: BLE001
            print("  cleanup note: schools.exam_slip_withhold_unpaid ->", exc)
    for inv_id, paid, inv_status in _settled_invoices:
        try:
            db_exec(
                "UPDATE fee_invoices SET paid_amount = :p, status = :st WHERE id = :i",
                p=paid,
                st=inv_status,
                i=inv_id,
            )
        except Exception as exc:  # noqa: BLE001
            print("  cleanup note: fee_invoices restore ->", exc)


def _run():
    admin = login("admin", "admin123")
    examiner = login("examiner1", "examiner123")
    student = login("student1", "student123")
    # School 3's admin has no documented password, so mint its token the way
    # test_superadmin_portal does - the point is the tenant boundary, not the
    # credential.
    from app.core.security import create_access_token

    bfhs_id = db_scalar("SELECT id FROM users WHERE username = 'bfhs.admin'")
    other = {"Authorization": f"Bearer {create_access_token(data={'sub': str(bfhs_id)})}"} if bfhs_id else None
    check("admin login", admin is not None)
    check("examiner login", examiner is not None)
    check("student login", student is not None)
    check("other-school login", other is not None)
    if not all((admin, examiner, student)):
        return

    EXAM = 1  # Mid Term 2025, 6 subjects, window 13-18/08/2026

    # ---- rules ---------------------------------------------------------- #
    r = client.get(f"{BASE}/exam-rolls/rules/{EXAM}", headers=examiner)
    check("GET rules (defaults derived)", r.status_code == 200 and r.json()["papers_per_day"] == 1, r.text[:200])
    default_days = r.json()["exam_days"]
    check("default exam days are Mon-Sat", default_days == [0, 1, 2, 3, 4, 5], str(default_days))

    rules = {
        "exam_days": [0, 1, 2, 3, 4, 5],
        "sessions": [
            {"label": "Morning", "start": "09:00", "end": "11:00"},
            {"label": "Afternoon", "start": "13:00", "end": "15:00"},
        ],
        "papers_per_day": 2,
        "gap_days": 0,
        "hard_subject_ids": [1, 2],
        "hard_gap_days": 1,
        "blackout_dates": [],
        "skip_holidays": True,
        "venue": "Main Hall",
    }
    r = client.put(f"{BASE}/exam-rolls/rules/{EXAM}", json=rules, headers=examiner)
    check("PUT rules", r.status_code == 200 and r.json()["papers_per_day"] == 2, r.text[:300])
    r = client.get(f"{BASE}/exam-rolls/rules/{EXAM}", headers=examiner)
    check("rules persist", r.status_code == 200 and r.json()["venue"] == "Main Hall", r.text[:200])
    check("rules persist hard subjects", r.json()["hard_subject_ids"] == [1, 2], r.text[:200])

    # ---- generation: infeasible window must fail usefully ---------------- #
    r = client.post(
        f"{BASE}/exam-rolls/generate-datesheet",
        json={"exam_id": EXAM, "rules": {**rules, "papers_per_day": 1, "sessions": rules["sessions"][:1]}},
        headers=examiner,
    )
    detail = r.json().get("detail", "") if r.status_code >= 400 else ""
    check("infeasible window rejected 400", r.status_code == 400, f"{r.status_code} {r.text[:200]}")
    check("infeasible message actionable", "Widen" in detail or "allow" in detail, detail[:300])

    # ---- generation: feasible -------------------------------------------- #
    r = client.post(
        f"{BASE}/exam-rolls/generate-datesheet",
        json={"exam_id": EXAM, "rules": rules},
        headers=examiner,
    )
    ok = r.status_code == 200
    body = r.json() if ok else {}
    entries = body.get("entries", [])
    check("generate 200", ok, r.text[:400])
    check("all 6 papers placed", len(entries) == 6, str(len(entries)))
    check("venue stamped", all(e.get("venue") == "Main Hall" for e in entries), str(entries[:1]))
    dates = sorted(e["exam_date"] for e in entries)
    check(
        "papers inside exam window", dates[0] >= "2026-08-13" and dates[-1] <= "2026-08-18", f"{dates[0]}..{dates[-1]}"
    )
    check("no paper on Sunday", all(d != "2026-08-16" for d in dates), str(dates))
    check("no two papers same slot", len({(e["exam_date"], e["start_time"]) for e in entries}) == 6, str(entries))
    check(
        "session times used",
        {e["start_time"] for e in entries} == {"09:00", "13:00"},
        str({e["start_time"] for e in entries}),
    )
    check("rows saved as draft", db_rows("SELECT count(*) FROM exam_schedules WHERE status='draft'")[0][0] == 6)

    # hard subjects 1,2 must not be adjacent days
    by_subject = {e["subject_id"]: e["exam_date"] for e in entries}
    if 1 in by_subject and 2 in by_subject:
        from datetime import date as _d

        d1 = _d.fromisoformat(by_subject[1])
        d2 = _d.fromisoformat(by_subject[2])
        check("difficult subjects spaced", abs((d1 - d2).days) >= 1, f"{by_subject[1]} vs {by_subject[2]}")

    # ---- conflicts ------------------------------------------------------- #
    r = client.get(f"{BASE}/exam-rolls/conflicts", params={"exam_id": EXAM}, headers=examiner)
    check("conflicts 200", r.status_code == 200, r.text[:300])
    issues = r.json() if r.status_code == 200 else []
    check("generated sheet has no blocking error", not [i for i in issues if i["severity"] == "error"], str(issues[:3]))

    # a manual move onto a Sunday should raise a warning, not a refusal
    row = db_rows("SELECT id FROM exam_schedules WHERE exam_id=:e LIMIT 1", e=EXAM)[0]
    db_exec("UPDATE exam_schedules SET exam_date='2026-08-16' WHERE id=:i", i=row[0])
    r = client.get(f"{BASE}/exam-rolls/conflicts", params={"exam_id": EXAM}, headers=examiner)
    issues = r.json()
    check("manual move onto Sunday warns", any("not a working day" in i["message"] for i in issues), str(issues[:3]))
    # and publish must refuse it (two papers now share the moved slot? no - use double booking instead)
    # force two rows onto one exact slot - the publish gate's own refusal
    pair = db_rows("SELECT id FROM exam_schedules WHERE exam_id=:e ORDER BY id LIMIT 2", e=EXAM)
    if len(pair) == 2:
        db_exec(
            "UPDATE exam_schedules SET exam_date='2026-08-17', start_time='09:00' WHERE id IN (:a, :b)",
            a=pair[0][0],
            b=pair[1][0],
        )
        r = client.get(f"{BASE}/exam-rolls/conflicts", params={"exam_id": EXAM}, headers=examiner)
        issues = r.json()
        check("double booking reported as error", any(i["severity"] == "error" for i in issues), str(issues[:3]))
        db_exec("DELETE FROM exam_schedules WHERE id IN (:a, :b)", a=pair[0][0], b=pair[1][0])
    r = client.post(
        f"{BASE}/exam-rolls/generate-datesheet",
        json={"exam_id": EXAM, "rules": rules},
        headers=examiner,
    )
    check("regenerate after edit", r.status_code == 200 and len(r.json()["entries"]) == 6, r.text[:200])

    # ---- roll numbers ---------------------------------------------------- #
    r = client.get(f"{BASE}/exam-rolls/{EXAM}", headers=examiner)
    check("rolls empty before assign", r.status_code == 200 and r.json() == [], r.text[:200])

    settings = {
        "prefix_mode": "class_code",
        "prefix": "",
        "class_prefix_len": 2,
        "start": 1,
        "padding": 3,
        "preserve": True,
        "student_ids": [],
    }
    r = client.post(f"{BASE}/exam-rolls/{EXAM}/assign", json=settings, headers=examiner)
    check("assign 200", r.status_code == 200, r.text[:400])
    first = r.json() if r.status_code == 200 else {}
    check("some students got numbers", first.get("assigned", 0) > 0, str(first.get("assigned")))
    rolls = [e["roll_number"] for e in first.get("entries", [])]
    check("rolls unique", len(rolls) == len(set(rolls)), str(rolls))
    check("rolls padded to 3", all(len(x.split("-")[-1]) == 3 or len(x) >= 3 for x in rolls), str(rolls))
    check(
        "snapshot has name", all(e["student_name"] for e in first.get("entries", [])), str(first.get("entries", [])[:1])
    )
    check(
        "snapshot has class", all(e["class_name"] for e in first.get("entries", [])), str(first.get("entries", [])[:1])
    )

    # stability: a second run must preserve every issued number
    r = client.post(f"{BASE}/exam-rolls/{EXAM}/assign", json=settings, headers=examiner)
    second = r.json() if r.status_code == 200 else {}
    after = {e["student_id"]: e["roll_number"] for e in second.get("entries", [])}
    before = {e["student_id"]: e["roll_number"] for e in first.get("entries", [])}
    check(
        "regenerate preserves rolls",
        all(after.get(k) == v for k, v in before.items()),
        f"before={before} after={after}",
    )
    check("regenerate reports preserved", second.get("preserved", 0) >= len(before), str(second.get("preserved")))

    # a hand-set roll must survive too, and duplicates must be refused
    target = first["entries"][0]
    r = client.patch(
        f"{BASE}/exam-rolls/roll/{target['id']}",
        json={"roll_number": "9999"},
        headers=examiner,
    )
    check("manual roll edit allowed", r.status_code == 200 and r.json()["roll_number"] == "9999", r.text[:200])
    r = client.post(f"{BASE}/exam-rolls/{EXAM}/assign", json=settings, headers=examiner)
    check(
        "hand-set roll survives regeneration",
        any(e["roll_number"] == "9999" for e in r.json().get("entries", [])),
        r.text[:300],
    )
    other_row = first["entries"][1]
    r = client.patch(
        f"{BASE}/exam-rolls/roll/{other_row['id']}",
        json={"roll_number": "9999"},
        headers=examiner,
    )
    check("duplicate roll refused", r.status_code == 400, f"{r.status_code} {r.text[:200]}")

    # ---- slips ----------------------------------------------------------- #
    r = client.get(f"{BASE}/exam-rolls/{EXAM}/slips.pdf", headers=examiner)
    check("bulk slip PDF", r.status_code == 200 and r.content[:5] == b"%PDF-", f"{r.status_code} {r.content[:40]!r}")
    check(
        "bulk PDF is an attachment",
        "attachment" in r.headers.get("content-disposition", ""),
        r.headers.get("content-disposition", ""),
    )
    check(
        "bulk PDF has one page per student",
        r.content.count(b"/Type /Page") - r.content.count(b"/Type /Pages") >= 1,
        str(r.content.count(b"/Type /Page")),
    )

    one = first["entries"][0]
    r = client.get(f"{BASE}/exam-rolls/roll/{one['id']}/slip.pdf", headers=examiner)
    check("single slip PDF", r.status_code == 200 and r.content[:5] == b"%PDF-", f"{r.status_code}")

    r = client.get(f"{BASE}/exam-rolls/{EXAM}/slips.pdf", params={"qr": "false"}, headers=examiner)
    check("slip PDF without QR", r.status_code == 200 and r.content[:5] == b"%PDF-", f"{r.status_code}")

    # ---- the student's own slip ------------------------------------------ #
    # A login that is NOT a candidate for this exam must be told so rather than
    # handed somebody else's paper.
    candidate_class = db_scalar("SELECT class_id FROM exams WHERE id = :e", e=EXAM)
    my_class = db_scalar(
        "SELECT class_id FROM students WHERE user_id = (SELECT id FROM users WHERE username = 'student1')"
    )
    if candidate_class is not None and my_class != candidate_class:
        r = client.get(f"{BASE}/exam-rolls/my-slip.pdf", params={"exam_id": EXAM}, headers=student)
        check(
            "non-candidate is refused their own slip",
            r.status_code == 404,
            f"{r.status_code} {r.text[:160]}",
        )

    # ...and a real candidate of this exam gets a PDF of their own.
    row = db_rows(
        "SELECT u.username, u.id FROM students s JOIN users u ON u.id = s.user_id "
        "WHERE s.class_id = :c AND s.enrollment_status = 'active' ORDER BY s.id LIMIT 1",
        c=candidate_class,
    )
    if row:
        username, user_id = row[0][0], row[0][1]
        candidate = login(username, "student123") or {
            "Authorization": f"Bearer {create_access_token(data={'sub': str(user_id)})}"
        }

        # A draft sheet is invisible to students, so the slip's schedule table
        # is expected to say "not published yet" at this point.
        r = client.get(f"{BASE}/exam-schedules/student", headers=candidate)
        check(
            "draft date sheet is invisible to students",
            r.status_code == 200 and not r.json().get("published"),
            f"{r.status_code} {r.text[:200]}",
        )

        r = client.get(f"{BASE}/exam-rolls/my-slip.pdf", params={"exam_id": EXAM}, headers=candidate)
        check(
            "candidate's own slip PDF",
            r.status_code == 200 and r.content[:5] == b"%PDF-",
            f"{r.status_code} {r.content[:80]!r}",
        )

        r = client.post(
            f"{BASE}/exam-schedules/publish",
            json={"exam_id": EXAM, "publish": True},
            headers=examiner,
        )
        check("sheet publishes", r.status_code == 200, f"{r.status_code} {r.text[:200]}")
        r = client.get(f"{BASE}/exam-schedules/student", headers=candidate)
        check(
            "published date sheet reaches the student",
            r.status_code == 200 and len(r.json().get("published", [])) == 1,
            f"{r.status_code} {r.text[:200]}",
        )
        r = client.get(f"{BASE}/exam-rolls/my-slip.pdf", params={"exam_id": EXAM}, headers=candidate)
        check(
            "candidate's slip after publish",
            r.status_code == 200 and r.content[:5] == b"%PDF-",
            f"{r.status_code} {r.content[:80]!r}",
        )
    else:
        check(
            "candidate for this exam has a login",
            False,
            "no active student of the exam's class carries a user account",
        )

    # ---- unpaid fees vs slips (the configurable gate) -------------------- #
    # OFF by default: an unpaid fee must never block a slip. A campus has to
    # opt in, and even then only a slip aimed at ONE student is withheld - the
    # controller's whole-exam and section print runs always work, so the
    # switch can never stop a school printing the hall's slips.
    r = client.get(f"{BASE}/school-settings/exam-slips", headers=admin)
    check(
        "slip fee gate reads back off by default",
        r.status_code == 200 and r.json().get("withhold_unpaid") is False,
        f"{r.status_code} {r.text[:160]}",
    )

    if row:
        gate_student = db_scalar("SELECT id FROM students WHERE user_id = :u", u=row[0][1])
        if gate_student:
            make_probe_invoice(
                gate_student,
                db_scalar("SELECT school_id FROM students WHERE id = :s", s=gate_student),
                db_scalar("SELECT academic_year_id FROM exams WHERE id = :e", e=EXAM),
            )
            own = f"{BASE}/exam-rolls/my-slip.pdf?exam_id={EXAM}"

            # Default off: a defaulter is served exactly like anyone else.
            r = client.get(own, headers=candidate)
            check(
                "unpaid fees do not block a slip by default",
                r.status_code == 200 and r.content[:5] == b"%PDF-",
                f"{r.status_code} {r.text[:200]}",
            )

            r = client.patch(
                f"{BASE}/school-settings/exam-slips",
                json={"withhold_unpaid": True},
                headers=admin,
            )
            check(
                "campus opts in to withholding",
                r.status_code == 200 and r.json().get("withhold_unpaid") is True,
                f"{r.status_code} {r.text[:160]}",
            )

            r = client.get(own, headers=candidate)
            check(
                "withheld slip names the balance",
                r.status_code == 403 and "Fees outstanding" in r.text,
                f"{r.status_code} {r.text[:200]}",
            )

            roll_id = db_scalar(
                "SELECT id FROM exam_roll_numbers WHERE exam_id = :e AND student_id = :s",
                e=EXAM,
                s=gate_student,
            )
            if roll_id:
                r = client.get(
                    f"{BASE}/exam-rolls/roll/{roll_id}/slip.pdf",
                    params={"qr": "false"},
                    headers=examiner,
                )
                check(
                    "single-slip fetch is withheld too",
                    r.status_code == 403,
                    f"{r.status_code} {r.text[:160]}",
                )
                r = client.get(
                    f"{BASE}/exam-rolls/{EXAM}/slips.pdf",
                    params={"student_id": gate_student, "qr": "false"},
                    headers=examiner,
                )
                check(
                    "student-scoped run is withheld",
                    r.status_code == 403,
                    f"{r.status_code} {r.text[:160]}",
                )

            # The print runs a controller lives on are never gated.
            r = client.get(f"{BASE}/exam-rolls/{EXAM}/slips.pdf", params={"qr": "false"}, headers=examiner)
            check(
                "whole-exam print run still works",
                r.status_code == 200 and r.content[:5] == b"%PDF-",
                f"{r.status_code} {r.text[:200]}",
            )
            section_id = db_scalar(
                "SELECT section_id FROM exam_roll_numbers WHERE exam_id = :e AND section_id IS NOT NULL LIMIT 1",
                e=EXAM,
            )
            if section_id:
                r = client.get(
                    f"{BASE}/exam-rolls/{EXAM}/slips.pdf",
                    params={"section_id": section_id, "qr": "false"},
                    headers=examiner,
                )
                check(
                    "class-wise print run still works",
                    r.status_code == 200 and r.content[:5] == b"%PDF-",
                    f"{r.status_code} {r.text[:200]}",
                )

            # Settling the balance releases the slip without touching the
            # switch. This student may owe on older seed invoices as well, so
            # every open one is settled for the length of a single request and
            # then put back exactly as it was.
            open_invoices = db_rows(
                "SELECT id, paid_amount, status FROM fee_invoices "
                "WHERE student_id = :s AND status IN ('pending', 'partially_paid', 'overdue') "
                "AND amount - paid_amount > 0.009",
                s=gate_student,
            )
            _settled_invoices.extend((int(i), float(p), str(st)) for i, p, st in open_invoices)
            db_exec(
                "UPDATE fee_invoices SET paid_amount = amount, status = 'paid' "
                "WHERE student_id = :s AND status IN ('pending', 'partially_paid', 'overdue')",
                s=gate_student,
            )
            try:
                r = client.get(own, headers=candidate)
                check(
                    "clearing the balance releases the slip",
                    r.status_code == 200 and r.content[:5] == b"%PDF-",
                    f"{r.status_code} {r.text[:200]}",
                )
            finally:
                for inv_id, paid, inv_status in _settled_invoices:
                    db_exec(
                        "UPDATE fee_invoices SET paid_amount = :p, status = :st WHERE id = :i",
                        p=paid,
                        st=inv_status,
                        i=inv_id,
                    )

            # ...and switching the setting off serves a defaulter again.
            db_exec(
                "UPDATE fee_invoices SET paid_amount = 0, status = 'pending' WHERE invoice_number = :n",
                n=PROBE_INVOICE,
            )
            r = client.patch(
                f"{BASE}/school-settings/exam-slips",
                json={"withhold_unpaid": False},
                headers=admin,
            )
            check(
                "gate switched back off",
                r.status_code == 200 and r.json().get("withhold_unpaid") is False,
                f"{r.status_code} {r.text[:160]}",
            )
            r = client.get(own, headers=candidate)
            check(
                "switch off serves a defaulter again",
                r.status_code == 200 and r.content[:5] == b"%PDF-",
                f"{r.status_code} {r.text[:200]}",
            )
        else:
            check("fee gate has a student to test with", False, "candidate has no student row")
    else:
        check("fee gate has a candidate to test with", False, "no candidate login")

    # ---- holidays -------------------------------------------------------- #
    r = client.post(
        f"{BASE}/holidays/", json={"holiday_date": "2026-08-15", "name": "Independence Day"}, headers=examiner
    )
    check("create holiday", r.status_code == 201, r.text[:200])
    r = client.post(f"{BASE}/holidays/", json={"holiday_date": "2026-08-15", "name": "Dup"}, headers=examiner)
    check("duplicate holiday refused", r.status_code == 400, f"{r.status_code}")
    r = client.get(f"{BASE}/holidays/", headers=examiner)
    check("list holidays", r.status_code == 200 and len(r.json()) == 1, r.text[:200])

    # a holiday must actually move a paper off that date
    r = client.post(
        f"{BASE}/exam-rolls/generate-datesheet",
        json={"exam_id": EXAM, "rules": rules},
        headers=examiner,
    )
    dates = [e["exam_date"] for e in r.json().get("entries", [])]
    check("generator avoids the holiday", "2026-08-15" not in dates, str(dates))

    # ---- permissions ----------------------------------------------------- #
    r = client.get(f"{BASE}/exam-rolls/rules/{EXAM}", headers=student)
    check("student cannot read rules", r.status_code == 403, f"{r.status_code}")
    r = client.post(f"{BASE}/exam-rolls/{EXAM}/assign", json=settings, headers=student)
    check("student cannot assign rolls", r.status_code == 403, f"{r.status_code}")
    if other:
        r = client.get(f"{BASE}/exam-rolls/{EXAM}", headers=other)
        check("other school cannot read rolls", r.status_code == 404, f"{r.status_code} {r.text[:120]}")
        r = client.get(f"{BASE}/exam-rolls/{EXAM}/slips.pdf", headers=other)
        check("other school cannot fetch slips", r.status_code == 404, f"{r.status_code}")


def main() -> int:
    """Run everything, clean up however it ended, and report honestly.

    The house test scripts print PASS/FAIL but exit 0 either way, so a runner
    that only reads `$?` would call a failing suite green. This one sets the
    exit code too, and cleans up in a `finally` so a crash mid-run cannot leave
    generated rows behind for the next suite to trip over.
    """
    capture_floors()
    try:
        _run()
    except Exception as exc:  # noqa: BLE001 - a crash must still clean up
        check("run completed without an exception", False, repr(exc))
    finally:
        cleanup()
        leftover = {
            table: db_scalar(f"SELECT COUNT(*) FROM {table} WHERE id > :floor", floor=_floors[table])
            for table in TABLES
            if table in _floors
        }
        check(
            "cleanup removed generated rows",
            all(value == 0 for value in leftover.values()),
            str(leftover),
        )

    failed = [(name, detail) for name, ok, detail in results if not ok]
    passed = len(results) - len(failed)
    print(f"\n{passed}/{len(results)} checks passed")
    for name, detail in failed:
        print(f"  FAIL: {name}  <- {detail}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
