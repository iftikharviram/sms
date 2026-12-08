"""The library: what the school owns, who has it, and what they owe.

Four tables, all school-owned like everything else here: `book_categories`
files the catalog, `books` is the catalog with its copy inventory, `book_issues`
is the loan history (students AND staff borrow), and `book_fines` records what
a late or damaged return costs. Loan rows are never deleted - returns stamp
`return_date`, history stays.
"""

from datetime import date

from sqlalchemy import Date, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin


class BookCategory(Base, TimestampMixin):
    """A shelf the books file under: Fiction, Science, Reference ..."""

    __tablename__ = "book_categories"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    __table_args__ = (UniqueConstraint("school_id", name, name="uq_book_category_school_name"),)

    def __repr__(self) -> str:
        return f"<BookCategory {self.name}>"


class Book(Base, TimestampMixin):
    """One catalog entry and its copy inventory.

    `copies_available` is the live count: issuing a copy decrements it,
    returning one increments it. The invariant `available <= total` is kept
    by the API, and `total` may never drop below the copies already out.
    """

    __tablename__ = "books"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False)
    category_id: Mapped[int | None] = mapped_column(
        ForeignKey("book_categories.id", ondelete="SET NULL"), nullable=True, index=True
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    author: Mapped[str | None] = mapped_column(String(120), nullable=True)
    isbn: Mapped[str | None] = mapped_column(String(30), nullable=True)
    publisher: Mapped[str | None] = mapped_column(String(120), nullable=True)
    edition: Mapped[str | None] = mapped_column(String(30), nullable=True)
    publication_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    copies_total: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    copies_available: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    shelf_location: Mapped[str | None] = mapped_column(String(50), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    category = relationship("BookCategory")
    issues = relationship("BookIssue", back_populates="book")

    @property
    def copies_out(self) -> int:
        return max(0, self.copies_total - self.copies_available)

    @property
    def category_name(self) -> str | None:
        return self.category.name if self.category else None

    def __repr__(self) -> str:
        return f"<Book {self.title} {self.copies_available}/{self.copies_total}>"


class BookIssue(Base, TimestampMixin):
    """One loan: a book out to a student or a staff member.

    Exactly one of `student_id` / `teacher_id` is set (the API enforces it).
    A loan ends by stamping `return_date` - rows are never deleted, so the
    borrowing history survives every return.
    """

    __tablename__ = "book_issues"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False)
    book_id: Mapped[int] = mapped_column(ForeignKey("books.id", ondelete="CASCADE"), nullable=False, index=True)
    student_id: Mapped[int | None] = mapped_column(
        ForeignKey("students.id", ondelete="SET NULL"), nullable=True, index=True
    )
    # Staff borrow too: a teacher (staff member) checked out a copy.
    teacher_id: Mapped[int | None] = mapped_column(
        ForeignKey("teachers.id", ondelete="SET NULL"), nullable=True, index=True
    )
    issue_date: Mapped[date] = mapped_column(Date, nullable=False)
    due_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    # NULL = still out. Stamped on return; the loan row stays forever.
    return_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    issued_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    book = relationship("Book", back_populates="issues")
    student = relationship("Student")
    teacher = relationship("Teacher")
    recorder = relationship("User", foreign_keys=[issued_by])
    fines = relationship("BookFine", back_populates="issue")

    @property
    def status(self) -> str:
        return "returned" if self.return_date else "issued"

    @property
    def book_title(self) -> str | None:
        return self.book.title if self.book else None

    @property
    def book_isbn(self) -> str | None:
        return self.book.isbn if self.book else None

    @property
    def student_name(self) -> str | None:
        if not self.student:
            return None
        return f"{self.student.first_name} {self.student.last_name}".strip()

    @property
    def student_no(self) -> str | None:
        return self.student.student_id if self.student else None

    @property
    def teacher_name(self) -> str | None:
        if not self.teacher:
            return None
        return f"{self.teacher.first_name} {self.teacher.last_name}".strip()

    @property
    def issued_by_name(self) -> str | None:
        if not self.recorder:
            return None
        return f"{self.recorder.first_name} {self.recorder.last_name}".strip() or self.recorder.username

    @property
    def borrower_name(self) -> str | None:
        return self.student_name or self.teacher_name

    def days_overdue(self, today: date | None = None) -> int:
        """Days past due while the copy is still out (0 once returned)."""
        if self.return_date:
            return 0
        today = today or date.today()
        return max(0, (today - self.due_date).days)

    def __repr__(self) -> str:
        return f"<BookIssue {self.book_id} due:{self.due_date}>"


class BookFine(Base, TimestampMixin):
    """What a late or damaged return costs: pending, paid or waived.

    Overdue returns raise one automatically (days late x the per-day rate);
    the librarian can also record damage/loss fines by hand. Financial rows
    are never deleted either - they are settled or waived instead.
    """

    __tablename__ = "book_fines"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False)
    issue_id: Mapped[int] = mapped_column(ForeignKey("book_issues.id", ondelete="CASCADE"), nullable=False, index=True)
    amount: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    reason: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")  # pending | paid | waived
    recorded_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    issue = relationship("BookIssue", back_populates="fines")
    recorder = relationship("User", foreign_keys=[recorded_by])

    @property
    def recorded_by_name(self) -> str | None:
        if not self.recorder:
            return None
        return f"{self.recorder.first_name} {self.recorder.last_name}".strip() or self.recorder.username

    @property
    def book_title(self) -> str | None:
        return self.issue.book_title if self.issue else None

    @property
    def borrower_name(self) -> str | None:
        return self.issue.borrower_name if self.issue else None

    def __repr__(self) -> str:
        return f"<BookFine {self.amount} {self.status}>"
