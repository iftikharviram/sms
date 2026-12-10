from sqlalchemy import Boolean, Float, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin


class School(Base, TimestampMixin):
    __tablename__ = "schools"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    code: Mapped[str] = mapped_column(String(50), unique=True, nullable=False, index=True)
    # 3-digit numeric campus/branch code used as the PSID block for bank fee challans
    campus_code: Mapped[str | None] = mapped_column(String(3), nullable=True, unique=True, index=True)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    logo_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    # Student portal: students always see their own fees unless a school opts out.
    show_fees_to_students: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # Monthly fee billing. FALSE (the default) = a human clicks Generate Monthly
    # and Generate on /fees; TRUE = the scheduler does both unattended on the
    # 1st of each month. Schools run manually for a month or two first, then
    # flip this on once they trust the output.
    auto_billing_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # Accountant Portal approval thresholds (School Admin configures these).
    # An expense at/above the threshold that is not entered by an approver is
    # held as `pending` until a principal/admin approves it.
    expense_approval_threshold: Mapped[float] = mapped_column(Float, default=10000.0, nullable=False)
    concession_approval_threshold: Mapped[float] = mapped_column(Float, default=5000.0, nullable=False)
    payroll_requires_approval: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # Registrar Portal: when TRUE the Registrar's approval only moves an
    # application to `approved`-pending - the Principal/Admin must approve.
    admission_requires_approval: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # Examination slips vs unpaid fees. FALSE (the default) = an unpaid fee
    # never stops a student getting their roll slip; TRUE = a campus with
    # outstanding dues is refused its own slip PDF until the balance clears.
    # Opt-in only: withholding a slip is a policy decision, never a default.
    exam_slip_withhold_unpaid: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # Instruction medium: `english` | `urdu`. A school teaches in one of them,
    # so this is the DEFAULT every new question and paper inherits - a teacher
    # at an Urdu-medium school never has to pick it. The bank itself is
    # per-question, which is what lets a bilingual campus hold both.
    medium: Mapped[str] = mapped_column(String(10), nullable=False, default="english")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    users = relationship("User", back_populates="school")
    academic_years = relationship("AcademicYear", back_populates="school")
    classes = relationship("SchoolClass", back_populates="school")
    sections = relationship("Section", back_populates="school")
    subjects = relationship("Subject", back_populates="school")
    students = relationship("Student", back_populates="school")
    parents = relationship("Parent", back_populates="school")
    teachers = relationship("Teacher", back_populates="school")
    fee_heads = relationship("FeeHead", back_populates="school", cascade="all, delete-orphan")
    fee_groups = relationship("FeeGroup", back_populates="school", cascade="all, delete-orphan")
    board_fee_schedules = relationship("BoardFeeSchedule", back_populates="school", cascade="all, delete-orphan")
    rooms = relationship("Room", back_populates="school", cascade="all, delete-orphan")
    school_days = relationship("SchoolDay", back_populates="school", cascade="all, delete-orphan")
    periods = relationship("Period", back_populates="school", cascade="all, delete-orphan")

    def __repr__(self) -> str:
        return f"<School {self.code}>"
