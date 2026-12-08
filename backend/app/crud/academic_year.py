from sqlalchemy.orm import Session

from app.models.academic_year import AcademicYear
from app.schemas.academic_year import AcademicYearCreate, AcademicYearUpdate


def get_academic_year(db: Session, academic_year_id: int) -> AcademicYear | None:
    return db.query(AcademicYear).filter(AcademicYear.id == academic_year_id).first()


def get_academic_year_by_name(db: Session, name: str, school_id: int) -> AcademicYear | None:
    return db.query(AcademicYear).filter(AcademicYear.name == name, AcademicYear.school_id == school_id).first()


def get_academic_years(db: Session, skip: int = 0, limit: int = 100, school_id: int | None = None) -> list[AcademicYear]:
    query = db.query(AcademicYear)
    if school_id is not None:
        query = query.filter(AcademicYear.school_id == school_id)
    return query.offset(skip).limit(limit).all()


def get_current_academic_year(db: Session, school_id: int) -> AcademicYear | None:
    return db.query(AcademicYear).filter(
        AcademicYear.is_current.is_(True),
        AcademicYear.school_id == school_id,
    ).first()


def create_academic_year(db: Session, data: AcademicYearCreate, school_id: int) -> AcademicYear:
    if data.is_current:
        _unset_current_academic_year(db, school_id)
    academic_year = AcademicYear(**data.model_dump(), school_id=school_id)
    db.add(academic_year)
    db.commit()
    db.refresh(academic_year)
    return academic_year


def update_academic_year(db: Session, academic_year: AcademicYear, data: AcademicYearUpdate) -> AcademicYear:
    update_data = data.model_dump(exclude_unset=True)
    if update_data.get("is_current"):
        _unset_current_academic_year(db, academic_year.school_id)
    for field, value in update_data.items():
        setattr(academic_year, field, value)
    db.commit()
    db.refresh(academic_year)
    return academic_year


def delete_academic_year(db: Session, academic_year: AcademicYear) -> None:
    db.delete(academic_year)
    db.commit()


def _unset_current_academic_year(db: Session, school_id: int) -> None:
    current = get_current_academic_year(db, school_id)
    if current:
        current.is_current = False
        db.flush()
