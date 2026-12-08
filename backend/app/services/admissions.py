"""Admission workflow: draft -> submitted -> under review -> approved -> enrolled.

Approval is the only place a `students` row is born from an application: it
generates the admission number, reuses or creates the guardians in the
family module (one parent account per real person, never duplicated), opens
the session's enrollment row and links any documents uploaded against the
application. Nothing here touches money - fee invoices come from the
existing auto-assignment path and stay the Accountant's business.
"""

from __future__ import annotations

from datetime import UTC, date, datetime

from fastapi import HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.academic_year import AcademicYear
from app.models.admission import AdmissionInquiry, StudentAdmission, StudentChange, StudentTransfer
from app.models.family import Family
from app.models.parent import Parent, student_parent
from app.models.school import School
from app.models.school_class import SchoolClass
from app.models.section import Section
from app.models.student import Student
from app.models.student_document import StudentDocument
from app.models.student_enrollment import StudentEnrollment
from app.models.user import User
from app.schemas.admission import AdmissionCreate, AdmissionUpdate
from app.schemas.student import StudentCreate
from app.services.admission_numbers import next_admission_number

EDITABLE_STATUSES = ("draft", "submitted", "under_review")
FINAL_STATUSES = ("approved", "rejected", "enrolled")

INQUIRY_PENDING = ("new", "contacted", "visit_scheduled")


# --------------------------------------------------------------- helpers


def get_admission(db: Session, school_id: int, admission_id: int) -> StudentAdmission:
    admission = (
        db.query(StudentAdmission)
        .filter(StudentAdmission.id == admission_id, StudentAdmission.school_id == school_id)
        .first()
    )
    if admission is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Admission not found")
    return admission


def current_academic_year(db: Session, school_id: int) -> AcademicYear | None:
    year = (
        db.query(AcademicYear)
        .filter(AcademicYear.school_id == school_id, AcademicYear.is_current.is_(True))
        .first()
    )
    if year:
        return year
    return (
        db.query(AcademicYear)
        .filter(AcademicYear.school_id == school_id)
        .order_by(AcademicYear.start_date.desc())
        .first()
    )


def section_occupancy(db: Session, school_id: int) -> dict[int, int]:
    """Students currently seated per section (active records of this school)."""
    rows = (
        db.query(Student.section_id, func.count(Student.id))
        .filter(
            Student.school_id == school_id,
            Student.section_id.isnot(None),
            Student.enrollment_status == "active",
        )
        .group_by(Student.section_id)
        .all()
    )
    return {int(section_id): int(count) for section_id, count in rows}


def seat_options(db: Session, school_id: int, class_id: int | None = None) -> list[dict]:
    """Sections with capacity / occupied / free seats for the allocation UI."""
    query = db.query(Section).filter(Section.school_id == school_id)
    if class_id is not None:
        query = query.filter(Section.class_id == class_id)
    sections = query.order_by(Section.id).all()
    occupied = section_occupancy(db, school_id)
    options: list[dict] = []
    for section in sections:
        taken = occupied.get(section.id, 0)
        free = None if section.capacity is None else max(section.capacity - taken, 0)
        options.append(
            {
                "id": section.id,
                "name": section.name,
                "class_id": section.class_id,
                "capacity": section.capacity,
                "occupied": taken,
                "free": free,
                "is_full": free is not None and free <= 0,
            }
        )
    return options


def assert_seat_available(db: Session, school_id: int, section_id: int) -> Section:
    section = (
        db.query(Section)
        .filter(Section.id == section_id, Section.school_id == school_id)
        .first()
    )
    if section is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Section not found")
    if section.capacity is not None:
        taken = section_occupancy(db, school_id).get(section.id, 0)
        if taken >= section.capacity:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Section {section.name} is full ({taken}/{section.capacity} seats)",
            )
    return section


def log_student_change(
    db: Session,
    school_id: int,
    student_id: int,
    user: User | None,
    section: str,
    changes: dict,
    note: str | None = None,
) -> None:
    """Append one row to the student's change history (never updates old rows)."""
    if not changes and not note:
        return
    db.add(
        StudentChange(
            school_id=school_id,
            student_id=student_id,
            changed_by=user.id if user else None,
            section=section,
            changes=changes,
            note=note,
        )
    )


