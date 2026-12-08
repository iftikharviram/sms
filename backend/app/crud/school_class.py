from sqlalchemy.orm import Session

from app.models.school_class import SchoolClass
from app.models.subject import Subject
from app.schemas.school_class import SchoolClassCreate, SchoolClassUpdate


def get_school_class(db: Session, class_id: int) -> SchoolClass | None:
    return db.query(SchoolClass).filter(SchoolClass.id == class_id).first()


def get_school_class_by_code(
    db: Session, code: str, school_id: int, academic_year_id: int | None = None
) -> SchoolClass | None:
    """Class codes repeat across academic years, so the caller decides scope."""
    query = db.query(SchoolClass).filter(SchoolClass.code == code, SchoolClass.school_id == school_id)
    if academic_year_id is not None:
        query = query.filter(SchoolClass.academic_year_id == academic_year_id)
    return query.first()


def get_school_classes(
    db: Session, skip: int = 0, limit: int = 100, school_id: int | None = None, academic_year_id: int | None = None
) -> list[SchoolClass]:
    query = db.query(SchoolClass)
    if school_id is not None:
        query = query.filter(SchoolClass.school_id == school_id)
    if academic_year_id is not None:
        query = query.filter(SchoolClass.academic_year_id == academic_year_id)
    return query.offset(skip).limit(limit).all()


def create_school_class(db: Session, data: SchoolClassCreate, school_id: int) -> SchoolClass:
    subject_ids = data.subject_ids
    create_data = data.model_dump(exclude={"subject_ids"})
    school_class = SchoolClass(**create_data, school_id=school_id)
    if subject_ids:
        school_class.subjects = db.query(Subject).filter(Subject.id.in_(subject_ids)).all()
    db.add(school_class)
    db.commit()
    db.refresh(school_class)
    return school_class


def update_school_class(db: Session, school_class: SchoolClass, data: SchoolClassUpdate) -> SchoolClass:
    update_data = data.model_dump(exclude_unset=True)
    if "subject_ids" in update_data:
        sub_ids = update_data.pop("subject_ids")
        if sub_ids is not None:
            school_class.subjects = db.query(Subject).filter(Subject.id.in_(sub_ids)).all()
        else:
            school_class.subjects = []
    for field, value in update_data.items():
        setattr(school_class, field, value)
    db.commit()
    db.refresh(school_class)
    return school_class


def delete_school_class(db: Session, school_class: SchoolClass) -> None:
    db.delete(school_class)
    db.commit()
