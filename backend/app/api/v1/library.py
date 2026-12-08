"""The Librarian Portal API: catalog, loans, returns, overdue and fines.

Every row is school-owned and every handler is tenant-scoped. Books carry a
live copy inventory (`available <= total`, never below the copies out), loans
are never deleted (returns stamp `return_date`, so history survives), and a
late return raises its overdue fine automatically at the per-day rate.
"""

from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from app.core.database import get_db
from app.core.deps import require_permission
from app.models.library import Book, BookCategory, BookFine, BookIssue
from app.models.student import Student
from app.models.teacher import Teacher
from app.models.user import User
from app.schemas.library import (
    BookCategoryCreate,
    BookCategoryResponse,
    BookCategoryUpdate,
    BookCreate,
    BookFineCreate,
    BookFineResponse,
    BookFineUpdate,
    BookIssueCreate,
    BookIssueResponse,
    BookIssueUpdate,
    BookResponse,
    BookUpdate,
    LibraryDashboard,
)

router = APIRouter(prefix="/library", tags=["Library"])

# Allowed values for this desk's own tables.
FINE_STATUSES = ("pending", "paid", "waived")
ISSUE_STATUSES = ("issued", "returned", "overdue")

# The overdue charge: one rupee-ish unit per day late, raised automatically
# when a copy comes back after its due date.
OVERDUE_FINE_PER_DAY = 10.0
# Default loan window when the librarian does not set a due date.
DEFAULT_LOAN_DAYS = 14


# ------------------------------- helpers ---------------------------------- #


def _category_for(db: Session, school_id: int, category_id: int) -> BookCategory:
    category = db.query(BookCategory).filter(BookCategory.id == category_id).first()
    if not category or category.school_id != school_id:
        raise HTTPException(status_code=404, detail="Book category not found")
    return category


def _book_for(db: Session, school_id: int, book_id: int) -> Book:
    book = db.query(Book).filter(Book.id == book_id).first()
    if not book or book.school_id != school_id:
        raise HTTPException(status_code=404, detail="Book not found")
    return book


def _issue_for(db: Session, school_id: int, issue_id: int) -> BookIssue:
    issue = db.query(BookIssue).filter(BookIssue.id == issue_id).first()
    if not issue or issue.school_id != school_id:
        raise HTTPException(status_code=404, detail="Loan record not found")
    return issue


def _fine_for(db: Session, school_id: int, fine_id: int) -> BookFine:
    fine = db.query(BookFine).filter(BookFine.id == fine_id).first()
    if not fine or fine.school_id != school_id:
        raise HTTPException(status_code=404, detail="Fine record not found")
    return fine


def _issue_to_response(issue: BookIssue) -> dict:
    return {
        "id": issue.id,
        "book_id": issue.book_id,
        "book_title": issue.book_title,
        "book_isbn": issue.book_isbn,
        "student_id": issue.student_id,
        "student_name": issue.student_name,
        "student_no": issue.student_no,
        "teacher_id": issue.teacher_id,
        "teacher_name": issue.teacher_name,
        "borrower_name": issue.borrower_name,
        "issue_date": issue.issue_date,
        "due_date": issue.due_date,
        "return_date": issue.return_date,
        "status": issue.status,
        "days_overdue": issue.days_overdue(),
        "notes": issue.notes,
        "issued_by_name": issue.issued_by_name,
        "school_id": issue.school_id,
        "created_at": issue.created_at,
        "updated_at": issue.updated_at,
    }


def _category_to_response(db: Session, category: BookCategory) -> dict:
    books_count = db.query(func.count(Book.id)).filter(Book.category_id == category.id).scalar() or 0
    return {
        "id": category.id,
        "name": category.name,
        "description": category.description,
        "books_count": int(books_count),
        "school_id": category.school_id,
        "created_at": category.created_at,
        "updated_at": category.updated_at,
    }


# ------------------------------------------------------------- dashboard