def validate_placement(
    db: Session,
    school_id: int,
    *,
    class_id: int | None = None,
    section_id: int | None = None,
    academic_year_id: int | None = None,
    parent_id: int | None = None,
    family_id: int | None = None,
) -> None:
    """Every foreign pointer on an application must belong to THIS school."""
    if class_id:
        cls = db.get(SchoolClass, class_id)
        if cls is None or cls.school_id != school_id:
            raise HTTPException(status_code=404, detail="Class not found")
    if section_id:
        section = assert_seat_available(db, school_id, section_id)
        if class_id and section.class_id != class_id:
            raise HTTPException(status_code=400, detail="Section does not belong to the selected class")
    if academic_year_id:
        year = db.get(AcademicYear, academic_year_id)
        if year is None or year.school_id != school_id:
            raise HTTPException(status_code=404, detail="Academic year not found")
    if parent_id:
        parent = db.get(Parent, parent_id)
        if parent is None or parent.school_id != school_id:
            raise HTTPException(status_code=404, detail="Parent not found")
    if family_id:
        family = db.get(Family, family_id)
        if family is None or family.school_id != school_id:
            raise HTTPException(status_code=404, detail="Family not found")


# ------------------------------------------------------------- CRUD


def create_admission(db: Session, school: School, user: User, payload: AdmissionCreate) -> StudentAdmission:
    data = payload.model_dump()
    inquiry_id = data.pop("inquiry_id", None)
    validate_placement(
        db,
        school.id,
        class_id=data.get("class_id"),
        section_id=data.get("section_id"),
        academic_year_id=data.get("academic_year_id"),
        parent_id=data.get("parent_id"),
        family_id=data.get("family_id"),
    )
    admission = StudentAdmission(**data, school_id=school.id, status="draft", created_by=user.id)
    if payload.academic_year_id is None:
        year = current_academic_year(db, school.id)
        if year:
            admission.academic_year_id = year.id
    if inquiry_id is not None:
        inquiry = (
            db.query(AdmissionInquiry)
            .filter(AdmissionInquiry.id == inquiry_id, AdmissionInquiry.school_id == school.id)
            .first()
        )
        if inquiry is None:
            raise HTTPException(status_code=404, detail="Inquiry not found")
        admission.inquiry_id = inquiry.id
    db.add(admission)
    db.commit()
    db.refresh(admission)
    if inquiry_id is not None:
        _mark_inquiry_converted(db, admission)
    return admission


def _mark_inquiry_converted(db: Session, admission: StudentAdmission) -> None:
    inquiry = db.get(AdmissionInquiry, admission.inquiry_id) if admission.inquiry_id else None
    if inquiry is None:
        return
    if inquiry.status in ("new", "contacted", "visit_scheduled"):
        inquiry.status = "application_submitted"
    inquiry.admission_id = admission.id
    db.commit()


def update_admission(db: Session, admission: StudentAdmission, payload: AdmissionUpdate) -> StudentAdmission:
    if admission.status in FINAL_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"A {admission.status.replace('_', ' ')} application can no longer be edited",
        )
    data = payload.model_dump(exclude_unset=True)
    validate_placement(
        db,
        admission.school_id,
        class_id=data.get("class_id", admission.class_id),
        section_id=data.get("section_id", admission.section_id),
        academic_year_id=data.get("academic_year_id", admission.academic_year_id),
        parent_id=data.get("parent_id", admission.parent_id),
        family_id=data.get("family_id", admission.family_id),
    )
    for field, value in data.items():
        setattr(admission, field, value)
    db.commit()
    db.refresh(admission)
    return admission


def transition(db: Session, admission: StudentAdmission, target: str, actor: User) -> StudentAdmission:
    """Move the workflow one step forward (or to rejected) with a timestamp."""
    allowed = {
        "submitted": ("draft",),
        "under_review": ("submitted",),
        "approved": ("submitted", "under_review"),
        "rejected": ("submitted", "under_review", "approved"),
        "enrolled": ("approved",),
    }
    if admission.status not in allowed[target]:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot move a {admission.status.replace('_', ' ')} application to {target.replace('_', ' ')}",
        )
    now = datetime.now(UTC)
    admission.status = target
    if target == "submitted":
        admission.submitted_at = now
    elif target == "under_review":
        admission.reviewed_at = now
    elif target == "approved":
        admission.approved_at = now
        admission.approved_by = actor.id
    elif target == "enrolled":
        admission.enrolled_at = now
        admission.enrolled_by = actor.id
    db.commit()
    db.refresh(admission)
    return admission


