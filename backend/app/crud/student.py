import re
from datetime import date

from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from app.models.parent import Parent
from app.models.school_class import SchoolClass
from app.models.section import Section
from app.models.student import Student
from app.schemas.student import StudentCreate, StudentUpdate


def get_student(db: Session, student_id: int) -> Student | None:
    return db.query(Student).filter(Student.id == student_id).first()


def get_student_by_student_id(db: Session, student_id: str, school_id: int) -> Student | None:
    return db.query(Student).filter(Student.student_id == student_id, Student.school_id == school_id).first()


def get_students(
    db: Session,
    skip: int = 0,
    limit: int = 100,
    school_id: int | None = None,
    class_id: int | None = None,
    section_id: int | None = None,
    section_ids: list[int] | None = None,
    q: str | None = None,
) -> list[Student]:
    query = db.query(Student).options(joinedload(Student.school_class), joinedload(Student.section))
    if school_id is not None:
        query = query.filter(Student.school_id == school_id)
    if class_id is not None:
        query = query.filter(Student.class_id == class_id)
    if section_id is not None:
        query = query.filter(Student.section_id == section_id)
    if section_ids is not None:
        # A teacher only ever sees the students of the sections they teach.
        query = query.filter(Student.section_id.in_(section_ids or [-1]))
    if q:
        # Registrar Portal: search by admission number, internal id or name.
        from sqlalchemy import or_

        needle = f"%{q.strip()}%"
        query = query.filter(
            or_(
                Student.first_name.ilike(needle),
                Student.last_name.ilike(needle),
                Student.student_id.ilike(needle),
                Student.admission_number.ilike(needle),
                Student.father_name.ilike(needle),
            )
        )
    return query.offset(skip).limit(limit).all()


def _generate_student_id(db: Session, class_id: int | None, section_id: int | None, school_id: int) -> str:
    year = str(date.today().year)

    cls_part = "XX"
    sec_part = "X"
    if class_id:
        cls = db.query(SchoolClass).filter(SchoolClass.id == class_id).first()
        if cls:
            nums = re.findall(r"\d+", cls.name)
            cls_part = nums[0] if nums else cls.code
    if section_id:
        sec = db.query(Section).filter(Section.id == section_id).first()
        if sec:
            sec_part = sec.name

    count = (
        db.query(func.count(Student.id))
        .filter(
            Student.school_id == school_id,
            Student.class_id == class_id,
            Student.section_id == section_id,
        )
        .scalar()
        or 0
    )

    serial = 1000 + count + 1
    candidate = f"{year}-{cls_part}{sec_part}-{serial}"
    # A student keeps this id forever, including after a section/class
    # transfer, so the section-scoped count above can collide with a
    # moved-out student. Bump the serial until the id is free in this school.
    while (
        db.query(Student.id)
        .filter(Student.school_id == school_id, Student.student_id == candidate)
        .first()
        is not None
    ):
        serial += 1
        candidate = f"{year}-{cls_part}{sec_part}-{serial}"
    return candidate


def _generate_roll_number(db: Session, section_id: int | None, school_id: int) -> int:
    if not section_id:
        return 0

    max_roll = (
        db.query(func.max(Student.roll_number))
        .filter(
            Student.section_id == section_id,
            Student.school_id == school_id,
        )
        .scalar()
        or 0
    )

    return max_roll + 1


def _sync_family_guardians(db: Session, student: Student) -> None:
    """Link a child to every guardian of the family it belongs to.

    Keeps `parent.students` (and therefore every parent-scoped page) in sync
    when a student is assigned a family, so one family login sees all children.
    """
    if not student.family_id:
        return
    guardians = db.query(Parent).filter(Parent.family_id == student.family_id).all()
    if not guardians:
        return
    linked = {p.id for p in student.parents}
    for guardian in guardians:
        if guardian.id not in linked:
            student.parents.append(guardian)


def create_student(db: Session, data: StudentCreate, school_id: int) -> Student:
    from sqlalchemy.exc import IntegrityError

    from app.services.admission_numbers import next_admission_number

    parent_ids = data.parent_ids
    create_data = data.model_dump(exclude={"parent_ids", "transport"})
    attempts = 0
    while True:
        attempts += 1
        try:
            student = Student(**create_data, school_id=school_id)
            student.student_id = _generate_student_id(db, data.class_id, data.section_id, school_id)
            # Human-readable admission number, unique per school (Registrar
            # Portal): internal identity stays the PK / student_id above.
            student.admission_number = next_admission_number(db, school_id)
            student.roll_number = _generate_roll_number(db, data.section_id, school_id)
            if parent_ids:
                student.parents = db.query(Parent).filter(Parent.id.in_(parent_ids)).all()
            _sync_family_guardians(db, student)
            db.add(student)
            db.commit()
            break
        except IntegrityError:
            db.rollback()
            if attempts >= 3:
                raise
    db.refresh(student)
    if data.transport is not None:
        from app.crud.transport import create_student_transport

        create_student_transport(db, student, data.transport)
    _auto_assign_fees(db, student)
    return student


def _auto_assign_fees(db: Session, student: Student) -> None:
    """Auto-copy the class fee group structure to the student and bill initial fees."""
    from app.crud.fee_operations import assign_fees_from_group, generate_initial_invoices
    from app.models.academic_year import AcademicYear

    if not student.class_id:
        return
    school_class = db.query(SchoolClass).filter(SchoolClass.id == student.class_id).first()
    if not school_class:
        return
    academic_year = db.query(AcademicYear).filter(AcademicYear.id == school_class.academic_year_id).first()
    if not academic_year:
        return

    assigned = assign_fees_from_group(db, student, academic_year.id, student.school_id)
    if assigned:
        generate_initial_invoices(db, student.id, academic_year.id, student.school_id)


def update_student(db: Session, student: Student, data: StudentUpdate) -> Student:
    from app.crud.section import get_section

    update_data = data.model_dump(exclude_unset=True)
    if "parent_ids" in update_data:
        p_ids = update_data.pop("parent_ids")
        if p_ids is not None:
            student.parents = db.query(Parent).filter(Parent.id.in_(p_ids)).all()
        else:
            student.parents = []
    new_section_id = update_data.get("section_id", student.section_id)
    if new_section_id is not None and new_section_id != student.section_id:
        section = get_section(db, new_section_id)
        if section:
            student.roll_number = _generate_roll_number(db, new_section_id, student.school_id)
            if "class_id" not in update_data or update_data["class_id"] is None:
                update_data["class_id"] = section.class_id
    for field, value in update_data.items():
        setattr(student, field, value)
    _sync_family_guardians(db, student)
    db.commit()
    db.refresh(student)
    return student


def delete_student(db: Session, student: Student) -> None:
    db.delete(student)
    db.commit()
