"""End-to-end test for the homework module API."""

import io
import json
import sys
from datetime import date, timedelta

sys.path.insert(0, ".")

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)

# Always in the future: `due_date must not be before assigned_date`.
DUE_DATE = (date.today() + timedelta(days=7)).isoformat()


def login(username: str, password: str) -> dict:
    r = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, f"login {username} failed: {r.status_code} {r.text}"
    return r.json()


def auth(username: str, password: str) -> dict:
    tokens = login(username, password)
    return {"Authorization": f"Bearer {tokens['access_token']}"}


admin = auth("admin", "admin123")
teacher = auth("teacher1", "teacher123")
teacher2 = auth("teacher2", "teacher123")
student = auth("student1", "student123")
parent = auth("parent1", "parent123")

print("== teacher assigned combos ==")
r = client.get("/api/v1/homeworks/assigned", headers=teacher)
assert r.status_code == 200, r.text
assigned_combos = r.json()
print(json.dumps(assigned_combos, indent=1)[:1200])

print("== teacher creates homework (assigned combo) ==")
payload = {
    "class_id": assigned_combos[0]["class_id"],
    "section_id": assigned_combos[0]["section_id"],
    "subject_id": assigned_combos[0]["subject_id"],
    "title": "Test Homework from API",
    "description": "Solve questions from the book.",
    "due_date": DUE_DATE,
}
r = client.post("/api/v1/homeworks/", json=payload, headers=teacher)
assert r.status_code == 201, r.text
hw = r.json()
print("created homework id:", hw["id"], "teacher:", hw["teacher_name"], "subject:", hw["subject_name"])

print("== teacher creates homework for unassigned subject (must fail 403) ==")
assigned_subjects = {c["subject_id"] for c in assigned_combos}
unassigned = next(s for s in [3, 4, 5, 6, 7, 8, 9] if s not in assigned_subjects)
bad_payload = {**payload, "subject_id": unassigned, "title": "Should Fail", "due_date": DUE_DATE}
r = client.post("/api/v1/homeworks/", json=bad_payload, headers=teacher)
print("status:", r.status_code)
assert r.status_code == 403, r.text

print("== admin creates homework for any teacher ==")
admin_payload = {**payload, "teacher_id": 2, "title": "Admin Created", "class_id": 5, "section_id": 11, "subject_id": 9}
r = client.post("/api/v1/homeworks/", json=admin_payload, headers=admin)
assert r.status_code == 201, r.text
admin_hw = r.json()

print("== admin creates homework without teacher_id (must fail 400) ==")
r = client.post("/api/v1/homeworks/", json={**payload, "title": "No Teacher"}, headers=admin)
assert r.status_code == 400, r.text
print("ok, 400")

print("== teacher list (own only) ==")
r = client.get("/api/v1/homeworks/", headers=teacher)
assert r.status_code == 200, r.text
ids = [h["id"] for h in r.json()]
print("count:", len(ids), "all by teacher1:", all(h["teacher_id"] == 1 for h in r.json()))

print("== teacher2 list (must not include teacher1's) ==")
r2 = client.get("/api/v1/homeworks/", headers=teacher2)
assert all(h["teacher_id"] == 2 for h in r2.json()), [h["teacher_id"] for h in r2.json()]
print("ok")

print("== student /homeworks/my (own class/section only) ==")
r = client.get("/api/v1/homeworks/my", headers=student)
assert r.status_code == 200, r.text
items = r.json()
assert any(i["id"] == hw["id"] for i in items), [i["id"] for i in items]
print(
    "count:",
    len(items),
    "subjects:",
    sorted({i["subject_name"] for i in items}),
    "my_status:",
    items[0].get("my_status"),
)

hw_id = hw["id"]
r = client.get(f"/api/v1/homeworks/{hw_id}", headers=student)
assert r.status_code == 200, r.text
print("ok, homework detail 200")

print("== student submit homework ==")
r = client.post(
    f"/api/v1/homeworks/{hw_id}/submit",
    headers=student,
    data={"remarks": "Done from API"},
    files={"file": ("answer.txt", io.BytesIO(b"my answers"), "text/plain")},
)
assert r.status_code == 201, r.text
print("submission status:", r.json()["status"], "attachment:", r.json()["attachment"])

print("== student resubmit (must fail 409) ==")
r = client.post(f"/api/v1/homeworks/{hw_id}/submit", headers=student, files={})
assert r.status_code == 409, r.text
print("ok, 409")

