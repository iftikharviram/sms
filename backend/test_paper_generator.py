"""Question Bank + Paper Generator, end to end.

The flow under test, in the order a teacher meets it:

    fill the bank -> see what is drawable -> pick a chapter range and counts
    -> the system draws a random, chapter-balanced set -> preview/edit it ->
    the draw is a SNAPSHOT, so later bank edits never touch a paper.

Also pins the permission split introduced with it: teachers hold the full
question/paper set, the Examiner may view/add/edit but never delete, the
Principal is read-only, and a student gets nothing.

Finally the two mediums: the bank is per-question (`english` | `urdu`), the
school's own medium is only the default new content inherits, and a paper is
always monolingual - availability, draw and swap all filter on it.

Self-restoring: every row this file creates is removed in `finally`, and the
counts below are the ones the next run must see.
"""

import sys

sys.path.insert(0, ".")

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.core.config import settings
from app.main import app

client = TestClient(app)
engine = create_engine(settings.DATABASE_URL)

FAILED: list[str] = []

# Class 1 / subject 1 is Mathematics - teacher1 teaches it, teacher2 does not.
CLASS_ID = 1
SUBJECT_ID = 1
CHAPTERS = ["PG Chapter 1", "PG Chapter 2", "PG Chapter 3"]

# Per chapter: enough of each type that a 6/3/2 draw is comfortably covered.
MCQ_PER_CHAPTER = 5
SHORT_PER_CHAPTER = 3
LONG_PER_CHAPTER = 2

MARKS = {"mcq": 1, "short": 3, "long": 5}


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


def execute(sql: str, **params) -> None:
    with engine.begin() as conn:
        conn.execute(text(sql), params)


def make_question(chapter: str, qtype: str, index: int) -> dict:
    payload = {
        "class_id": CLASS_ID,
        "subject_id": SUBJECT_ID,
        "chapter": chapter,
        "question_type": qtype,
        "question_text": f"PG {qtype} {chapter} #{index}",
        "difficulty": "medium",
        "marks": MARKS[qtype],
        "answer_text": f"model answer {index}",
        "status": "active",
    }
    if qtype == "mcq":
        payload["options"] = [
            {"option_text": f"right {index}", "is_correct": True},
            {"option_text": f"wrong A {index}", "is_correct": False},
            {"option_text": f"wrong B {index}", "is_correct": False},
        ]
    return payload


