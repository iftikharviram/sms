from sqlalchemy.orm import Session

from app.models.subject import Subject
from app.models.teacher import Teacher
from app.schemas.teacher import TeacherCreate, TeacherUpdate


def get_teacher(db: Session, teacher_id: int) -> Teacher | None:
    return db.query(Teacher).filter(Teacher.id == teacher_id).first()


def get_teacher_by_employee_id(db: Session, employee_id: str, school_id: int) -> Teacher | None:
    return db.query(Teacher).filter(Teacher.employee_id == employee_id, Teacher.school_id == school_id).first()


def get_teachers(db: Session, skip: int = 0, limit: int = 100, school_id: int | None = None) -> list[Teacher]:
    query = db.query(Teacher)
    if school_id is not None:
        query = query.filter(Teacher.school_id == school_id)
    return query.offset(skip).limit(limit).all()


def create_teacher(db: Session, data: TeacherCreate, school_id: int) -> Teacher:
    subject_ids = data.subject_ids
    create_data = data.model_dump(exclude={"subject_ids"})
    teacher = Teacher(**create_data, school_id=school_id)
    if subject_ids:
        teacher.subjects = db.query(Subject).filter(Subject.id.in_(subject_ids)).all()
    db.add(teacher)
    db.commit()
    db.refresh(teacher)
    return teacher


def update_teacher(db: Session, teacher: Teacher, data: TeacherUpdate) -> Teacher:
    update_data = data.model_dump(exclude_unset=True)
    if "subject_ids" in update_data:
        sub_ids = update_data.pop("subject_ids")
        if sub_ids is not None:
            teacher.subjects = db.query(Subject).filter(Subject.id.in_(sub_ids)).all()
        else:
            teacher.subjects = []
    for field, value in update_data.items():
        setattr(teacher, field, value)
    db.commit()
    db.refresh(teacher)
    return teacher


def delete_teacher(db: Session, teacher: Teacher) -> None:
    db.delete(teacher)
    db.commit()
