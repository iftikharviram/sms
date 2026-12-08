from datetime import date

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_permission
from app.crud.expense import (
    count_expenses,
    create_expense,
    delete_expense,
    get_expense,
    get_expenses,
    reverse_expense,
    update_expense,
)
from app.crud.expense_category import get_expense_category
from app.models.user import User
from app.schemas.expense import PAYMENT_METHODS, ExpenseCreate, ExpenseResponse, ExpenseReverse, ExpenseUpdate
from app.services.uploads import save_finance_attachment

router = APIRouter(prefix="/expenses", tags=["Expenses"])


def _to_response(expense) -> ExpenseResponse:
    response = ExpenseResponse.model_validate(expense)
    if expense.category:
        response.category_name = expense.category.name
        response.category_color = expense.category.color
    if expense.creator:
        response.creator_name = f"{expense.creator.first_name} {expense.creator.last_name}".strip()
    if expense.approver:
        response.approved_by_name = f"{expense.approver.first_name} {expense.approver.last_name}".strip()
    return response


def _load(db: Session, expense_id: int, school_id: int):
    expense = get_expense(db, expense_id)
    if not expense or expense.school_id != school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Expense not found")
    return expense


@router.get("/", response_model=list[ExpenseResponse])
def list_expenses(
    from_date: date | None = None,
    to_date: date | None = None,
    category_id: int | None = None,
    payment_method: str | None = Query(
        default=None, pattern="^(cash|bank|bank_transfer|cheque|online|card|mobile|other)$"
    ),
    status_filter: str | None = Query(default=None, alias="status", pattern="^(active|reversed)$"),
    approval_status: str | None = Query(default=None, pattern="^(none|pending|approved|rejected)$"),
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_expense")),
):
    expenses = get_expenses(
        db,
        school_id=current_user.school_id,
        from_date=from_date,
        to_date=to_date,
        category_id=category_id,
        payment_method=payment_method,
        status=status_filter,
        approval_status=approval_status,
        skip=skip,
        limit=limit,
    )
    return [_to_response(expense) for expense in expenses]


@router.get("/count")
def count_all_expenses(
    from_date: date | None = None,
    to_date: date | None = None,
    category_id: int | None = None,
    payment_method: str | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_expense")),
):
    total = count_expenses(
        db,
        school_id=current_user.school_id,
        from_date=from_date,
        to_date=to_date,
        category_id=category_id,
        payment_method=payment_method,
    )
    return {"total": total}


@router.get("/{expense_id}", response_model=ExpenseResponse)
def read_expense(
    expense_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("view_expense"))
):
    return _to_response(_load(db, expense_id, current_user.school_id))


@router.post("/", response_model=ExpenseResponse, status_code=status.HTTP_201_CREATED)
def create_new_expense(
    data: ExpenseCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_expense")),
):
    if data.payment_method not in PAYMENT_METHODS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"payment_method must be one of {', '.join(PAYMENT_METHODS)}",
        )
    if data.amount <= 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Amount must be greater than zero")
    category = get_expense_category(db, data.expense_category_id)
    if not category or category.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Expense category not found")

    # Approval workflow: routine amounts post straight away, anything at or
    # above the school's threshold is held for the principal (an accountant
    # can never approve their own restricted transaction).
    from app.models.financial import FinancialApproval
    from app.models.school import School
    from app.services.ledger import audit, is_approver

    school = db.get(School, current_user.school_id)
    threshold = float(school.expense_approval_threshold or 0.0) if school else 0.0
    needs_approval = threshold > 0 and data.amount >= threshold and not is_approver(current_user)
    approval_status = "pending" if needs_approval else "none"

    expense = create_expense(
        db,
        data,
        school_id=current_user.school_id,
        created_by=current_user.id,
        approval_status=approval_status,
        submitted_by=current_user.id if needs_approval else None,
    )
    if needs_approval:
        db.add(
            FinancialApproval(
                school_id=current_user.school_id,
                subject_type="expense",
                subject_id=expense.id,
                title=f"Expense: {expense.description}"[:255],
                requested_amount=expense.amount,
                threshold=threshold,
                requested_by=current_user.id,
                status="pending",
            )
        )
        audit(
            db,
            current_user.school_id,
            current_user.id,
            "expense.submitted",
            "expense",
            expense.id,
            f"{expense.amount} pending approval (threshold {threshold})",
        )
        db.commit()
        db.refresh(expense)
    else:
        audit(
            db,
            current_user.school_id,
            current_user.id,
            "expense.created",
            "expense",
            expense.id,
            f"{expense.amount} {expense.payment_method}",
        )
        db.commit()
        db.refresh(expense)
    return _to_response(expense)


@router.post("/{expense_id}/attachment", response_model=ExpenseResponse)
async def upload_expense_attachment(
    expense_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_expense")),
):
    """Attach a supporting receipt to an expense entry."""
    expense = _load(db, expense_id, current_user.school_id)
    content = await file.read()
    try:
        url = save_finance_attachment("expenses", current_user.school_id, file.filename, content)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    expense.attachment = url
    db.commit()
    db.refresh(expense)
    return _to_response(expense)


@router.patch("/{expense_id}", response_model=ExpenseResponse)
def update_existing_expense(
    expense_id: int,
    data: ExpenseUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_expense")),
):
    expense = _load(db, expense_id, current_user.school_id)
    if expense.status != "active":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Reversed expenses cannot be edited")
    payload = data.model_dump(exclude_unset=True)
    if "amount" in payload and payload["amount"] is not None and payload["amount"] <= 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Amount must be greater than zero")
    if (
        "payment_method" in payload
        and payload["payment_method"] is not None
        and payload["payment_method"] not in PAYMENT_METHODS
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"payment_method must be one of {', '.join(PAYMENT_METHODS)}",
        )
    if "expense_category_id" in payload and payload["expense_category_id"] is not None:
        category = get_expense_category(db, payload["expense_category_id"])
        if not category or category.school_id != current_user.school_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Expense category not found")
    updated = update_expense(db, expense, data)
    return _to_response(updated)


@router.post("/{expense_id}/reverse", response_model=ExpenseResponse)
def reverse_existing_expense(
    expense_id: int,
    data: ExpenseReverse,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_expense")),
):
    expense = _load(db, expense_id, current_user.school_id)
    if expense.status == "reversed":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Expense is already reversed")
    reversed_expense = reverse_expense(db, expense, reason=data.reason, reversed_by=current_user.id)
    return _to_response(reversed_expense)


@router.delete("/{expense_id}", response_model=ExpenseResponse)
def delete_existing_expense(
    expense_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("delete_expense"))
):
    expense = _load(db, expense_id, current_user.school_id)
    response = _to_response(expense)
    delete_expense(db, expense)
    return response
