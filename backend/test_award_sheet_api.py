"""End-to-end test for the award-sheet driven examination flow.

Covers: sheet generation -> teacher marks entry -> missing-marks guard ->
out-of-scope 403 -> Excel template download + import preview/confirm ->
submit -> correction request/decision -> verify -> result calculation ->
principal pass override -> recalculation preserves override -> finalize.
Uses a brand-new exam per run so it re-runs safely, and deletes it again in
`finally` - the exam, its award sheets, marks, overrides and results all go,
so nothing from this run is left behind in the Exams / Final Results screens.
"""

import io
import sys
import time
from datetime import date, timedelta

sys.path.insert(0, ".")

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.core.config import settings
from app.main import app

client = TestClient(app)
BASE = "/api/v1"

engine = create_engine(settings.DATABASE_URL)

# Every exam this run creates, so `finally` can take it all back out again.
CREATED_EXAM_IDS: list[int] = []


def db_exec(sql: str) -> None:
    with engine.begin() as conn:
        conn.execute(text(sql))


def cleanup() -> None:
    """Delete every row this run created, children first.

    Without this the suite leaked two exams, four award sheets and all their
    marks/results on EVERY run - 88 stray exams had piled up in the Exams and
    Final Results screens, most of them visible to students as published
    results. Cleanup runs in a `finally`, so it happens even when an assert
    aborts the flow halfway.
    """
    if not CREATED_EXAM_IDS:
        return
    ids = ",".join(str(int(i)) for i in CREATED_EXAM_IDS)
    for sql in (
        f"DELETE FROM result_overrides WHERE exam_id IN ({ids})",
        f"DELETE FROM award_sheet_marks WHERE award_sheet_id IN "
        f"(SELECT id FROM award_sheets WHERE exam_id IN ({ids}))",
        f"DELETE FROM award_sheets WHERE exam_id IN ({ids})",
        f"DELETE FROM exam_schedules WHERE exam_id IN ({ids})",
        f"DELETE FROM exam_results WHERE exam_subject_id IN "
        f"(SELECT id FROM exam_subjects WHERE exam_id IN ({ids}))",
        f"DELETE FROM exam_subjects WHERE exam_id IN ({ids})",
        f"DELETE FROM results WHERE exam_id IN ({ids})",
        f"DELETE FROM exams WHERE id IN ({ids})",
    ):
        db_exec(sql)
    CREATED_EXAM_IDS.clear()


