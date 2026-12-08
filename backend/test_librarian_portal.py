"""End-to-end test for the Librarian Portal.

Covers: librarian1/admin login + the Librarian role's exact permission set
(and what it must NOT reach) -> dashboard KPIs compared against the database
-> book categories (CRUD, case-insensitive duplicate 409, delete guards) ->
books (CRUD, search/filter, copy inventory and the shelf-count guard) ->
issuing (student AND staff loans, no-copies 409, duplicate-loan 409,
one-borrower-only 400, 404s, due-date validation) -> returns (overdue list,
the automatic 10/day fine, double-return and reschedule guards) -> fines
(create/patch, status validation, no delete) -> borrowing history ->
dashboard re-check -> communication reads with writes refused -> boundaries
(money, users, roles, settings, promotions, exams all 403) -> tenant probes
for school 3 in all four library tables. Everything created is removed in
cleanup so the suite can be re-run.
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
TODAY_ISO = TODAY.isoformat()
DEFAULT_DUE_ISO = (TODAY + timedelta(days=14)).isoformat()
# A loan that went out 20 days ago and was due 6 days ago: it shows on the
# overdue list with 6 days overdue, and its late return fine is 6 x 10 = 60.
BACKDATED_ISSUE_ISO = (TODAY - timedelta(days=20)).isoformat()
BACKDATED_DUE_ISO = (TODAY - timedelta(days=6)).isoformat()

# Tables this suite writes. Captured as id floors at start, deleted above
# them in cleanup - baseline rows (left behind by other suites) stay intact.
FLOOR_TABLES = (
    "book_categories",
    "books",
    "book_issues",
    "book_fines",
)

# Every fixture this suite creates, by exact name (prune after a crashed run).
BOOK_TITLES = ("LIB Test Atlas", "LIB Test Primer", "LIB Staff Reader", "LIB Lone Book")
CATEGORY_NAMES = ("LIB Test Fiction", "LIB Test Science", "LIB Empty Shelf")

results: list[tuple[str, bool, object]] = []
floors: dict[str, int] = {}

# Ids created by this run.
created: dict[str, int] = {}


def check(name: str, cond: bool, detail: object = "") -> None:
    results.append((name, bool(cond), detail))
    shown = str(detail)[:300]
    print(("PASS" if cond else "FAIL"), "-", name, ("| " + shown) if shown else "")


def login(username: str, password: str) -> dict:
    r = client.post(f"{BASE}/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, f"login {username} failed: {r.status_code} {r.text}"
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


librarian = login("librarian1", "librarian123")
admin = login("admin", "admin123")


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


def expected_library_kpis() -> dict:
    """The dashboard's KPIs, computed straight from the database."""

    def n(sql: str) -> int:
        return int(db_scalar(sql) or 0)

    overdue_where = f"return_date IS NULL AND due_date < '{TODAY_ISO}'"
    return {
        "books": n("SELECT count(*) FROM books WHERE school_id = 1"),
        "categories": n("SELECT count(*) FROM book_categories WHERE school_id = 1"),
        "copies_total": n("SELECT COALESCE(sum(copies_total), 0) FROM books WHERE school_id = 1"),
        "copies_available": n("SELECT COALESCE(sum(copies_available), 0) FROM books WHERE school_id = 1"),
        "issued_now": n("SELECT count(*) FROM book_issues WHERE school_id = 1 AND return_date IS NULL"),
        "overdue": n(f"SELECT count(*) FROM book_issues WHERE school_id = 1 AND {overdue_where}"),
        "returned_total": n("SELECT count(*) FROM book_issues WHERE school_id = 1 AND return_date IS NOT NULL"),
        "fines_pending": n("SELECT count(*) FROM book_fines WHERE school_id = 1 AND status = 'pending'"),
    }


def _prune_fixtures() -> None:
    """Start-of-suite sweep: remove rows a previous crashed run may have left.

    Name-based and scoped to this suite's fixtures (and the school-3 probe
    student) so any real library data a human added is left alone.
    """
    titles = ", ".join(f"'{t}'" for t in BOOK_TITLES + ("BFHS Probe Book",))
    names = ", ".join(f"'{n}'" for n in CATEGORY_NAMES + ("BFHS Probe Category",))
    db_exec(
        "DELETE FROM book_fines WHERE issue_id IN "
        f"(SELECT id FROM book_issues WHERE book_id IN (SELECT id FROM books WHERE title IN ({titles})))"
    )
    db_exec(f"DELETE FROM book_issues WHERE book_id IN (SELECT id FROM books WHERE title IN ({titles}))")
    db_exec(f"DELETE FROM books WHERE title IN ({titles})")
    db_exec(f"DELETE FROM book_categories WHERE name IN ({names})")
    db_exec("DELETE FROM students WHERE student_id = 'BFHS-PROBE-1'")


def _capture_floors() -> None:
    for table in FLOOR_TABLES:
        floors[table] = int(db_scalar(f"SELECT COALESCE(max(id), 0) FROM {table}") or 0)


def _cleanup_once() -> None:
    """Delete every row this suite created (children first)."""
    f = floors

    def above(table: str) -> str:
        return f" WHERE id > {f.get(table, 10**9)}"

    # The school-3 probe rows used for the tenant checks.
    db_exec("DELETE FROM book_fines WHERE school_id = 3")
    db_exec("DELETE FROM book_issues WHERE school_id = 3")
    db_exec("DELETE FROM books WHERE school_id = 3")
    db_exec("DELETE FROM book_categories WHERE school_id = 3")
    db_exec("DELETE FROM students WHERE student_id = 'BFHS-PROBE-1'")

    for sql in (
        "DELETE FROM book_fines" + above("book_fines"),
        "DELETE FROM book_issues" + above("book_issues"),
        "DELETE FROM books" + above("books"),
        "DELETE FROM book_categories" + above("book_categories"),
    ):
        db_exec(sql)


def cleanup() -> None:
    try:
        _cleanup_once()
    except Exception as exc:  # noqa: BLE001 - cleanup must not mask a failure
        print("cleanup error:", exc)


# ---------------------------------- main ----------------------------------- #


