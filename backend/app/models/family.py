from datetime import date

from sqlalchemy import Boolean, Date, Float, ForeignKey, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin


class Family(Base, TimestampMixin):
    """A family groups children and their guardians into one account."""

    __tablename__ = "families"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    family_code: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    family_name: Mapped[str] = mapped_column(String(200), nullable=False)
    primary_contact: Mapped[str | None] = mapped_column(String(20), nullable=True)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)

    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False)
    # Login the school admin creates for this family (role: Parent), so one
    # guardian ID/password opens every child's records.
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)

    school = relationship("School")
    user = relationship("User")
    guardians = relationship("Parent", back_populates="family", cascade="all, delete-orphan")
    students = relationship("Student", back_populates="family")
    wallets = relationship("FamilyWallet", back_populates="family", cascade="all, delete-orphan")
    fee_profiles = relationship("FamilyFeeProfile", back_populates="family", cascade="all, delete-orphan")

    __table_args__ = (UniqueConstraint("family_code", "school_id", name="uq_family_code_school"),)

    def __repr__(self) -> str:
        return f"<Family {self.family_code} {self.family_name}>"


class FamilyWallet(Base, TimestampMixin):
    __tablename__ = "family_wallets"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    balance: Mapped[float] = mapped_column(Numeric(12, 2), default=0.0)

    family_id: Mapped[int] = mapped_column(ForeignKey("families.id", ondelete="CASCADE"), nullable=False)

    family = relationship("Family", back_populates="wallets")

    __table_args__ = (UniqueConstraint("family_id", name="uq_family_wallet_family"),)

    def __repr__(self) -> str:
        return f"<FamilyWallet Family:{self.family_id} balance:{self.balance}>"


class FamilyWalletTransaction(Base, TimestampMixin):
    __tablename__ = "family_wallet_transactions"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    transaction_type: Mapped[str] = mapped_column(String(20), nullable=False)  # credit / debit
    method: Mapped[str | None] = mapped_column(String(30), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    family_id: Mapped[int] = mapped_column(ForeignKey("families.id", ondelete="CASCADE"), nullable=False)

    family = relationship("Family")


class ConcessionPolicy(Base, TimestampMixin):
    """Fee concession policies, e.g. sibling discount for the 2nd/3rd child."""

    __tablename__ = "concession_policies"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    concession_type: Mapped[str] = mapped_column(String(10), nullable=False)  # percent / fixed
    value: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    min_child_position: Mapped[int] = mapped_column(default=2)  # 2 = 2nd child, 3 = 3rd child, ...
    applies_to_fee_head_id: Mapped[int | None] = mapped_column(
        ForeignKey("fee_heads.id", ondelete="SET NULL"), nullable=True
    )
    academic_year_id: Mapped[int | None] = mapped_column(
        ForeignKey("academic_years.id", ondelete="CASCADE"), nullable=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False)

    fee_head = relationship("FeeHead")
    academic_year = relationship("AcademicYear")

    def __repr__(self) -> str:
        return f"<ConcessionPolicy {self.name}: {self.min_child_position}nd+ child {self.concession_type} {self.value}>"


class FamilyFeeProfile(Base, TimestampMixin):
    """Session-scoped sibling discount enablement per family."""

    __tablename__ = "family_fee_profiles"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    sibling_discount_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    effective_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)

    family_id: Mapped[int] = mapped_column(ForeignKey("families.id", ondelete="CASCADE"), nullable=False)
    academic_year_id: Mapped[int] = mapped_column(ForeignKey("academic_years.id", ondelete="CASCADE"), nullable=False)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False)

    family = relationship("Family", back_populates="fee_profiles")
    academic_year = relationship("AcademicYear")

    __table_args__ = (UniqueConstraint("family_id", "academic_year_id", name="uq_family_profile_family_session"),)

    def __repr__(self) -> str:
        return f"<FamilyFeeProfile Family:{self.family_id} enabled:{self.sibling_discount_enabled}>"
