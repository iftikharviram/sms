from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel, Field

PAYMENT_TYPES = ("cash", "credit")
ITEM_CATEGORIES = ("uniform", "book", "notebook", "stationery", "other")


class InventoryItemBase(BaseModel):
    name: str = Field(min_length=1, max_length=150)
    category: str = "other"
    unit: str = Field(default="piece", min_length=1, max_length=30)
    cost_price: float = Field(default=0.0, ge=0)
    sale_price: float = Field(default=0.0, ge=0)
    stock_qty: float = Field(default=0.0, ge=0)
    low_stock_threshold: float = Field(default=0.0, ge=0)
    notes: str | None = None


class InventoryItemCreate(InventoryItemBase):
    pass


class InventoryItemUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=150)
    category: str | None = None
    unit: str | None = Field(default=None, min_length=1, max_length=30)
    cost_price: float | None = Field(default=None, ge=0)
    sale_price: float | None = Field(default=None, ge=0)
    stock_qty: float | None = Field(default=None, ge=0)
    low_stock_threshold: float | None = Field(default=None, ge=0)
    is_active: bool | None = None
    notes: str | None = None


class InventoryItemResponse(InventoryItemBase):
    id: int
    school_id: int
    is_active: bool = True
    low_stock: bool = False
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class InventorySaleLineCreate(BaseModel):
    item_id: int
    quantity: float = Field(gt=0)
    # None = use the item's current sale_price; set to override (discount, price change)
    unit_price: float | None = Field(default=None, ge=0)


class InventorySaleCreate(BaseModel):
    sale_date: date | None = None
    payment_type: str = "cash"
    payment_method: str = "cash"  # how a cash sale was paid (income & expense filter)
    student_id: int | None = None  # required for credit sales (khata posting)
    items: list[InventorySaleLineCreate] = Field(min_length=1)
    notes: str | None = None


class InventorySaleLineResponse(BaseModel):
    item_id: int | None = None
    item_name: str
    unit: str
    unit_price: float
    quantity: float
    line_total: float

    model_config = {"from_attributes": True}


class InventorySaleResponse(BaseModel):
    id: int
    school_id: int
    sale_number: str
    sale_date: date
    payment_type: str
    payment_method: str = "cash"
    total_amount: float
    paid_amount: float
    notes: str | None = None
    student_id: int | None = None
    invoice_id: int | None = None
    created_by: int | None = None
    items: list[InventorySaleLineResponse] = []
    created_at: datetime

    student_name: str | None = None
    invoice_number: str | None = None
    invoice_status: str | None = None
    invoice_balance: float | None = None

    model_config = {"from_attributes": True}


class InventorySummary(BaseModel):
    total_items: int
    active_items: int
    low_stock_count: int
    stock_value: float  # at cost price
    sales_this_month: float
    cash_this_month: float
    credit_this_month: float
    credit_outstanding: float  # credit-sale invoices still unpaid (khata)


class InventoryRestockCreate(BaseModel):
    """Buy more stock: raises the quantity AND auto-records the purchase as an
    expense so the money-out appears in Income & Expenses without manual entry."""

    quantity: float = Field(gt=0)
    unit_cost: float | None = Field(default=None, ge=0)  # None = item's current cost price
    payment_method: str = "cash"
    expense_date: date | None = None
    notes: str | None = None
