"""Inventory API: stock items + sales (cash / credit).

A credit sale posts an automatic FeeInvoice against the student so the amount
joins their fee khata and is collected with the next fee challan.
"""

from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from app.core.database import get_db
from app.core.deps import require_permission
from app.crud.academic_year import get_current_academic_year
from app.models.expense import Expense
from app.models.expense_category import ExpenseCategory
from app.models.fee_head import FeeHead
from app.models.fee_invoice import FeeInvoice
from app.models.inventory import ITEM_CATEGORIES, PAYMENT_TYPES, InventoryItem, InventorySale, InventorySaleItem
from app.models.student import Student
from app.models.user import User
from app.schemas.expense import PAYMENT_METHODS
from app.schemas.inventory import (
    InventoryItemCreate,
    InventoryItemResponse,
    InventoryItemUpdate,
    InventoryRestockCreate,
    InventorySaleCreate,
    InventorySaleResponse,
    InventorySummary,
)

router = APIRouter(prefix="/inventory", tags=["Inventory"])


# --------------------------------------------------------------------------- #
# Scoping helpers
# --------------------------------------------------------------------------- #
def _scope_school(current_user: User, requested: int | None = None) -> int:
    """School staff always work in their own school; platform superusers may pass ?school_id=."""
    if current_user.school_id:
        return current_user.school_id
    if requested:
        return requested
    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="This account is not linked to a school. Use a school admin account (or pass ?school_id=).",
    )


def _list_school_id(current_user: User, requested: int | None) -> int | None:
    """None means 'no school filter' (platform superuser sees everything)."""
    return current_user.school_id if current_user.school_id else requested


def _load_item(db: Session, item_id: int, school_id: int | None) -> InventoryItem:
    item = db.query(InventoryItem).filter(InventoryItem.id == item_id).first()
    if not item or (school_id is not None and item.school_id != school_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Inventory item not found")
    return item


def _item_response(item: InventoryItem) -> InventoryItemResponse:
    response = InventoryItemResponse.model_validate(item)
    response.low_stock = item.low_stock
    return response


def _sale_response(sale: InventorySale) -> InventorySaleResponse:
    response = InventorySaleResponse.model_validate(sale)
    if sale.student:
        response.student_name = f"{sale.student.first_name} {sale.student.last_name}".strip()
    if sale.invoice:
        response.invoice_number = sale.invoice.invoice_number
        response.invoice_status = sale.invoice.status
        response.invoice_balance = round(sale.invoice.amount - sale.invoice.paid_amount, 2)
    return response


# --------------------------------------------------------------------------- #
# Items
# --------------------------------------------------------------------------- #
@router.get("/items", response_model=list[InventoryItemResponse])
def list_items(
    search: str | None = None,
    category: str | None = Query(default=None, pattern="^(uniform|book|notebook|stationery|other)$"),
    include_inactive: bool = False,
    school_id: int | None = None,
    skip: int = 0,
    limit: int = 200,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_inventory")),
):
    scope = _list_school_id(current_user, school_id)
    query = db.query(InventoryItem)
    if scope is not None:
        query = query.filter(InventoryItem.school_id == scope)
    if not include_inactive:
        query = query.filter(InventoryItem.is_active.is_(True))
    if category:
        query = query.filter(InventoryItem.category == category)
    if search:
        query = query.filter(InventoryItem.name.ilike(f"%{search}%"))
    items = query.order_by(InventoryItem.name.asc()).offset(skip).limit(limit).all()
    return [_item_response(item) for item in items]


@router.post("/items", response_model=InventoryItemResponse, status_code=status.HTTP_201_CREATED)
def create_item(
    data: InventoryItemCreate,
    school_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_inventory")),
):
    scope = _scope_school(current_user, school_id)
    if data.category not in ITEM_CATEGORIES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=f"category must be one of {', '.join(ITEM_CATEGORIES)}"
        )
    if (
        db.query(InventoryItem.id)
        .filter(InventoryItem.school_id == scope, func.lower(InventoryItem.name) == data.name.lower())
        .first()
    ):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="An item with this name already exists")
    item = InventoryItem(school_id=scope, **data.model_dump())
    db.add(item)
    db.commit()
    db.refresh(item)
    return _item_response(item)


