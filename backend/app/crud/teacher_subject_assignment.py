from sqlalchemy.orm import Session

from app.models.teacher_subject_assignment import TeacherSubjectAssignment
from app.schemas.teacher_subject_assignment import (
    TeacherSubjectAssignmentCreate,
    TeacherSubjectAssignmentUpdate,
)


def get_assignment(db: Session, assignment_id: int) -> TeacherSubjectAssignment | None:
    return db.query(TeacherSubjectAssignment).filter(TeacherSubjectAssignment.id == assignment_id).first()


def get_assignments(
    db: Session,
    school_id: int | None = None,
    teacher_id: int | None = None,
    subject_id: int | None = None,
    class_id: int | None = None,
    section_id: int | None = None,
) -> list[TeacherSubjectAssignment]:
    query = db.query(TeacherSubjectAssignment)
    if school_id is not None:
        query = query.filter(TeacherSubjectAssignment.school_id == school_id)
    if teacher_id is not None:
        query = query.filter(TeacherSubjectAssignment.teacher_id == teacher_id)
    if subject_id is not None:
        query = query.filter(TeacherSubjectAssignment.subject_id == subject_id)
    if class_id is not None:
        query = query.filter(TeacherSubjectAssignment.class_id == class_id)
    if section_id is not None:
        query = query.filter(TeacherSubjectAssignment.section_id == section_id)
    return query.order_by(TeacherSubjectAssignment.id).all()


def assignment_exists(
    db: Session,
    school_id: int,
    teacher_id: int,
    subject_id: int,
    class_id: int | None,
    section_id: int | None,
    exclude_id: int | None = None,
) -> TeacherSubjectAssignment | None:
    query = db.query(TeacherSubjectAssignment).filter(
        TeacherSubjectAssignment.school_id == school_id,
        TeacherSubjectAssignment.teacher_id == teacher_id,
        TeacherSubjectAssignment.subject_id == subject_id,
        TeacherSubjectAssignment.class_id == class_id,
        TeacherSubjectAssignment.section_id == section_id,
    )
    if exclude_id is not None:
        query = query.filter(TeacherSubjectAssignment.id != exclude_id)
    return query.first()


def create_assignment(
    db: Session, data: TeacherSubjectAssignmentCreate, school_id: int
) -> TeacherSubjectAssignment:
    assignment = TeacherSubjectAssignment(**data.model_dump(), school_id=school_id)
    db.add(assignment)
    db.commit()
    db.refresh(assignment)
    return assignment


def update_assignment(
    db: Session, assignment: TeacherSubjectAssignment, data: TeacherSubjectAssignmentUpdate
) -> TeacherSubjectAssignment:
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(assignment, field, value)
    db.commit()
    db.refresh(assignment)
    return assignment


def delete_assignment(db: Session, assignment: TeacherSubjectAssignment) -> None:
    db.delete(assignment)
    db.commit()
