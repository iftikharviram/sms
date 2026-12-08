"""School inventory: sellable stock items (uniforms, books, stationery...).

Stock is decremented whenever a sale is recorded. Sales are cash or credit;
a credit sale posts an automatic FeeInvoice so the amount joins the student's
fee khata and is collected with the next fee challan (period="once", bucketed
by due date like other one-time invoices).
"""

from datetime import date

from sqlalchemy import Boolean, Date, Float, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin

ITEM_CATEGORIES = ("uniform", "book", "notebook", "stationery", "other")
PAYMENT_TYPES = ("cash", "credit")


class InventoryItem(Base, TimestampMixin):
    """A stock item the school sells (uniform, book, notebook, pen, eraser...)."""

    __tablename__ = "inventory_items"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True)

    name: Mapped[str] = mapped_column(String(150), nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(50), nullable=False, default="other")
    unit: Mapped[str] = mapped_column(String(30), nullable=False, default="piece")  # piece / set / box / dozen ...
    cost_price: Mapped[float] = mapped_column(Float, default=0.0)
    sale_price: Mapped[float] = mapped_column(Float, default=0.0)
    stock_qty: Mapped[float] = mapped_column(Float, default=0.0)
    low_stock_threshold: Mapped[float] = mapped_column(Float, default=0.0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    sale_lines = relationship("InventorySaleItem", back_populates="item")

    @property
    def low_stock(self) -> bool:
        return self.stock_qty <= self.low_stock_threshold

    def __repr__(self) -> str:
        return f"<InventoryItem {self.name} stock={self.stock_qty}>"


class InventorySale(Base, TimestampMixin):
    """One sale of one or more items - cash paid now, credit posted to the student's fee khata."""

    __tablename__ = "inventory_sales"
    __table_args__ = (
        Index("ix_inventory_sales_school_date", "school_id", "sale_date"),
        UniqueConstraint("sale_number", name="uq_inventory_sales_number"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True)
    sale_number: Mapped[str] = mapped_column(String(30), nullable=False, index=True)

    sale_date: Mapped[date] = mapped_column(Date, nullable=False)
    payment_type: Mapped[str] = mapped_column(String(10), nullable=False, default="cash")  # cash / credit
    # How a cash sale was paid (cash/bank/card/mobile/other) - drives the
    # payment-account filter in Income & Expenses. Credit sales ignore this:
    # their money arrives later through the fee challan.
    payment_method: Mapped[str] = mapped_column(String(20), nullable=False, default="cash")
    total_amount: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    paid_amount: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)  # cash: total; credit: 0
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Credit sales: the amount joins the student's fee khata as an invoice.
    student_id: Mapped[int | None] = mapped_column(ForeignKey("students.id", ondelete="SET NULL"), nullable=True, index=True)
    invoice_id: Mapped[int | None] = mapped_column(ForeignKey("fee_invoices.id", ondelete="SET NULL"), nullable=True)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    student = relationship("Student")
    invoice = relationship("FeeInvoice")
    creator = relationship("User", foreign_keys=[created_by])
    items = relationship("InventorySaleItem", back_populates="sale", cascade="all, delete-orphan")

    def __repr__(self) -> str:
        return f"<InventorySale {self.sale_number} {self.payment_type} {self.total_amount}>"


class InventorySaleItem(Base, TimestampMixin):
    """Line of a sale; keeps a name/price snapshot so history survives item edits."""

    __tablename__ = "inventory_sale_items"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    sale_id: Mapped[int] = mapped_column(ForeignKey("inventory_sales.id", ondelete="CASCADE"), nullable=False, index=True)
    item_id: Mapped[int | None] = mapped_column(ForeignKey("inventory_items.id", ondelete="SET NULL"), nullable=True)

    item_name: Mapped[str] = mapped_column(String(150), nullable=False)
    unit: Mapped[str] = mapped_column(String(30), nullable=False, default="piece")
    unit_price: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    quantity: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    line_total: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)

    sale = relationship("InventorySale", back_populates="items")
    item = relationship("InventoryItem", back_populates="sale_lines")

    def __repr__(self) -> str:
        return f"<InventorySaleItem {self.item_name} x{self.quantity}>"
