from sqlalchemy import ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin


class Notice(Base, TimestampMixin):
    """A school-wide announcement.

    The school admin types the notice or uploads a file with it; every role in
    that school (admins, teachers, students and families) may read it. Only the
    school admin may update or delete it.
    """

    __tablename__ = "notices"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    message: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Optional uploaded file, stored under uploads/notices/<id>/ and served
    # from /uploads/notices/<id>/<name>.
    attachment: Mapped[str | None] = mapped_column(String(500), nullable=True)
    attachment_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    attachment_type: Mapped[str | None] = mapped_column(String(100), nullable=True)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    school = relationship("School")
    creator = relationship("User")

    def __repr__(self) -> str:
        return f"<Notice {self.title}>"