def login(username: str, password: str) -> dict:
    r = client.post(f"{BASE}/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, f"login {username} failed: {r.status_code} {r.text}"
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


admin = login("admin", "admin123")
teacher1 = login("teacher1", "teacher123")  # Class 6 & 7 (Mathematics, Physics)
teacher4 = login("teacher4", "teacher123")  # Class 8 & 10 only
student1 = login("student1", "student123")
parent1 = login("parent1", "parent123")


def subjects() -> dict[str, int]:
    r = client.get(f"{BASE}/subjects", headers=admin)
    assert r.status_code == 200, r.text
    lookup = {s["name"].lower(): s["id"] for s in r.json()}
    assert "mathematics" in lookup and "physics" in lookup, r.text
    return lookup


def classes() -> dict[str, int]:
    r = client.get(f"{BASE}/classes", headers=admin)
    assert r.status_code == 200, r.text
    lookup = {c["name"].lower(): c["id"] for c in r.json()}
    return lookup


def sections(class_id: int) -> dict[str, int]:
    r = client.get(f"{BASE}/sections", headers=admin, params={"class_id": class_id})
    assert r.status_code == 200, r.text
    return {s["name"]: s["id"] for s in r.json()}


def sheet_by_name(db_sheets: list[dict], section_id: int, subject_name: str) -> dict:
    for s in db_sheets:
        if s["section_id"] == section_id and s["subject_name"] == subject_name:
            return s
    raise AssertionError(f"sheet not found: {section_id} {subject_name} in {db_sheets}")


def students_of(sheet: dict) -> list[dict]:
    r = client.get(f"{BASE}/award-sheets/{sheet['id']}", headers=teacher1)
    assert r.status_code == 200, r.text
    return r.json()["students"]


def save_marks(sheet_id: int, entries: list[dict], headers=teacher1, expect: int = 200):
    r = client.post(f"{BASE}/award-sheets/{sheet_id}/marks", headers=headers, json=entries)
    assert r.status_code == expect, f"marks {expect}? got {r.status_code}: {r.text}"
    return r


def submit(sheet_id: int, headers=teacher1, expect: int = 200):
    r = client.post(f"{BASE}/award-sheets/{sheet_id}/submit", headers=headers)
    assert r.status_code == expect, f"submit {expect}? got {r.status_code}: {r.text}"
    return r


def verify(sheet_id: int, expect: int = 200):
    r = client.post(f"{BASE}/award-sheets/{sheet_id}/verify", headers=admin)
    assert r.status_code == expect, f"verify->{r.status_code}: {r.text}"
    return r


def run() -> None:
    subs = subjects()
    classes_lookup = classes()
    class6 = classes_lookup["class 6"]
    sec = sections(class6)
    sec_a = sec["A"]
    sec_b = sec["B"]
    assert sec_a and sec_b, "Class 6 sections A/B missing"

    start = date.today() - timedelta(days=30)
    end = date.today() + timedelta(days=30)
    name = f"Award Flow {time.time_ns()}"[:80]
    r = client.post(
        f"{BASE}/exams",
        headers=admin,
        json={
            "name": name,
            "exam_type": "Midterm",
            "start_date": str(start),
            "end_date": str(end),
            "description": "award-sheet E2E",
            "class_id": class6,
            "overall_pass_percentage": 40.0,
            "subjects": [
                {"subject_id": subs["mathematics"], "total_marks": 100, "pass_marks": 40},
                {"subject_id": subs["physics"], "total_marks": 100, "pass_marks": 40},
            ],
        },
    )
    assert r.status_code == 201, r.text
    exam = r.json()
    exam_id = exam["id"]
    CREATED_EXAM_IDS.append(exam_id)
    print(f"exam #{exam_id}")

    # -- generation ------------------------------------------------
    r = client.post(f"{BASE}/award-sheets/generate", headers=admin, params={"exam_id": exam_id})
    assert r.status_code == 200, r.text
    assert r.json()["created"] == 4, r.json()
    r = client.post(f"{BASE}/award-sheets/generate", headers=admin, params={"exam_id": exam_id})
    assert r.json()["skipped"] == 4 and r.json()["created"] == 0, r.json()

    # teachers can list but a student cannot
    r = client.get(f"{BASE}/award-sheets/", headers=student1, params={"exam_id": exam_id})
    assert r.status_code == 403, r.text

    r = client.get(f"{BASE}/award-sheets/", headers=teacher1, params={"exam_id": exam_id})
    assert r.status_code == 200, r.text
    sheets = r.json()
    assert len(sheets) == 4, sheets
    t1_id = sheets[0]["teacher_id"]
    assert all(s["teacher_id"] == t1_id for s in sheets), "teacher scope broken"
    assert len({s["section_id"] for s in sheets}) == 2

    math_a = sheet_by_name(sheets, sec_a, "Mathematics")
    phys_a = sheet_by_name(sheets, sec_a, "Physics")
    math_b = sheet_by_name(sheets, sec_b, "Mathematics")
    phys_b = sheet_by_name(sheets, sec_b, "Physics")

    # 2) marks entry --------------------------------------------------
    sd = students_of(math_a)  # lists students + any saved marks
    assert len(sd) >= 2, sd
    (s1, s2) = sd[0], sd[1]
    extras = sd[2:]

    # out-of-range marks rejected
    save_marks(math_a["id"], [{"student_id": s1["id"], "marks_obtained": 105}], expect=400)
    # other teacher cannot touch this sheet
    save_marks(math_a["id"], [{"student_id": s1["id"], "marks_obtained": 10}], headers=teacher4, expect=403)

    save_marks(
        math_a["id"], [{"student_id": s1["id"], "marks_obtained": 95}, {"student_id": s2["id"], "marks_obtained": 35}]
    )
    for st in extras:
        save_marks(math_a["id"], [{"student_id": st["id"], "marks_obtained": 30}])

    # Excel template + import while still a draft
    r = client.get(f"{BASE}/award-sheets/{math_a['id']}/template", headers=teacher1)
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("application/vnd.openxmlformats"), r.headers
    import openpyxl

    wb = openpyxl.load_workbook(io.BytesIO(r.content))
    ws = wb.active
    assert ws.max_row >= 4, "template should have student rows"
    assert ws.cell(row=3, column=5).value == "Marks Obtained"
    adm_row = {str(ws.cell(row=rr, column=2).value): rr for rr in range(4, ws.max_row + 1)}
    expected_adm = {st["student_no"] for st in sd}
    assert set(adm_row) == expected_adm, adm_row

    # fill the score column from admission numbers, then preview
    marks_by_adm = {s1["student_no"]: 92, s2["student_no"]: 36}
    for st in extras:
        marks_by_adm[st["student_no"]] = 30
    for adm, rr in adm_row.items():
        ws.cell(row=rr, column=5).value = marks_by_adm[adm]
    buf = io.BytesIO()
    wb.save(buf)
    preview = client.post(
        f"{BASE}/award-sheets/{math_a['id']}/import-preview",
        headers=teacher1,
        files={
            "file": ("sheet.xlsx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        },
    )
    assert preview.status_code == 200, preview.text
    assert preview.json()["valid"] == len(sd) and preview.json()["errors"] == 0, preview.json()
    assert {p["student_id"] for p in preview.json()["rows_payload"]} == {st["id"] for st in sd}

    # import with an out-of-range mark is reported but never saved
    for adm in adm_row:
        ws.cell(row=adm_row[adm], column=5).value = 105
    buf = io.BytesIO()
    wb.save(buf)
    preview = client.post(
        f"{BASE}/award-sheets/{math_a['id']}/import-preview",
        headers=teacher1,
        files={
            "file": ("sheet.xlsx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        },
    )
    assert preview.status_code == 200, preview.text
    assert preview.json()["valid"] == 0, preview.json()
    range_errors = [e for e in preview.json()["error_rows"] if "exceed maximum" in e["message"]]
    assert len(range_errors) == len(sd) and preview.json()["missing"] == len(sd), preview.json()

    # confirm import with the validated rows
    r = client.post(
        f"{BASE}/award-sheets/{math_a['id']}/import-confirm",
        headers=teacher1,
        json=[{"student_id": st["id"], "marks_obtained": marks_by_adm[st["student_no"]]} for st in sd],
    )
    assert r.status_code == 200, r.text
    assert r.json()["is_excel"] is True, r.json()
    assert next(m["marks_obtained"] for m in r.json()["students"] if m["id"] == s1["id"]) == 92
    assert next(m["marks_obtained"] for m in r.json()["students"] if m["id"] == s2["id"]) == 36

    r = submit(math_a["id"])
    assert r.json()["status"] == "submitted", r.json()
    save_marks(phys_a["id"], [{"student_id": s1["id"], "marks_obtained": 78}])
    submit(phys_a["id"], expect=400)  # every student (incl. extras) must be covered

    # 3) complete section B and physics A ----------------------------
    sd_b = students_of(math_b)
    assert len(sd_b) >= 2, sd_b
    (b1, b2) = sd_b[0], sd_b[1]
    extra_b = sd_b[2:]
    save_marks(
        math_b["id"], [{"student_id": b1["id"], "marks_obtained": 60}, {"student_id": b2["id"], "marks_obtained": 45}]
    )
    for st in extra_b:
        save_marks(math_b["id"], [{"student_id": st["id"], "marks_obtained": 30}])
    submit(math_b["id"])
    save_marks(
        phys_b["id"], [{"student_id": b1["id"], "marks_obtained": 60}, {"student_id": b2["id"], "marks_obtained": 50}]
    )
    for st in extra_b:
        save_marks(phys_b["id"], [{"student_id": st["id"], "marks_obtained": 30}])
    submit(phys_b["id"])
    save_marks(
        phys_a["id"], [{"student_id": s1["id"], "marks_obtained": 78}, {"student_id": s2["id"], "marks_obtained": 88}]
    )
    for st in extras:
        save_marks(phys_a["id"], [{"student_id": st["id"], "marks_obtained": 30}])
    submit(phys_a["id"])

    # correction flow on physics A
    r = client.post(
        f"{BASE}/award-sheets/{phys_a['id']}/correction-request", headers=teacher1, params={"reason": "typo in mark"}
    )
    assert r.status_code == 200 and r.json()["correction_reason"] == "typo in mark", r.text
    r = client.post(f"{BASE}/award-sheets/{phys_a['id']}/correction-decision", headers=admin, params={"accept": "true"})
    assert r.status_code == 200 and r.json()["status"] == "draft", r.text
    save_marks(
        phys_a["id"], [{"student_id": s1["id"], "marks_obtained": 78}, {"student_id": s2["id"], "marks_obtained": 88}]
    )
    submit(phys_a["id"])

    for sheet_id in (math_a["id"], phys_a["id"], math_b["id"], phys_b["id"]):
        verify(sheet_id)

    # 3) teacher cannot calculate; student gets 403 on generate
    r = client.post(f"{BASE}/exams/{exam_id}/calculate", headers=teacher1)
    assert r.status_code == 403, r.text
    r = client.post(f"{BASE}/award-sheets/generate", headers=student1, params={"exam_id": exam_id})
    assert r.status_code == 403, r.text

    # 4) calculate -> ranked results ----------------------------------
    r = client.post(f"{BASE}/exams/{exam_id}/calculate", headers=admin)
    assert r.status_code == 200, f"calculate failed: {r.text}"
    assert r.json()["calculated"] == len(sd) + len(sd_b), r.json()

    r = client.get(f"{BASE}/exams/{exam_id}/results", headers=admin)
    assert r.status_code == 200, r.text
    data = r.json()["results"]
    by_id = {row["student_id"]: row for row in data}
    assert len(by_id) == len(sd) + len(sd_b)

    assert by_id[s1["id"]]["pass_status"] == "pass", by_id[s1["id"]]
    assert by_id[s1["id"]]["section_rank"] == 1, by_id[s1["id"]]
    assert by_id[s1["id"]]["percentage"] == 85.0, by_id[s1["id"]]  # 92+78 / 200
    assert by_id[s2["id"]]["pass_status"] == "fail", by_id[s2["id"]]  # 62%, but math 36 < 40
    assert by_id[b1["id"]]["pass_status"] == "pass"  # 60+60 = 60%
    assert by_id[b2["id"]]["pass_status"] == "pass"  # 45+50 = 47.5%, overall & math both >= 40
    for st in extras + extra_b:
        assert by_id[st["id"]]["pass_status"] == "fail", by_id[st["id"]]  # 30% < 40

    # competition ranks within the section
    assert by_id[s1["id"]]["section_rank"] == 1 and by_id[s2["id"]]["section_rank"] == 2, by_id

    # per-subject detail
    subj = {d["subject_name"] for d in by_id[s1["id"]]["subject_results"]}
    assert subj == {"Mathematics", "Physics"}, subj

    # 5) principal override ---------------------------------------------
    r = client.post(
        f"{BASE}/exams/{exam_id}/results/{s2['id']}/override",
        headers=admin,
        json={"reason": "student paid for retake", "remarks": "school decision"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["pass_status"] == "pass" and r.json()["is_overridden"], r.text

    r = client.post(
        f"{BASE}/exams/{exam_id}/results/{s1['id']}/override", headers=admin, json={"reason": "already passed"}
    )
    assert r.status_code == 400, r.text  # cannot override a pass

    r = client.post(f"{BASE}/exams/{exam_id}/calculate", headers=admin)
    assert r.status_code == 200, r.text  # recalc allowed pre-finalize
    r = client.get(f"{BASE}/exams/{exam_id}/results", headers=admin, params={"section_id": sec_a})
    rows = r.json()["results"]
    row2 = next(x for x in rows if x["student_id"] == s2["id"])
    assert row2["pass_status"] == "pass" and row2["is_overridden"], row2

    # bring every failing student to pass via principal override
    r = client.get(f"{BASE}/exams/{exam_id}/results", headers=admin, params={"pass_status": "fail"})
    fails = r.json()["results"]
    if extras or extra_b:
        assert fails, "expected at least the low-score extras to fail"
    else:
        # Sections are allowed to hold just two students (the contract above is
        # `len(sd) >= 2`): s1 passes outright and s2 was just overridden, so
        # there is nobody left for this sweep to catch.
        print("note: no low-score extras in either section - override sweep is a no-op")
    for f in fails:
        r = client.post(
            f"{BASE}/exams/{exam_id}/results/{f['student_id']}/override",
            headers=admin,
            json={"reason": "school decision", "remarks": "cleared"},
        )
        assert r.status_code == 200, r.text
    r = client.get(f"{BASE}/exams/{exam_id}/results", headers=admin, params={"pass_status": "fail"})
    assert len(r.json()["results"]) == 0, r.json()  # everyone eventually passes

    # 6) finalize --------------------------------------------------------
    r = client.post(f"{BASE}/exams/{exam_id}/finalize", headers=admin)
    assert r.status_code == 200 and r.json()["is_published"], r.text
    r = client.post(f"{BASE}/exams/{exam_id}/calculate", headers=admin)
    assert r.status_code == 400, r.text  # no recalc after publishing

    # 7) portal: student and parent read the published result card -------------
    r0 = client.get(f"{BASE}/exams/my-results", headers=student1)
    assert r0.status_code == 200, r0.text
    mine = [x for x in r0.json() if x["exam_id"] == exam_id]
    assert len(mine) == 1, r0.json()
    entry = mine[0]
    assert entry["published"] is True, entry
    assert entry["student_id"] == s1["id"], entry
    assert entry["class_name"] == "Class 6" and entry["section_name"] == "A", entry
    assert entry["roll_number"] == s1["roll_number"], entry
    assert entry["result"]["pass_status"] == "pass", entry
    assert len(entry["result"]["subject_results"]) == 2, entry

    r0 = client.get(f"{BASE}/exams/{exam_id}/my-result", headers=student1)
    assert r0.status_code == 200, r0.text
    card = r0.json()
    assert card["result"]["section_rank"] == 1, card
    assert card["result"]["percentage"] == 85.0, card
    assert (
        next(sr for sr in card["result"]["subject_results"] if sr["subject_name"] == "Mathematics")["marks_obtained"]
        == 92
    )

    r0 = client.get(f"{BASE}/exams/{exam_id}/my-result", headers=parent1)
    assert r0.status_code == 200, r0.text
    assert r0.json()["student_id"] == s1["id"], r0.json()

    r0 = client.get(f"{BASE}/exams/{exam_id}/my-result", headers=teacher1)
    assert r0.status_code == 403, r0.text  # staff has no portal permission

    # an unpublished exam cannot be peeked at
    r = client.post(
        f"{BASE}/exams",
        headers=admin,
        json={
            "name": f"Unpublished {time.time_ns()}"[:80],
            "exam_type": "Final",
            "start_date": str(start),
            "end_date": str(end),
            "class_id": class6,
            "subjects": [{"subject_id": subs["mathematics"], "total_marks": 100, "pass_marks": 40}],
        },
    )
    assert r.status_code == 201, r.text
    unpub_id = r.json()["id"]
    CREATED_EXAM_IDS.append(unpub_id)
    r0 = client.get(f"{BASE}/exams/{unpub_id}/my-result", headers=student1)
    assert r0.status_code == 403, r0.text

    print(f"OK exam {exam_id} (finalized)")


if __name__ == "__main__":
    try:
        run()
    finally:
        cleanup()