@router.get("/dashboard", response_model=LibraryDashboard)
def library_dashboard(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_dashboard")),
):
    """The library at a glance: what we own, what is out, what is late."""
    school_id = current_user.school_id
    today = date.today()

    def count(model, *extra):
        query = db.query(func.count(model.id)).filter(model.school_id == school_id)
        for clause in extra:
            query = query.filter(clause)
        return int(query.scalar() or 0)

    open_clause = BookIssue.return_date.is_(None)
    overdue_clause = (BookIssue.return_date.is_(None)) & (BookIssue.due_date < today)

    copies_total = int(
        db.query(func.coalesce(func.sum(Book.copies_total), 0)).filter(Book.school_id == school_id).scalar() or 0
    )
    copies_available = int(
        db.query(func.coalesce(func.sum(Book.copies_available), 0)).filter(Book.school_id == school_id).scalar() or 0
    )
    fines_pending_amount = float(
        db.query(func.coalesce(func.sum(BookFine.amount), 0))
        .filter(BookFine.school_id == school_id, BookFine.status == "pending")
        .scalar()
        or 0
    )

    kpis = {
        "books": count(Book),
        "categories": count(BookCategory),
        "copies_total": copies_total,
        "copies_available": copies_available,
        "issued_now": count(BookIssue, open_clause),
        "overdue": count(BookIssue, overdue_clause),
        "returned_total": count(BookIssue, BookIssue.return_date.isnot(None)),
        "fines_pending": count(BookFine, BookFine.status == "pending"),
    }

    overdue_rows = (
        db.query(BookIssue)
        .options(joinedload(BookIssue.book), joinedload(BookIssue.student), joinedload(BookIssue.teacher))
        .filter(BookIssue.school_id == school_id, overdue_clause)
        .order_by(BookIssue.due_date.asc())
        .limit(10)
        .all()
    )
    recent = (
        db.query(BookIssue)
        .options(joinedload(BookIssue.book), joinedload(BookIssue.student), joinedload(BookIssue.teacher))
        .filter(BookIssue.school_id == school_id)
        .order_by(BookIssue.created_at.desc())
        .limit(5)
        .all()
    )

    return LibraryDashboard(
        kpis=kpis,
        fines_pending_amount=fines_pending_amount,
        overdue=[BookIssueResponse(**_issue_to_response(i)) for i in overdue_rows],
        recent_issues=[BookIssueResponse(**_issue_to_response(i)) for i in recent],
        quick_actions=[
            {"label": "Add book", "href": "/library"},
            {"label": "New category", "href": "/library"},
            {"label": "Issue a book", "href": "/library/issue"},
            {"label": "Take a return", "href": "/library/issue"},
            {"label": "Overdue list", "href": "/library/overdue"},
            {"label": "Fines", "href": "/library/fines"},
        ],
    )


# ------------------------------------------------------------- categories


@router.get("/categories", response_model=list[BookCategoryResponse])
def list_categories(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_bookcategory")),
):
    categories = (
        db.query(BookCategory)
        .filter(BookCategory.school_id == current_user.school_id)
        .order_by(BookCategory.name.asc())
        .all()
    )
    return [BookCategoryResponse(**_category_to_response(db, c)) for c in categories]


@router.post("/categories", response_model=BookCategoryResponse, status_code=status.HTTP_201_CREATED)
def create_category(
    data: BookCategoryCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_bookcategory")),
):
    clash = (
        db.query(BookCategory)
        .filter(BookCategory.school_id == current_user.school_id, func.lower(BookCategory.name) == data.name.lower())
        .first()
    )
    if clash:
        raise HTTPException(status_code=409, detail=f"Category '{data.name}' already exists")
    category = BookCategory(school_id=current_user.school_id, name=data.name, description=data.description)
    db.add(category)
    db.commit()
    db.refresh(category)
    return BookCategoryResponse(**_category_to_response(db, category))


@router.patch("/categories/{category_id}", response_model=BookCategoryResponse)
def update_category(
    category_id: int,
    data: BookCategoryUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_bookcategory")),
):
    category = _category_for(db, current_user.school_id, category_id)
    if data.name is not None and data.name != category.name:
        clash = (
            db.query(BookCategory)
            .filter(
                BookCategory.school_id == current_user.school_id,
                func.lower(BookCategory.name) == data.name.lower(),
                BookCategory.id != category.id,
            )
            .first()
        )
        if clash:
            raise HTTPException(status_code=409, detail=f"Category '{data.name}' already exists")
        category.name = data.name
    if data.description is not None:
        category.description = data.description
    db.commit()
    db.refresh(category)
    return BookCategoryResponse(**_category_to_response(db, category))