@router.patch("/items/{item_id}", response_model=InventoryItemResponse)
def update_item(
    item_id: int,
    data: InventoryItemUpdate,
    school_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_inventory")),
):
    scope = _list_school_id(current_user, school_id)
    item = _load_item(db, item_id, scope)
    payload = data.model_dump(exclude_unset=True)
    if "category" in payload and payload["category"] is not None and payload["category"] not in ITEM_CATEGORIES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=f"category must be one of {', '.join(ITEM_CATEGORIES)}"
        )
    if "name" in payload and payload["name"]:
        clash = (
            db.query(InventoryItem.id)
            .filter(
                InventoryItem.school_id == item.school_id,
                InventoryItem.id != item.id,
                func.lower(InventoryItem.name) == payload["name"].lower(),
            )
            .first()
        )
        if clash:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="An item with this name already exists")
    for field, value in payload.items():
        setattr(item, field, value)
    db.commit()
    db.refresh(item)
    return _item_response(item)


@router.delete("/items/{item_id}", response_model=InventoryItemResponse)
def delete_item(
    item_id: int,
    school_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("delete_inventory")),
):
    scope = _list_school_id(current_user, school_id)
    item = _load_item(db, item_id, scope)
    already_sold = db.query(InventorySaleItem.id).filter(InventorySaleItem.item_id == item.id).first()
    if already_sold:
        # Keep sale history intact: deactivate instead of destroying the row.
        item.is_active = False
        db.commit()
        db.refresh(item)
        return _item_response(item)
    response = _item_response(item)
    db.delete(item)
    db.commit()
    return response


RESTOCK_CATEGORY = "Store Purchases"


@router.post("/items/{item_id}/restock", response_model=InventoryItemResponse)
def restock_item(
    item_id: int,
    data: InventoryRestockCreate,
    school_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_inventory", "create_expense")),
):
    """Buy more stock: raises the quantity AND auto-records the purchase as an
    expense (category "Store Purchases") so the money-out shows up in Income &
    Expenses without anyone entering it manually."""
    if data.payment_method not in PAYMENT_METHODS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"payment_method must be one of {', '.join(PAYMENT_METHODS)}",
        )

    scope = _list_school_id(current_user, school_id)
    item = db.query(InventoryItem).filter(InventoryItem.id == item_id).with_for_update().first()
    if not item or (scope is not None and item.school_id != scope):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Inventory item not found")

    unit_cost = item.cost_price if data.unit_cost is None else data.unit_cost
    item.stock_qty = round(item.stock_qty + data.quantity, 6)
    if data.unit_cost is not None:
        item.cost_price = data.unit_cost  # latest purchase price becomes the running cost

    amount = round(unit_cost * data.quantity, 2)
    if amount > 0:
        category = (
            db.query(ExpenseCategory)
            .filter(ExpenseCategory.school_id == item.school_id, ExpenseCategory.name == RESTOCK_CATEGORY)
            .first()
        )
        if not category:
            category = ExpenseCategory(name=RESTOCK_CATEGORY, color="#f59e0b", school_id=item.school_id)
            db.add(category)
            db.flush()
        db.add(
            Expense(
                expense_date=data.expense_date or date.today(),
                description=f"Stock purchase: {item.name} x{data.quantity:g} {item.unit}",
                amount=amount,
                payment_method=data.payment_method,
                expense_category_id=category.id,
                notes=data.notes or f"Restocked {data.quantity:g} {item.unit} of {item.name}",
                school_id=item.school_id,
                created_by=current_user.id,
            )
        )

    db.commit()
    db.refresh(item)
    return _item_response(item)


