"""Test all backend APIs with sample data."""
import requests
import json

BASE = "http://localhost:8000/api/v1"

# Login
print("=" * 60)
print("1. LOGIN")
r = requests.post(f"{BASE}/auth/login", json={"username": "admin", "password": "admin123"})
assert r.status_code == 200, f"Login failed: {r.text}"
token = r.json()["access_token"]
print("  OK - got token")
headers = {"Authorization": f"Bearer {token}"}

# Dashboard
print("\n2. DASHBOARD")
r = requests.get(f"{BASE}/dashboard/", headers=headers)
assert r.status_code == 200, f"Dashboard failed: {r.text}"
d = r.json()
print(f"  Students: {d['total_students']}")
print(f"  Teachers: {d['total_teachers']}")
print(f"  Classes: {d['total_classes']}")
print(f"  Subjects: {d['total_subjects']}")
print(f"  Active Academic Year: {d['active_academic_year']}")
print(f"  Today Attendance: {d['today_attendance']}")
print(f"  Fee Summary: collected={d['fee_summary']['monthly_collection']}, outstanding={d['fee_summary']['outstanding']}")
print(f"  Exams: total={d['exam_summary']['total']}, published={d['exam_summary']['published']}")
print(f"  Recent Students: {len(d['recent_students'])}")
print(f"  Recent Payments: {len(d['recent_payments'])}")

# Students
print("\n3. STUDENTS")
r = requests.get(f"{BASE}/students/?limit=5", headers=headers)
assert r.status_code == 200, f"Students failed: {r.text}"
students = r.json()
print(f"  Total: {len(students)} students returned")
for s in students[:3]:
    cls = s.get('school_class', {})
    sec = s.get('section', {})
    print(f"    {s['student_id']}: {s['first_name']} {s['last_name']} - {cls.get('name','?')}/{sec.get('name','?')} - {s['enrollment_status']}")

# Teachers
print("\n4. TEACHERS")
r = requests.get(f"{BASE}/teachers/", headers=headers)
assert r.status_code == 200, f"Teachers failed: {r.text}"
teachers = r.json()
print(f"  Total: {len(teachers)} teachers")
for t in teachers:
    subs = [s['name'] for s in t.get('subjects', [])]
    print(f"    {t['employee_id']}: {t['first_name']} {t['last_name']} - {t['employment_status']} - Subjects: {subs}")

# Classes
print("\n5. CLASSES")
r = requests.get(f"{BASE}/classes/", headers=headers)
assert r.status_code == 200, f"Classes failed: {r.text}"
classes = r.json()
for c in classes:
    secs = [s['name'] for s in c.get('sections', [])]
    print(f"    {c['name']} ({c['code']}) - Sections: {secs}")

# Exams
print("\n6. EXAMS")
r = requests.get(f"{BASE}/exams/", headers=headers)
assert r.status_code == 200, f"Exams failed: {r.text}"
exams = r.json()
for e in exams:
    subs = [s.get('subject_name') or f"subject_id={s['subject_id']}" for s in e.get('subjects', [])]
    cls_name = f"class_id={e['class_id']}"
    print(f"    {e['name']} ({e['exam_type']}) - {cls_name} - Published: {e['is_published']} - Subjects: {subs}")

# Exam Results
print("\n7. EXAM RESULTS (Mid Term)")
r = requests.get(f"{BASE}/exams/1/results", headers=headers)
assert r.status_code == 200, f"Exam results failed: {r.text}"
er = r.json()
print(f"    Exam: {er['exam_name']}, Students: {er['total_students']}, Published: {er['published']}")
for res in er.get('results', [])[:2]:
    subs = [f"{s['subject_name']}:{s['marks_obtained']}" for s in res.get('subject_results', [])]
    print(f"    {res['student_name']}: {res['percentage']}% Grade={res['grade']} Pos={res['position']}")

# Attendance Report
print("\n8. ATTENDANCE REPORT (Class 10 - ID 5)")
r = requests.get(f"{BASE}/reports/attendance", params={"class_id": 5}, headers=headers)
assert r.status_code == 200, f"Attendance report failed: {r.text}"
ar = r.json()
print(f"    Summary: {ar['summary']}")
print(f"    Days: {len(ar['daily_breakdown'])}, Students: {len(ar['student_breakdown'])}")
for s in ar['student_breakdown'][:3]:
    print(f"    {s['student_name']}: {s['percentage']}% (P:{s['present']} A:{s['absent']})")

# Exam Report
print("\n9. EXAM REPORT")
r = requests.get(f"{BASE}/reports/exams/1", headers=headers)
assert r.status_code == 200, f"Exam report failed: {r.text}"
erp = r.json()
print(f"    {erp['exam_name']} - {erp['class_name']} - Students: {erp['total_students']}")
for sb in erp['subject_breakdown']:
    print(f"    {sb['subject_name']}: avg={sb['average_marks']} pass={sb['pass_percentage']}% high={sb['highest_marks']}/low={sb['lowest_marks']}")

# Fee Report
print("\n10. FEE REPORT (by status)")
r = requests.get(f"{BASE}/reports/fee", params={"group_by": "status"}, headers=headers)
assert r.status_code == 200, f"Fee report failed: {r.text}"
fr = r.json()
print(f"    Total: {fr['summary']['total_amount']}, Collected: {fr['summary']['collected']}, Outstanding: {fr['summary']['outstanding']}")
for b in fr['breakdown']:
    print(f"    {b['label']}: {b['total_invoices']} invoices, amount={b['total_amount']}, collected={b['collected']}")

# Student Report
print("\n11. STUDENT REPORT")
r = requests.get(f"{BASE}/reports/students", headers=headers)
assert r.status_code == 200, f"Student report failed: {r.text}"
sr = r.json()
print(f"    Active: {sr['total_active']}, Inactive: {sr['total_inactive']}, New: {sr['new_admissions']}")
for c in sr['by_class']:
    print(f"    Class {c['class']}: {c['count']}")
for g in sr['by_gender']:
    print(f"    {g['gender']}: {g['count']}")

# Teacher Report
print("\n12. TEACHER REPORT")
r = requests.get(f"{BASE}/reports/teachers", headers=headers)
assert r.status_code == 200, f"Teacher report failed: {r.text}"
tr = r.json()
print(f"    Active: {tr['total_active']}, Inactive: {tr['total_inactive']}")
for s in tr['by_status']:
    print(f"    {s['status']}: {s['count']}")
for sd in tr['subject_distribution']:
    print(f"    {sd['subject']}: {sd['teacher_count']} teachers")

# Fee Invoices
print("\n13. FEE INVOICES (first 5)")
r = requests.get(f"{BASE}/fee-invoices/?limit=5", headers=headers)
assert r.status_code == 200, f"Fee invoices failed: {r.text}"
fi = r.json()
for i in fi:
    print(f"    {i['invoice_number']}: amount={i['amount']} paid={i['paid_amount']} balance={i['balance']} status={i['status']} due={i['due_date']}")

print("\n" + "=" * 60)
print("ALL 13 API TESTS PASSED SUCCESSFULLY!")
print("=" * 60)