def main() -> None:
    _prune_fixtures()
    cleanup()
    _capture_floors()

    # Baseline this suite depends on (real school data, captured by floors).
    for name, expected in (
        ("students", 25),
        ("users", 66),
        ("permissions", 298),
        ("roles", 11),
    ):
        actual = db_scalar(f"SELECT count(*) FROM {name}")
        check(f"baseline {name}", actual == expected, (actual, expected))

    try:
        _run()
    finally:
        failed = [name for name, ok, _ in results if not ok]
        cleanup()
        for table in FLOOR_TABLES:
            actual = int(db_scalar(f"SELECT COALESCE(max(id), 0) FROM {table}") or 0)
            check(
                f"{table} back to its floor",
                actual == floors.get(table, actual),
                (actual, floors.get(table)),
            )
        check(
            "no BFHS probe rows left behind",
            db_scalar(
                "SELECT (SELECT count(*) FROM book_categories WHERE name = 'BFHS Probe Category')"
                " + (SELECT count(*) FROM books WHERE title = 'BFHS Probe Book')"
                " + (SELECT count(*) FROM book_issues WHERE school_id = 3)"
                " + (SELECT count(*) FROM book_fines WHERE school_id = 3)"
                " + (SELECT count(*) FROM students WHERE student_id = 'BFHS-PROBE-1')"
            )
            == 0,
        )
        check(
            "librarian1 still exists and is active",
            db_scalar("SELECT is_active FROM users WHERE username = 'librarian1'") is True,
        )
        check(
            "the Librarian role keeps its 20 permissions",
            db_scalar(
                "SELECT count(*) FROM role_permissions rp "
                "JOIN roles r ON r.id = rp.role_id JOIN permissions p ON p.id = rp.permission_id "
                "WHERE r.name = 'Librarian'"
            )
            == 20,
        )
        check(
            "298 permissions in total (276 + 14 library + 8 paper-generator ones)",
            db_scalar("SELECT count(*) FROM permissions") == 298,
            db_scalar("SELECT count(*) FROM permissions"),
        )
        check("users untouched", db_scalar("SELECT count(*) FROM users") == 66)
        check("roles untouched", db_scalar("SELECT count(*) FROM roles") == 11)
        check("students untouched", db_scalar("SELECT count(*) FROM students") == 25)
        check(
            "fee_invoices untouched (the library never issues invoices)",
            db_scalar("SELECT count(*) FROM fee_invoices") == 153,
            db_scalar("SELECT count(*) FROM fee_invoices"),
        )
        check(
            "student_fee_assignments back to baseline",
            db_scalar("SELECT count(*) FROM student_fee_assignments") == 120,
            db_scalar("SELECT count(*) FROM student_fee_assignments"),
        )
        check("fee_heads back to baseline", db_scalar("SELECT count(*) FROM fee_heads") == 6)
        check("no checks failed before cleanup", failed == [], failed)

    print(f"\n{len(results) - len([1 for _, ok, _ in results if not ok])}/{len(results)} checks passed")
    failed = [name for name, ok, _ in results if not ok]
    assert not failed, f"failed checks: {failed}"
    print("ALL LIBRARIAN PORTAL TESTS PASSED")


