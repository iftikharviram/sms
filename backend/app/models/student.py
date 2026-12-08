from datetime import date

from sqlalchemy import Date, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin


class Student(Base, TimestampMixin):
    __tablename__ = "students"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    student_id: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    roll_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    photo: Mapped[str | None] = mapped_column(String(500), nullable=True)

    first_name: Mapped[str] = mapped_column(String(100), nullable=False)
    last_name: Mapped[str] = mapped_column(String(100), nullable=False)
    date_of_birth: Mapped[date | None] = mapped_column(Date, nullable=True)
    gender: Mapped[str | None] = mapped_column(String(10), nullable=True)
    cnic: Mapped[str | None] = mapped_column(String(20), nullable=True)
    admission_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    # Human-readable admission number (GVHS001-2026-00001): unique per school.
    # The internal identity stays the integer PK / student_id above.
    admission_number: Mapped[str | None] = mapped_column(String(30), nullable=True, index=True)
    # Registrar Portal personal extras (step 1 of the admission form).
    blood_group: Mapped[str | None] = mapped_column(String(10), nullable=True)
    previous_school: Mapped[str | None] = mapped_column(String(255), nullable=True)
    previous_class: Mapped[str | None] = mapped_column(String(100), nullable=True)
    previous_record: Mapped[str | None] = mapped_column(Text, nullable=True)
    emergency_contact: Mapped[str | None] = mapped_column(String(100), nullable=True)
    authorized_pickup: Mapped[str | None] = mapped_column(String(200), nullable=True)
    # regular | scholarship
    student_category: Mapped[str | None] = mapped_column(String(20), nullable=True)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    religion: Mapped[str | None] = mapped_column(String(50), nullable=True)
    urdu_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    enrollment_status: Mapped[str] = mapped_column(String(20), default="active")

    father_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    father_cnic: Mapped[str | None] = mapped_column(String(20), nullable=True)
    father_phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    father_whatsapp: Mapped[str | None] = mapped_column(String(20), nullable=True)
    father_workplace: Mapped[str | None] = mapped_column(String(255), nullable=True)
    mother_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    mother_cnic: Mapped[str | None] = mapped_column(String(20), nullable=True)
    mother_phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    mother_whatsapp: Mapped[str | None] = mapped_column(String(20), nullable=True)
    mother_workplace: Mapped[str | None] = mapped_column(String(255), nullable=True)

    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False)
    family_id: Mapped[int | None] = mapped_column(ForeignKey("families.id", ondelete="SET NULL"), nullable=True, index=True)
    class_id: Mapped[int | None] = mapped_column(ForeignKey("classes.id", ondelete="SET NULL"), nullable=True)
    section_id: Mapped[int | None] = mapped_column(ForeignKey("sections.id", ondelete="SET NULL"), nullable=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)

    school = relationship("School", back_populates="students")
    family = relationship("Family", back_populates="students")
    school_class = relationship("SchoolClass")
    section = relationship("Section")
    user = relationship("User")
    parents = relationship("Parent", secondary="student_parent", back_populates="students")
    documents = relationship("StudentDocument", back_populates="student", cascade="all, delete-orphan")
    enrollments = relationship(
        "StudentEnrollment", back_populates="student", cascade="all, delete-orphan", order_by="StudentEnrollment.id"
    )
    promotions = relationship("StudentPromotion", back_populates="student", cascade="all, delete-orphan", order_by="StudentPromotion.id")
    fee_assignments = relationship("StudentFeeAssignment", back_populates="student", cascade="all, delete-orphan")
    fee_concessions = relationship("FeeConcession", back_populates="student", cascade="all, delete-orphan")
    transport_assignments = relationship("StudentTransportAssignment", back_populates="student", cascade="all, delete-orphan")

    __table_args__ = (
        UniqueConstraint("student_id", "school_id", name="uq_student_id_school"),
        UniqueConstraint("roll_number", "section_id", name="uq_roll_number_section"),
        # Admission numbers only have to be unique inside one tenant.
        UniqueConstraint("admission_number", "school_id", name="uq_students_admission_number_school"),
    )

    def __repr__(self) -> str:
        return f"<Student {self.student_id}>"
