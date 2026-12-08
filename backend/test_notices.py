"""School-wide notice board.

The school admin types a notice or uploads a file with it; teachers, students
and families read it. Nobody but the school admin may write - every other role
answers 403 on create/update/delete - and notices never leak across schools.

Run: .venv/Scripts/python.exe test_notices.py
"""

import sys
import time

sys.path.insert(0, ".")

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)
BASE = "/api/v1"


def auth(username: str, password: str) -> dict:
    r = client.post(f"{BASE}/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, f"login {username} failed: {r.status_code} {r.text[:160]}"
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def check(label: str, ok: bool, detail="") -> None:
    print(f"  {'ok ' if ok else 'FAIL'} - {label}" + (f" [{detail}]" if not ok else ""))
    assert ok, f"{label}: {detail}"


def read_all(headers: dict) -> list[dict]:
    r = client.get(f"{BASE}/notices/", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


admin = auth("admin", "admin123")  # school 1 school admin
superadmin = auth("superadmin", "SuperAdmin@123")
teacher = auth("teacher1", "teacher123")
student = auth("student1", "student123")
parent = auth("parent1", "parent123")

created_ids: list[int] = []
temp_school_id: int | None = None
temp_user_id: int | None = None
temp_family_id: int | None = None
attachment_url: str | None = None
replacement_url: str | None = None


def cleanup() -> None:
    # Notices first (they belong to school 1, which stays).
    for notice_id in created_ids:
        client.delete(f"{BASE}/notices/{notice_id}", headers=admin)
    # The temp school cascades its admin login and its own notices.
    if temp_school_id:
        client.delete(f"{BASE}/schools/{temp_school_id}", headers=superadmin)
    if temp_user_id:
        client.delete(f"{BASE}/users/{temp_user_id}", headers=admin)
    if temp_family_id:
        client.delete(f"{BASE}/families/{temp_family_id}", headers=admin)


def main() -> None:
    global temp_school_id, temp_user_id, temp_family_id, attachment_url, replacement_url
    try:
        print("\n== 1. the school admin types a notice ==")
        r = client.post(
            f"{BASE}/notices/",
            headers=admin,
            json={"title": "Annual Sports Day", "message": "Sports Day is on Friday. Bring your kits."},
        )
        check("admin creates a typed notice -> 201", r.status_code == 201, f"{r.status_code} {r.text[:200]}")
        typed = r.json()
        created_ids.append(typed["id"])
        check(
            "notice records who posted it",
            typed["created_by_name"] and typed["school_id"] == 1,
            typed,
        )
        check(
            "empty title is refused",
            client.post(f"{BASE}/notices/", headers=admin, json={"title": "   "}).status_code == 400,
        )

        print("\n== 2. a family login is created so families can be tested ==")
        r = client.post(
            f"{BASE}/families",
            headers=admin,
            json={"family_name": "Notice Test Family", "primary_contact": "0300-0000000", "address": "Test street"},
        )
        check("family created", r.status_code == 201, f"{r.status_code} {r.text[:200]}")
        family = r.json()
        temp_family_id = family["id"]
        r = client.post(f"{BASE}/school-accounts/family/{family['id']}", headers=admin, json={})
        check("family ID + password created", r.status_code == 201, f"{r.status_code} {r.text[:200]}")
        facc = r.json()
        family_headers = auth(facc["account"]["username"], facc["password"])
        r = client.get(f"{BASE}/auth/me", headers=family_headers)
        temp_user_id = r.json()["id"]
        check("family login holds the Parent role", r.json()["role"]["name"] == "Parent", r.json()["role"])

        print("\n== 3. every role in the school can read it ==")
        readers = {
            "school admin": admin,
            "teacher": teacher,
            "student": student,
            "parent": parent,
            "family": family_headers,
            "platform superadmin": superadmin,
        }
        for role_name, headers in readers.items():
            rows = read_all(headers)
            match = [n for n in rows if n["id"] == typed["id"]]
            check(f"{role_name} sees the notice", bool(match), f"{len(rows)} row(s)")
        r = client.get(f"{BASE}/notices/{typed['id']}", headers=student)
        check(
            "student can open the notice directly",
            r.status_code == 200 and r.json()["title"] == typed["title"],
            r.status_code,
        )

        print("\n== 4. everyone else is read-only ==")
        for role_name, headers in (
            ("teacher", teacher),
            ("student", student),
            ("parent", parent),
            ("family", family_headers),
        ):
            r = client.post(f"{BASE}/notices/", headers=headers, json={"title": "mine", "message": "x"})
            check(f"{role_name} cannot create a notice -> 403", r.status_code == 403, r.status_code)
            r = client.put(f"{BASE}/notices/{typed['id']}", headers=headers, json={"title": "hacked"})
            check(f"{role_name} cannot update a notice -> 403", r.status_code == 403, r.status_code)
            r = client.delete(f"{BASE}/notices/{typed['id']}", headers=headers)
            check(f"{role_name} cannot delete a notice -> 403", r.status_code == 403, r.status_code)
            r = client.post(
                f"{BASE}/notices/upload",
                headers=headers,
                data={"title": "file"},
                files={"file": ("circular.txt", b"hello", "text/plain")},
            )
            check(f"{role_name} cannot upload a notice -> 403", r.status_code == 403, r.status_code)

        print("\n== 5. the school admin uploads a file-backed notice ==")
        r = client.post(
            f"{BASE}/notices/upload",
            headers=admin,
            data={"title": "Test Circular", "message": "Attached timetable for the mock tests."},
            files={"file": ("timetable.txt", b"Period 1 - Mathematics", "text/plain")},
        )
        check("admin uploads a notice -> 201", r.status_code == 201, f"{r.status_code} {r.text[:200]}")
        uploaded = r.json()
        created_ids.append(uploaded["id"])
        attachment_url = uploaded["attachment"]
        check(
            "the file is stored and named",
            bool(attachment_url) and uploaded["attachment_name"] == "timetable.txt",
            uploaded,
        )
        r = client.get(attachment_url)
        check("the uploaded file is served back", r.status_code == 200 and b"Mathematics" in r.content, r.status_code)
        r = client.get(f"{BASE}/notices/{uploaded['id']}", headers=student)
        check("student sees the attachment link", r.json().get("attachment") == attachment_url, r.text[:200])
        r = client.post(
            f"{BASE}/notices/upload",
            headers=admin,
            data={"title": "bad"},
            files={"file": ("virus.exe", b"MZ", "application/octet-stream")},
        )
        check("a wrong file type is refused -> 400", r.status_code == 400, r.status_code)

        print("\n== 6. only the school admin can update ==")
        r = client.put(f"{BASE}/notices/{typed['id']}", headers=admin, json={"title": "Annual Sports Day (POSTPONED)"})
        check("admin updates the title -> 200", r.status_code == 200, r.status_code)
        check(
            "update is visible to a teacher",
            any(n["id"] == typed["id"] and "POSTPONED" in n["title"] for n in read_all(teacher)),
        )
        r = client.post(
            f"{BASE}/notices/{uploaded['id']}/attachment",
            headers=admin,
            files={"file": ("extra.pdf", b"%PDF-1.4 test", "application/pdf")},
        )
        check(
            "admin swaps the file on an existing notice -> 200", r.status_code == 200, f"{r.status_code} {r.text[:200]}"
        )
        replacement_url = r.json()["attachment"]
        check(
            "the attachment replaced the old one",
            replacement_url != attachment_url and r.json()["attachment_name"] == "extra.pdf",
            r.json(),
        )
        check("the replaced file is gone from storage", client.get(attachment_url).status_code == 404)
        r = client.post(
            f"{BASE}/notices/{uploaded['id']}/attachment",
            headers=teacher,
            files={"file": ("x.txt", b"x", "text/plain")},
        )
        check("a teacher cannot attach a file -> 403", r.status_code == 403, r.status_code)

        print("\n== 7. notices never leak across schools ==")
        suffix = str(int(time.time()))[-6:]
        r = client.post(
            f"{BASE}/schools/",
            headers=superadmin,
            json={
                "name": "Notice Isolation School",
                "code": f"NTS{suffix}",
                "admin_username": f"nts.admin{suffix}",
                "admin_password": "SchoolPass9",
            },
        )
        check("superadmin creates a second school", r.status_code == 201, f"{r.status_code} {r.text[:200]}")
        temp_school_id = r.json()["id"]
        other = auth(f"nts.admin{suffix}", "SchoolPass9")
        rows = read_all(other)
        check(
            "the other school's admin sees none of school 1's notices", typed["id"] not in {n["id"] for n in rows}, rows
        )
        check(
            "and cannot open one directly -> 404",
            client.get(f"{BASE}/notices/{typed['id']}", headers=other).status_code == 404,
        )
        r = client.post(f"{BASE}/notices/", headers=other, json={"title": "Only our school", "message": ""})
        check(
            "that admin can post for his own school",
            r.status_code == 201 and r.json()["school_id"] == temp_school_id,
            r.text[:200],
        )
        created_ids.append(r.json()["id"])
        check(
            "school 1's admin does not see it",
            r.json()["id"] not in {n["id"] for n in read_all(admin)},
        )

        print("\n== 8. only the school admin can delete ==")
        r = client.delete(f"{BASE}/notices/{uploaded['id']}", headers=admin)
        check("admin deletes a notice -> 200", r.status_code == 200, r.status_code)
        created_ids.remove(uploaded["id"])
        check("the deleted file is gone from storage", client.get(replacement_url).status_code == 404)
        check(
            "readers get 404 after deletion",
            client.get(f"{BASE}/notices/{uploaded['id']}", headers=student).status_code == 404,
        )
        check(
            "it is gone from the list",
            uploaded["id"] not in {n["id"] for n in read_all(teacher)},
        )

        print("\nNOTICE TESTS PASSED")
    finally:
        cleanup()


if __name__ == "__main__":
    main()
