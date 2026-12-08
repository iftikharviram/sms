from sqlalchemy.orm import Session

from app.models.student_penalty import StudentPenalty
from app.schemas.penalty import StudentPenaltyCreate, StudentPenaltyUpdate


def get_penalty(db: Session, penalty_id: int) -> StudentPenalty | None:
    return db.query(StudentPenalty).filter(StudentPenalty.id == penalty_id).first()


def get_penalties(
    db: Session,
    school_id: int,
    student_id: int | None = None,
    status_filter: str | None = None,
    skip: int = 0,
    limit: int = 100,
) -> list[StudentPenalty]:
    query = db.query(StudentPenalty).filter(StudentPenalty.school_id == school_id)
    if student_id is not None:
        query = query.filter(StudentPenalty.student_id == student_id)
    if status_filter is not None:
        query = query.filter(StudentPenalty.status == status_filter)
    return query.order_by(StudentPenalty.created_at.desc()).offset(skip).limit(limit).all()


def create_penalty(db: Session, data: StudentPenaltyCreate, school_id: int, created_by: int) -> StudentPenalty:
    penalty = StudentPenalty(
        student_id=data.student_id,
        attendance_id=data.attendance_id,
        leave_application_id=data.leave_application_id,
        penalty_type=data.penalty_type,
        reason=data.reason,
        amount=data.amount,
        status="unpaid",
        created_by=created_by,
        school_id=school_id,
    )
    db.add(penalty)
    db.commit()
    db.refresh(penalty)
    return penalty


def update_penalty(db: Session, penalty: StudentPenalty, data: StudentPenaltyUpdate) -> StudentPenalty:
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(penalty, field, value)
    db.commit()
    db.refresh(penalty)
    return penalty


def delete_penalty(db: Session, penalty: StudentPenalty) -> None:
    db.delete(penalty)
    db.commit()