from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin


class QrCode(Base, TimestampMixin):
    """A revocable QR identity for a student, invoice or payment receipt.

    The QR image contains a URL whose last segment is a **MAC** derived from a
    server-side secret plus the stored ``salt``:

        /s/{school_id}/{qr_type}/{subject_id}/{mac}

    Only the salt is persisted, never the printed token itself, so a leaked
    database dump cannot be turned back into working QR codes. Rotating the
    salt immediately invalidates previously printed codes.
    """

    __tablename__ = "qr_codes"
    __table_args__ = (UniqueConstraint("school_id", "qr_type", "subject_id", name="uq_qr_subject"),)

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True)

    # student / invoice / receipt
    qr_type: Mapped[str] = mapped_column(String(20), nullable=False)
    # students.id | fee_invoices.id | fee_payments.id depending on qr_type
    subject_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)

    salt: Mapped[str] = mapped_column(String(32), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    revoked_at: Mapped[str | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[str | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    student = relationship("Student")
    school = relationship("School")

    @property
    def is_usable(self) -> bool:
        if not self.is_active or self.revoked_at is not None:
            return False
        if self.expires_at is not None:
            from datetime import UTC, datetime

            expires = self.expires_at
            if expires.tzinfo is None:
                expires = expires.replace(tzinfo=UTC)
            if datetime.now(UTC) > expires:
                return False
        return True

    def __repr__(self) -> str:
        return f"<QrCode {self.qr_type}:{self.subject_id} active={self.is_active}>"
