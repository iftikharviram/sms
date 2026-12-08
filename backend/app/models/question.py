from sqlalchemy import Boolean, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin


class Question(Base, TimestampMixin):
    """One entry in the school's question bank.

    Scoped by school (the tenant) plus the class and subject it is taught to,
    so every school keeps its own bank and a teacher only ever draws from the
    classes they actually teach.

    ``chapter`` is free text rather than a FK: there is no chapters table in
    this schema, and ``lesson_plans.chapter`` is already a String(150) - using
    the same shape keeps "which chapters have I planned?" and "which chapters
    can I draw questions from?" answerable with the same vocabulary.

    ``created_by_user_id`` is deliberately nullable: the requirement is that
    any teacher may add questions for their own subjects, but the teacher id
    is not required on the record - school_id comes from the authenticated
    tenant and the author is kept for audit only.
    """

    __tablename__ = "questions"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True)
    class_id: Mapped[int] = mapped_column(ForeignKey("classes.id", ondelete="CASCADE"), nullable=False, index=True)
    subject_id: Mapped[int] = mapped_column(ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False, index=True)
    chapter: Mapped[str] = mapped_column(String(150), nullable=False)

    question_type: Mapped[str] = mapped_column(String(10), nullable=False, default="mcq")  # mcq | short | long
    question_text: Mapped[str] = mapped_column(Text, nullable=False)
    difficulty: Mapped[str] = mapped_column(String(10), nullable=False, default="medium")  # easy | medium | hard
    marks: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    # Model answer: the correct option text for an MCQ, the expected response
    # for short/long. Rendered in the answer key, never in the question list.
    answer_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    # draft | active - only Active questions are ever drawn into a paper.
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="active")
    # Instruction medium this question is WRITTEN in: `english` | `urdu`.
    # Kept per question (not per school) so one paper can never mix the two:
    # the draw filters on it, and a school running both mediums just keeps two
    # banks side by side. Defaults to the school's medium at creation.
    medium: Mapped[str] = mapped_column(String(10), nullable=False, default="english")

    created_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )

    school = relationship("School")
    school_class = relationship("SchoolClass")
    subject = relationship("Subject")
    created_by = relationship("User", foreign_keys=[created_by_user_id])
    options = relationship(
        "QuestionOption",
        back_populates="question",
        cascade="all, delete-orphan",
        order_by="QuestionOption.position",
    )

    def __repr__(self) -> str:
        return f"<Question {self.id} {self.question_type} {self.chapter}>"


class QuestionOption(Base, TimestampMixin):
    """One answer choice of an MCQ. Only MCQ questions carry options."""

    __tablename__ = "question_options"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    question_id: Mapped[int] = mapped_column(
        ForeignKey("questions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    option_text: Mapped[str] = mapped_column(Text, nullable=False)
    is_correct: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    question = relationship("Question", back_populates="options")

    def __repr__(self) -> str:
        return f"<QuestionOption {self.id} q={self.question_id}>"