@router.delete("/categories/{category_id}")
def delete_category(
    category_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("delete_bookcategory")),
):
    category = _category_for(db, current_user.school_id, category_id)
    books_filed = db.query(func.count(Book.id)).filter(Book.category_id == category.id).scalar() or 0
    if books_filed:
        raise HTTPException(
            status_code=409,
            detail="Cannot delete: books are filed under this category. Move them first.",
        )
    db.delete(category)
    db.commit()
    return {"message": "Category deleted"}


# ----------------------------------------------------------------- books


@router.get("/books", response_model=list[BookResponse])
def list_books(
    q: str | None = Query(default=None, description="title/author/isbn contains"),
    category_id: int | None = None,
    available: bool | None = Query(default=None, description="only books with a free copy"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_book")),
):
    query = db.query(Book).filter(Book.school_id == current_user.school_id)
    if q:
        like = f"%{q}%"
        query = query.filter((Book.title.ilike(like)) | (Book.author.ilike(like)) | (Book.isbn.ilike(like)))
    if category_id is not None:
        query = query.filter(Book.category_id == category_id)
    if available:
        query = query.filter(Book.copies_available > 0)
    return [BookResponse.model_validate(b) for b in query.order_by(Book.title.asc()).all()]


@router.post("/books", response_model=BookResponse, status_code=status.HTTP_201_CREATED)
def create_book(
    data: BookCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_book")),
):
    if data.category_id is not None:
        _category_for(db, current_user.school_id, data.category_id)
    book = Book(
        school_id=current_user.school_id,
        category_id=data.category_id,
        title=data.title,
        author=data.author,
        isbn=data.isbn,
        publisher=data.publisher,
        edition=data.edition,
        publication_year=data.publication_year,
        copies_total=data.copies_total,
        copies_available=data.copies_total,  # every copy starts on the shelf
        shelf_location=data.shelf_location,
        description=data.description,
    )
    db.add(book)
    db.commit()
    db.refresh(book)
    return BookResponse.model_validate(book)


@router.patch("/books/{book_id}", response_model=BookResponse)
def update_book(
    book_id: int,
    data: BookUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_book")),
):
    book = _book_for(db, current_user.school_id, book_id)
    if data.category_id is not None:
        _category_for(db, current_user.school_id, data.category_id)
    if data.copies_total is not None and data.copies_total < book.copies_out:
        raise HTTPException(
            status_code=409,
            detail=f"Cannot lower the shelf count: {book.copies_out} copies are on loan",
        )
    for field in (
        "title",
        "author",
        "isbn",
        "publisher",
        "edition",
        "publication_year",
        "category_id",
        "shelf_location",
        "description",
    ):
        value = getattr(data, field)
        if value is not None:
            setattr(book, field, value)
    if data.copies_total is not None:
        # Keep `available = total - out` when the shelf count changes. The
        # copies-out count must be read BEFORE the shelf count is replaced.
        copies_out = max(0, book.copies_total - book.copies_available)
        book.copies_total = data.copies_total
        book.copies_available = data.copies_total - copies_out
    db.commit()
    db.refresh(book)
    return BookResponse.model_validate(book)


@router.delete("/books/{book_id}")
def delete_book(
    book_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("delete_book")),
):
    book = _book_for(db, current_user.school_id, book_id)
    loans = db.query(func.count(BookIssue.id)).filter(BookIssue.book_id == book.id).scalar() or 0
    if loans:
        raise HTTPException(
            status_code=409,
            detail="Cannot delete: this book has borrowing history.",
        )
    db.delete(book)
    db.commit()
    return {"message": "Book deleted"}


# ---------------------------------------------------------------- issues


@router.get("/issues", response_model=list[BookIssueResponse])
def list_issues(
    status_filter: str | None = Query(default=None, alias="status"),
    student_id: int | None = None,
    teacher_id: int | None = None,
    book_id: int | None = None,
    overdue: bool = Query(default=False),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_bookissue")),
):
    if status_filter is not None and status_filter not in ISSUE_STATUSES:
        raise HTTPException(
            status_code=400,
            detail="status must be one of issued, returned, overdue",
        )
    query = db.query(BookIssue).filter(BookIssue.school_id == current_user.school_id)
    query = query.options(joinedload(BookIssue.book), joinedload(BookIssue.student), joinedload(BookIssue.teacher))
    if status_filter == "issued":
        query = query.filter(BookIssue.return_date.is_(None))
    elif status_filter == "returned":
        query = query.filter(BookIssue.return_date.isnot(None))
    elif status_filter == "overdue":
        query = query.filter(BookIssue.return_date.is_(None), BookIssue.due_date < date.today())
    if student_id is not None:
        query = query.filter(BookIssue.student_id == student_id)
    if teacher_id is not None:
        query = query.filter(BookIssue.teacher_id == teacher_id)
    if book_id is not None:
        query = query.filter(BookIssue.book_id == book_id)
    if overdue:
        query = query.filter(BookIssue.return_date.is_(None), BookIssue.due_date < date.today())
    rows = query.order_by(BookIssue.issue_date.desc(), BookIssue.id.desc()).all()
    return [BookIssueResponse(**_issue_to_response(i)) for i in rows]


