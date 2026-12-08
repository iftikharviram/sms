from sqlalchemy.orm import Session, joinedload

from app.models.student_fee_assignment import StudentFeeAssignment
from app.schemas.student_fee_assignment import StudentFeeAssignmentCreate, StudentFeeAssignmentUpdate


def get_fee_assignment(db: Session, assignment_id: int) -> StudentFeeAssignment | None:
    return (
        db.query(StudentFeeAssignment)
        .options(joinedload(StudentFeeAssignment.fee_head))
        .filter(StudentFeeAssignment.id == assignment_id)
        .first()
    )


def get_student_fee_assignments(db: Session, student_id: int | None = None, school_id: int | None = None, academic_year_id: int | None = None) -> list[StudentFeeAssignment]:
    query = db.query(StudentFeeAssignment).options(joinedload(StudentFeeAssignment.fee_head))
    if student_id is not None:
        query = query.filter(StudentFeeAssignment.student_id == student_id)
    if school_id is not None:
        query = query.filter(StudentFeeAssignment.school_id == school_id)
    if academic_year_id is not None:
        query = query.filter(StudentFeeAssignment.academic_year_id == academic_year_id)
    return query.order_by(StudentFeeAssignment.fee_head_id).all()


def create_fee_assignment(db: Session, data: StudentFeeAssignmentCreate, school_id: int) -> StudentFeeAssignment:
    assignment = StudentFeeAssignment(**data.model_dump(), school_id=school_id)
    db.add(assignment)
    db.commit()
    db.refresh(assignment)
    return assignment


def update_fee_assignment(db: Session, assignment: StudentFeeAssignment, data: StudentFeeAssignmentUpdate) -> StudentFeeAssignment:
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(assignment, field, value)
    db.commit()
    db.refresh(assignment)
    return assignment


def delete_fee_assignment(db: Session, assignment: StudentFeeAssignment) -> None:
    db.delete(assignment)
    db.commit()