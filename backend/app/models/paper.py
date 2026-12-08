from sqlalchemy import ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin


class Paper(Base, TimestampMixin):
    """A generated question paper: the configuration that was asked for.

    The chosen chapter list and the per-type counts are stored so the paper
    can be regenerated and audited later; the drawn questions themselves live
    in ``paper_questions`` as snapshots.
    """

    __tablename__ = "papers"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True)
    class_id: Mapped[int] = mapped_column(ForeignKey("classes.id", ondelete="CASCADE"), nullable=False, index=True)
    subject_id: Mapped[int] = mapped_column(ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False, index=True)

    title: Mapped[str] = mapped_column(String(200), nullable=False)
    # The chapter range the teacher selected, in the order they picked it.
    chapters: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    mcq_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    short_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    long_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_marks: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    duration_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # The medium the draw was made in (`english` | `urdu`). Stored on the paper
    # so a re-draw and the printed sheet both know, independently of whatever
    # the school's default is changed to later.
    medium: Mapped[str] = mapped_column(String(10), nullable=False, default="english")

    generated_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    school = relationship("School")
    school_class = relationship("SchoolClass")
    subject = relationship("Subject")
    generated_by = relationship("User", foreign_keys=[generated_by_user_id])
    questions = relationship(
        "PaperQuestion",
        back_populates="paper",
        cascade="all, delete-orphan",
        order_by="PaperQuestion.position",
    )

    def __repr__(self) -> str:
        return f"<Paper {self.id} {self.title}>"


class PaperQuestion(Base, TimestampMixin):
    """One drawn question, snapshotted at generation time.

    ``question_text`` / ``answer_text`` / ``options`` are COPIES, not reads
    through the FK: editing or deleting a bank question afterwards must never
    silently change a paper that was already generated (and printed). The
    ``question_id`` link is kept only as a lineage pointer, and it is SET NULL
    so a bank cleanup never destroys a paper.
    """

    __tablename__ = "paper_questions"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    paper_id: Mapped[int] = mapped_column(ForeignKey("papers.id", ondelete="CASCADE"), nullable=False, index=True)
    question_id: Mapped[int | None] = mapped_column(
        ForeignKey("questions.id", ondelete="SET NULL"), nullable=True, index=True
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    # --- snapshot columns (never re-read from the bank) ---
    question_type: Mapped[str] = mapped_column(String(10), nullable=False)
    chapter: Mapped[str] = mapped_column(String(150), nullable=False)
    difficulty: Mapped[str] = mapped_column(String(10), nullable=False, default="medium")
    marks: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    question_text: Mapped[str] = mapped_column(Text, nullable=False)
    answer_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    # [{"text": "...", "is_correct": true}, ...] - an MCQ answer key snapshot.
    options: Mapped[list] = mapped_column(JSON, nullable=False, default=list)

    paper = relationship("Paper", back_populates="questions")
    question = relationship("Question")

    def __repr__(self) -> str:
        return f"<PaperQuestion {self.id} paper={self.paper_id} {self.question_type}>"