# --------------------------------------------------------------------------- #
# Sales
# --------------------------------------------------------------------------- #
@router.get("/sales", response_model=list[InventorySaleResponse])
def list_sales(
    payment_type: str | None = Query(default=None, pattern="^(cash|credit)$"),
    from_date: date | None = None,
    to_date: date | None = None,
    student_id: int | None = None,
    school_id: int | None = None,
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_inventory")),
):
    scope = _list_school_id(current_user, school_id)
    query = db.query(InventorySale).options(
        joinedload(InventorySale.items), joinedload(InventorySale.student), joinedload(InventorySale.invoice)
    )
    if scope is not None:
        query = query.filter(InventorySale.school_id == scope)
    if payment_type:
        query = query.filter(InventorySale.payment_type == payment_type)
    if from_date:
        query = query.filter(InventorySale.sale_date >= from_date)
    if to_date:
        query = query.filter(InventorySale.sale_date <= to_date)
    if student_id:
        query = query.filter(InventorySale.student_id == student_id)
    sales = query.order_by(InventorySale.sale_date.desc(), InventorySale.id.desc()).offset(skip).limit(limit).all()
    return [_sale_response(sale) for sale in sales]


@router.get("/sales/{sale_id}", response_model=InventorySaleResponse)
def read_sale(
    sale_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_inventory")),
):
    sale = (
        db.query(InventorySale)
        .options(joinedload(InventorySale.items), joinedload(InventorySale.student), joinedload(InventorySale.invoice))
        .filter(InventorySale.id == sale_id)
        .first()
    )
    scope = current_user.school_id
    if not sale or (scope is not None and sale.school_id != scope):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sale not found")
    return _sale_response(sale)


@router.post("/sales", response_model=InventorySaleResponse, status_code=status.HTTP_201_CREATED)
def create_sale(
    data: InventorySaleCreate,
    school_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_inventory")),
):
    scope = _scope_school(current_user, school_id)
    if data.payment_type not in PAYMENT_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=f"payment_type must be one of {', '.join(PAYMENT_TYPES)}"
        )
    if data.payment_method not in PAYMENT_METHODS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"payment_method must be one of {', '.join(PAYMENT_METHODS)}",
        )

    # --- credit sales need a student + a current academic year to post the khata invoice
    student: Student | None = None
    academic_year = None
    if data.payment_type == "credit":
        if not data.student_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Credit sales need a student so the amount can be added to their fee khata",
            )
        student = db.get(Student, data.student_id)
        if not student or student.school_id != scope:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Student not found")
        academic_year = get_current_academic_year(db, scope)
        if not academic_year:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No current academic year is set for this school - set one before recording credit sales",
            )

    # --- merge duplicate lines of the same item, then lock and validate stock
    merged: dict[int, float] = {}
    for line in data.items:
        merged[line.item_id] = merged.get(line.item_id, 0.0) + line.quantity

    items = {
        item.id: item
        for item in db.query(InventoryItem)
        .filter(
            InventoryItem.id.in_(merged.keys()),
            InventoryItem.school_id == scope,
            InventoryItem.is_active.is_(True),
        )
        .with_for_update()
        .all()
    }
    if len(items) != len(merged):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="One or more items were not found (or are inactive)"
        )

    sale = InventorySale(
        school_id=scope,
        sale_date=data.sale_date or date.today(),
        payment_type=data.payment_type,
        payment_method=data.payment_method if data.payment_type == "cash" else "cash",
        notes=data.notes,
        student_id=student.id if student else None,
        created_by=current_user.id,
        sale_number="pending",
    )
    db.add(sale)
    db.flush()  # get the id -> sale_number / invoice_number are derived from it
    sale.sale_number = f"SAL-{sale.id:06d}"

    # price per line: explicit override wins, otherwise the item's current price
    price_overrides = {line.item_id: line.unit_price for line in data.items if line.unit_price is not None}

    total = 0.0
    for item_id, quantity in merged.items():
        item = items[item_id]
        if quantity > item.stock_qty + 1e-9:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Not enough stock for '{item.name}': {item.stock_qty:g} {item.unit} available, {quantity:g} requested",
            )
        unit_price = price_overrides.get(item_id, item.sale_price)
        line_total = round(unit_price * quantity, 2)
        total += line_total
        item.stock_qty = round(item.stock_qty - quantity, 6)
        db.add(
            InventorySaleItem(
                sale_id=sale.id,
                item_id=item.id,
                item_name=item.name,
                unit=item.unit,
                unit_price=unit_price,
                quantity=quantity,
                line_total=line_total,
            )
        )

    sale.total_amount = round(total, 2)
    if sale.total_amount <= 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Sale total must be greater than zero")
    sale.paid_amount = sale.total_amount if data.payment_type == "cash" else 0.0

    # --- credit: post the amount to the student's fee khata as a one-time invoice
    if data.payment_type == "credit":
        fee_head = (
            db.query(FeeHead)
            .filter(FeeHead.school_id == scope, func.lower(FeeHead.name) == "store & stationery")
            .first()
        )
        if not fee_head:
            fee_head = FeeHead(
                name="Store & Stationery",
                description="Uniforms, books, stationery and other store purchases on credit",
                is_recurring=False,
                school_id=scope,
            )
            db.add(fee_head)
            db.flush()
        invoice = FeeInvoice(
            invoice_number=f"INV-STORE-{sale.id}",
            base_amount=sale.total_amount,
            discount_amount=0.0,
            amount=sale.total_amount,
            paid_amount=0.0,
            due_date=sale.sale_date + timedelta(days=30),
            status="pending",
            period="once",
            fee_head_id=fee_head.id,
            academic_year_id=academic_year.id,
            school_id=scope,
            student_id=student.id,
            notes=f"Inventory credit sale {sale.sale_number}",
        )
        db.add(invoice)
        db.flush()
        sale.invoice_id = invoice.id

    db.commit()
    db.refresh(sale)
    return _sale_response(sale)


