"""1Link / 1Bill payment gateway abstraction.

Two interchangeable implementations are provided:

* ``Mock1BillClient`` (default) - an in-process simulator so the whole
  challan -> bank payment -> database update flow can be built and tested
  without any bank credentials. Swap to the real bank by setting
  ``PAYMENT_GATEWAY=onebill`` plus the ONEBILL_* environment variables.
* ``Live1BillClient`` - talks to the real 1Link/1Bill HTTP API via httpx.

Both expose the same contract so application code never branches on which
one is active:

    gateway.query_payment(psid)  -> PaymentResult      (status inquiry / polling)
    gateway.verify_callback(...) -> PaymentResult      (bank-originated webhook)
"""

from __future__ import annotations

import hashlib
import hmac
import json
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Protocol

from app.core.config import settings


class GatewayStatus(StrEnum):
    PENDING = "pending"
    PAID = "paid"
    FAILED = "failed"


class GatewayError(RuntimeError):
    """Gateway is unavailable / not configured / returned an unusable response."""


@dataclass
class PaymentResult:
    psid: str
    status: GatewayStatus
    amount: float | None = None
    bank_ref: str | None = None
    paid_at: datetime | None = None
    raw: dict[str, Any] = field(default_factory=dict)

    @property
    def is_paid(self) -> bool:
        return self.status == GatewayStatus.PAID


class PaymentGateway(Protocol):
    def register_challan(self, psid: str, amount: float, due_date: datetime | None = None) -> dict[str, Any]: ...

    def query_payment(self, psid: str) -> PaymentResult: ...

    def verify_callback(self, headers: dict[str, str], body: bytes) -> PaymentResult: ...


# --------------------------------------------------------------------------- #
# Mock / simulator
# --------------------------------------------------------------------------- #
class Mock1BillClient:
    """In-process 1Bill simulator.

    A PSID registered here starts as PENDING. ``simulate_payment`` marks it
    PAID (this is what the test suite and the optional
    ``POST /1bill/simulate-payment`` endpoint call), after which the ordinary
    callback and status-inquiry paths behave exactly as they would against a
    real bank.
    """

    def __init__(self) -> None:
        self._challans: dict[str, dict[str, Any]] = {}
        self._payments: dict[str, PaymentResult] = {}

    def reset(self) -> None:
        self._challans.clear()
        self._payments.clear()

    def register_challan(self, psid: str, amount: float, due_date: datetime | None = None) -> dict[str, Any]:
        self._challans[psid] = {"psid": psid, "amount": amount, "due_date": due_date, "status": "pending"}
        self._payments.setdefault(
            psid,
            PaymentResult(psid=psid, status=GatewayStatus.PENDING, amount=amount, raw={"SOURCE": "MOCK1BILL"}),
        )
        return {"PSID": psid, "STATUS": "PENDING", "AMOUNT": amount, "SOURCE": "MOCK1BILL"}

    def simulate_payment(self, psid: str, amount: float | None = None, bank_ref: str | None = None) -> PaymentResult:
        """Test hook: pretend the bank received this PSID's payment."""
        record = self._challans.get(psid)
        paid_amount = amount if amount is not None else (record or {}).get("amount", 0.0)
        result = PaymentResult(
            psid=psid,
            status=GatewayStatus.PAID,
            amount=float(paid_amount or 0.0),
            bank_ref=bank_ref or f"MOCK-{uuid.uuid4().hex[:10].upper()}",
            paid_at=datetime.now(UTC),
            raw={"SOURCE": "MOCK1BILL", "RESPCODE": "000"},
        )
        self._payments[psid] = result
        if record:
            record["status"] = "paid"
        return result

    def simulate_failure(self, psid: str) -> PaymentResult:
        result = PaymentResult(psid=psid, status=GatewayStatus.FAILED, raw={"SOURCE": "MOCK1BILL", "RESPCODE": "111"})
        self._payments[psid] = result
        return result

    def query_payment(self, psid: str) -> PaymentResult:
        result = self._payments.get(psid)
        if result is None:
            # Unknown PSID: report pending rather than failing the inquiry, like a
            # bank that has not yet received the bill advice.
            return PaymentResult(psid=psid, status=GatewayStatus.PENDING, raw={"SOURCE": "MOCK1BILL"})
        return result

    def verify_callback(self, headers: dict[str, str], body: bytes) -> PaymentResult:
        payload = json.loads(body.decode("utf-8") or "{}")
        psid = str(payload.get("PSID") or payload.get("psid") or "")
        if not psid:
            raise GatewayError("Callback payload is missing PSID")
        status_raw = str(payload.get("STATUS") or payload.get("status") or "pending").upper()
        status = GatewayStatus.PAID if status_raw == "PAID" else GatewayStatus.FAILED if status_raw in ("FAILED", "REJECTED") else GatewayStatus.PENDING
        amount = payload.get("AMOUNT", payload.get("amount"))
        paid_at_raw = payload.get("PAIDAT", payload.get("paid_at"))
        paid_at = None
        if paid_at_raw:
            try:
                paid_at = datetime.fromisoformat(str(paid_at_raw).replace("Z", "+00:00"))
            except ValueError:
                paid_at = datetime.now(UTC)
        elif status == GatewayStatus.PAID:
            paid_at = datetime.now(UTC)
        result = PaymentResult(
            psid=psid,
            status=status,
            amount=float(amount) if amount is not None else None,
            bank_ref=str(payload.get("TRANSID") or payload.get("transid") or "") or None,
            paid_at=paid_at,
            raw=dict(payload),
        )
        if status == GatewayStatus.PAID:
            self._payments[psid] = result
        return result


