from sqlalchemy.orm import Session

from app.models.school_day import SchoolDay
from app.schemas.school_day import SchoolDayCreate, SchoolDayUpdate


def get_school_day(db: Session, day_id: int) -> SchoolDay | None:
    return db.query(SchoolDay).filter(SchoolDay.id == day_id).first()


def get_school_day_by_name(db: Session, day_name: str, school_id: int) -> SchoolDay | None:
    return db.query(SchoolDay).filter(SchoolDay.day_name == day_name, SchoolDay.school_id == school_id).first()


def get_school_days(db: Session, school_id: int | None = None) -> list[SchoolDay]:
    query = db.query(SchoolDay)
    if school_id is not None:
        query = query.filter(SchoolDay.school_id == school_id)
    return query.order_by(SchoolDay.order, SchoolDay.day_name).all()


def get_working_school_days(db: Session, school_id: int) -> list[SchoolDay]:
    return (
        db.query(SchoolDay)
        .filter(SchoolDay.school_id == school_id, SchoolDay.is_working.is_(True))
        .order_by(SchoolDay.order)
        .all()
    )


def create_school_day(db: Session, data: SchoolDayCreate, school_id: int) -> SchoolDay:
    school_day = SchoolDay(**data.model_dump(), school_id=school_id)
    db.add(school_day)
    db.commit()
    db.refresh(school_day)
    return school_day


def update_school_day(db: Session, school_day: SchoolDay, data: SchoolDayUpdate) -> SchoolDay:
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(school_day, field, value)
    db.commit()
    db.refresh(school_day)
    return school_day


def delete_school_day(db: Session, school_day: SchoolDay) -> None:
    db.delete(school_day)
    db.commit()
