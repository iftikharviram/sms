from sqlalchemy import ForeignKey, Integer, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin


class SectionSubject(Base, TimestampMixin):
    """Section curriculum: which subjects a section takes and how many periods/week."""

    __tablename__ = "section_subjects"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    section_id: Mapped[int] = mapped_column(ForeignKey("sections.id", ondelete="CASCADE"), nullable=False)
    subject_id: Mapped[int] = mapped_column(ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False)
    periods_per_week: Mapped[int | None] = mapped_column(Integer, nullable=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False)

    section = relationship("Section")
    subject = relationship("Subject")

    __table_args__ = (
        UniqueConstraint("section_id", "subject_id", name="uq_section_subject"),
    )

    def __repr__(self) -> str:
        return f"<SectionSubject S:{self.section_id} Subj:{self.subject_id}>"