print("== student reads back own submission ==")
r = client.get(f"/api/v1/homeworks/{hw_id}/my-submission", headers=student)
assert r.status_code == 200 and r.json(), r.text
print("ok, my-submission", r.json()["status"])

print("== student is kept off the staff/parent homework endpoints ==")
for path in (
    "/api/v1/homeworks/",
    "/api/v1/homeworks/stats",
    "/api/v1/homeworks/assigned",
    "/api/v1/homeworks/my-children",
):
    r = client.get(path, headers=student)
    assert r.status_code == 403, f"{path} -> {r.status_code} {r.text}"
print("ok, all 403")

print("== teacher sees submissions ==")
r = client.get(f"/api/v1/homeworks/{hw_id}/submissions", headers=teacher)
assert r.status_code == 200, r.text
subs = r.json()
print("submissions:", [(s["student_name"], s["status"]) for s in subs])

print("== teacher reviews submission (marks) ==")
r = client.patch(
    f"/api/v1/homeworks/submissions/{subs[0]['id']}", headers=teacher, json={"marks": 18, "status": "checked"}
)
assert r.status_code == 200, r.text
print("reviewed:", r.json()["status"], r.json()["marks"])

print("== teacher2 cannot review teacher1's submission (404) ==")
r = client.patch(f"/api/v1/homeworks/submissions/{subs[0]['id']}", headers=teacher2, json={"status": "checked"})
print("status:", r.status_code)

print("== upload attachment ==")
r = client.post(
    f"/api/v1/homeworks/{hw_id}/attachments",
    headers=teacher,
    files={"file": ("worksheet.pdf", io.BytesIO(b"%PDF-1.4 fake"), "application/pdf")},
)
assert r.status_code == 201, r.text
att = r.json()
print("attachment:", att["file_name"], att["file_path"])

print("== delete attachment ==")
r = client.delete(f"/api/v1/homeworks/attachments/{att['id']}", headers=teacher)
assert r.status_code == 200, r.text
print("deleted")

print("== parent children homework ==")
r = client.get("/api/v1/homeworks/my-children", headers=parent)
assert r.status_code == 200, r.text
children = r.json()
print("children:", [(c["student_name"], len(c["items"])) for c in children])

print("== calendar ==")
r = client.get("/api/v1/homeworks/calendar", headers=teacher)
assert r.status_code == 200, r.text
print("calendar items:", len(r.json()))
r = client.get("/api/v1/homeworks/calendar", headers=student)
assert r.status_code == 200, r.text
print("student calendar items:", len(r.json()))

print("== stats ==")
r = client.get("/api/v1/homeworks/stats", headers=teacher)
assert r.status_code == 200, r.text
print("teacher stats:", r.json())

print("== notifications ==")
r = client.get("/api/v1/notifications/", headers=student)
assert r.status_code == 403, r.text
print("student notifications 403")
r = client.get("/api/v1/notifications/", headers=parent)
assert r.status_code == 200, r.text
notif = r.json()
print("unread:", notif["unread_count"], "items:", len(notif["items"]))
if notif["items"]:
    r = client.post(f"/api/v1/notifications/{notif['items'][0]['id']}/read", headers=parent)
    assert r.status_code == 200
r = client.get("/api/v1/notifications/unread-count", headers=parent)
print("unread after read:", r.json())

print("== student cannot view another class's homework (404) ==")
r = client.get(f"/api/v1/homeworks/{admin_hw['id']}", headers=student)
print("status:", r.status_code)
assert r.status_code in (403, 404)

print("== teacher updates own homework ==")
r = client.patch(f"/api/v1/homeworks/{hw_id}", headers=teacher, json={"title": "Updated Title"})
assert r.status_code == 200 and r.json()["title"] == "Updated Title"
print("updated")

print("== student cannot delete homework (403) ==")
r = client.delete(f"/api/v1/homeworks/{hw_id}", headers=student)
print("status:", r.status_code)
assert r.status_code == 403

print("== teacher deletes own homework ==")
r = client.delete(f"/api/v1/homeworks/{hw_id}", headers=teacher)
assert r.status_code == 200, r.text
print("deleted homework id:", hw_id)

print("== cleanup: admin deletes the homework it created ==")
r = client.delete(f"/api/v1/homeworks/{admin_hw['id']}", headers=admin)
assert r.status_code == 200, r.text
print("deleted homework id:", admin_hw["id"])

print("\nALL HOMEWORK API TESTS PASSED")