@router.get("/overdue", response_model=list[BookIssueResponse])
def list_overdue(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_bookissue")),
):
    """Every copy still out past its due date, worst first."""
    rows = (
        db.query(BookIssue)
        .options(joinedload(BookIssue.book), joinedload(BookIssue.student), joinedload(BookIssue.teacher))
        .filter(
            BookIssue.school_id == current_user.school_id,
            BookIssue.return_date.is_(None),
            BookIssue.due_date < date.today(),
        )
        .order_by(BookIssue.due_date.asc())
        .all()
    )
    return [BookIssueResponse(**_issue_to_response(i)) for i in rows]


@router.get("/history/{borrower_type}/{borrower_id}", response_model=list[BookIssueResponse])
def borrowing_history(
    borrower_type: str,
    borrower_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_bookissue")),
):
    """A student's or a staff member's full loan history (open and returned)."""
    if borrower_type not in ("student", "staff"):
        raise HTTPException(status_code=400, detail="borrower_type must be student or staff")
    query = db.query(BookIssue).filter(BookIssue.school_id == current_user.school_id)
    query = query.options(joinedload(BookIssue.book), joinedload(BookIssue.student), joinedload(BookIssue.teacher))
    if borrower_type == "student":
        exists = (
            db.query(Student).filter(Student.id == borrower_id, Student.school_id == current_user.school_id).first()
        )
        if not exists:
            raise HTTPException(status_code=404, detail="Student not found")
        query = query.filter(BookIssue.student_id == borrower_id)
    else:
        exists = (
            db.query(Teacher).filter(Teacher.id == borrower_id, Teacher.school_id == current_user.school_id).first()
        )
        if not exists:
            raise HTTPException(status_code=404, detail="Staff member not found")
        query = query.filter(BookIssue.teacher_id == borrower_id)
    rows = query.order_by(BookIssue.issue_date.desc(), BookIssue.id.desc()).all()
    return [BookIssueResponse(**_issue_to_response(i)) for i in rows]


@router.post("/issues", response_model=BookIssueResponse, status_code=status.HTTP_201_CREATED)
def create_issue(
    data: BookIssueCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_bookissue")),
):
    book = _book_for(db, current_user.school_id, data.book_id)

    # Exactly one borrower: a student OR a staff member.
    if (data.student_id is None) == (data.teacher_id is None):
        raise HTTPException(
            status_code=400,
            detail="Choose exactly one borrower: a student or a staff member",
        )
    if data.student_id is not None:
        student = (
            db.query(Student).filter(Student.id == data.student_id, Student.school_id == current_user.school_id).first()
        )
        if not student:
            raise HTTPException(status_code=404, detail="Student not found")
    else:
        teacher = (
            db.query(Teacher).filter(Teacher.id == data.teacher_id, Teacher.school_id == current_user.school_id).first()
        )
        if not teacher:
            raise HTTPException(status_code=404, detail="Staff member not found")

    issue_date = data.issue_date or date.today()
    due_date = data.due_date or issue_date + timedelta(days=DEFAULT_LOAN_DAYS)
    if due_date < issue_date:
        raise HTTPException(status_code=400, detail="due_date must be on or after issue_date")

    if book.copies_available <= 0:
        raise HTTPException(
            status_code=409,
            detail=f"No copies available: all {book.copies_total} of '{book.title}' are on loan",
        )

    # One open loan per (book, borrower) - a copy cannot be out twice.
    borrower_clause = (
        BookIssue.student_id == data.student_id
        if data.student_id is not None
        else BookIssue.teacher_id == data.teacher_id
    )
    open_loan = (
        db.query(BookIssue)
        .filter(BookIssue.book_id == book.id, BookIssue.return_date.is_(None), borrower_clause)
        .first()
    )
    if open_loan:
        raise HTTPException(status_code=409, detail="This borrower already has this book on loan")

    issue = BookIssue(
        school_id=current_user.school_id,
        book_id=book.id,
        student_id=data.student_id,
        teacher_id=data.teacher_id,
        issue_date=issue_date,
        due_date=due_date,
        notes=data.notes,
        issued_by=current_user.id,
    )
    book.copies_available -= 1
    db.add(issue)
    db.commit()
    db.refresh(issue)
    return BookIssueResponse(**_issue_to_response(issue))


