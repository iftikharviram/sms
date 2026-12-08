from sqlalchemy import Column, ForeignKey, String, Table, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin

fee_group_classes = Table(
    "fee_group_classes",
    Base.metadata,
    Column("fee_group_id", ForeignKey("fee_groups.id", ondelete="CASCADE"), primary_key=True),
    Column("class_id", ForeignKey("classes.id", ondelete="CASCADE"), primary_key=True),
)


class FeeGroup(Base, TimestampMixin):
    __tablename__ = "fee_groups"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    academic_year_id: Mapped[int] = mapped_column(ForeignKey("academic_years.id", ondelete="CASCADE"), nullable=False)

    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False)

    school = relationship("School", back_populates="fee_groups")
    academic_year = relationship("AcademicYear")
    classes = relationship("SchoolClass", secondary=fee_group_classes, backref="fee_groups")
    structures = relationship("FeeStructure", back_populates="fee_group", cascade="all, delete-orphan")

    __table_args__ = (
        UniqueConstraint("name", "academic_year_id", "school_id", name="uq_fee_group_name_year_school"),
    )

    def __repr__(self) -> str:
        return f"<FeeGroup {self.name}>"
