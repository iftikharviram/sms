"""Bank account details printed on the 3-copy fee challan.

A parent who would rather transfer than walk into a bank needs the school's
account number on the voucher itself. This pins both halves of that:

 * the details ARE printed - on all three copies, so each detached piece
   still says where the money goes - while the sheet stays one A4 page,
   even when a copy is nearly full (see the dense-voucher test at the end);
 * a school with no usable bank account gets NOTHING printed there rather
   than an empty label.

The selection rule matters as much as the printing: `ensure_accounts` creates
a *blank* default `Bank Account` row on first use, so taking "the default"
without checking it has a number would mask a real account the school filled
in later on a non-default row, and the number would never reach the sheet.

Runs as `admin` (school 1) rather than `schooladmin` - the latter is the
account this environment never re-seeded, which is why the neighbouring
fee-challan suite errors instead of passing.

Everything created here (one throwaway challan, any bank rows) is removed
again, so the seeded voucher, the seeded `Bank Account` row and the row-count
baselines are left exactly as they were.
"""

from __future__ import annotations

import re
import zlib
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.core.database import SessionLocal
from app.main import app
from app.models.academic_year import AcademicYear
from app.models.fee_challan import FeeChallan, FeeChallanInvoice
from app.models.fee_invoice import FeeInvoice
from app.models.financial import FinancialAccount
from app.models.student import Student
from app.services.ledger import bank_payment_details

BASE = "/api/v1"
TEST_CHALLAN_NO = "CHL-TEST-BANK-0001"
TEST_PSID = "000000000000099"
# A second voucher, linked to five items, for the density test at the end.
DENSE_CHALLAN_NO = "CHL-TEST-BANK-DENSE"
DENSE_PSID = "000000000000098"

client = TestClient(app)


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def _pdf_text(data: bytes) -> str:
    """Pull the visible strings out of a ReportLab PDF.

    ReportLab writes page content into Flate-compressed streams (optionally
    ASCII85-wrapped first), so the text cannot be grepped off the raw bytes.
    """
    pieces: list[str] = []
    for match in re.finditer(rb"stream\r?\n(.*?)endstream", data, re.S):
        raw = match.group(1).rstrip(b"\r\n")
        for candidate in (raw, _try_a85(raw)):
            if candidate is None:
                continue
            try:
                stream = zlib.decompress(candidate)
            except zlib.error:
                continue
            for lit in re.finditer(rb"\((?:[^()\\]|\\.)*\)", stream):
                chunk = lit.group(0)[1:-1]
                pieces.append(re.sub(rb"\\([()\\])", rb"\1", chunk).decode("latin-1"))
            break
    return " ".join(pieces)


def _try_a85(raw: bytes):
    try:
        import base64

        return base64.a85decode(raw, adobe=True)
    except Exception:  # noqa: BLE001 - not an ASCII85 stream, just move on
        return None


def _page_count(data: bytes) -> int:
    return data.count(b"/Type /Page") - data.count(b"/Type /Pages")


class BankRows:
    """Throwaway `financial_accounts` rows, removed again on teardown.

    Kept in one place so a test can set up any combination - blank default,
    numbered non-default - without each test re-implementing cleanup, and so
    a failing assertion still leaves the database clean.
    """

    def __init__(self) -> None:
        self._ids: list[int] = []
        self._n = 0

    def create(self, **fields) -> int:
        self._n += 1
        db = SessionLocal()
        row = FinancialAccount(
            school_id=1,
            name=f"CHALLAN TEST BANK {self._n}",
            account_type="bank",
            opening_balance=0.0,
            is_active=True,
            **fields,
        )
        db.add(row)
        db.commit()
        row_id = row.id
        db.close()
        self._ids.append(row_id)
        return row_id

    def set(self, row_id: int, **fields) -> None:
        db = SessionLocal()
        row = db.get(FinancialAccount, row_id)
        for key, value in fields.items():
            setattr(row, key, value)
        db.commit()
        db.close()

    def cleanup(self) -> None:
        if not self._ids:
            return
        db = SessionLocal()
        db.query(FinancialAccount).filter(FinancialAccount.id.in_(self._ids)).delete(synchronize_session=False)
        db.commit()
        db.close()
        self._ids.clear()


@pytest.fixture()
def admin() -> dict:
    response = client.post(f"{BASE}/auth/login", json={"username": "admin", "password": "admin123"})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture()
