from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_permission
from app.crud.expense import get_expenses
from app.crud.expense_category import (
    create_expense_category,
    delete_expense_category,
    get_expense_categories,
    get_expense_category,
    get_expense_category_by_name,
    update_expense_category,
)
from app.models.user import User
from app.schemas.expense import ExpenseResponse
from app.schemas.expense_category import ExpenseCategoryCreate, ExpenseCategoryResponse, ExpenseCategoryUpdate

router = APIRouter(prefix="/expense-categories", tags=["Expense Categories"])


@router.get("/", response_model=list[ExpenseCategoryResponse])
def list_expense_categories(
    include_inactive: bool = False,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_expensecategory")),
):
    return get_expense_categories(db, school_id=current_user.school_id, include_inactive=include_inactive)


@router.get("/{category_id}", response_model=ExpenseCategoryResponse)
def read_expense_category(
    category_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_expensecategory")),
):
    category = get_expense_category(db, category_id)
    if not category or category.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Expense category not found")
    count = len(get_expenses(db, school_id=current_user.school_id, category_id=category.id, limit=1000))
    category.expense_count = count  # type: ignore[attr-defined]
    return category


@router.post("/", response_model=ExpenseCategoryResponse, status_code=status.HTTP_201_CREATED)
def create_new_expense_category(
    data: ExpenseCategoryCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_expensecategory")),
):
    if not data.name.strip():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Category name is required")
    if get_expense_category_by_name(db, current_user.school_id, data.name.strip()):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="A category with this name already exists")
    data.name = data.name.strip()
    return create_expense_category(db, data, school_id=current_user.school_id)


@router.patch("/{category_id}", response_model=ExpenseCategoryResponse)
def update_existing_expense_category(
    category_id: int,
    data: ExpenseCategoryUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_expensecategory")),
):
    category = get_expense_category(db, category_id)
    if not category or category.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Expense category not found")
    if data.name is not None:
        data.name = data.name.strip()
        if not data.name:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Category name is required")
        existing = get_expense_category_by_name(db, current_user.school_id, data.name)
        if existing and existing.id != category.id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="A category with this name already exists"
            )
    return update_expense_category(db, category, data)


@router.delete("/{category_id}", response_model=ExpenseCategoryResponse)
def delete_existing_expense_category(
    category_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("delete_expensecategory")),
):
    category = get_expense_category(db, category_id)
    if not category or category.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Expense category not found")
    used = len(get_expenses(db, school_id=current_user.school_id, category_id=category.id, limit=1))
    if used:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Category has expenses - deactivate it instead of deleting"
        )
    response = ExpenseCategoryResponse.model_validate(category)
    delete_expense_category(db, category)
    return response
