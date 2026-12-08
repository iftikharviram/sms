"""Shapes for the Librarian Portal: the catalog, loans, fines and the dashboard."""

from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel, Field

# ------------------------------------------------------------- categories


class BookCategoryCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    description: str | None = None


class BookCategoryUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = None


class BookCategoryResponse(BaseModel):
    id: int
    name: str
    description: str | None = None
    books_count: int = 0
    school_id: int
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# ----------------------------------------------------------------- books


class BookCreate(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    author: str | None = None
    isbn: str | None = None
    publisher: str | None = None
    edition: str | None = None
    publication_year: int | None = Field(default=None, ge=0, le=2100)
    category_id: int | None = None
    copies_total: int = Field(default=1, ge=1)
    shelf_location: str | None = None
    description: str | None = None


class BookUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    author: str | None = None
    isbn: str | None = None
    publisher: str | None = None
    edition: str | None = None
    publication_year: int | None = Field(default=None, ge=0, le=2100)
    category_id: int | None = None
    # Raising/lowering the shelf count: may never go below the copies out.
    copies_total: int | None = Field(default=None, ge=1)
    shelf_location: str | None = None
    description: str | None = None


class BookResponse(BaseModel):
    id: int
    title: str
    author: str | None = None
    isbn: str | None = None
    publisher: str | None = None
    edition: str | None = None
    publication_year: int | None = None
    category_id: int | None = None
    category_name: str | None = None
    copies_total: int
    copies_available: int
    copies_out: int
    shelf_location: str | None = None
    description: str | None = None
    school_id: int
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# ---------------------------------------------------------------- issues


class BookIssueCreate(BaseModel):
    """Hand a copy to exactly one borrower: a student OR a staff member."""

    book_id: int
    student_id: int | None = None
    teacher_id: int | None = None
    issue_date: date | None = None  # defaults to today
    due_date: date | None = None  # defaults to issue_date + 14 days
    notes: str | None = None


class BookIssueUpdate(BaseModel):
    """Stamp a return, reschedule the due date, or annotate the loan."""

    return_date: date | None = None
    due_date: date | None = None
    notes: str | None = None


class BookIssueResponse(BaseModel):
    id: int
    book_id: int
    book_title: str | None = None
    book_isbn: str | None = None
    student_id: int | None = None
    student_name: str | None = None
    student_no: str | None = None
    teacher_id: int | None = None
    teacher_name: str | None = None
    borrower_name: str | None = None
    issue_date: date
    due_date: date
    return_date: date | None = None
    status: str
    days_overdue: int = 0
    notes: str | None = None
    issued_by_name: str | None = None
    school_id: int
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# ----------------------------------------------------------------- fines


class BookFineCreate(BaseModel):
    issue_id: int
    amount: float = Field(ge=0)
    reason: str = Field(min_length=1, max_length=255)
    status: str = "pending"  # pending | paid | waived (validated in the handler)


class BookFineUpdate(BaseModel):
    amount: float | None = Field(default=None, ge=0)
    reason: str | None = Field(default=None, min_length=1, max_length=255)
    status: str | None = None  # pending | paid | waived


class BookFineResponse(BaseModel):
    id: int
    issue_id: int
    amount: float
    reason: str
    status: str
    book_title: str | None = None
    borrower_name: str | None = None
    recorded_by_name: str | None = None
    school_id: int
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# -------------------------------------------------------------- dashboard


class LibraryDashboard(BaseModel):
    kpis: dict[str, int]
    fines_pending_amount: float
    overdue: list[BookIssueResponse]
    recent_issues: list[BookIssueResponse]
    quick_actions: list[dict]
