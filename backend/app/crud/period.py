from sqlalchemy.orm import Session

from app.models.period import Period
from app.schemas.period import PeriodCreate, PeriodUpdate


def get_period(db: Session, period_id: int) -> Period | None:
    return db.query(Period).filter(Period.id == period_id).first()


def get_period_by_name(db: Session, name: str, school_id: int) -> Period | None:
    return db.query(Period).filter(Period.name == name, Period.school_id == school_id).first()


def get_periods(db: Session, school_id: int | None = None) -> list[Period]:
    query = db.query(Period)
    if school_id is not None:
        query = query.filter(Period.school_id == school_id)
    return query.order_by(Period.order, Period.start_time).all()


def get_teaching_periods(db: Session, school_id: int) -> list[Period]:
    return (
        db.query(Period)
        .filter(Period.school_id == school_id, Period.is_break.is_(False))
        .order_by(Period.order, Period.start_time)
        .all()
    )


def create_period(db: Session, data: PeriodCreate, school_id: int) -> Period:
    period = Period(**data.model_dump(), school_id=school_id)
    db.add(period)
    db.commit()
    db.refresh(period)
    return period


def update_period(db: Session, period: Period, data: PeriodUpdate) -> Period:
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(period, field, value)
    db.commit()
    db.refresh(period)
    return period


def delete_period(db: Session, period: Period) -> None:
    db.delete(period)
    db.commit()
