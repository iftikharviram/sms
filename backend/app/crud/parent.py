from sqlalchemy.orm import Session

from app.models.parent import Parent
from app.models.student import Student
from app.schemas.parent import ParentCreate, ParentUpdate


def get_parent(db: Session, parent_id: int) -> Parent | None:
    return db.query(Parent).filter(Parent.id == parent_id).first()


def get_parents(db: Session, skip: int = 0, limit: int = 100, school_id: int | None = None, family_id: int | None = None) -> list[Parent]:
    query = db.query(Parent)
    if school_id is not None:
        query = query.filter(Parent.school_id == school_id)
    if family_id is not None:
        query = query.filter(Parent.family_id == family_id)
    return query.offset(skip).limit(limit).all()


def create_parent(db: Session, data: ParentCreate, school_id: int) -> Parent:
    student_ids = data.student_ids
    create_data = data.model_dump(exclude={"student_ids"})
    parent = Parent(**create_data, school_id=school_id)
    if student_ids:
        parent.students = db.query(Student).filter(Student.id.in_(student_ids)).all()
    db.add(parent)
    db.commit()
    db.refresh(parent)
    return parent


def update_parent(db: Session, parent: Parent, data: ParentUpdate) -> Parent:
    update_data = data.model_dump(exclude_unset=True)
    if "student_ids" in update_data:
        s_ids = update_data.pop("student_ids")
        if s_ids is not None:
            parent.students = db.query(Student).filter(Student.id.in_(s_ids)).all()
        else:
            parent.students = []
    for field, value in update_data.items():
        setattr(parent, field, value)
    db.commit()
    db.refresh(parent)
    return parent


def delete_parent(db: Session, parent: Parent) -> None:
    db.delete(parent)
    db.commit()