def approve_admission(db: Session, school: School, admission: StudentAdmission, actor: User) -> StudentAdmission:
    """Approve: number + student + enrollment, all in one transaction."""
    if admission.section_id:
        assert_seat_available(db, school.id, admission.section_id)

    admission = transition(db, admission, "approved", actor)

    if admission.student_id is None:
        student = _materialize_student(db, school, admission, actor)
        admission.student_id = student.id
        admission.admission_number = student.admission_number
        db.commit()
        db.refresh(admission)
    return admission


def enroll_admission(db: Session, admission: StudentAdmission, actor: User) -> StudentAdmission:
    """Final step: the student is on the rolls for the session."""
    admission = transition(db, admission, "enrolled", actor)
    if admission.student_id:
        student = db.get(Student, admission.student_id)
        if student and student.enrollment_status != "active":
            student.enrollment_status = "active"
            db.commit()
    return admission


def reject_admission(db: Session, admission: StudentAdmission, actor: User, reason: str | None) -> StudentAdmission:
    admission = transition(db, admission, "rejected", actor)
    admission.rejection_reason = reason
    if admission.inquiry_id:
        inquiry = db.get(AdmissionInquiry, admission.inquiry_id)
        if inquiry is not None and inquiry.status != "converted":
            inquiry.status = "rejected"
    db.commit()
    db.refresh(admission)
    return admission


# --------------------------------------------------- student materialization


def _find_parent_by_phone(db: Session, school_id: int, phone: str | None, relationship: str) -> Parent | None:
    """Reuse a guardian with this phone AND a compatible role.

    Households share one landline, so a phone hit alone is not enough: a
    "Mother" row must never be swallowed by the Father's lookup (or the
    siblings' mother would silently disappear from the family).
    """
    if not phone:
        return None
    candidates = (
        db.query(Parent)
        .filter(Parent.school_id == school_id, func.lower(Parent.phone) == phone.strip().lower())
        .all()
    )
    wanted = (relationship or "").strip().lower()
    for parent in candidates:
        current = (parent.guardian_relationship or "").strip().lower()
        if not current or current == wanted or wanted == "guardian" or current == "guardian":
            return parent
    return None


def _ensure_parent(
    db: Session,
    school_id: int,
    *,
    name: str | None,
    phone: str | None,
    relationship: str,
    family_id: int | None,
    address: str | None,
    cnic: str | None = None,
    email: str | None = None,
    reuse_id: int | None = None,
) -> Parent | None:
    """Reuse an existing guardian by id/phone; only create when nothing matches."""
    if reuse_id is not None:
        parent = db.get(Parent, reuse_id)
        if parent is not None and parent.school_id == school_id:
            return parent
    existing = _find_parent_by_phone(db, school_id, phone, relationship)
    if existing is not None:
        return existing
    if not name and not phone:
        return None
    parts = (name or "").split(None, 1)
    parent = Parent(
        first_name=parts[0] if parts else (name or "Guardian"),
        last_name=parts[1] if len(parts) > 1 else "",
        phone=phone or "",
        email=email,
        address=address,
        cnic=cnic,
        guardian_relationship=relationship,
        school_id=school_id,
        family_id=family_id,
        is_primary=False,
    )
    db.add(parent)
    db.flush()
    return parent


def _ensure_family(
    db: Session,
    school: School,
    admission: StudentAdmission,
    guardians: list[Parent],
) -> Family:
    """One family per household: follow an existing link, else open a new one."""
    if admission.family_id:
        family = db.get(Family, admission.family_id)
        if family is not None and family.school_id == school.id:
            return family
    for guardian in guardians:
        if guardian.family_id:
            family = db.get(Family, guardian.family_id)
            if family is not None and family.school_id == school.id:
                return family
    surname = (
        (admission.father_name or admission.guardian_name or admission.last_name or "").strip().split()[-1:]
    )
    family_name = f"{surname[0]} Family" if surname else f"{admission.last_name} Family"
    count = db.query(Family).filter(Family.school_id == school.id).count()
    family = Family(
        family_code=f"FAM-{school.id}-{1000 + count + 1}",
        family_name=family_name,
        primary_contact=admission.father_phone or admission.guardian_phone or admission.emergency_contact,
        address=admission.address,
        school_id=school.id,
    )
    db.add(family)
    db.flush()
    return family