def main() -> None:
    baseline = {
        table: int(scalar(f"SELECT count(*) FROM {table}"))
        for table in ("questions", "question_options", "papers", "paper_questions")
    }
    print("=== 0. baselines ===")
    for table, expected in baseline.items():
        check(f"baseline {table} = {expected}", True, expected)
    check("permissions baseline = 298", scalar("SELECT count(*) FROM permissions") == 298, scalar("SELECT count(*) FROM permissions"))

    admin = auth("admin", "admin123")
    teacher = auth("teacher1", "teacher123")
    teacher2 = auth("teacher2", "teacher123")
    student = auth("student1", "student123")

    created_question_ids: list[int] = []
    created_paper_ids: list[int] = []

    try:
        # ================= 1. filling the bank ==========================
        print("\n=== 1. filling the bank ===")
        for chapter in CHAPTERS:
            for qtype, per in (("mcq", MCQ_PER_CHAPTER), ("short", SHORT_PER_CHAPTER), ("long", LONG_PER_CHAPTER)):
                for index in range(1, per + 1):
                    r = client.post("/api/v1/questions/", json=make_question(chapter, qtype, index), headers=admin)
                    if r.status_code != 201:
                        check(f"create {qtype} {chapter} #{index}", False, f"{r.status_code} {r.text[:300]}")
                        continue
                    created_question_ids.append(r.json()["id"])
        expected_total = len(CHAPTERS) * (MCQ_PER_CHAPTER + SHORT_PER_CHAPTER + LONG_PER_CHAPTER)
        check(
            f"bank filled ({expected_total} questions)",
            len(created_question_ids) == expected_total,
            len(created_question_ids),
        )
        check(
            "MCQ carries its options",
            scalar(
                "SELECT count(*) FROM question_options o JOIN questions q ON q.id = o.question_id "
                "WHERE q.chapter LIKE 'PG %'"
            )
            == len(CHAPTERS) * MCQ_PER_CHAPTER * 3,
        )

        # ================= 2. availability =============================
        # Runs against the freshly filled bank, before anyone adds a stray
        # question, so the counts below are exactly what section 1 created.
        print("\n=== 2. availability ===")
        r = client.get(
            "/api/v1/questions/availability",
            params={"class_id": CLASS_ID, "subject_id": SUBJECT_ID},
            headers=teacher,
        )
        check("availability reachable (200)", r.status_code == 200, (r.status_code, r.text[:300]))
        if r.status_code == 200:
            body = r.json()
            by_chapter = {c["chapter"]: c for c in body["chapters"]}
            pg = {k: v for k, v in by_chapter.items() if k in CHAPTERS}
            check(
                "every PG chapter reports its counts",
                len(pg) == len(CHAPTERS)
                and all(
                    v["mcq"] == MCQ_PER_CHAPTER
                    and v["short"] == SHORT_PER_CHAPTER
                    and v["long"] == LONG_PER_CHAPTER
                    for v in pg.values()
                ),
                pg,
            )
            check(
                "totals cover the whole bank, not just PG chapters",
                body["total_mcq"] >= len(CHAPTERS) * MCQ_PER_CHAPTER,
                (body["total_mcq"], body["total_short"], body["total_long"]),
            )

        # ================= 3. who may add ==============================
        print("\n=== 3. who may add ===")
        r = client.post("/api/v1/questions/", json=make_question(CHAPTERS[0], "short", 99), headers=teacher)
        check("teacher1 adds for an assigned subject (201)", r.status_code == 201, (r.status_code, r.text[:300]))
        if r.status_code == 201:
            created_question_ids.append(r.json()["id"])
            check(
                "author is recorded for audit only",
                r.json()["created_by_user_id"] is not None,
                r.json().get("created_by_user_id"),
            )

        r = client.post("/api/v1/questions/", json=make_question(CHAPTERS[0], "short", 98), headers=teacher2)
        check(
            "teacher2 refused for a subject they do not teach (403)",
            r.status_code == 403,
            (r.status_code, r.text[:300]),
        )

        r = client.post("/api/v1/questions/", json=make_question(CHAPTERS[0], "short", 97), headers=student)
        check("student cannot add questions (403)", r.status_code == 403, (r.status_code, r.text[:200]))

        r = client.post(
            "/api/v1/questions/",
            json={
                "class_id": CLASS_ID,
                "subject_id": SUBJECT_ID,
                "chapter": CHAPTERS[0],
                "question_type": "mcq",
                "question_text": "bad mcq",
                "options": [{"option_text": "only one", "is_correct": True}],
            },
            headers=admin,
        )
        check("MCQ with one option rejected (422)", r.status_code == 422, (r.status_code, r.text[:300]))

        r = client.post(
            "/api/v1/questions/",
            json={
                "class_id": 999999,
                "subject_id": SUBJECT_ID,
                "chapter": CHAPTERS[0],
                "question_type": "short",
                "question_text": "orphan",
            },
            headers=admin,
        )
        check("unknown class rejected (400)", r.status_code == 400, (r.status_code, r.text[:200]))

        # ================= 4. guard rails =============================
        print("\n=== 4. guard rails ===")
        base_payload = {
            "class_id": CLASS_ID,
            "subject_id": SUBJECT_ID,
            "title": "PG guard",
            "chapters": CHAPTERS,
            "mcq_count": 6,
            "short_count": 3,
            "long_count": 2,
        }

        r = client.post(
            "/api/v1/papers/generate",
            json={**base_payload, "chapters": ["PG Chapter Does Not Exist"]},
            headers=teacher,
        )
        check("unknown chapter refused (400)", r.status_code == 400, (r.status_code, r.text[:300]))
        check(
            "unknown chapter named in the error",
            "PG Chapter Does Not Exist" in (r.json().get("detail") or ""),
            r.json().get("detail"),
        )

        # The bank holds 15 MCQs (3 chapters x 5); 100 is well-formed but
        # unsatisfiable, so the refusal must come from the BANK, not the schema.
        r = client.post(
            "/api/v1/papers/generate",
            json={**base_payload, "mcq_count": 100},
            headers=teacher,
        )
        check("shortfall refused (400, never a thinner paper)", r.status_code == 400, (r.status_code, r.text[:300]))
        detail = r.json().get("detail") or ""
        check("shortfall states the exact numbers", "Insufficient" in detail and "100" in detail, detail)

        r = client.post(
            "/api/v1/papers/generate",
            json={**base_payload, "mcq_count": 0, "short_count": 0, "long_count": 0},
            headers=teacher,
        )
        check("zero questions rejected (422)", r.status_code == 422, (r.status_code, r.text[:200]))

        r = client.post("/api/v1/papers/generate", json=base_payload, headers=student)
        check("student cannot generate a paper (403)", r.status_code == 403, (r.status_code, r.text[:200]))

        # ================= 5. a good draw ==============================
        print("\n=== 5. a good draw ===")
        r = client.post("/api/v1/papers/generate", json=base_payload, headers=teacher)
        check("paper generated (201)", r.status_code == 201, (r.status_code, r.text[:400]))
        if r.status_code != 201:
            raise SystemExit(1)
        paper = r.json()
        created_paper_ids.append(paper["id"])

        check("drawn count matches the request", len(paper["questions"]) == 11, len(paper["questions"]))
        types = [q["question_type"] for q in paper["questions"]]
        check(
            "6 MCQ / 3 short / 2 long",
            types.count("mcq") == 6 and types.count("short") == 3 and types.count("long") == 2,
            types,
        )
        check(
            "total marks = 6*1 + 3*3 + 2*5",
            paper["total_marks"] == 6 * 1 + 3 * 3 + 2 * 5,
            paper["total_marks"],
        )
        check(
            "positions are 1..n in order",
            [q["position"] for q in paper["questions"]] == list(range(1, len(paper["questions"]) + 1)),
            [q["position"] for q in paper["questions"]],
        )
        chapters_drawn = {q["chapter"] for q in paper["questions"]}
        check("every selected chapter contributes", chapters_drawn == set(CHAPTERS), chapters_drawn)
        check(
            "MCQ draw is spread across chapters",
            len([q for q in paper["questions"] if q["chapter"] == CHAPTERS[0] and q["question_type"] == "mcq"]) >= 1,
        )
        check(
            "drawn MCQs kept their answer key",
            all(q["options"] and any(o["is_correct"] for o in q["options"]) for q in paper["questions"] if q["question_type"] == "mcq"),
        )

        # The draw must be random: a second draw gives a different set of ids.
        r2 = client.post("/api/v1/papers/generate", json=base_payload, headers=teacher)
        if r2.status_code == 201:
            second = r2.json()
            first_ids = sorted(q["question_id"] for q in paper["questions"])
            second_ids = sorted(q["question_id"] for q in second["questions"])
            check(
                "a second draw is not byte-identical to the first",
                first_ids != second_ids,
                (first_ids, second_ids),
            )
            check(
                "but still covers every chapter",
                {q["chapter"] for q in second["questions"]} == set(CHAPTERS),
            )
            # This paper only exists to prove randomness - drop it now so the
            # regenerate check below sees exactly one "PG guard" paper.
            rdel = client.delete(f"/api/v1/papers/{second['id']}", headers=teacher)
            check("throwaway draw deleted (200)", rdel.status_code == 200, (rdel.status_code, rdel.text[:200]))
        else:
            check("second draw (201)", False, (r2.status_code, r2.text[:300]))

        # ================= 6. the snapshot rule ========================
        print("\n=== 6. the snapshot rule ===")
        victim = paper["questions"][0]
        r = client.patch(
            f"/api/v1/questions/{victim['question_id']}",
            json={"question_text": "EDITED AFTER THE PAPER WAS MADE"},
            headers=admin,
        )
        check("bank question edited after generation", r.status_code == 200, (r.status_code, r.text[:300]))

        r = client.get(f"/api/v1/papers/{paper['id']}", headers=teacher)
        check("paper re-read (200)", r.status_code == 200, (r.status_code, r.text[:300]))
        if r.status_code == 200:
            after = r.json()
            check(
                "paper still shows the ORIGINAL text",
                after["questions"][0]["question_text"] == victim["question_text"],
                after["questions"][0]["question_text"],
            )
            check(
                "the edit did not leak into the paper",
                all(q["question_text"] != "EDITED AFTER THE PAPER WAS MADE" for q in after["questions"]),
            )

        # ================= 7. preview editing ==========================
        print("\n=== 7. preview editing ===")
        target = paper["questions"][-1]
        r = client.delete(
            f"/api/v1/papers/{paper['id']}/questions/{target['id']}",
            headers=teacher,
        )
        check("one question removed from the preview (200)", r.status_code == 200, (r.status_code, r.text[:300]))
        if r.status_code == 200:
            after = r.json()
            check("now 10 questions", len(after["questions"]) == 10, len(after["questions"]))
            check(
                "positions renumbered 1..10",
                [q["position"] for q in after["questions"]] == list(range(1, 11)),
                [q["position"] for q in after["questions"]],
            )

        # Replace: same chapter + type, but a different bank question.
        mcq_row = next(q for q in paper["questions"] if q["question_type"] == "mcq")
        r = client.post(
            f"/api/v1/papers/{paper['id']}/questions/{mcq_row['id']}/replace",
            headers=teacher,
        )
        check("question replaced (200)", r.status_code == 200, (r.status_code, r.text[:300]))
        if r.status_code == 200:
            after = r.json()
            replaced = next(q for q in after["questions"] if q["id"] == mcq_row["id"])
            check(
                "replacement kept the chapter and type",
                replaced["chapter"] == mcq_row["chapter"] and replaced["question_type"] == mcq_row["question_type"],
                (replaced["chapter"], replaced["question_type"]),
            )
            check(
                "replacement is a different question",
                replaced["question_id"] != mcq_row["question_id"],
                (replaced["question_id"], mcq_row["question_id"]),
            )
            check("count unchanged by a swap", len(after["questions"]) == 10, len(after["questions"]))

        # ================= 8. regenerate ==============================
        print("\n=== 8. regenerate ===")
        r = client.post(f"/api/v1/papers/{paper['id']}/regenerate", headers=teacher)
        check("regenerated (201)", r.status_code == 201, (r.status_code, r.text[:400]))
        if r.status_code == 201:
            fresh = r.json()
            created_paper_ids.append(fresh["id"])
            check("back to 11 questions", len(fresh["questions"]) == 11, len(fresh["questions"]))
            check(
                "original counts honoured again",
                fresh["mcq_count"] == 6 and fresh["short_count"] == 3 and fresh["long_count"] == 2,
                (fresh["mcq_count"], fresh["short_count"], fresh["long_count"]),
            )
            check(
                "regeneration replaces rather than duplicates",
                scalar("SELECT count(*) FROM papers WHERE title = :t", t="PG guard") == 1,
                scalar("SELECT count(*) FROM papers WHERE title = :t", t="PG guard"),
            )
            paper = fresh

        # ================= 9. bank deletion ===========================
        print("\n=== 9. bank deletion ===")
        doomed_id = paper["questions"][0]["question_id"]
        r = client.delete(f"/api/v1/questions/{doomed_id}", headers=admin)
        check("bank question deleted (200)", r.status_code == 200, (r.status_code, r.text[:300]))
        if doomed_id in created_question_ids:
            created_question_ids.remove(doomed_id)

        r = client.get(f"/api/v1/papers/{paper['id']}", headers=teacher)
        check("paper survives the deletion (200)", r.status_code == 200, (r.status_code, r.text[:300]))
        if r.status_code == 200:
            after = r.json()
            check(
                "its questions are still printed",
                len(after["questions"]) == 11,
                len(after["questions"]),
            )
            check(
                "the dead link is nulled, not broken",
                all(q["question_id"] is not None or q["question_text"] for q in after["questions"]),
            )

        # Deleting a question nobody may touch: teacher2 is not the author.
        r = client.delete(f"/api/v1/questions/{created_question_ids[0]}", headers=teacher2)
        check(
            "teacher2 cannot delete someone else's question (403)",
            r.status_code == 403,
            (r.status_code, r.text[:200]),
        )

        # ================= 10. permissions =============================
        print("\n=== 10. permissions ===")
        check(
            "Examiner holds 34 permissions",
            scalar(
                "SELECT count(*) FROM role_permissions rp "
                "JOIN roles r ON r.id = rp.role_id JOIN permissions p ON p.id = rp.permission_id "
                "WHERE r.name = 'Examiner'"
            )
            == 34,
        )
        check("Admin holds 296 permissions", scalar(
            "SELECT count(*) FROM role_permissions rp JOIN roles r ON r.id = rp.role_id WHERE r.name = 'Admin'"
        ) == 296)
        for codename in ("view_question", "create_question", "delete_question", "view_paper", "create_paper", "delete_paper"):
            check(
                f"Teacher has {codename}",
                scalar(
                    "SELECT count(*) FROM role_permissions rp "
                    "JOIN roles r ON r.id = rp.role_id JOIN permissions p ON p.id = rp.permission_id "
                    "WHERE r.name = 'Teacher' AND p.codename = :c",
                    c=codename,
                )
                == 1,
            )
        check(
            "Examiner has create_paper but NOT delete_paper",
            scalar(
                "SELECT count(*) FROM role_permissions rp "
                "JOIN roles r ON r.id = rp.role_id JOIN permissions p ON p.id = rp.permission_id "
                "WHERE r.name = 'Examiner' AND p.codename = 'create_paper'"
            )
            == 1
            and scalar(
                "SELECT count(*) FROM role_permissions rp "
                "JOIN roles r ON r.id = rp.role_id JOIN permissions p ON p.id = rp.permission_id "
                "WHERE r.name = 'Examiner' AND p.codename = 'delete_paper'"
            )
            == 0,
        )
        check(
            "Principal is read-only on the module",
            scalar(
                "SELECT count(*) FROM role_permissions rp "
                "JOIN roles r ON r.id = rp.role_id JOIN permissions p ON p.id = rp.permission_id "
                "WHERE r.name = 'Principal' AND p.codename = 'view_question'"
            )
            == 1
            and scalar(
                "SELECT count(*) FROM role_permissions rp "
                "JOIN roles r ON r.id = rp.role_id JOIN permissions p ON p.id = rp.permission_id "
                "WHERE r.name = 'Principal' AND p.codename = 'create_question'"
            )
            == 0,
        )
        check(
            "Student holds none of them",
            scalar(
                "SELECT count(*) FROM role_permissions rp "
                "JOIN roles r ON r.id = rp.role_id JOIN permissions p ON p.id = rp.permission_id "
                "WHERE r.name = 'Student' AND (p.codename LIKE '%question%' OR p.codename LIKE '%paper%')"
            )
            == 0,
        )

        # ================= 11. english / urdu medium ================
        print("\n=== 11. english / urdu medium ===")
        URDU_CHAPTER = "PG Urdu Chapter"
        check(
            "baseline has no urdu questions",
            scalar("SELECT count(*) FROM questions WHERE medium = 'urdu'") == 0,
            scalar("SELECT count(*) FROM questions WHERE medium = 'urdu'"),
        )

        r = client.get("/api/v1/school-settings/medium", headers=admin)
        check("school medium readable (200)", r.status_code == 200, (r.status_code, r.text[:200]))
        school_medium = r.json().get("medium") if r.status_code == 200 else "english"
        check("school default is english", school_medium == "english", school_medium)

        r = client.post(
            "/api/v1/questions/",
            json={**make_question(CHAPTERS[0], "short", 90), "medium": "klingon"},
            headers=admin,
        )
        check("unknown medium rejected (422)", r.status_code == 422, (r.status_code, r.text[:200]))

        r = client.post("/api/v1/questions/", json=make_question(CHAPTERS[0], "short", 89), headers=admin)
        check(
            "a question sent without a medium inherits the school's",
            r.status_code == 201 and r.json().get("medium") == school_medium,
            (r.status_code, r.json().get("medium") if r.status_code == 201 else r.text[:200]),
        )
        if r.status_code == 201:
            created_question_ids.append(r.json()["id"])

        # A parallel Urdu bank: same class + subject, its own chapter, so the
        # draw has something monolingual to pull from.
        for index in range(1, 3):
            r = client.post(
                "/api/v1/questions/",
                json={**make_question(URDU_CHAPTER, "mcq", index), "medium": "urdu"},
                headers=admin,
            )
            check(
                f"urdu mcq #{index} stored as urdu",
                r.status_code == 201 and r.json().get("medium") == "urdu",
                (r.status_code, r.json().get("medium") if r.status_code == 201 else r.text[:200]),
            )
            if r.status_code == 201:
                created_question_ids.append(r.json()["id"])
        r = client.post(
            "/api/v1/questions/",
            json={**make_question(URDU_CHAPTER, "short", 5), "medium": "urdu"},
            headers=admin,
        )
        check(
            "urdu short answer stored as urdu",
            r.status_code == 201 and r.json().get("medium") == "urdu",
            (r.status_code, r.text[:200]),
        )
        if r.status_code == 201:
            created_question_ids.append(r.json()["id"])

        # --- filtering -------------------------------------------------
        r = client.get("/api/v1/questions/", params={"medium": "urdu", "limit": 500}, headers=admin)
        urdu_rows = r.json() if r.status_code == 200 else []
        check("the urdu filter answers 200", r.status_code == 200, (r.status_code, r.text[:200]))
        check(
            "the urdu filter returns urdu rows only",
            all(q["medium"] == "urdu" for q in urdu_rows),
            [q["medium"] for q in urdu_rows],
        )
        check("exactly the 3 urdu questions are listed", len(urdu_rows) == 3, len(urdu_rows))
        check(
            "the english bank is not in the urdu list",
            all(q["chapter"] != CHAPTERS[0] for q in urdu_rows),
            [q["chapter"] for q in urdu_rows],
        )

        # --- availability ----------------------------------------------
        r = client.get(
            "/api/v1/questions/availability",
            params={"class_id": CLASS_ID, "subject_id": SUBJECT_ID, "medium": "urdu"},
            headers=teacher,
        )
        check("urdu availability (200)", r.status_code == 200, (r.status_code, r.text[:300]))
        if r.status_code == 200:
            body = r.json()
            by_chapter = {c["chapter"]: c for c in body["chapters"]}
            check("availability echoes the medium it counted", body.get("medium") == "urdu", body.get("medium"))
            check(
                "urdu availability shows the urdu bank only",
                set(by_chapter) == {URDU_CHAPTER},
                set(by_chapter),
            )
            if URDU_CHAPTER in by_chapter:
                c = by_chapter[URDU_CHAPTER]
                check(
                    "urdu counts are 2 mcq / 1 short / 0 long",
                    c["mcq"] == 2 and c["short"] == 1 and c["long"] == 0,
                    c,
                )

        r = client.get(
            "/api/v1/questions/availability",
            params={"class_id": CLASS_ID, "subject_id": SUBJECT_ID},
            headers=teacher,
        )
        if r.status_code == 200:
            default_chapters = {c["chapter"] for c in r.json()["chapters"]}
            check(
                "omitting the medium falls back to the school's (english)",
                CHAPTERS[0] in default_chapters and URDU_CHAPTER not in default_chapters,
                default_chapters,
            )

        # --- the draw stays monolingual --------------------------------
        urdu_payload = {
            "class_id": CLASS_ID,
            "subject_id": SUBJECT_ID,
            "title": "PG Urdu paper",
            "chapters": [URDU_CHAPTER],
            "mcq_count": 1,
            "short_count": 1,
            "long_count": 0,
            "medium": "urdu",
        }
        r = client.post("/api/v1/papers/generate", json=urdu_payload, headers=teacher)
        check("urdu paper generated (201)", r.status_code == 201, (r.status_code, r.text[:400]))
        urdu_paper = None
        if r.status_code == 201:
            urdu_paper = r.json()
            created_paper_ids.append(urdu_paper["id"])
            check("paper records its medium", urdu_paper.get("medium") == "urdu", urdu_paper.get("medium"))
            ids = [q["question_id"] for q in urdu_paper["questions"] if q["question_id"] is not None]
            joined = ",".join(str(int(i)) for i in ids)
            langs = scalar(f"SELECT string_agg(DISTINCT medium, ',') FROM questions WHERE id IN ({joined})")
            check("every drawn question is an urdu bank row", langs == "urdu", langs)

        r = client.post(
            "/api/v1/papers/generate",
            json={**urdu_payload, "mcq_count": 5, "short_count": 0},
            headers=teacher,
        )
        check(
            "urdu shortfall refused with the exact numbers (400)",
            r.status_code == 400 and "Insufficient" in (r.json().get("detail") or ""),
            (r.status_code, r.json().get("detail") if r.status_code == 400 else r.text[:300]),
        )

        r = client.post(
            "/api/v1/papers/generate",
            json={**urdu_payload, "medium": "english", "short_count": 0},
            headers=teacher,
        )
        check(
            "an english paper refuses an urdu-only chapter (400)",
            r.status_code == 400 and "english" in (r.json().get("detail") or "").lower(),
            (r.status_code, r.json().get("detail") if r.status_code == 400 else r.text[:300]),
        )

        if urdu_paper is not None:
            r = client.post(f"/api/v1/papers/{urdu_paper['id']}/regenerate", headers=teacher)
            check("urdu paper re-drawn (201)", r.status_code == 201, (r.status_code, r.text[:400]))
            if r.status_code == 201:
                fresh = r.json()
                created_paper_ids.append(fresh["id"])
                check(
                    "a re-draw stays in the same medium",
                    fresh.get("medium") == "urdu",
                    fresh.get("medium"),
                )
                urdu_paper = fresh

            # Swap guard: the only other short answer in this chapter is
            # English, so an Urdu paper must refuse rather than take it.
            short_row = next((q for q in urdu_paper["questions"] if q["question_type"] == "short"), None)
            if short_row is not None:
                r = client.post(
                    f"/api/v1/papers/{urdu_paper['id']}/questions/{short_row['id']}/replace",
                    headers=teacher,
                )
                check(
                    "swap never crosses to the other medium (400)",
                    r.status_code == 400,
                    (r.status_code, r.text[:300]),
                )

        r = client.get("/api/v1/papers/", params={"medium": "urdu"}, headers=teacher)
        urdu_papers = r.json() if r.status_code == 200 else []
        check(
            "paper list filters by medium",
            r.status_code == 200
            and len(urdu_papers) >= 1
            and all(p["medium"] == "urdu" for p in urdu_papers),
            (r.status_code, [(p["title"], p["medium"]) for p in urdu_papers]),
        )

        # --- the school default ----------------------------------------
        r = client.patch("/api/v1/school-settings/medium", json={"medium": "urdu"}, headers=admin)
        check("school switched to urdu medium (200)", r.status_code == 200, (r.status_code, r.text[:300]))
        r = client.post("/api/v1/questions/", json=make_question(CHAPTERS[0], "short", 88), headers=admin)
        check(
            "new questions now default to urdu",
            r.status_code == 201 and r.json().get("medium") == "urdu",
            (r.status_code, r.json().get("medium") if r.status_code == 201 else r.text[:200]),
        )
        if r.status_code == 201:
            created_question_ids.append(r.json()["id"])
        r = client.patch("/api/v1/school-settings/medium", json={"medium": "english"}, headers=admin)
        check("school default restored (200)", r.status_code == 200, (r.status_code, r.text[:300]))

        print("\nno checks failed before cleanup" if not FAILED else f"\nFAILURES BEFORE CLEANUP: {FAILED}")

    finally:
        # ===================== cleanup =================================
        print("\n=== cleanup ===")
        # Safety net: whatever happened above, the campus default must not
        # leak into the next run (every other test assumes english).
        execute("UPDATE schools SET medium = 'english' WHERE medium <> 'english'")
        execute("DELETE FROM papers")
        execute("DELETE FROM questions WHERE chapter LIKE 'PG %'")
        for table in ("questions", "question_options", "papers", "paper_questions"):
            got = int(scalar(f"SELECT count(*) FROM {table}"))
            check(f"{table} back to baseline ({baseline[table]})", got == baseline[table], got)
        check(
            "no PG questions left",
            scalar("SELECT count(*) FROM questions WHERE chapter LIKE 'PG %'") == 0,
        )
        check(
            "permissions still 298 after cleanup",
            scalar("SELECT count(*) FROM permissions") == 298,
            scalar("SELECT count(*) FROM permissions"),
        )

    print("\n" + ("ALL CHECKS PASSED" if not FAILED else f"{len(FAILED)} FAILED: {FAILED}"))
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()
