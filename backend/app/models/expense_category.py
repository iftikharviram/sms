from sqlalchemy import Boolean, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin


class ExpenseCategory(Base, TimestampMixin):
    """School-defined expense classification (Utilities, Stationery, Salaries, ...)."""

    __tablename__ = "expense_categories"
    __table_args__ = (UniqueConstraint("school_id", "name", name="uq_expense_category_school_name"),)

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    color: Mapped[str | None] = mapped_column(String(7), nullable=True)  # hex tint for charts
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)  # seeded by the system

    school = relationship("School")
    expenses = relationship("Expense", back_populates="category")

    def __repr__(self) -> str:
        return f"<ExpenseCategory {self.id} {self.name} School:{self.school_id}>"