@router.patch("/issues/{issue_id}", response_model=BookIssueResponse)
def update_issue(
    issue_id: int,
    data: BookIssueUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_bookissue")),
):
    issue = _issue_for(db, current_user.school_id, issue_id)

    # A return: stamp the date, put the copy back, fine the days late.
    if data.return_date is not None:
        if issue.return_date is not None:
            raise HTTPException(status_code=409, detail="This loan is already returned")
        if data.return_date < issue.issue_date:
            raise HTTPException(status_code=400, detail="return_date must be on or after issue_date")
        issue.return_date = data.return_date
        book = db.query(Book).filter(Book.id == issue.book_id).first()
        if book and book.copies_available < book.copies_total:
            book.copies_available += 1
        # The overdue charge, raised automatically for the days late.
        days_late = (data.return_date - issue.due_date).days
        if days_late > 0:
            db.add(
                BookFine(
                    school_id=issue.school_id,
                    issue_id=issue.id,
                    amount=round(days_late * OVERDUE_FINE_PER_DAY, 2),
                    reason=f"Overdue: {days_late} day(s) late",
                    status="pending",
                    recorded_by=current_user.id,
                )
            )

    # Rescheduling only makes sense while the copy is still out.
    if data.due_date is not None:
        if issue.return_date is not None:
            raise HTTPException(status_code=409, detail="A returned loan cannot be rescheduled")
        if data.due_date < issue.issue_date:
            raise HTTPException(status_code=400, detail="due_date must be on or after issue_date")
        issue.due_date = data.due_date

    if data.notes is not None:
        issue.notes = data.notes

    db.commit()
    db.refresh(issue)
    return BookIssueResponse(**_issue_to_response(issue))


# ----------------------------------------------------------------- fines


@router.get("/fines", response_model=list[BookFineResponse])
def list_fines(
    status_filter: str | None = Query(default=None, alias="status"),
    issue_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_bookfine")),
):
    if status_filter is not None and status_filter not in FINE_STATUSES:
        raise HTTPException(status_code=400, detail="status must be one of pending, paid, waived")
    query = db.query(BookFine).filter(BookFine.school_id == current_user.school_id)
    query = query.options(joinedload(BookFine.issue).joinedload(BookIssue.book))
    if status_filter is not None:
        query = query.filter(BookFine.status == status_filter)
    if issue_id is not None:
        query = query.filter(BookFine.issue_id == issue_id)
    rows = query.order_by(BookFine.created_at.desc()).all()
    return [BookFineResponse.model_validate(f) for f in rows]


@router.post("/fines", response_model=BookFineResponse, status_code=status.HTTP_201_CREATED)
def create_fine(
    data: BookFineCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_bookfine")),
):
    if data.status not in FINE_STATUSES:
        raise HTTPException(status_code=400, detail="status must be one of pending, paid, waived")
    issue = _issue_for(db, current_user.school_id, data.issue_id)
    fine = BookFine(
        school_id=issue.school_id,
        issue_id=issue.id,
        amount=data.amount,
        reason=data.reason,
        status=data.status,
        recorded_by=current_user.id,
    )
    db.add(fine)
    db.commit()
    db.refresh(fine)
    return BookFineResponse.model_validate(fine)


@router.patch("/fines/{fine_id}", response_model=BookFineResponse)
def update_fine(
    fine_id: int,
    data: BookFineUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_bookfine")),
):
    fine = _fine_for(db, current_user.school_id, fine_id)
    if data.status is not None:
        if data.status not in FINE_STATUSES:
            raise HTTPException(status_code=400, detail="status must be one of pending, paid, waived")
        fine.status = data.status
    if data.amount is not None:
        fine.amount = data.amount
    if data.reason is not None:
        fine.reason = data.reason
    db.commit()
    db.refresh(fine)
    return BookFineResponse.model_validate(fine)