def banks() -> BankRows:
    rows = BankRows()

    # The "prints nothing" tests need there to be NO usable account for
    # school 1. A dev who has configured a real one would otherwise make them
    # fail for a reason that is not a defect, so blank whatever is there for
    # the duration of the test and put it back afterwards.
    db = SessionLocal()
    existing = (
        db.query(FinancialAccount)
        .filter(
            FinancialAccount.school_id == 1,
            FinancialAccount.account_type == "bank",
            FinancialAccount.account_number.isnot(None),
        )
        .all()
    )
    saved = [(row.id, row.bank_name, row.account_number) for row in existing]
    for row in existing:
        row.account_number = None
    db.commit()
    db.close()

    yield rows

    rows.cleanup()
    if saved:
        db = SessionLocal()
        for row_id, name, number in saved:
            row = db.get(FinancialAccount, row_id)
            if row is not None:
                row.bank_name, row.account_number = name, number
        db.commit()
        db.close()


@pytest.fixture()
def challan_id() -> int:
    """A throwaway voucher in school 1, removed again on teardown."""
    db = SessionLocal()
    # Clear residue from an earlier run that died before its teardown.
    stale = db.query(FeeChallan).filter(FeeChallan.challan_number == TEST_CHALLAN_NO).all()
    for row in stale:
        db.query(FeeChallanInvoice).filter(FeeChallanInvoice.challan_id == row.id).delete(synchronize_session=False)
        db.delete(row)

    student = db.query(Student).filter(Student.school_id == 1, Student.enrollment_status == "active").first()
    year = db.query(AcademicYear).order_by(AcademicYear.id).first()
    assert student is not None, "school 1 has no active student to bill"
    assert year is not None, "no academic year to attach the challan to"

    row = FeeChallan(
        school_id=1,
        student_id=student.id,
        academic_year_id=year.id,
        period="2099-06",
        psid=TEST_PSID,
        challan_number=TEST_CHALLAN_NO,
        amount=1500.0,
        paid_amount=0.0,
        due_date=date(2099, 6, 10),
        status="pending",
    )
    db.add(row)
    db.commit()
    created = row.id
    db.close()

    yield created

    db = SessionLocal()
    db.query(FeeChallanInvoice).filter(FeeChallanInvoice.challan_id == created).delete(synchronize_session=False)
    db.query(FeeChallan).filter(FeeChallan.id == created).delete(synchronize_session=False)
    db.commit()
    db.close()


@pytest.fixture()
def dense_challan_id() -> int:
    """A voucher linked to several items, so a copy is nearly full.

    The page-count guarantee is only interesting at the limit: three copies of
    a sparse sheet have room to spare, while three copies of a five-item sheet
    plus the deposit line is what actually overflowed onto a second page in
    production. Invoices are only *linked* here - never modified - and the
    links are removed again with the voucher.
    """
    db = SessionLocal()
    stale = db.query(FeeChallan).filter(FeeChallan.challan_number == DENSE_CHALLAN_NO).all()
    for row in stale:
        db.query(FeeChallanInvoice).filter(FeeChallanInvoice.challan_id == row.id).delete(synchronize_session=False)
        db.delete(row)
    db.commit()

    student = db.query(Student).filter(Student.school_id == 1, Student.enrollment_status == "active").first()
    year = db.query(AcademicYear).order_by(AcademicYear.id).first()
    assert student is not None and year is not None, "school 1 has nothing to bill"
    items = db.query(FeeInvoice).filter(FeeInvoice.student_id == student.id).order_by(FeeInvoice.id).limit(5).all()
    assert len(items) >= 4, "need a student with several items to make a copy dense"

    row = FeeChallan(
        school_id=1,
        student_id=student.id,
        academic_year_id=year.id,
        period="2099-07",
        psid=DENSE_PSID,
        challan_number=DENSE_CHALLAN_NO,
        amount=sum(max(i.amount - (i.paid_amount or 0.0), 0.0) for i in items),
        paid_amount=0.0,
        due_date=date(2099, 7, 10),
        status="pending",
    )
    db.add(row)
    db.flush()
    for item in items:
        db.add(FeeChallanInvoice(challan_id=row.id, invoice_id=item.id))
    db.commit()
    created = row.id
    db.close()

    yield created

    db = SessionLocal()
    db.query(FeeChallanInvoice).filter(FeeChallanInvoice.challan_id == created).delete(synchronize_session=False)
    db.query(FeeChallan).filter(FeeChallan.id == created).delete(synchronize_session=False)
    db.commit()
    db.close()


def _download(admin: dict, challan: int) -> tuple[str, int]:
    response = client.get(f"{BASE}/fee-challans/{challan}/pdf", headers=admin)
    assert response.status_code == 200, response.text[:300]
    assert response.content.startswith(b"%PDF"), "not a PDF"
    return _pdf_text(response.content), _page_count(response.content)


