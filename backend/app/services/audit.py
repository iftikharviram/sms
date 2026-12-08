"""Write rows to the generic `audit_logs` table.

The table (method/path/status/action/ip/ua) predates this module and had no
writer; the multi-role RBAC feature needs "who assigned which role, when"
to be answerable, so role changes call `record()` here. Keep the write
non-fatal: an audit row must never break the business transaction it
describes (the caller has already committed its own change).
"""

from fastapi import Request
from sqlalchemy.orm import Session

from app.models.audit import AuditLog


def record(
    db: Session,
    *,
    action: str,
    user_id: int | None,
    school_id: int | None,
    request: Request | None = None,
    path: str | None = None,
    method: str = "POST",
    status_code: int = 200,
) -> None:
    """Append one audit row (caller commits/rollbacks with its transaction)."""
    ip = None
    agent = None
    if request is not None:
        ip = request.client.host if request.client else None
        agent = (request.headers.get("user-agent") or "")[:255] or None
        path = path or request.url.path
        method = request.method
    db.add(
        AuditLog(
            school_id=school_id,
            user_id=user_id,
            method=method,
            path=(path or "/")[:255],
            status_code=status_code,
            action=action[:100],
            ip_address=ip,
            user_agent=agent,
        )
    )
