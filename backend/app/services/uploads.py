"""Shared storage helper for finance attachments (expense receipts, income slips)."""

from __future__ import annotations

import uuid
from pathlib import Path

from app.core.config import settings

ALLOWED_FINANCE_EXTENSIONS = {
    ".pdf",
    ".jpg",
    ".jpeg",
    ".png",
    ".gif",
    ".webp",
    ".doc",
    ".docx",
    ".xls",
    ".xlsx",
    ".txt",
}
MAX_FINANCE_SIZE_MB = 10


def validate_finance_upload(filename: str | None, content: bytes) -> str:
    """Return the lower-cased extension or raise ValueError with the reason."""
    ext = Path(filename or "").suffix.lower()
    if ext not in ALLOWED_FINANCE_EXTENSIONS:
        raise ValueError(f"Invalid file type. Allowed: {', '.join(sorted(ALLOWED_FINANCE_EXTENSIONS))}")
    if not content:
        raise ValueError("Empty file")
    if len(content) > MAX_FINANCE_SIZE_MB * 1024 * 1024:
        raise ValueError(f"Attachment must be smaller than {MAX_FINANCE_SIZE_MB}MB")
    return ext


def save_finance_attachment(scope: str, school_id: int, filename: str | None, content: bytes) -> str:
    """Persist the bytes under uploads/finance/<school>/<scope>/ and return the URL path."""
    ext = validate_finance_upload(filename, content)
    upload_dir = Path(settings.UPLOAD_DIR) / "finance" / str(school_id) / scope
    upload_dir.mkdir(parents=True, exist_ok=True)
    stored = f"{uuid.uuid4().hex}{ext}"
    (upload_dir / stored).write_bytes(content)
    return f"/uploads/finance/{school_id}/{scope}/{stored}"


def delete_finance_attachment(url_path: str | None) -> None:
    """Best-effort removal of a previously stored attachment."""
    if not url_path or not url_path.startswith("/uploads/finance/"):
        return
    relative = url_path[len("/uploads/") :]
    target = Path(settings.UPLOAD_DIR) / relative
    try:
        if target.is_file():
            target.unlink()
    except OSError:
        pass