# --------------------------------------------------------------------------- #
# Summary
# --------------------------------------------------------------------------- #
@router.get("/summary", response_model=InventorySummary)
def inventory_summary(
    school_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_inventory")),
):
    scope = _list_school_id(current_user, school_id)
    month_start = date.today().replace(day=1)

    item_q = db.query(InventoryItem)
    sale_q = db.query(InventorySale)
    if scope is not None:
        item_q = item_q.filter(InventoryItem.school_id == scope)
        sale_q = sale_q.filter(InventorySale.school_id == scope)

    total_items = item_q.count()
    active_items = item_q.filter(InventoryItem.is_active.is_(True)).count()
    low_stock_count = item_q.filter(
        InventoryItem.is_active.is_(True),
        InventoryItem.stock_qty <= InventoryItem.low_stock_threshold,
    ).count()
    stock_value_q = db.query(func.coalesce(func.sum(InventoryItem.stock_qty * InventoryItem.cost_price), 0.0)).filter(
        InventoryItem.is_active.is_(True)
    )
    if scope is not None:
        stock_value_q = stock_value_q.filter(InventoryItem.school_id == scope)
    stock_value = stock_value_q.scalar() or 0.0

    month_rows = (
        sale_q.with_entities(
            InventorySale.payment_type,
            func.coalesce(func.sum(InventorySale.total_amount), 0.0),
        )
        .filter(InventorySale.sale_date >= month_start)
        .group_by(InventorySale.payment_type)
        .all()
    )
    by_type = {row[0]: float(row[1]) for row in month_rows}

    khata_q = (
        db.query(func.coalesce(func.sum(FeeInvoice.amount - FeeInvoice.paid_amount), 0.0))
        .join(InventorySale, InventorySale.invoice_id == FeeInvoice.id)
        .filter(FeeInvoice.amount - FeeInvoice.paid_amount > 0.009)
    )
    if scope is not None:
        khata_q = khata_q.filter(InventorySale.school_id == scope)
    credit_outstanding = float(khata_q.scalar() or 0.0)

    return InventorySummary(
        total_items=total_items,
        active_items=active_items,
        low_stock_count=low_stock_count,
        stock_value=round(float(stock_value), 2),
        sales_this_month=round(by_type.get("cash", 0.0) + by_type.get("credit", 0.0), 2),
        cash_this_month=round(by_type.get("cash", 0.0), 2),
        credit_this_month=round(by_type.get("credit", 0.0), 2),
        credit_outstanding=round(credit_outstanding, 2),
    )