# --------------------------------------------------------------------------- #
# 1. printed when the school has an account
# --------------------------------------------------------------------------- #
def test_bank_account_is_printed_on_every_copy(admin: dict, banks: BankRows, challan_id: int):
    banks.create(bank_name="Habib Bank Limited", account_number="1234567890123456", is_default=True)

    text, pages = _download(admin, challan_id)

    assert "1234567890123456" in text, "account number missing from the sheet"
    assert "Habib Bank Limited" in text, "bank name missing from the sheet"
    assert "Deposit in" in text, "the label that makes the line readable is missing"
    assert "A/C No." in text, "the number is not marked as an account number"
    # Three copies share one sheet; each detached piece must carry it alone.
    assert text.count("1234567890123456") == 3, "not printed on all three copies"
    # The extra line must not push a copy onto a second page.
    assert pages == 1, f"sheet grew to {pages} A4 pages"
    # The PSID - the other way to pay - is still there.
    assert TEST_PSID in text


def test_blank_bank_account_prints_nothing(admin: dict, banks: BankRows, challan_id: int):
    """The seeded state: a bank row exists but was never given a number.

    The `banks` fixture also blanks any account a developer configured on
    school 1, so "no usable account" holds regardless of local setup - and
    whether the database has one blank row or none at all, the helper
    returns None and the sheet carries no line.
    """
    banks.create(bank_name="Allied Bank", account_number=None, is_default=True)

    text, pages = _download(admin, challan_id)

    assert "Deposit in" not in text, "an empty label was printed"
    assert "Allied Bank" not in text, "a bank name was printed without a number"
    assert "A/C No." not in text
    assert pages == 1
    assert TEST_PSID in text, "the PSID must still print"


# --------------------------------------------------------------------------- #
# 2. which account wins
# --------------------------------------------------------------------------- #
def test_blank_default_does_not_mask_a_numbered_account(admin: dict, banks: BankRows, challan_id: int):
    """The bug the selection rule exists to prevent.

    `ensure_accounts` auto-creates a *blank* default row. If selection took
    "the default" first and only then checked for a number, this school would
    print nothing even though it has a perfectly good account configured.
    """
    banks.create(account_number=None, is_default=True)  # the auto-created shape
    banks.create(bank_name="Meezan Bank", account_number="555666777888999", is_default=False)

    text, pages = _download(admin, challan_id)

    assert "555666777888999" in text, "the only usable account was masked by a blank default"
    assert "Meezan Bank" in text
    assert pages == 1


def test_default_numbered_account_is_preferred(admin: dict, banks: BankRows, challan_id: int):
    banks.create(bank_name="HBL", account_number="111111111111111", is_default=True)
    banks.create(bank_name="UBL", account_number="222222222222222", is_default=False)

    text, _pages = _download(admin, challan_id)

    assert "111111111111111" in text, "the default account should win"
    assert "222222222222222" not in text, "a second account leaked onto the sheet"


def test_surrounding_whitespace_is_trimmed(admin: dict, banks: BankRows, challan_id: int):
    banks.create(bank_name="  Meezan  ", account_number="  999888777666  ", is_default=True)

    text, _pages = _download(admin, challan_id)

    assert "999888777666" in text
    assert "  Meezan  " not in text, "padding was printed onto the sheet"


# --------------------------------------------------------------------------- #
# 3. the selection helper on its own
# --------------------------------------------------------------------------- #
def test_selection_helper_edges(banks: BankRows):
    db = SessionLocal()
    try:
        assert bank_payment_details(db, None) is None, "no school -> nothing"
        assert bank_payment_details(db, 999999) is None, "unknown school -> nothing"

        blank = banks.create(account_number="   ", is_default=True)
        assert bank_payment_details(db, 1) is None, "whitespace-only number counts as no number"

        banks.set(blank, account_number="000111222333444", bank_name="")
        picked = bank_payment_details(db, 1)
        assert picked == {"bank_name": "", "account_number": "000111222333444"}, picked
    finally:
        db.close()


# --------------------------------------------------------------------------- #
# 4. a nearly-full sheet still fits one page
# --------------------------------------------------------------------------- #
def test_dense_voucher_with_bank_line_stays_one_page(admin: dict, banks: BankRows, dense_challan_id: int):
    """The case that broke in production, and why the spacing is what it is.

    Three copies of a five-item sheet plus the deposit line pushed the
    trailing "Computer generated" line onto a second page - only the copies
    stayed on page 1, so nothing looked wrong unless you counted pages. The
    arithmetic is tight by nature: the line costs ~14pt per copy and a full
    sheet had ~41pt of slack, so the height has to come out of each copy's
    own spacing rather than be added on top of it.
    """
    banks.create(bank_name="Habib Bank Limited", account_number="1234567890123456", is_default=True)

    text, pages = _download(admin, dense_challan_id)

    assert pages == 1, f"a full sheet with the bank line grew to {pages} A4 pages"
    assert text.count("1234567890123456") == 3, "not printed on all three copies"
    assert "Computer generated challan" in text, "the footer fell off the sheet"
    assert DENSE_PSID in text, "the PSID must still print"
    assert "+2 more item(s)" in text or "+1 more item(s)" in text, "the item list did not render densely"