def _materialize_student(db: Session, school: School, admission: StudentAdmission, actor: User) -> Student:
    """Create the `students` row (and its guardians/family/enrollment) once."""
    # parent id -> (row, relationship label); first claim on a row wins so a
    # shared phone can never relink the same guardian twice.
    guardians: dict[int, tuple[Parent, str]] = {}

    def _claim(parent: Parent | None, relationship: str) -> None:
        if parent is not None and parent.id not in guardians:
            guardians[parent.id] = (parent, relationship)

    _claim(
        _ensure_parent(
            db,
            school.id,
            name=admission.father_name,
            phone=admission.father_phone,
            relationship="Father",
            family_id=admission.family_id,
            address=admission.address,
        ),
        "Father",
    )
    _claim(
        _ensure_parent(
            db,
            school.id,
            name=admission.mother_name,
            phone=admission.mother_phone,
            relationship="Mother",
            family_id=admission.family_id,
            address=admission.address,
        ),
        "Mother",
    )
    _claim(
        _ensure_parent(
            db,
            school.id,
            name=admission.guardian_name,
            phone=admission.guardian_phone,
            relationship=admission.guardian_relationship or "Guardian",
            family_id=admission.family_id,
            address=admission.address,
            email=admission.email,
            reuse_id=admission.parent_id,
        ),
        admission.guardian_relationship or "Guardian",
    )

    claimed = [g for g, _ in guardians.values()]
    family = _ensure_family(db, school, admission, claimed)
    for guardian in claimed:
        guardian.family_id = family.id
    if claimed and not any(g.is_primary for g in claimed):
        claimed[0].is_primary = True

    payload = StudentCreate(
        first_name=admission.first_name,
        last_name=admission.last_name,
        date_of_birth=admission.date_of_birth,
        gender=admission.gender,
        cnic=admission.cnic,
        admission_date=admission.admission_date or date.today(),
        address=admission.address,
        email=admission.email,
        religion=admission.religion,
        father_name=admission.father_name,
        father_cnic=None,
        father_phone=admission.father_phone,
        mother_name=admission.mother_name,
        mother_phone=admission.mother_phone,
        blood_group=admission.blood_group,
        previous_school=admission.previous_school,
        previous_class=admission.previous_class,
        previous_record=admission.previous_record,
        emergency_contact=admission.emergency_contact,
        authorized_pickup=admission.authorized_pickup,
        student_category=admission.student_category,
        class_id=admission.class_id,
        section_id=admission.section_id,
        parent_ids=[g.id for g, _ in guardians.values()],
        family_id=family.id,
    )

    from app.crud.student import create_student

    student = create_student(db, payload, school_id=school.id)

    # Relationship labels (Father/Mother/Guardian) on the linking table.
    for parent, relationship in guardians.values():
        db.execute(
            student_parent.update()
            .where(student_parent.c.student_id == student.id, student_parent.c.parent_id == parent.id)
            .values(relationship=relationship)
        )

    year = None
    if admission.academic_year_id:
        year = db.get(AcademicYear, admission.academic_year_id)
    if year is None and admission.class_id:
        cls = db.get(SchoolClass, admission.class_id)
        if cls is not None:
            year = db.get(AcademicYear, cls.academic_year_id)
    if year is None:
        year = current_academic_year(db, school.id)
    if year is not None:
        enrollment = (
            db.query(StudentEnrollment)
            .filter(
                StudentEnrollment.student_id == student.id,
                StudentEnrollment.academic_year_id == year.id,
            )
            .first()
        )
        if enrollment is None:
            db.add(
                StudentEnrollment(
                    school_id=school.id,
                    student_id=student.id,
                    academic_year_id=year.id,
                    class_id=student.class_id,
                    section_id=student.section_id,
                    roll_number=student.roll_number,
                    status="active",
                )
            )

    # Documents uploaded against the application follow the student.
    db.query(StudentDocument).filter(StudentDocument.admission_id == admission.id).update(
        {"student_id": student.id, "school_id": school.id}, synchronize_session=False
    )

    log_student_change(
        db,
        school.id,
        student.id,
        actor,
        "admission",
        {"admission_number": student.admission_number, "status": "enrolled"}
        if student.admission_number
        else {"status": "enrolled"},
        note=f"Admitted via application #{admission.id}",
    )
    db.commit()
    db.refresh(student)
    return student


# ---------------------------------------------------------- allocation


