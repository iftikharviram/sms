"""Tests for the QR identity system (student / invoice / receipt).

Run from the backend directory:

    python -m pytest tests/test_qr.py -v

Covers the token maths, the public scan page (including what it must NOT
reveal), revocation/rotation, tenant isolation and the QR images embedded in
the fee slip and receipt PDFs.
"""

from __future__ import annotations

from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.core.database import SessionLocal
from app.main import app
from app.models.academic_year import AcademicYear
from app.models.fee_invoice import FeeInvoice
from app.models.fee_payment import FeePayment
from app.models.qr_code import QrCode
from app.models.school import School
from app.models.student import Student
from app.services.qr import (
    MAC_LENGTH,
    QrError,
    QR_TYPES,
    build_qr_path,
    build_qr_url,
    compute_mac,
    get_or_create_qr,
    get_qr,
    revoke_qr,
    rotate_qr,
    verify_mac,
    verify_qr,
)

BASE = "/api/v1"
TEST_INVOICE_NUMBER = "TEST-QR-INV"

client = TestClient(app)


# --------------------------------------------------------------------------- #
# helpers / fixtures
# --------------------------------------------------------------------------- #
def _login(username: str, password: str) -> dict:
    response = client.post(f"{BASE}/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, f"login {username} failed: {response.status_code} {response.text}"
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture(scope="module")
def admin() -> dict:
    return _login("schooladmin", "school123")


@pytest.fixture(scope="module")
def teacher() -> dict:
    return _login("teacher1", "teacher123")


@pytest.fixture(scope="module")
def student() -> dict:
    db = SessionLocal()
    row = db.query(Student).filter(Student.enrollment_status == "active").order_by(Student.id.asc()).first()
    assert row is not None, "at least one active student is required"
    data = {
        "id": row.id,
        "school_id": row.school_id,
        "first_name": row.first_name,
        "last_name": row.last_name,
        "father_name": row.father_name,
        "phone": row.phone,
        "address": row.address,
        "cnic": row.cnic,
        "student_id": row.student_id,
    }
    db.close()
    return data


@pytest.fixture(scope="module")
def invoice(admin: dict, student: dict):
    """A throw-away invoice so QR/payment tests never touch demo data."""
    db = SessionLocal()
    for stale in db.query(FeeInvoice).filter(FeeInvoice.invoice_number == TEST_INVOICE_NUMBER).all():
        db.query(FeePayment).filter(FeePayment.invoice_id == stale.id).delete(synchronize_session=False)
        db.delete(stale)
    db.commit()

    academic_year = (
        db.query(AcademicYear)
        .filter(AcademicYear.school_id == student["school_id"], AcademicYear.is_current.is_(True))
        .first()
    )
    assert academic_year is not None, "an academic year must be marked current"

    row = FeeInvoice(
        invoice_number=TEST_INVOICE_NUMBER,
        base_amount=1200.0,
        discount_amount=0.0,
        amount=1200.0,
        paid_amount=0.0,
        due_date=date(2027, 3, 10),
        status="pending",
        student_id=student["id"],
        period="2027-03",
        academic_year_id=academic_year.id,
        school_id=student["school_id"],
    )
    db.add(row)
    db.commit()
    invoice_id = row.id
    db.close()
    yield invoice_id

    db = SessionLocal()
    invoice_row = db.get(FeeInvoice, invoice_id)
    if invoice_row:
        db.query(FeePayment).filter(FeePayment.invoice_id == invoice_id).delete(synchronize_session=False)
        db.query(QrCode).filter(QrCode.qr_type == "invoice", QrCode.subject_id == invoice_id).delete(
            synchronize_session=False
        )
        db.delete(invoice_row)
    db.commit()
    db.close()


def _scan(path: str):
    return client.get(path)


# --------------------------------------------------------------------------- #
# 1. Token maths
# --------------------------------------------------------------------------- #
def test_mac_is_16_hex_chars_and_deterministic():
    mac = compute_mac(1, "student", 7, "abcd1234")
    assert len(mac) == MAC_LENGTH == 16
    assert all(c in "0123456789abcdef" for c in mac)
    assert mac == compute_mac(1, "student", 7, "abcd1234")


def test_mac_changes_with_every_component():
    base = compute_mac(1, "student", 7, "salt")
    assert base != compute_mac(2, "student", 7, "salt")  # school
    assert base != compute_mac(1, "invoice", 7, "salt")  # type
    assert base != compute_mac(1, "student", 8, "salt")  # subject
    assert base != compute_mac(1, "student", 7, "other")  # salt


def test_verify_mac_rejects_wrong_tokens():
    salt = "deadbeefdeadbeef"
    mac = compute_mac(1, "student", 5, salt)
    assert verify_mac(1, "student", 5, salt, mac)
    assert not verify_mac(1, "student", 5, salt, mac[:-1] + "0")
    assert not verify_mac(1, "student", 5, salt, "")
    assert not verify_mac(9, "student", 5, salt, mac)


def test_path_and_url_shape():
    salt = "cafebabecafebabe"
    path = build_qr_path(3, "invoice", 42, salt)
    assert path == f"/s/3/invoice/42/{compute_mac(3, 'invoice', 42, salt)}"
    url = build_qr_url(3, "invoice", 42, salt)
    assert url.endswith(path)
    with pytest.raises(QrError):
        build_qr_path(3, "unknown", 42, salt)


def test_only_known_qr_types_are_allowed():
    assert set(QR_TYPES) == {"student", "invoice", "receipt"}


# --------------------------------------------------------------------------- #
# 2. Persistence + revocation
# --------------------------------------------------------------------------- #
def test_qr_row_is_created_once_and_reused(student: dict):
    db = SessionLocal()
    try:
        first = get_or_create_qr(db, student["school_id"], student["id"], "student", student["id"])
        db.commit()
        second = get_or_create_qr(db, student["school_id"], student["id"], "student", student["id"])
        db.commit()
        assert first.id == second.id
        assert first.salt == second.salt
    finally:
        db.close()


def test_rotate_invalidates_the_previous_token(student: dict):
    db = SessionLocal()
    try:
        qr = get_or_create_qr(db, student["school_id"], student["id"], "student", student["id"])
        db.commit()
        old_salt = qr.salt
        old_token = compute_mac(qr.school_id, qr.qr_type, qr.subject_id, old_salt)

        rotate_qr(db, qr)
        assert qr.salt != old_salt
        with pytest.raises(QrError):
            verify_qr(db, qr.school_id, qr.qr_type, qr.subject_id, old_token)
        verify_qr(db, qr.school_id, qr.qr_type, qr.subject_id, compute_mac(qr.school_id, qr.qr_type, qr.subject_id, qr.salt))
    finally:
        db.close()


def test_revoked_qr_is_rejected(student: dict):
    db = SessionLocal()
    try:
        qr = get_or_create_qr(db, student["school_id"], student["id"], "student", student["id"])
        db.commit()
        token = compute_mac(qr.school_id, qr.qr_type, qr.subject_id, qr.salt)
        verify_qr(db, qr.school_id, qr.qr_type, qr.subject_id, token)  # usable before revoke

        revoke_qr(db, qr)
        with pytest.raises(QrError):
            verify_qr(db, qr.school_id, qr.qr_type, qr.subject_id, token)
    finally:
        db.close()
    # leave it usable for the rest of the suite / demo data
    _rotate_via_api(student["id"], _login("schooladmin", "school123"))


def _rotate_via_api(student_id: int, headers: dict) -> None:
    response = client.post(f"{BASE}/qr/students/{student_id}/rotate", headers=headers)
    assert response.status_code == 200, response.text


def test_unknown_subject_is_rejected(student: dict):
    db = SessionLocal()
    try:
        with pytest.raises(QrError):
            verify_qr(db, student["school_id"], "student", 999999, "0" * 16)
        with pytest.raises(QrError):
            verify_qr(db, student["school_id"], "nonsense", 1, "0" * 16)
    finally:
        db.close()


# --------------------------------------------------------------------------- #
# 3. Staff API
# --------------------------------------------------------------------------- #
def test_staff_can_read_their_student_qr(admin: dict, student: dict):
    response = client.get(f"{BASE}/qr/students/{student['id']}", headers=admin)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["qr_type"] == "student"
    assert body["is_active"] is True
    assert body["path"].startswith(f"/s/{student['school_id']}/student/{student['id']}/")
    assert body["url"].startswith("http")


def test_qr_image_is_a_png(admin: dict, student: dict):
    response = client.get(f"{BASE}/qr/students/{student['id']}/image", headers=admin)
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "image/png"
    assert response.content.startswith(b"\x89PNG")


def test_qr_requires_authentication():
    assert client.get(f"{BASE}/qr/students/1").status_code in (401, 403)
    assert client.post(f"{BASE}/qr/students/1/rotate").status_code in (401, 403)


def test_teacher_can_view_but_not_manage(admin: dict, teacher: dict, student: dict):
    view = client.get(f"{BASE}/qr/students/{student['id']}", headers=teacher)
    assert view.status_code == 200, view.text

    manage = client.post(f"{BASE}/qr/students/{student['id']}/rotate", headers=teacher)
    assert manage.status_code == 403
    assert "manage_qrcode" in manage.json()["detail"]


def test_another_schools_student_is_404(admin: dict, student: dict):
    response = client.get(f"{BASE}/qr/students/999999", headers=admin)
    assert response.status_code == 404


# --------------------------------------------------------------------------- #
# 4. Public scan page
# --------------------------------------------------------------------------- #
def _admin_qr_path(student_id: int, admin: dict) -> str:
    response = client.get(f"{BASE}/qr/students/{student_id}", headers=admin)
    assert response.status_code == 200, response.text
    return response.json()["path"]


def test_scan_page_returns_html_with_public_fields_only(admin: dict, student: dict):
    path = _admin_qr_path(student["id"], admin)
    response = _scan(path)
    assert response.status_code == 200, response.text
    assert "text/html" in response.headers["content-type"]
    html = response.text

    assert student["first_name"] in html
    assert student["student_id"] in html
    assert "Fee Information" in html
    assert "Attendance" in html or "Fee Information" in html

    # private fields must never appear on the public page
    for secret_key in ("father_name", "phone", "address", "cnic"):
        secret = student.get(secret_key)
        if secret:
            assert secret not in html, f"{secret_key} leaked on the public QR page"


def test_scan_page_needs_the_right_token(admin: dict, student: dict):
    path = _admin_qr_path(student["id"], admin)
    wrong = path.rsplit("/", 1)[0] + "/" + "0" * MAC_LENGTH
    response = _scan(wrong)
    assert response.status_code == 404
    assert "does not match" in response.text


def test_scan_page_rejects_an_unknown_qr_type(admin: dict, student: dict):
    path = _admin_qr_path(student["id"], admin)
    school_id, _, subject_id, token = path.strip("/").split("/")[1:]
    response = _scan(f"/s/{school_id}/nonsense/{subject_id}/{token}")
    assert response.status_code == 404


def test_scan_page_cannot_cross_tenants(admin: dict, student: dict):
    """A token minted for school 1 must not resolve under another school id."""
    path = _admin_qr_path(student["id"], admin)
    school_id, qr_type, subject_id, token = path.strip("/").split("/")[1:]
    response = _scan(f"/s/{int(school_id) + 1}/{qr_type}/{subject_id}/{token}")
    assert response.status_code == 404


def test_scan_page_is_not_cached(admin: dict, student: dict):
    path = _admin_qr_path(student["id"], admin)
    response = _scan(path)
    assert response.headers.get("cache-control") == "no-store"


def test_rotate_and_revoke_over_the_api(admin: dict, student: dict):
    original = _admin_qr_path(student["id"], admin)

    rotated = client.post(f"{BASE}/qr/students/{student['id']}/rotate", headers=admin)
    assert rotated.status_code == 200, rotated.text
    new_path = rotated.json()["path"]
    assert new_path != original
    assert _scan(original).status_code == 404
    assert _scan(new_path).status_code == 200

    revoked = client.post(f"{BASE}/qr/students/{student['id']}/revoke", headers=admin)
    assert revoked.status_code == 200, revoked.text
    assert revoked.json()["is_active"] is False
    dead = _scan(revoked.json()["path"])
    assert dead.status_code == 404
    assert "revoked" in dead.text

    # restore a working QR for the demo data
    assert client.post(f"{BASE}/qr/students/{student['id']}/rotate", headers=admin).status_code == 200
    assert _scan(_admin_qr_path(student["id"], admin)).status_code == 200


# --------------------------------------------------------------------------- #
# 5. Invoice + receipt QRs, PDF embedding
# --------------------------------------------------------------------------- #
def test_invoice_qr_page_shows_that_invoice(admin: dict, invoice: int):
    response = client.get(f"{BASE}/qr/invoices/{invoice}", headers=admin)
    assert response.status_code == 200, response.text
    path = response.json()["path"]
    assert f"/invoice/{invoice}/" in path

    page = _scan(path)
    assert page.status_code == 200
    assert "Fee Invoice" in page.text
    assert TEST_INVOICE_NUMBER in page.text
    assert "2027-03" in page.text


def test_invoice_qr_rejects_unknown_invoice(admin: dict):
    response = client.get(f"{BASE}/qr/invoices/999999", headers=admin)
    assert response.status_code == 404


def test_payment_qr_marks_the_receipt_verified(admin: dict, invoice: int):
    payment = client.post(
        f"{BASE}/fee-payments/",
        json={
            "invoice_id": invoice,
            "amount_paid": 200.0,
            "payment_date": "2027-03-05",
            "payment_method": "cash",
        },
        headers=admin,
    )
    assert payment.status_code == 201, payment.text
    payment_id = payment.json()["id"]

    response = client.get(f"{BASE}/qr/payments/{payment_id}", headers=admin)
    assert response.status_code == 200, response.text
    page = _scan(response.json()["path"])
    assert page.status_code == 200
    assert "Payment Receipt" in page.text
    assert "VERIFIED" in page.text

    client.delete(f"{BASE}/fee-payments/{payment_id}", headers=admin)


def test_receipt_pdf_embeds_a_qr_image(admin: dict, invoice: int):
    response = client.get(f"{BASE}/fee-invoices/{invoice}/receipt-pdf", headers=admin)
    assert response.status_code == 200, response.text
    assert response.content.startswith(b"%PDF")
    assert b"/Subtype /Image" in response.content, "the invoice QR should be embedded in the receipt PDF"


def test_fee_slip_pdf_embeds_a_qr_image(admin: dict, student: dict):
    response = client.get(f"{BASE}/fee-invoices/students/{student['id']}/fee-slip", headers=admin)
    assert response.status_code == 200, response.text
    assert response.content.startswith(b"%PDF")
    assert b"/Subtype /Image" in response.content, "the student QR should be embedded in the fee slip PDF"
