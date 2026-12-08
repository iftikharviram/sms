from sqlalchemy.orm import Session

from app.models.teacher_qualification import TeacherQualification
from app.schemas.teacher_qualification import TeacherQualificationCreate, TeacherQualificationUpdate


def get_teacher_qualification(db: Session, qualification_id: int) -> TeacherQualification | None:
    return db.query(TeacherQualification).filter(TeacherQualification.id == qualification_id).first()


def get_teacher_qualifications(db: Session, teacher_id: int) -> list[TeacherQualification]:
    return db.query(TeacherQualification).filter(TeacherQualification.teacher_id == teacher_id).all()


def create_teacher_qualification(db: Session, data: TeacherQualificationCreate, teacher_id: int) -> TeacherQualification:
    qualification = TeacherQualification(**data.model_dump(), teacher_id=teacher_id)
    db.add(qualification)
    db.commit()
    db.refresh(qualification)
    return qualification


def update_teacher_qualification(db: Session, qualification: TeacherQualification, data: TeacherQualificationUpdate) -> TeacherQualification:
    update_data = data.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(qualification, field, value)
    db.commit()
    db.refresh(qualification)
    return qualification


def delete_teacher_qualification(db: Session, qualification: TeacherQualification) -> None:
    db.delete(qualification)
    db.commit()
