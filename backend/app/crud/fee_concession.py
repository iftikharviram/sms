from sqlalchemy.orm import Session, joinedload

from app.models.fee_concession import FeeConcession
from app.schemas.fee_concession import FeeConcessionCreate, FeeConcessionUpdate


def get_fee_concession(db: Session, concession_id: int) -> FeeConcession | None:
    return (
        db.query(FeeConcession)
        .options(joinedload(FeeConcession.fee_head))
        .filter(FeeConcession.id == concession_id)
        .first()
    )


def get_fee_concessions(db: Session, school_id: int | None = None, student_id: int | None = None) -> list[FeeConcession]:
    query = db.query(FeeConcession).options(joinedload(FeeConcession.fee_head))
    if school_id is not None:
        query = query.filter(FeeConcession.school_id == school_id)
    if student_id is not None:
        query = query.filter(FeeConcession.student_id == student_id)
    return query.all()


def create_fee_concession(db: Session, data: FeeConcessionCreate, school_id: int) -> FeeConcession:
    concession = FeeConcession(**data.model_dump(), school_id=school_id)
    db.add(concession)
    db.commit()
    db.refresh(concession)
    return concession


def update_fee_concession(db: Session, concession: FeeConcession, data: FeeConcessionUpdate) -> FeeConcession:
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(concession, field, value)
    db.commit()
    db.refresh(concession)
    return concession


def delete_fee_concession(db: Session, concession: FeeConcession) -> None:
    db.delete(concession)
    db.commit()