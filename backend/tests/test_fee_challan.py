"""End-to-end tests for the fee challan (3-copy PSID voucher) module.

Run from the backend directory:

    python -m pytest tests/test_fee_challan.py -v

The suite creates its own invoices for a far-future billing month
(``FUTURE_PERIOD``) inside school 1, exercises the whole life-cycle
(generate -> settle -> bank callback -> inquiry -> PDF) and removes everything
it created, so it can be re-run safely against the dev database.
"""

from __future__ import annotations

import re
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.core.database import SessionLocal
from app.main import app
from app.models.academic_year import AcademicYear
from app.models.fee_challan import FeeChallan, FeeChallanInvoice
from app.models.fee_invoice import FeeInvoice
from app.models.fee_payment import FeePayment
from app.models.school import School
from app.models.student import Student
from app.services.gateway import get_mock_gateway
from app.services.psid import (
    PsidError,
    generate_psid,
    normalize_campus_code,
    parse_period,
    psid_blocks,
    validate_psid,
)

BASE = "/api/v1"
FUTURE_PERIOD = "2027-01"

client = TestClient(app)


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def _login(username: str, password: str) -> dict:
    response = client.post(f"{BASE}/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, f"login {username} failed: {response.status_code} {response.text}"
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _fresh_challan(admin: dict, student_id: int) -> dict:
    """Return an OPEN challan for the test student/month, wiping any prior state.

    Every test therefore starts from the same voucher no matter what the
    previous test did to it (paid, cancelled, partially settled, ...).
    """
    listing = client.get(
        f"{BASE}/fee-challans/", params={"student_id": student_id, "period": FUTURE_PERIOD, "limit": 10}, headers=admin
    ).json()
    for existing in listing:
        _wipe_challan(existing["id"])
    # the mock 1Bill gateway remembers PSIDs process-wide - start each test from
    # a clean gateway so a previous test's payment never leaks into this one.
    get_mock_gateway().reset()

    response = client.post(
        f"{BASE}/fee-challans/",
        json={"student_id": student_id, "period": FUTURE_PERIOD},
        headers=admin,
    )
    assert response.status_code == 201, response.text
    return response.json()


def _wipe_challan(challan_id: int) -> None:
    """Delete a challan and reverse every payment it collected (test hygiene)."""
    db = SessionLocal()
    challan = db.get(FeeChallan, challan_id)
    if not challan:
        db.close()
        return
    for link in list(db.query(FeeChallanInvoice).filter(FeeChallanInvoice.challan_id == challan.id).all()):
        invoice = db.get(FeeInvoice, link.invoice_id)
        if invoice:
            for payment in list(invoice.payments):
                invoice.paid_amount = max((invoice.paid_amount or 0.0) - payment.amount_paid, 0.0)
                invoice.status = "pending" if invoice.paid_amount <= 0 else "partially_paid"
                db.delete(payment)
    db.query(FeeChallanInvoice).filter(FeeChallanInvoice.challan_id == challan.id).delete(synchronize_session=False)
    db.query(FeePayment).filter(FeePayment.challan_id == challan.id).update(
        {"challan_id": None}, synchronize_session=False
    )
    db.delete(challan)
    db.commit()
    db.close()


@pytest.fixture(scope="module")
def admin() -> dict:
    return _login("schooladmin", "school123")


@pytest.fixture(scope="module")
def teacher() -> dict:
    return _login("teacher1", "teacher123")


@pytest.fixture(scope="module")
def context():
    """Create the two test invoices plus the school/student fixtures."""
    db = SessionLocal()
    # purge leftovers from an interrupted earlier run so the suite is self-healing
    stale = db.query(FeeInvoice).filter(FeeInvoice.invoice_number.in_(["TEST-CHL-A", "TEST-CHL-B"])).all()
    for invoice in stale:
        db.query(FeePayment).filter(FeePayment.invoice_id == invoice.id).delete(synchronize_session=False)
        for link in db.query(FeeChallanInvoice).filter(FeeChallanInvoice.invoice_id == invoice.id).all():
            db.delete(link)
        db.delete(invoice)
    db.query(FeeChallan).filter(FeeChallan.period == FUTURE_PERIOD).delete(synchronize_session=False)
    db.commit()

    school = db.query(School).filter(School.id == 1).first()
    assert school is not None, "school 1 must exist (run seed.py first)"
    academic_year = (
        db.query(AcademicYear).filter(AcademicYear.school_id == school.id, AcademicYear.is_current.is_(True)).first()
    )
    assert academic_year is not None, "an academic year must be marked current"

    student = (
        db.query(Student)
        .filter(Student.school_id == school.id, Student.enrollment_status == "active")
        .order_by(Student.id.asc())
        .first()
    )
    assert student is not None, "at least one active student is required"

    invoice_a = FeeInvoice(
        invoice_number="TEST-CHL-A",
        base_amount=5000.0,
        discount_amount=0.0,
        amount=5000.0,
        paid_amount=0.0,
        due_date=date(2027, 1, 10),
        status="pending",
        student_id=student.id,
        period=FUTURE_PERIOD,
        academic_year_id=academic_year.id,
        school_id=school.id,
    )
    invoice_b = FeeInvoice(
        invoice_number="TEST-CHL-B",
        base_amount=1500.0,
        discount_amount=0.0,
        amount=1500.0,
        paid_amount=0.0,
        due_date=date(2027, 1, 10),
        status="pending",
        student_id=student.id,
        period=FUTURE_PERIOD,
        academic_year_id=academic_year.id,
        school_id=school.id,
    )
    db.add_all([invoice_a, invoice_b])
    db.commit()
    ids = {
        "school_id": school.id,
        "campus_code": school.campus_code,
        "student_id": student.id,
        "invoice_a": invoice_a.id,
        "invoice_b": invoice_b.id,
    }
    db.close()
    yield ids

    # ---- cleanup: everything this suite created ----
    db = SessionLocal()
    for challan in db.query(FeeChallan).filter(FeeChallan.student_id == ids["student_id"]).all():
        db.query(FeeChallanInvoice).filter(FeeChallanInvoice.challan_id == challan.id).delete(synchronize_session=False)
        db.query(FeePayment).filter(FeePayment.challan_id == challan.id).update(
            {"challan_id": None}, synchronize_session=False
        )
        db.delete(challan)
    for invoice_id in (ids["invoice_a"], ids["invoice_b"]):
        db.query(FeePayment).filter(FeePayment.invoice_id == invoice_id).delete(synchronize_session=False)
        invoice = db.get(FeeInvoice, invoice_id)
        if invoice:
            db.delete(invoice)
    db.commit()
    db.close()


def _expected_psid(context: dict, period: str = FUTURE_PERIOD) -> str:
    return generate_psid(context["campus_code"], period, context["student_id"], school_id=context["school_id"])


# --------------------------------------------------------------------------- #
# 1. PSID formula (pure unit tests - no database, no HTTP)
# --------------------------------------------------------------------------- #
def test_psid_is_exactly_15_digits_and_numeric():
    psid = generate_psid("101", "2026-09", 4812, school_id=1)
    assert psid == "101260900004812"
    assert len(psid) == 15
    assert psid.isdigit()
    assert validate_psid(psid)


def test_psid_blocks_are_labelled():
    assert psid_blocks("101260900004812") == {
        "campus": "101",
        "year": "26",
        "month": "09",
        "student": "00004812",
    }


def test_psid_is_deterministic():
    assert generate_psid("101", "2026-09", 4812) == generate_psid("101", "2026-09", 4812)


def test_psid_differs_per_month_and_student():
    jan = generate_psid("101", "2027-01", 42)
    feb = generate_psid("101", "2027-02", 42)
    other = generate_psid("101", "2027-01", 43)
    assert len({jan, feb, other}) == 3


def test_psid_rejects_bad_period_and_bad_student():
    with pytest.raises(PsidError):
        generate_psid("101", "2027-13", 1)
    with pytest.raises(PsidError):
        generate_psid("101", "Jan 2027", 1)
    with pytest.raises(PsidError):
        generate_psid("101", "2027-01", 0)
    with pytest.raises(PsidError):
        generate_psid("101", "2027-01", 10**9)


def test_campus_code_normalisation_and_validation():
    assert normalize_campus_code("7") == "007"
    assert normalize_campus_code("101") == "101"
    assert normalize_campus_code(None, school_id=5) == "005"
    with pytest.raises(PsidError):
        normalize_campus_code("ABC")
    with pytest.raises(PsidError):
        normalize_campus_code("1234")
    with pytest.raises(PsidError):
        normalize_campus_code(None, school_id=None)


def test_validate_psid_rejects_letters_and_wrong_length():
    assert not validate_psid("ABC12345678901")
    assert not validate_psid("1012609000048120")
    assert not validate_psid("")
    assert validate_psid("101260900004812")


def test_parse_period():
    assert parse_period("2026-12") == (2026, 12)
    with pytest.raises(PsidError):
        parse_period("2026-00")


# --------------------------------------------------------------------------- #
# 2. Challan generation
# --------------------------------------------------------------------------- #
def test_generate_challan_builds_expected_psid(admin: dict, context: dict):
    challan = _fresh_challan(admin, context["student_id"])
    assert challan["psid"] == _expected_psid(context)
    assert len(challan["psid"]) == 15
    assert challan["amount"] == pytest.approx(6500.0)  # 5000 + 1500
    assert challan["status"] == "pending"
    assert challan["invoice_count"] == 2
    assert challan["period"] == FUTURE_PERIOD
    assert challan["challan_number"].startswith("CHL-1-202701-")


def test_challan_is_idempotent_for_the_same_student_and_month(admin: dict, context: dict):
    first = _fresh_challan(admin, context["student_id"])
    second_response = client.post(
        f"{BASE}/fee-challans/",
        json={"student_id": context["student_id"], "period": FUTURE_PERIOD},
        headers=admin,
    )
    assert second_response.status_code == 201
    second = second_response.json()
    assert first["id"] == second["id"], "generating twice must return the same voucher"
    assert first["psid"] == second["psid"]


def test_challan_detail_lists_linked_invoices(admin: dict, context: dict):
    challan = _fresh_challan(admin, context["student_id"])
    response = client.get(f"{BASE}/fee-challans/{challan['id']}", headers=admin)
    assert response.status_code == 200, response.text
    detail = response.json()
    assert {i["invoice_number"] for i in detail["invoices"]} == {"TEST-CHL-A", "TEST-CHL-B"}
    assert detail["balance"] == pytest.approx(6500.0)
    assert detail["class_name"]


def test_teacher_cannot_generate_challans(teacher: dict, context: dict):
    response = client.post(
        f"{BASE}/fee-challans/",
        json={"student_id": context["student_id"], "period": FUTURE_PERIOD},
        headers=teacher,
    )
    assert response.status_code == 403, response.text
    assert "create_feechallan" in response.json()["detail"]


def test_unauthenticated_requests_are_rejected():
    response = client.get(f"{BASE}/fee-challans/")
    assert response.status_code in (401, 403)


def test_generation_without_invoices_is_a_400(admin: dict):
    db = SessionLocal()
    student = db.query(Student).filter(Student.enrollment_status == "active").order_by(Student.id.desc()).first()
    db.close()
    response = client.post(
        f"{BASE}/fee-challans/",
        json={"student_id": student.id, "period": "2031-07"},
        headers=admin,
    )
    assert response.status_code == 400


def test_bulk_generation_finds_our_student(admin: dict, context: dict):
    response = client.post(
        f"{BASE}/fee-challans/generate",
        json={"period": FUTURE_PERIOD, "class_id": None, "section_id": None},
        headers=admin,
    )
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["period"] == FUTURE_PERIOD
    assert result["created"] + result["updated"] >= 1
    ours = [
        c
        for c in client.get(
            f"{BASE}/fee-challans/", params={"period": FUTURE_PERIOD, "limit": 500}, headers=admin
        ).json()
        if c["student_id"] == context["student_id"]
    ]
    assert len(ours) == 1, "one student must have exactly one challan per month"


# --------------------------------------------------------------------------- #
# 3. Settlement
# --------------------------------------------------------------------------- #
def test_partial_then_full_settlement(admin: dict, context: dict):
    challan = _fresh_challan(admin, context["student_id"])

    response = client.post(
        f"{BASE}/fee-challans/{challan['id']}/settle",
        json={"amount": 2500.0, "payment_method": "cash", "payment_date": "2027-01-05"},
        headers=admin,
    )
    assert response.status_code == 200, response.text
    partial = response.json()
    assert partial["paid_amount"] == pytest.approx(2500.0)
    assert partial["balance"] == pytest.approx(4000.0)
    assert partial["status"] == "partially_paid"

    response = client.post(
        f"{BASE}/fee-challans/{challan['id']}/settle",
        json={"amount": 4000.0, "payment_method": "cash", "payment_date": "2027-01-06"},
        headers=admin,
    )
    assert response.status_code == 200, response.text
    settled = response.json()
    assert settled["status"] == "paid"
    assert settled["balance"] == pytest.approx(0.0)

    detail = client.get(f"{BASE}/fee-challans/{challan['id']}", headers=admin).json()
    assert all(i["status"] == "paid" for i in detail["invoices"])

    again = client.post(
        f"{BASE}/fee-challans/{challan['id']}/settle",
        json={"amount": 100.0, "payment_method": "cash"},
        headers=admin,
    )
    assert again.status_code == 400


def test_overpaying_is_capped_at_the_outstanding_balance(admin: dict, context: dict):
    challan = _fresh_challan(admin, context["student_id"])
    response = client.post(
        f"{BASE}/fee-challans/{challan['id']}/settle",
        json={"amount": 999999.0, "payment_method": "cash"},
        headers=admin,
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "paid"
    assert response.json()["paid_amount"] == pytest.approx(6500.0)


# --------------------------------------------------------------------------- #
# 4. Bank gateway (mock 1Bill): status page, callback, inquiry, simulator
# --------------------------------------------------------------------------- #
def test_status_endpoint_is_public_and_returns_psid_info(admin: dict, context: dict):
    challan = _fresh_challan(admin, context["student_id"])
    response = client.get(f"{BASE}/fee-challans/status/{challan['psid']}")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["psid"] == challan["psid"]
    assert body["status"] == challan["status"]
    assert body["school_name"]
    assert body["student_name"]

    assert client.get(f"{BASE}/fee-challans/status/123").status_code == 400
    assert client.get(f"{BASE}/fee-challans/status/999999999999999").status_code == 404


def test_bank_callback_settles_the_challan(admin: dict, context: dict):
    challan = _fresh_challan(admin, context["student_id"])
    response = client.post(
        f"{BASE}/webhooks/1bill/callback",
        json={"PSID": challan["psid"], "STATUS": "PAID", "AMOUNT": 6500.0, "TRANSID": "BANK-TRN-001"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["RESULT"] == "paid"

    detail = client.get(f"{BASE}/fee-challans/{challan['id']}", headers=admin).json()
    assert detail["status"] == "paid"
    assert detail["paid_amount"] == pytest.approx(6500.0)
    assert detail["gateway_status"] == "paid"
    assert detail["gateway_ref"] == "BANK-TRN-001"
    assert all(i["status"] == "paid" for i in detail["invoices"])


def test_bank_callback_is_idempotent(admin: dict, context: dict):
    challan = _fresh_challan(admin, context["student_id"])
    payload = {"PSID": challan["psid"], "STATUS": "PAID", "AMOUNT": 6500.0, "TRANSID": "BANK-TRN-002"}
    assert client.post(f"{BASE}/webhooks/1bill/callback", json=payload).status_code == 200
    assert client.post(f"{BASE}/webhooks/1bill/callback", json=payload).status_code == 200  # bank retry

    detail = client.get(f"{BASE}/fee-challans/{challan['id']}", headers=admin).json()
    assert detail["paid_amount"] == pytest.approx(6500.0), "a retried callback must never double-credit"


def test_callback_for_unknown_psid_is_acknowledged():
    response = client.post(
        f"{BASE}/webhooks/1bill/callback",
        json={"PSID": "000000000000000", "STATUS": "PAID", "AMOUNT": 100.0},
    )
    assert response.status_code == 200
    assert response.json()["DETAIL"] == "PSID not found"


def test_simulator_pays_the_challan(admin: dict, context: dict):
    challan = _fresh_challan(admin, context["student_id"])
    response = client.post(
        f"{BASE}/1bill/simulate-payment",
        json={"psid": challan["psid"], "bank_ref": "ATM-777"},
        headers=admin,
    )
    assert response.status_code == 200, response.text
    assert response.json()["RESULT"] == "paid"

    detail = client.get(f"{BASE}/fee-challans/{challan['id']}", headers=admin).json()
    assert detail["status"] == "paid"
    assert detail["gateway_ref"] == "ATM-777"
    assert detail["payment_method"] == "bank"


def test_inquiry_settles_after_the_bank_has_paid(admin: dict, context: dict):
    challan = _fresh_challan(admin, context["student_id"])

    # not paid yet -> inquiry reports pending and does not settle
    body = client.post(f"{BASE}/fee-challans/{challan['id']}/inquiry", headers=admin).json()
    assert body["settled"] is False
    assert body["status"] == "pending"

    # pay through the simulator, then inquiry confirms settlement
    client.post(f"{BASE}/1bill/simulate-payment", json={"psid": challan["psid"]}, headers=admin)
    body = client.post(f"{BASE}/fee-challans/{challan['id']}/inquiry", headers=admin).json()
    assert body["settled"] is True
    assert body["status"] == "paid"
    assert body["gateway_status"] == "paid"


def test_gateway_health_is_public():
    response = client.get(f"{BASE}/1bill/health")
    assert response.status_code == 200
    body = response.json()
    assert body["gateway"] == "mock"
    assert body["simulator"] is True


# --------------------------------------------------------------------------- #
# 5. Ad-hoc counter payments keep the voucher in step
# --------------------------------------------------------------------------- #
def test_cash_payment_created_elsewhere_updates_the_open_challan(admin: dict, context: dict):
    challan = _fresh_challan(admin, context["student_id"])
    response = client.post(
        f"{BASE}/fee-payments/",
        json={
            "invoice_id": context["invoice_b"],
            "amount_paid": 1500.0,
            "payment_date": "2027-01-04",
            "payment_method": "cash",
        },
        headers=admin,
    )
    assert response.status_code == 201, response.text
    payment_id = response.json()["id"]

    detail = client.get(f"{BASE}/fee-challans/{challan['id']}", headers=admin).json()
    assert detail["paid_amount"] == pytest.approx(1500.0)
    assert detail["status"] == "partially_paid"

    client.delete(f"{BASE}/fee-payments/{payment_id}", headers=admin)
    detail = client.get(f"{BASE}/fee-challans/{challan['id']}", headers=admin).json()
    assert detail["paid_amount"] == pytest.approx(0.0)
    assert detail["status"] == "pending"


# --------------------------------------------------------------------------- #
# 6. Cancel
# --------------------------------------------------------------------------- #
def test_cancel_unpaid_challan(admin: dict, context: dict):
    challan = _fresh_challan(admin, context["student_id"])
    response = client.post(
        f"{BASE}/fee-challans/{challan['id']}/cancel",
        json={"reason": "duplicate voucher"},
        headers=admin,
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "cancelled"

    settle = client.post(
        f"{BASE}/fee-challans/{challan['id']}/settle",
        json={"amount": 100.0, "payment_method": "cash"},
        headers=admin,
    )
    assert settle.status_code == 400


# --------------------------------------------------------------------------- #
# 7. Summary + PDF
# --------------------------------------------------------------------------- #
def test_summary_reports_totals_for_the_period(admin: dict, context: dict):
    _fresh_challan(admin, context["student_id"])
    response = client.get(f"{BASE}/fee-challans/summary", params={"period": FUTURE_PERIOD}, headers=admin)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["period"] == FUTURE_PERIOD
    assert body["count"] >= 1
    assert body["total_amount"] >= 6500.0
    assert body["outstanding"] >= 0


def test_pdf_downloads_as_a_valid_document(admin: dict, context: dict):
    challan = _fresh_challan(admin, context["student_id"])
    response = client.get(f"{BASE}/fee-challans/{challan['id']}/pdf", headers=admin)
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/pdf"
    assert response.content.startswith(b"%PDF")
    assert len(response.content) > 2000
    assert "challan-" in response.headers.get("content-disposition", "")
    # all three copies (bank / student / office) must fit on a single A4 sheet
    page_objects = len(re.findall(rb"/Type\s*/Page[^s]", response.content))
    assert page_objects == 1, f"expected one page, found {page_objects}"