# --------------------------------------------------------------------------- #
# Live 1Link / 1Bill client
# --------------------------------------------------------------------------- #
class Live1BillClient:
    """Thin HTTP client for the real 1Link/1Bill merchant API.

    Endpoints follow the standard 1Bill merchant flow (bill registration,
    payment inquiry and an asynchronous payment notification). Exact paths and
    field names are configurable at integration time without touching
    application code.
    """

    REGISTER_PATH = "/api/v1/bill/register"
    INQUIRY_PATH = "/api/v1/bill/inquiry"

    def __init__(self) -> None:
        if not settings.ONEBILL_BASE_URL:
            raise GatewayError(
                "PAYMENT_GATEWAY=onebill but ONEBILL_BASE_URL is not configured. "
                "Set ONEBILL_BASE_URL, ONEBILL_MERCHANT_ID, ONEBILL_USERNAME, "
                "ONEBILL_PASSWORD and ONEBILL_CALLBACK_SECRET."
            )

    def _client(self):
        try:
            import httpx
        except ImportError as exc:  # pragma: no cover - dependency guard
            raise GatewayError("httpx is required for the live payment gateway: pip install httpx") from exc
        return httpx.Client(
            base_url=settings.ONEBILL_BASE_URL.rstrip("/"),
            timeout=15.0,
            auth=(settings.ONEBILL_USERNAME, settings.ONEBILL_PASSWORD),
            headers={"X-Merchant-Id": settings.ONEBILL_MERCHANT_ID},
        )

    def register_challan(self, psid: str, amount: float, due_date: datetime | None = None) -> dict[str, Any]:
        payload = {
            "PSID": psid,
            "AMOUNT": amount,
            "DUEDATE": due_date.strftime("%Y-%m-%d") if due_date else None,
            "CONSUMERNAME": None,
        }
        with self._client() as client:
            response = client.post(self.REGISTER_PATH, json={k: v for k, v in payload.items() if v is not None})
            response.raise_for_status()
            return response.json()

    def query_payment(self, psid: str) -> PaymentResult:
        with self._client() as client:
            response = client.get(self.INQUIRY_PATH, params={"PSID": psid})
            response.raise_for_status()
            data = response.json()
        return self._parse(data)

    def verify_callback(self, headers: dict[str, str], body: bytes) -> PaymentResult:
        signature = headers.get("x-1bill-signature") or headers.get("X-1Bill-Signature") or ""
        if settings.ONEBILL_CALLBACK_SECRET:
            expected = hmac.new(settings.ONEBILL_CALLBACK_SECRET.encode(), body, hashlib.sha256).hexdigest()
            if not hmac.compare_digest(signature, expected):
                raise GatewayError("Invalid 1Bill callback signature")
        try:
            data = json.loads(body.decode("utf-8") or "{}")
        except json.JSONDecodeError as exc:
            raise GatewayError("Callback body is not valid JSON") from exc
        return self._parse(data)

    @staticmethod
    def _parse(data: dict[str, Any]) -> PaymentResult:
        psid = str(data.get("PSID") or data.get("psid") or "")
        if not psid:
            raise GatewayError("Gateway response is missing PSID")
        status_raw = str(data.get("STATUS") or data.get("status") or "pending").upper()
        status = (
            GatewayStatus.PAID
            if status_raw in ("PAID", "SUCCESS", "000")
            else GatewayStatus.FAILED
            if status_raw in ("FAILED", "REJECTED", "CANCELLED")
            else GatewayStatus.PENDING
        )
        paid_at_raw = data.get("PAIDAT") or data.get("paid_at")
        paid_at = None
        if paid_at_raw:
            try:
                paid_at = datetime.fromisoformat(str(paid_at_raw).replace("Z", "+00:00"))
            except ValueError:
                paid_at = None
        amount = data.get("AMOUNT", data.get("amount"))
        return PaymentResult(
            psid=psid,
            status=status,
            amount=float(amount) if amount is not None else None,
            bank_ref=str(data.get("TRANSID") or data.get("transid") or "") or None,
            paid_at=paid_at,
            raw=dict(data),
        )


_mock_singleton = Mock1BillClient()


def get_gateway() -> Mock1BillClient | Live1BillClient:
    """Return the configured gateway implementation."""
    if settings.PAYMENT_GATEWAY.lower() == "onebill":
        return Live1BillClient()
    return _mock_singleton


def get_mock_gateway() -> Mock1BillClient:
    """The simulator instance (used by the simulate endpoint and tests)."""
    return _mock_singleton