def _run() -> None:
    # ===================== 1. role, login, permissions =================== #
    print("\n=== 1. Role, login and permissions ===")
    r = client.get(f"{BASE}/auth/me", headers=librarian)
    check("librarian1 reads /auth/me", r.status_code == 200, r.status_code)
    me = r.json()
    check("role is Librarian", (me.get("role") or {}).get("name") == "Librarian", me.get("role"))
    check("role id is 11", (me.get("role") or {}).get("id") == 11, (me.get("role") or {}).get("id"))
    check("school is Green Valley", me.get("school_id") == 1, me.get("school_id"))
    check("account is active", me.get("is_active") is True)

    perms = {p["codename"] for p in (me.get("role") or {}).get("permissions", [])}
    context = {
        "view_student",
        "view_teacher",
        "view_dashboard",
        "view_notification",
        "view_notice",
        "view_announcement",
    }
    expected = {
        # the catalog itself
        "view_book",
        "create_book",
        "update_book",
        "delete_book",
        # the categories the catalog files under
        "view_bookcategory",
        "create_bookcategory",
        "update_bookcategory",
        "delete_bookcategory",
        # lending: issue, take back, reschedule, read the history
        "view_bookissue",
        "create_bookissue",
        "update_bookissue",
        # fines: what a late or damaged return costs (settled, never deleted)
        "view_bookfine",
        "create_bookfine",
        "update_bookfine",
        # context: who is borrowing and the boards they read
        *context,
    }
    check("holds exactly the 20 portal permissions", perms == expected, sorted(perms ^ expected))

    forbidden = {
        "approve_admission",
        "create_student",
        "update_student",
        "create_parent",
        "view_feeinvoice",
        "create_feepayment",
        "view_finance",
        "view_employeesalary",
        "create_user",
        "update_user",
        "view_role",
        "update_school",
        "manage_promotion",
        "create_exam",
        "publish_exam",
        "create_notice",
        "update_notice",
        "delete_notice",
        "create_grade",
    }
    check("holds none of the forbidden permissions", not (perms & forbidden), sorted(perms & forbidden))

    r = client.post(f"{BASE}/auth/login", json={"username": "librarian1", "password": "wrong"})
    check("wrong password refused", r.status_code in (400, 401), r.status_code)

    db_exec("UPDATE users SET is_active = FALSE WHERE username = 'librarian1'")
    try:
        r = client.post(f"{BASE}/auth/login", json={"username": "librarian1", "password": "librarian123"})
        check("deactivated login refused with 403", r.status_code == 403, (r.status_code, r.text[:80]))
    finally:
        db_exec("UPDATE users SET is_active = TRUE WHERE username = 'librarian1'")

    # The Admin inherits the library; the Principal does not.
    r = client.get(f"{BASE}/auth/me", headers=admin)
    admin_perms = {p["codename"] for p in r.json()["role"]["permissions"]}
    check("Admin also holds the portal permissions", expected <= admin_perms, sorted(expected - admin_perms))
    r = client.get(f"{BASE}/auth/me", headers=login("principal1", "principal123"))
    principal_perms = {p["codename"] for p in r.json()["role"]["permissions"]}
    library_writes = expected - context
    check(
        "Principal gets none of the library permissions",
        not (library_writes & principal_perms),
        sorted(library_writes & principal_perms),
    )

    # ============================ 2. dashboard =========================== #
    print("\n=== 2. Dashboard ===")
    r = client.get(f"{BASE}/library/dashboard", headers=librarian)
    check("dashboard responds", r.status_code == 200, r.status_code)
    dash = r.json()
    k = dash["kpis"]
    check(
        "eight KPI keys",
        set(k)
        == {
            "books",
            "categories",
            "copies_total",
            "copies_available",
            "issued_now",
            "overdue",
            "returned_total",
            "fines_pending",
        },
        sorted(k),
    )
    expected_kpis = expected_library_kpis()
    check("KPIs match the database", k == expected_kpis, (k, expected_kpis))
    check("no library rows yet (baseline)", all(v == 0 for v in k.values()), k)
    check("no pending fines yet", dash["fines_pending_amount"] == 0.0, dash["fines_pending_amount"])
    check("no overdue list yet", dash["overdue"] == [])
    check("no recent issues yet", dash["recent_issues"] == [])
    check(
        "six quick actions",
        dash["quick_actions"]
        == [
            {"label": "Add book", "href": "/library"},
            {"label": "New category", "href": "/library"},
            {"label": "Issue a book", "href": "/library/issue"},
            {"label": "Take a return", "href": "/library/issue"},
            {"label": "Overdue list", "href": "/library/overdue"},
            {"label": "Fines", "href": "/library/fines"},
        ],
        dash["quick_actions"],
    )

    # ========================== 3. categories ============================ #
    print("\n=== 3. Book categories ===")
    r = client.post(f"{BASE}/library/categories", headers=librarian, json={"name": "LIB Test Fiction"})
    check("category created", r.status_code == 201, (r.status_code, r.text[:160]))
    created["cat"] = r.json()["id"]
    check("category carries school 1", r.json()["school_id"] == 1, r.json()["school_id"])
    check("category starts with no books", r.json()["books_count"] == 0, r.json()["books_count"])

    r = client.post(f"{BASE}/library/categories", headers=librarian, json={"name": "lib test fiction"})
    check(
        "duplicate name refused (case-insensitive)",
        r.status_code == 409 and r.json()["detail"] == "Category 'lib test fiction' already exists",
        (r.status_code, r.text[:120]),
    )

    r = client.post(f"{BASE}/library/categories", headers=librarian, json={"name": "LIB Test Science"})
    check("second category created", r.status_code == 201, r.status_code)
    created["cat2"] = r.json()["id"]

    r = client.get(f"{BASE}/library/categories", headers=librarian)
    names = [row["name"] for row in r.json()]
    check(
        "categories listed alphabetically",
        r.status_code == 200 and names == ["LIB Test Fiction", "LIB Test Science"],
        names,
    )

    r = client.patch(
        f"{BASE}/library/categories/{created['cat']}",
        headers=librarian,
        json={"description": "novels and stories"},
    )
    check(
        "category description edited",
        r.status_code == 200 and r.json()["description"] == "novels and stories",
        r.text[:140],
    )

    r = client.post(f"{BASE}/library/categories", headers=librarian, json={"name": "LIB Empty Shelf"})
    check("empty category created", r.status_code == 201, r.status_code)
    created["empty"] = r.json()["id"]
    r = client.patch(
        f"{BASE}/library/categories/{created['empty']}",
        headers=librarian,
        json={"name": "LIB Test Fiction"},
    )
    check(
        "rename into an existing name refused",
        r.status_code == 409 and r.json()["detail"] == "Category 'LIB Test Fiction' already exists",
        (r.status_code, r.text[:120]),
    )

    r = client.delete(f"{BASE}/library/categories/{created['empty']}", headers=librarian)
    check("empty category deletable", r.status_code == 200 and r.json()["message"] == "Category deleted", r.text[:120])

    r = client.patch(f"{BASE}/library/categories/999999", headers=librarian, json={"name": "x"})
    check(
        "unknown category is 404",
        r.status_code == 404 and r.json()["detail"] == "Book category not found",
        (r.status_code, r.text[:100]),
    )
    r = client.delete(f"{BASE}/library/categories/999999", headers=librarian)
    check(
        "deleting an unknown category is 404",
        r.status_code == 404 and r.json()["detail"] == "Book category not found",
        (r.status_code, r.text[:100]),
    )

    # ============================ 4. books =============================== #
    print("\n=== 4. Books and copy inventory ===")
    r = client.post(
        f"{BASE}/library/books",
        headers=librarian,
        json={
            "title": "LIB Test Atlas",
            "author": "T. Author",
            "isbn": "978-0-LIB-ATLAS",
            "category_id": created["cat"],
            "copies_total": 2,
            "shelf_location": "A-1",
        },
    )
    check("book created", r.status_code == 201, (r.status_code, r.text[:160]))
    created["atlas"] = r.json()["id"]
    check("every copy starts on the shelf", r.json()["copies_available"] == 2, r.json()["copies_available"])
    check("nothing out yet", r.json()["copies_out"] == 0, r.json()["copies_out"])
    check("category name denormalized", r.json()["category_name"] == "LIB Test Fiction", r.json()["category_name"])
    check("book carries school 1", r.json()["school_id"] == 1, r.json()["school_id"])

    r = client.post(
        f"{BASE}/library/books",
        headers=librarian,
        json={"title": "LIB Test Primer", "author": "P. Writer", "category_id": created["cat"], "copies_total": 1},
    )
    check("single-copy book created", r.status_code == 201, r.status_code)
    created["primer"] = r.json()["id"]

    r = client.post(
        f"{BASE}/library/books",
        headers=librarian,
        json={"title": "LIB Staff Reader", "category_id": created["cat2"], "copies_total": 1},
    )
    check("staff reading copy created", r.status_code == 201, r.status_code)
    created["staff_book"] = r.json()["id"]

    r = client.post(
        f"{BASE}/library/books",
        headers=librarian,
        json={"title": "LIB Lone Book", "copies_total": 1},
    )
    check("category-less book created", r.status_code == 201, r.status_code)
    created["lone"] = r.json()["id"]

    r = client.get(f"{BASE}/library/books", headers=librarian)
    check("four books listed", r.status_code == 200 and len(r.json()) == 4, r.status_code)

    r = client.get(f"{BASE}/library/books", headers=librarian, params={"q": "atlas"})
    check(
        "search by title",
        r.status_code == 200 and [row["title"] for row in r.json()] == ["LIB Test Atlas"],
        [row["title"] for row in r.json()],
    )
    r = client.get(f"{BASE}/library/books", headers=librarian, params={"q": "978-0-LIB-ATLAS"})
    check("search by isbn", r.status_code == 200 and len(r.json()) == 1, len(r.json()))
    r = client.get(f"{BASE}/library/books", headers=librarian, params={"category_id": created["cat"]})
    check(
        "filter by category",
        r.status_code == 200 and {row["title"] for row in r.json()} == {"LIB Test Atlas", "LIB Test Primer"},
        [row["title"] for row in r.json()],
    )
    r = client.get(f"{BASE}/library/books", headers=librarian, params={"available": "true"})
    check("everything free so far", r.status_code == 200 and len(r.json()) == 4, len(r.json()))

    r = client.patch(
        f"{BASE}/library/books/{created['atlas']}",
        headers=librarian,
        json={"title": "LIB Test Atlas", "shelf_location": "A-4"},
    )
    check(
        "book edited",
        r.status_code == 200 and r.json()["shelf_location"] == "A-4",
        r.text[:140],
    )

    r = client.patch(
        f"{BASE}/library/books/{created['atlas']}",
        headers=librarian,
        json={"copies_total": 3},
    )
    check(
        "shelf count raised (available follows)",
        r.status_code == 200 and r.json()["copies_total"] == 3 and r.json()["copies_available"] == 3,
        (r.json().get("copies_total"), r.json().get("copies_available")),
    )
    r = client.patch(
        f"{BASE}/library/books/{created['atlas']}",
        headers=librarian,
        json={"copies_total": 2},
    )
    check(
        "shelf count lowered back (available follows)",
        r.status_code == 200 and r.json()["copies_total"] == 2 and r.json()["copies_available"] == 2,
        (r.json().get("copies_total"), r.json().get("copies_available")),
    )

    r = client.post(
        f"{BASE}/library/books",
        headers=librarian,
        json={"title": "Ghost", "category_id": 999999},
    )
    check(
        "unknown category refused on create",
        r.status_code == 404 and r.json()["detail"] == "Book category not found",
        (r.status_code, r.text[:100]),
    )

    r = client.get(f"{BASE}/library/categories", headers=librarian)
    counts = {row["name"]: row["books_count"] for row in r.json()}
    check(
        "categories count their books",
        counts == {"LIB Test Fiction": 2, "LIB Test Science": 1},
        counts,
    )
    r = client.delete(f"{BASE}/library/categories/{created['cat']}", headers=librarian)
    check(
        "category with books cannot be deleted",
        r.status_code == 409
        and r.json()["detail"] == "Cannot delete: books are filed under this category. Move them first.",
        (r.status_code, r.text[:140]),
    )

    r = client.delete(f"{BASE}/library/books/{created['lone']}", headers=librarian)
    check(
        "book without history deletable",
        r.status_code == 200 and r.json()["message"] == "Book deleted",
        r.text[:120],
    )
    r = client.delete(f"{BASE}/library/books/999999", headers=librarian)
    check(
        "deleting an unknown book is 404",
        r.status_code == 404 and r.json()["detail"] == "Book not found",
        (r.status_code, r.text[:100]),
    )
    r = client.patch(f"{BASE}/library/books/999999", headers=librarian, json={"title": "x"})
    check(
        "editing an unknown book is 404",
        r.status_code == 404 and r.json()["detail"] == "Book not found",
        (r.status_code, r.text[:100]),
    )

    # =========================== 5. issues =============================== #
    print("\n=== 5. Issuing books ===")
    r = client.post(
        f"{BASE}/library/issues",
        headers=librarian,
        json={"book_id": created["atlas"], "student_id": 1},
    )
    check("student loan created", r.status_code == 201, (r.status_code, r.text[:160]))
    created["issue_atlas_s1"] = r.json()["id"]
    check("loan is out", r.json()["status"] == "issued", r.json()["status"])
    check("borrower resolved", r.json()["borrower_name"] == "Ali Ahmed", r.json()["borrower_name"])
    check("student number carried", r.json()["student_no"] == "2025-6A-1001", r.json()["student_no"])
    check("default due date is +14 days", r.json()["due_date"] == DEFAULT_DUE_ISO, r.json()["due_date"])
    check("recorded by the librarian", r.json()["issued_by_name"] == "Laura Librarian", r.json()["issued_by_name"])
    check("fresh loan is not overdue", r.json()["days_overdue"] == 0, r.json()["days_overdue"])

    r = client.get(f"{BASE}/library/books", headers=librarian, params={"q": "atlas"})
    check("one copy out", r.json()[0]["copies_available"] == 1 and r.json()[0]["copies_out"] == 1, r.json()[0])

    r = client.post(
        f"{BASE}/library/issues",
        headers=librarian,
        json={"book_id": created["atlas"], "student_id": 1},
    )
    check(
        "same borrower cannot hold it twice",
        r.status_code == 409 and r.json()["detail"] == "This borrower already has this book on loan",
        (r.status_code, r.text[:140]),
    )

    r = client.post(
        f"{BASE}/library/issues",
        headers=librarian,
        json={"book_id": created["atlas"], "student_id": 2},
    )
    check("second student gets the other copy", r.status_code == 201, (r.status_code, r.text[:160]))
    created["issue_atlas_s2"] = r.json()["id"]

    r = client.post(
        f"{BASE}/library/issues",
        headers=librarian,
        json={"book_id": created["atlas"], "teacher_id": 1},
    )
    check(
        "no copies left refused",
        r.status_code == 409 and r.json()["detail"] == "No copies available: all 2 of 'LIB Test Atlas' are on loan",
        (r.status_code, r.text[:160]),
    )

    r = client.post(
        f"{BASE}/library/issues",
        headers=librarian,
        json={
            "book_id": created["primer"],
            "student_id": 3,
            "issue_date": BACKDATED_ISSUE_ISO,
            "due_date": BACKDATED_DUE_ISO,
        },
    )
    check("backdated loan created", r.status_code == 201, (r.status_code, r.text[:160]))
    created["issue_primer"] = r.json()["id"]

    r = client.post(
        f"{BASE}/library/issues",
        headers=librarian,
        json={"book_id": created["primer"], "teacher_id": 1},
    )
    check(
        "single-copy book refuses a second loan",
        r.status_code == 409 and r.json()["detail"] == "No copies available: all 1 of 'LIB Test Primer' are on loan",
        (r.status_code, r.text[:160]),
    )

    r = client.post(
        f"{BASE}/library/issues",
        headers=librarian,
        json={"book_id": created["staff_book"], "teacher_id": 1},
    )
    check("staff loan created", r.status_code == 201, (r.status_code, r.text[:160]))
    created["issue_staff"] = r.json()["id"]
    check("staff borrower resolved", r.json()["teacher_name"] == "Ahmed Hassan", r.json()["teacher_name"])
    check("staff loan is out", r.json()["status"] == "issued", r.json()["status"])

    r = client.post(
        f"{BASE}/library/issues",
        headers=librarian,
        json={"book_id": created["atlas"], "student_id": 1, "teacher_id": 1},
    )
    check(
        "two borrowers refused",
        r.status_code == 400 and r.json()["detail"] == "Choose exactly one borrower: a student or a staff member",
        (r.status_code, r.text[:140]),
    )
    r = client.post(f"{BASE}/library/issues", headers=librarian, json={"book_id": created["atlas"]})
    check(
        "no borrower refused",
        r.status_code == 400 and r.json()["detail"] == "Choose exactly one borrower: a student or a staff member",
        (r.status_code, r.text[:140]),
    )

    r = client.post(
        f"{BASE}/library/issues",
        headers=librarian,
        json={"book_id": created["atlas"], "student_id": 1, "due_date": BACKDATED_DUE_ISO},
    )
    check(
        "due date before issue date refused",
        r.status_code == 400 and r.json()["detail"] == "due_date must be on or after issue_date",
        (r.status_code, r.text[:140]),
    )

    r = client.post(f"{BASE}/library/issues", headers=librarian, json={"book_id": 999999, "student_id": 1})
    check(
        "unknown book is 404",
        r.status_code == 404 and r.json()["detail"] == "Book not found",
        (r.status_code, r.text[:100]),
    )
    r = client.post(
        f"{BASE}/library/issues", headers=librarian, json={"book_id": created["atlas"], "student_id": 999999}
    )
    check(
        "unknown student is 404",
        r.status_code == 404 and r.json()["detail"] == "Student not found",
        (r.status_code, r.text[:100]),
    )
    r = client.post(
        f"{BASE}/library/issues", headers=librarian, json={"book_id": created["atlas"], "teacher_id": 999999}
    )
    check(
        "unknown staff member is 404",
        r.status_code == 404 and r.json()["detail"] == "Staff member not found",
        (r.status_code, r.text[:100]),
    )
    r = client.patch(f"{BASE}/library/issues/999999", headers=librarian, json={"notes": "x"})
    check(
        "editing an unknown loan is 404",
        r.status_code == 404 and r.json()["detail"] == "Loan record not found",
        (r.status_code, r.text[:100]),
    )

    # ---- filters over the four open loans ----
    r = client.get(f"{BASE}/library/issues", headers=librarian, params={"status": "issued"})
    check("status=issued lists the four open loans", r.status_code == 200 and len(r.json()) == 4, len(r.json()))
    r = client.get(f"{BASE}/library/issues", headers=librarian, params={"status": "returned"})
    check("status=returned lists nothing yet", r.status_code == 200 and r.json() == [], r.text[:80])
    r = client.get(f"{BASE}/library/issues", headers=librarian, params={"status": "weird"})
    check(
        "bad status filter refused",
        r.status_code == 400 and r.json()["detail"] == "status must be one of issued, returned, overdue",
        (r.status_code, r.text[:120]),
    )
    r = client.get(f"{BASE}/library/issues", headers=librarian, params={"overdue": "true"})
    check(
        "overdue filter finds the backdated loan",
        r.status_code == 200 and [row["id"] for row in r.json()] == [created["issue_primer"]],
        [(row["book_title"], row["days_overdue"]) for row in r.json()],
    )
    r = client.get(f"{BASE}/library/issues", headers=librarian, params={"student_id": 1})
    check("filter by student", r.status_code == 200 and len(r.json()) == 1, len(r.json()))
    r = client.get(f"{BASE}/library/issues", headers=librarian, params={"teacher_id": 1})
    check("filter by staff", r.status_code == 200 and len(r.json()) == 1, len(r.json()))
    r = client.get(f"{BASE}/library/issues", headers=librarian, params={"book_id": created["atlas"]})
    check("filter by book", r.status_code == 200 and len(r.json()) == 2, len(r.json()))

    # ---- inventory guards while copies are out ----
    r = client.patch(
        f"{BASE}/library/books/{created['atlas']}",
        headers=librarian,
        json={"copies_total": 1},
    )
    check(
        "shelf count cannot drop below the copies out",
        r.status_code == 409 and r.json()["detail"] == "Cannot lower the shelf count: 2 copies are on loan",
        (r.status_code, r.text[:160]),
    )
    r = client.patch(
        f"{BASE}/library/books/{created['atlas']}",
        headers=librarian,
        json={"copies_total": 3},
    )
    check(
        "raising the shelf count frees a copy",
        r.status_code == 200 and r.json()["copies_available"] == 1,
        (r.json().get("copies_total"), r.json().get("copies_available")),
    )
    r = client.patch(
        f"{BASE}/library/books/{created['atlas']}",
        headers=librarian,
        json={"copies_total": 2},
    )
    check(
        "lowering it back takes the free copy off",
        r.status_code == 200 and r.json()["copies_available"] == 0,
        (r.json().get("copies_total"), r.json().get("copies_available")),
    )

    r = client.delete(f"{BASE}/library/books/{created['atlas']}", headers=librarian)
    check(
        "book with borrowing history cannot be deleted",
        r.status_code == 409 and r.json()["detail"] == "Cannot delete: this book has borrowing history.",
        (r.status_code, r.text[:140]),
    )

    # ==================== 6. returns, overdue, fines ===================== #
    print("\n=== 6. Returns, overdue list and the automatic fine ===")
    r = client.get(f"{BASE}/library/overdue", headers=librarian)
    check("overdue list has the backdated loan", r.status_code == 200 and len(r.json()) == 1, r.status_code)
    row = r.json()[0]
    check("worst offender listed first", row["id"] == created["issue_primer"], row["id"])
    check("days overdue counted", row["days_overdue"] == 6, row["days_overdue"])
    check("overdue loan shows its book", row["book_title"] == "LIB Test Primer", row["book_title"])
    check("overdue loan still out", row["status"] == "issued", row["status"])

    r = client.get(f"{BASE}/library/dashboard", headers=librarian)
    k = r.json()["kpis"]
    check(
        "dashboard sees four out, one late",
        k["issued_now"] == 4 and k["overdue"] == 1 and k["copies_available"] == 0,
        k,
    )

    r = client.patch(
        f"{BASE}/library/issues/{created['issue_primer']}",
        headers=librarian,
        json={"return_date": TODAY_ISO},
    )
    check("late return taken", r.status_code == 200 and r.json()["status"] == "returned", r.text[:160])
    check("returned loan is no longer overdue", r.json()["days_overdue"] == 0, r.json()["days_overdue"])

    r = client.get(f"{BASE}/library/books", headers=librarian, params={"q": "primer"})
    check("returned copy counted again", r.json()[0]["copies_available"] == 1, r.json()[0])

    r = client.get(f"{BASE}/library/fines", headers=librarian)
    fines = r.json()
    check("the overdue fine raised itself", len(fines) == 1, [(f["amount"], f["reason"]) for f in fines])
    fine = fines[0]
    created["auto_fine"] = fine["id"]
    check("fine is 6 days x 10", fine["amount"] == 60.0, fine["amount"])
    check("fine says why", fine["reason"] == "Overdue: 6 day(s) late", fine["reason"])
    check("fine starts pending", fine["status"] == "pending", fine["status"])
    check("fine names the book", fine["book_title"] == "LIB Test Primer", fine["book_title"])
    check("fine names the recorder", fine["recorded_by_name"] == "Laura Librarian", fine["recorded_by_name"])

    r = client.patch(
        f"{BASE}/library/issues/{created['issue_primer']}",
        headers=librarian,
        json={"return_date": TODAY_ISO},
    )
    check(
        "double return refused",
        r.status_code == 409 and r.json()["detail"] == "This loan is already returned",
        (r.status_code, r.text[:140]),
    )
    r = client.patch(
        f"{BASE}/library/issues/{created['issue_primer']}",
        headers=librarian,
        json={"due_date": DEFAULT_DUE_ISO},
    )
    check(
        "returned loan cannot be rescheduled",
        r.status_code == 409 and r.json()["detail"] == "A returned loan cannot be rescheduled",
        (r.status_code, r.text[:140]),
    )
    r = client.patch(
        f"{BASE}/library/issues/{created['issue_staff']}",
        headers=librarian,
        json={"return_date": BACKDATED_DUE_ISO},
    )
    check(
        "return before issue date refused",
        r.status_code == 400 and r.json()["detail"] == "return_date must be on or after issue_date",
        (r.status_code, r.text[:140]),
    )

    # On-time returns: no extra fines.
    for key in ("issue_atlas_s1", "issue_atlas_s2", "issue_staff"):
        r = client.patch(
            f"{BASE}/library/issues/{created[key]}",
            headers=librarian,
            json={"return_date": TODAY_ISO},
        )
        check(f"{key} returned on time", r.status_code == 200 and r.json()["status"] == "returned", r.text[:140])

    r = client.get(f"{BASE}/library/fines", headers=librarian)
    check("on-time returns raised no fine", len(r.json()) == 1, [(f["amount"], f["reason"]) for f in r.json()])

    r = client.get(f"{BASE}/library/dashboard", headers=librarian)
    k = r.json()["kpis"]
    check(
        "everything back: nothing out, nothing late",
        k["issued_now"] == 0 and k["overdue"] == 0 and k["copies_available"] == 4,
        k,
    )
    check("four loans in history", k["returned_total"] == 4, k["returned_total"])

    # ============================ 7. fines =============================== #
    print("\n=== 7. Fines ===")
    r = client.post(
        f"{BASE}/library/fines",
        headers=librarian,
        json={"issue_id": created["issue_staff"], "amount": 25, "reason": "Damaged cover"},
    )
    check("manual fine created", r.status_code == 201, (r.status_code, r.text[:160]))
    created["manual_fine"] = r.json()["id"]
    check("manual fine starts pending", r.json()["status"] == "pending", r.json()["status"])
    check("manual fine names the book", r.json()["book_title"] == "LIB Staff Reader", r.json()["book_title"])
    check("manual fine names the borrower", r.json()["borrower_name"] == "Ahmed Hassan", r.json()["borrower_name"])

    r = client.post(
        f"{BASE}/library/fines",
        headers=librarian,
        json={"issue_id": created["issue_staff"], "amount": 5, "reason": "x", "status": "nonsense"},
    )
    check(
        "bad status refused on create",
        r.status_code == 400 and r.json()["detail"] == "status must be one of pending, paid, waived",
        (r.status_code, r.text[:140]),
    )
    r = client.get(f"{BASE}/library/fines", headers=librarian, params={"status": "weird"})
    check(
        "bad status filter refused",
        r.status_code == 400 and r.json()["detail"] == "status must be one of pending, paid, waived",
        (r.status_code, r.text[:140]),
    )

    r = client.get(f"{BASE}/library/fines", headers=librarian)
    check("both fines listed", r.status_code == 200 and len(r.json()) == 2, len(r.json()))
    r = client.get(f"{BASE}/library/fines", headers=librarian, params={"status": "pending"})
    check("status filter works", r.status_code == 200 and len(r.json()) == 2, len(r.json()))
    r = client.get(
        f"{BASE}/library/fines",
        headers=librarian,
        params={"issue_id": created["issue_staff"]},
    )
    check("filter by loan", r.status_code == 200 and len(r.json()) == 1, len(r.json()))

    r = client.patch(
        f"{BASE}/library/fines/{created['manual_fine']}",
        headers=librarian,
        json={"status": "paid", "amount": 30},
    )
    check(
        "fine settled",
        r.status_code == 200 and r.json()["status"] == "paid" and r.json()["amount"] == 30.0,
        r.text[:160],
    )
    r = client.get(f"{BASE}/library/fines", headers=librarian, params={"status": "paid"})
    check("paid filter finds it", r.status_code == 200 and len(r.json()) == 1, len(r.json()))
    r = client.get(f"{BASE}/library/fines", headers=librarian, params={"status": "pending"})
    check("only the auto fine still pending", r.status_code == 200 and len(r.json()) == 1, len(r.json()))

    r = client.post(
        f"{BASE}/library/fines",
        headers=librarian,
        json={"issue_id": 999999, "amount": 5, "reason": "x"},
    )
    check(
        "fine on an unknown loan is 404",
        r.status_code == 404 and r.json()["detail"] == "Loan record not found",
        (r.status_code, r.text[:100]),
    )
    r = client.patch(f"{BASE}/library/fines/999999", headers=librarian, json={"status": "paid"})
    check(
        "editing an unknown fine is 404",
        r.status_code == 404 and r.json()["detail"] == "Fine record not found",
        (r.status_code, r.text[:100]),
    )
    r = client.delete(f"{BASE}/library/fines/{created['manual_fine']}", headers=librarian)
    check("fines are never deleted (405)", r.status_code == 405, r.status_code)
    r = client.delete(f"{BASE}/library/issues/{created['issue_staff']}", headers=librarian)
    check("loans are never deleted (405)", r.status_code == 405, r.status_code)

    # =========================== 8. history ============================== #
    print("\n=== 8. Borrowing history ===")
    r = client.get(f"{BASE}/library/history/student/1", headers=librarian)
    rows = r.json()
    check("student 1 history read", r.status_code == 200 and len(rows) == 1, len(rows))
    check(
        "history is all theirs",
        all(row["student_name"] == "Ali Ahmed" for row in rows),
        [row["student_name"] for row in rows],
    )
    check(
        "history keeps the returned loans",
        all(row["status"] == "returned" for row in rows),
        [row["status"] for row in rows],
    )

    r = client.get(f"{BASE}/library/history/staff/1", headers=librarian)
    rows = r.json()
    check("staff history read", r.status_code == 200 and len(rows) == 1, len(rows))
    check(
        "staff loan names the borrower",
        rows and rows[0]["teacher_name"] == "Ahmed Hassan",
        rows[0]["teacher_name"] if rows else None,
    )

    r = client.get(f"{BASE}/library/history/student/3", headers=librarian)
    check(
        "student 3 kept the late book",
        r.status_code == 200 and [row["book_title"] for row in r.json()] == ["LIB Test Primer"],
        [row["book_title"] for row in r.json()],
    )

    r = client.get(f"{BASE}/library/history/student/999999", headers=librarian)
    check(
        "unknown student is 404",
        r.status_code == 404 and r.json()["detail"] == "Student not found",
        (r.status_code, r.text[:100]),
    )
    r = client.get(f"{BASE}/library/history/staff/999999", headers=librarian)
    check(
        "unknown staff member is 404",
        r.status_code == 404 and r.json()["detail"] == "Staff member not found",
        (r.status_code, r.text[:100]),
    )
    r = client.get(f"{BASE}/library/history/ghost/1", headers=librarian)
    check(
        "bad borrower type refused",
        r.status_code == 400 and r.json()["detail"] == "borrower_type must be student or staff",
        (r.status_code, r.text[:100]),
    )

    # ====================== 9. dashboard re-check ======================== #
    print("\n=== 9. Dashboard reflects the day ===")
    r = client.get(f"{BASE}/library/dashboard", headers=librarian)
    check("dashboard still responds", r.status_code == 200, r.status_code)
    dash = r.json()
    k = dash["kpis"]
    expected_kpis = expected_library_kpis()
    check("KPIs match the database again", k == expected_kpis, (k, expected_kpis))
    check("three books on the catalog", k["books"] == 3, k["books"])
    check("two categories", k["categories"] == 2, k["categories"])
    check("four copies, all free", k["copies_total"] == 4 and k["copies_available"] == 4, k)
    check("nothing out, nothing late", k["issued_now"] == 0 and k["overdue"] == 0, k)
    check("one pending fine", k["fines_pending"] == 1, k["fines_pending"])
    check("pending fines total 60", dash["fines_pending_amount"] == 60.0, dash["fines_pending_amount"])
    check("overdue list empty now", dash["overdue"] == [])
    check(
        "recent issues listed",
        0 < len(dash["recent_issues"]) <= 5,
        [(row["book_title"], row["status"]) for row in dash["recent_issues"]],
    )

    # ======================== 10. communication =========================== #
    print("\n=== 10. Communication ===")
    r = client.get(f"{BASE}/notices/", headers=librarian)
    check("notices readable", r.status_code == 200, r.status_code)
    r = client.post(
        f"{BASE}/notices/",
        headers=librarian,
        json={"title": "Library notice", "content": "should be refused"},
    )
    check("notices stay read-only for this desk", r.status_code == 403, (r.status_code, r.text[:120]))

    r = client.get(f"{BASE}/announcements/", headers=librarian)
    check("announcements readable", r.status_code == 200, r.status_code)
    r = client.post(
        f"{BASE}/announcements/",
        headers=librarian,
        json={"title": "Library announcement", "content": "should be refused"},
    )
    check("announcements stay read-only for this desk", r.status_code == 403, (r.status_code, r.text[:120]))

    r = client.get(f"{BASE}/notifications/", headers=librarian)
    check("own notifications readable", r.status_code == 200, r.status_code)
    r = client.get(f"{BASE}/notifications/unread-count", headers=librarian)
    check(
        "unread count readable",
        r.status_code == 200 and isinstance(r.json().get("unread_count"), int),
        r.text[:80],
    )

    r = client.get(f"{BASE}/students/", headers=librarian)
    check("student lookup readable", r.status_code == 200, r.status_code)
    r = client.get(f"{BASE}/teachers/", headers=librarian)
    check("staff lookup readable", r.status_code == 200, r.status_code)

    # ========================== 11. boundaries =========================== #
    print("\n=== 11. What this desk must not reach ===")
    denied = [
        ("GET", "/users/", None),
        ("POST", "/users/", {"username": "x", "password": "y", "email": "x@y.z"}),
        ("GET", "/roles/", None),
        ("POST", "/roles/", {"name": "Rogue"}),
        ("PATCH", "/users/1", {"first_name": "hacked"}),
        ("POST", "/students/", {"first_name": "x", "last_name": "y"}),
        ("POST", "/parents/", {"first_name": "x", "last_name": "y", "phone": "0300"}),
        ("GET", "/parents/", None),
        ("GET", "/schools/", None),
        ("PATCH", "/school-settings/student-portal", {}),
        ("POST", "/fee-payments/", {}),
        ("GET", "/finance/summary", None),
        ("GET", "/fee-invoices/", None),
        ("GET", "/fee-structures/", None),
        ("POST", "/exams/", {}),
        ("POST", "/grades/", {"name": "R", "min_percentage": 0, "max_percentage": 1, "grade_point": 0}),
        ("POST", "/promotions/confirm", {}),
        ("GET", "/employee/list", None),
        ("POST", "/admissions/1/approve", {}),
        ("GET", "/attendance/", None),
    ]
    for method, path, body in denied:
        r = client.request(method, f"{BASE}{path}", headers=librarian, json=body)
        check(
            f"{method} {path} refused",
            r.status_code == 403,
            (r.status_code, r.text[:100]),
        )

    # =================== 12. tenant probes for school 3 ================== #
    print("\n=== 12. Tenant probes for school 3 ===")
    db_exec(
        """
        INSERT INTO book_categories (school_id, name, description, created_at, updated_at)
        SELECT 3, 'BFHS Probe Category', 'probe', now(), now()
        WHERE NOT EXISTS (SELECT 1 FROM book_categories WHERE name = 'BFHS Probe Category')
        """
    )
    db_exec(
        """
        INSERT INTO books (school_id, category_id, title, copies_total, copies_available, created_at, updated_at)
        SELECT 3, (SELECT id FROM book_categories WHERE name = 'BFHS Probe Category'),
               'BFHS Probe Book', 1, 1, now(), now()
        WHERE NOT EXISTS (SELECT 1 FROM books WHERE title = 'BFHS Probe Book')
        """
    )
    db_exec(
        """
        INSERT INTO book_issues (school_id, book_id, issue_date, due_date, created_at, updated_at)
        SELECT 3, (SELECT id FROM books WHERE title = 'BFHS Probe Book'),
               CURRENT_DATE, CURRENT_DATE + 14, now(), now()
        WHERE NOT EXISTS (SELECT 1 FROM book_issues WHERE school_id = 3)
        """
    )
    db_exec(
        """
        INSERT INTO book_fines (school_id, issue_id, amount, reason, status, created_at, updated_at)
        SELECT 3, (SELECT id FROM book_issues WHERE school_id = 3), 10, 'BFHS Probe Fine', 'pending', now(), now()
        WHERE NOT EXISTS (SELECT 1 FROM book_fines WHERE school_id = 3)
        """
    )
    db_exec(
        """
        INSERT INTO students (student_id, first_name, last_name, enrollment_status, school_id, created_at, updated_at)
        SELECT 'BFHS-PROBE-1', 'BFHS', 'Probe', 'active', 3, now(), now()
        WHERE NOT EXISTS (SELECT 1 FROM students WHERE student_id = 'BFHS-PROBE-1')
        """
    )

    bfhs_cat = db_scalar("SELECT id FROM book_categories WHERE name = 'BFHS Probe Category'")
    bfhs_book = db_scalar("SELECT id FROM books WHERE title = 'BFHS Probe Book'")
    bfhs_issue = db_scalar("SELECT id FROM book_issues WHERE school_id = 3")
    bfhs_fine = db_scalar("SELECT id FROM book_fines WHERE school_id = 3")
    bfhs_student = db_scalar("SELECT id FROM students WHERE student_id = 'BFHS-PROBE-1'")
    check(
        "school-3 probe rows created",
        all([bfhs_cat, bfhs_book, bfhs_issue, bfhs_fine, bfhs_student]),
    )

    for label, method, path, body, needle in (
        ("category", "PATCH", f"/library/categories/{bfhs_cat}", {"name": "x"}, "Book category not found"),
        ("category", "DELETE", f"/library/categories/{bfhs_cat}", None, "Book category not found"),
        ("book", "PATCH", f"/library/books/{bfhs_book}", {"title": "x"}, "Book not found"),
        ("book", "DELETE", f"/library/books/{bfhs_book}", None, "Book not found"),
        ("loan", "PATCH", f"/library/issues/{bfhs_issue}", {"notes": "x"}, "Loan record not found"),
        ("fine", "PATCH", f"/library/fines/{bfhs_fine}", {"status": "paid"}, "Fine record not found"),
    ):
        r = client.request(method, f"{BASE}{path}", headers=librarian, json=body)
        check(
            f"another school's {label} is 404",
            r.status_code == 404 and needle in r.text,
            (label, method, r.status_code, r.text[:100]),
        )

    r = client.post(
        f"{BASE}/library/issues",
        headers=librarian,
        json={"book_id": created["atlas"], "student_id": bfhs_student},
    )
    check(
        "another school's student is 404 for issuing",
        r.status_code == 404 and r.json()["detail"] == "Student not found",
        (r.status_code, r.text[:100]),
    )
    r = client.post(
        f"{BASE}/library/books",
        headers=librarian,
        json={"title": "Rogue", "category_id": bfhs_cat},
    )
    check(
        "another school's category is 404 for filing",
        r.status_code == 404 and r.json()["detail"] == "Book category not found",
        (r.status_code, r.text[:100]),
    )
    r = client.get(f"{BASE}/library/history/student/{bfhs_student}", headers=librarian)
    check(
        "another school's student is 404 for history",
        r.status_code == 404 and r.json()["detail"] == "Student not found",
        (r.status_code, r.text[:100]),
    )

    for path, needle in (
        ("/library/books", "BFHS Probe Book"),
        ("/library/categories", "BFHS Probe Category"),
        ("/library/issues", "BFHS Probe"),
        ("/library/overdue", "BFHS Probe"),
        ("/library/fines", "BFHS Probe"),
    ):
        r = client.get(f"{BASE}{path}", headers=librarian)
        check(f"{path} stays tenant-scoped", needle not in r.text, needle)

    r = client.get(f"{BASE}/library/dashboard", headers=librarian)
    check(
        "dashboard never shows another school's rows",
        "BFHS Probe" not in r.text,
        r.text[:200],
    )


if __name__ == "__main__":
    main()
