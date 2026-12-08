from sqlalchemy import Boolean, ForeignKey, String, Table, Column, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin

student_parent = Table(
    "student_parent",
    Base.metadata,
    Column("student_id", ForeignKey("students.id", ondelete="CASCADE"), primary_key=True),
    Column("parent_id", ForeignKey("parents.id", ondelete="CASCADE"), primary_key=True),
    Column("relationship", String(50), nullable=True),
)


class Parent(Base, TimestampMixin):
    __tablename__ = "parents"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    first_name: Mapped[str] = mapped_column(String(100), nullable=False)
    last_name: Mapped[str] = mapped_column(String(100), nullable=False)
    phone: Mapped[str] = mapped_column(String(20), nullable=False)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    occupation: Mapped[str | None] = mapped_column(String(100), nullable=True)
    cnic: Mapped[str | None] = mapped_column(String(20), nullable=True)
    guardian_relationship: Mapped[str | None] = mapped_column("relationship", String(50), nullable=True)  # Father / Mother / Guardian / Grandparent ...
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False)

    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False)
    family_id: Mapped[int | None] = mapped_column(ForeignKey("families.id", ondelete="SET NULL"), nullable=True, index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)

    school = relationship("School", back_populates="parents")
    family = relationship("Family", back_populates="guardians")
    user = relationship("User")
    students = relationship("Student", secondary=student_parent, back_populates="parents")

    def __repr__(self) -> str:
        return f"<Parent {self.first_name} {self.last_name}>"
