from sqlalchemy import Boolean, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin


class Notification(Base, TimestampMixin):
    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    message: Mapped[str | None] = mapped_column(Text, nullable=True)
    homework_id: Mapped[int | None] = mapped_column(ForeignKey("homeworks.id", ondelete="CASCADE"), nullable=True)
    leave_application_id: Mapped[int | None] = mapped_column(ForeignKey("leave_applications.id", ondelete="CASCADE"), nullable=True)
    is_read: Mapped[bool] = mapped_column(Boolean, default=False)

    user = relationship("User")
    homework = relationship("Homework")
    leave_application = relationship("LeaveApplication")

    def __repr__(self) -> str:
        return f"<Notification {self.title}>"