"""QR identity tokens: minting, verification and image rendering.

Design
------
A printed QR code encodes a URL::

    {PUBLIC_BASE_URL}/s/{school_id}/{qr_type}/{subject_id}/{mac}

``mac`` is an HMAC-SHA256 over ``school_id:qr_type:subject_id:salt`` keyed with
a server-side secret and truncated to 16 hex characters. The **salt** is the
only thing stored in the database - the printed token itself is never
persisted, so a leaked database dump cannot be replayed into working QR codes.

Because the MAC is reproducible from the salt, an admin can re-print the same
QR at any time. Rotating the salt (``rotate_qr``) instantly invalidates every
previously printed copy, and ``revoke_qr`` disables the QR entirely.
"""

from __future__ import annotations

import hashlib
import hmac
import io
import secrets
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.qr_code import QrCode

QR_TYPES = ("student", "invoice", "receipt")

SALT_BYTES = 8
MAC_LENGTH = 16  # hex chars -> 64 bits


class QrError(ValueError):
    """Raised for an unusable QR request (bad type, unknown subject, revoked)."""


# --------------------------------------------------------------------------- #
# Tokens
# --------------------------------------------------------------------------- #
def compute_mac(school_id: int, qr_type: str, subject_id: int, salt: str) -> str:
    message = f"{school_id}:{qr_type}:{subject_id}:{salt}".encode()
    return hmac.new(settings.qr_secret.encode(), message, hashlib.sha256).hexdigest()[:MAC_LENGTH]


def build_qr_path(school_id: int, qr_type: str, subject_id: int, salt: str) -> str:
    if qr_type not in QR_TYPES:
        raise QrError(f"Unknown QR type '{qr_type}'")
    return f"/s/{school_id}/{qr_type}/{subject_id}/{compute_mac(school_id, qr_type, subject_id, salt)}"


def build_qr_url(school_id: int, qr_type: str, subject_id: int, salt: str) -> str:
    return settings.PUBLIC_BASE_URL.rstrip("/") + build_qr_path(school_id, qr_type, subject_id, salt)


def verify_mac(school_id: int, qr_type: str, subject_id: int, salt: str, token: str) -> bool:
    return hmac.compare_digest(compute_mac(school_id, qr_type, subject_id, salt), token or "")


# --------------------------------------------------------------------------- #
# Persistence
# --------------------------------------------------------------------------- #
def get_qr(db: Session, school_id: int, qr_type: str, subject_id: int) -> QrCode | None:
    return (
        db.query(QrCode)
        .filter(QrCode.school_id == school_id, QrCode.qr_type == qr_type, QrCode.subject_id == subject_id)
        .first()
    )


def get_or_create_qr(
    db: Session,
    school_id: int,
    student_id: int,
    qr_type: str,
    subject_id: int,
    created_by: int | None = None,
) -> QrCode:
    if qr_type not in QR_TYPES:
        raise QrError(f"Unknown QR type '{qr_type}'")
    qr = get_qr(db, school_id, qr_type, subject_id)
    if qr is None:
        qr = QrCode(
            school_id=school_id,
            student_id=student_id,
            qr_type=qr_type,
            subject_id=subject_id,
            salt=secrets.token_hex(SALT_BYTES),
            is_active=True,
            created_by=created_by,
        )
        db.add(qr)
        db.flush()
    return qr


def rotate_qr(db: Session, qr: QrCode) -> QrCode:
    """Issue a new salt: every previously printed copy of this QR stops working."""
    qr.salt = secrets.token_hex(SALT_BYTES)
    qr.is_active = True
    qr.revoked_at = None
    db.commit()
    db.refresh(qr)
    return qr


def revoke_qr(db: Session, qr: QrCode) -> QrCode:
    qr.is_active = False
    qr.revoked_at = datetime.now(UTC)
    db.commit()
    db.refresh(qr)
    return qr


def verify_qr(db: Session, school_id: int, qr_type: str, subject_id: int, token: str) -> QrCode:
    """Resolve a scanned URL to its QR row, rejecting anything unusable."""
    if qr_type not in QR_TYPES:
        raise QrError("Unknown QR type")
    qr = get_qr(db, school_id, qr_type, subject_id)
    if qr is None:
        raise QrError("QR code not recognised")
    if not verify_mac(school_id, qr_type, subject_id, qr.salt, token):
        raise QrError("QR code does not match this record")
    if not qr.is_usable:
        raise QrError("QR code has been revoked or has expired")
    return qr


# --------------------------------------------------------------------------- #
# Images
# --------------------------------------------------------------------------- #
def qr_png(url: str, box_size: int = 8, border: int = 3) -> bytes:
    """Render the URL as a PNG QR image (requires the ``qrcode`` package)."""
    import qrcode

    qr = qrcode.QRCode(version=None, box_size=box_size, border=border, error_correction=qrcode.constants.ERROR_CORRECT_M)
    qr.add_data(url)
    qr.make(fit=True)
    image = qr.make_image(fill_color="black", back_color="white")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def qr_image_flowable(url: str, width_mm: float, height_mm: float | None = None):
    """ReportLab ``Image`` flowable for embedding a QR code in a PDF."""
    from reportlab.lib.utils import ImageReader
    from reportlab.platypus import Image

    data = qr_png(url, box_size=6, border=2)
    reader = ImageReader(io.BytesIO(data))
    width, height = reader.getSize()
    draw_width = width_mm
    draw_height = height_mm if height_mm is not None else width_mm * (height / width)
    return Image(io.BytesIO(data), width=draw_width, height=draw_height)


def qr_url_for(db: Session, school_id: int, student_id: int, qr_type: str, subject_id: int,
               created_by: int | None = None) -> tuple[QrCode, str]:
    """Convenience: make sure a QR exists and return (row, printable url)."""
    qr = get_or_create_qr(db, school_id, student_id, qr_type, subject_id, created_by=created_by)
    return qr, build_qr_url(qr.school_id, qr.qr_type, qr.subject_id, qr.salt)