def assign_section(
    db: Session,
    school_id: int,
    student_id: int,
    section_id: int,
    academic_year_id: int | None,
    actor: User,
    record_transfer: bool = True,
) -> Student:
    """Seat a student (assign / move) without erasing where they were before.

    The current session's `student_enrollments` row is updated (that IS this
    session's record), every older session's row stays untouched, and the move
    itself is appended to `student_transfers` + the change history.
    """
    student = (
        db.query(Student)
        .filter(Student.id == student_id, Student.school_id == school_id, )
        .first()
    )
    if student is None:
        raise HTTPException(status_code=404, detail="Student not found")
    if student.enrollment_status != "active":
        raise HTTPException(status_code=409, detail=f"Student is {student.enrollment_status}, not active")
    section = (
        db.query(Section)
        .filter(Section.id == section_id, Section.school_id == school_id)
        .first()
    )
    if section is None:
        raise HTTPException(status_code=404, detail="Section not found")
    if student.section_id == section_id:
        raise HTTPException(status_code=409, detail="Student is already in this section")

    if section.capacity is not None:
        taken = (
            db.query(func.count(Student.id))
            .filter(
                Student.school_id == school_id,
                Student.section_id == section_id,
                Student.enrollment_status == "active",
                Student.id != student.id,
            )
            .scalar()
            or 0
        )
        if taken >= section.capacity:
            raise HTTPException(
                status_code=409,
                detail=f"Section {section.name} is full ({taken}/{section.capacity} seats)",
            )

    from app.crud.student import _generate_roll_number

    from_class_id, from_section_id = student.class_id, student.section_id
    student.class_id = section.class_id
    student.section_id = section.id
    student.roll_number = _generate_roll_number(db, section.id, school_id)

    year_id = academic_year_id
    if year_id is None:
        year = current_academic_year(db, school_id)
        year_id = year.id if year else None
    if year_id:
        enrollment = (
            db.query(StudentEnrollment)
            .filter(StudentEnrollment.student_id == student.id, StudentEnrollment.academic_year_id == year_id)
            .first()
        )
        if enrollment is None:
            db.add(
                StudentEnrollment(
                    school_id=school_id,
                    student_id=student.id,
                    academic_year_id=year_id,
                    class_id=student.class_id,
                    section_id=student.section_id,
                    roll_number=student.roll_number,
                    status="active",
                )
            )
        else:
            enrollment.class_id = student.class_id
            enrollment.section_id = student.section_id
            enrollment.roll_number = student.roll_number

    if record_transfer:
        db.add(
            StudentTransfer(
                school_id=school_id,
                student_id=student.id,
                transfer_type="class" if from_class_id != section.class_id else "section",
                academic_year_id=year_id,
                from_class_id=from_class_id,
                from_section_id=from_section_id,
                to_class_id=section.class_id,
                to_section_id=section.id,
                effective_date=date.today(),
                status="approved",
                requested_by=actor.id,
                decided_by=actor.id,
                decided_at=datetime.now(UTC),
                decision_note="Class/section allocation",
            )
        )
    db.flush()
    log_student_change(
        db,
        school_id,
        student.id,
        actor,
        "allocation",
        {"from_section_id": from_section_id, "to_section_id": section.id},
        note="Class/section allocation",
    )
    db.commit()
    db.refresh(student)
    return student


# ------------------------------------------------------------- attendance


def student_history(db: Session, school_id: int, student_id: int) -> dict:
    """Admission history + previous classes/sessions for the records screen."""
    student = (
        db.query(Student).filter(Student.id == student_id, Student.school_id == school_id).first()
    )
    if student is None:
        raise HTTPException(status_code=404, detail="Student not found")
    enrollments = (
        db.query(StudentEnrollment)
        .filter(StudentEnrollment.student_id == student_id, StudentEnrollment.school_id == school_id)
        .order_by(StudentEnrollment.id.asc())
        .all()
    )
    admissions = (
        db.query(StudentAdmission)
        .filter(StudentAdmission.student_id == student_id, StudentAdmission.school_id == school_id)
        .order_by(StudentAdmission.id.asc())
        .all()
    )
    return {
        "enrollments": [
            {
                "id": e.id,
                "academic_year_id": e.academic_year_id,
                "academic_year": e.academic_year_name,
                "class_id": e.class_id,
                "class_name": e.class_name,
                "section_id": e.section_id,
                "section_name": e.section_name,
                "roll_number": e.roll_number,
                "status": e.status,
                "created_at": e.created_at.isoformat() if e.created_at else None,
            }
            for e in enrollments
        ],
        "admissions": [
            {
                "id": a.id,
                "admission_number": a.admission_number,
                "status": a.status,
                "admission_date": a.admission_date.isoformat() if a.admission_date else None,
                "approved_at": a.approved_at.isoformat() if a.approved_at else None,
            }
            for a in admissions
        ],
    }
