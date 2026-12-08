from sqlalchemy.orm import Session

from app.models.exam import Exam, ExamSubject
from app.models.subject import Subject
from app.schemas.exam import ExamCreate, ExamUpdate


def get_exam(db: Session, exam_id: int) -> Exam | None:
    return db.query(Exam).filter(Exam.id == exam_id).first()


def get_exams(db: Session, skip: int = 0, limit: int = 100, school_id: int | None = None, class_id: int | None = None) -> list[Exam]:
    query = db.query(Exam)
    if school_id is not None:
        query = query.filter(Exam.school_id == school_id)
    if class_id is not None:
        query = query.filter(Exam.class_id == class_id)
    return query.order_by(Exam.start_date.desc()).offset(skip).limit(limit).all()


def create_exam(db: Session, data: ExamCreate, school_id: int, academic_year_id: int) -> Exam:
    subjects_data = [s.model_dump() for s in data.subjects]
    exam = Exam(
        name=data.name,
        exam_type=data.exam_type,
        start_date=data.start_date,
        end_date=data.end_date,
        description=data.description,
        overall_pass_percentage=data.overall_pass_percentage,
        class_id=data.class_id,
        section_ids=data.section_ids,
        academic_year_id=academic_year_id,
        school_id=school_id,
    )
    db.add(exam)
    db.flush()

    for s in subjects_data:
        exam_subject = ExamSubject(exam_id=exam.id, **s)
        db.add(exam_subject)

    db.commit()
    db.refresh(exam)
    return exam


def update_exam(db: Session, exam: Exam, data: ExamUpdate) -> Exam:
    update_data = data.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(exam, field, value)
    db.commit()
    db.refresh(exam)
    return exam


def delete_exam(db: Session, exam: Exam) -> None:
    db.delete(exam)
    db.commit()


def publish_exam(db: Session, exam: Exam) -> Exam:
    exam.is_published = True
    db.commit()
    db.refresh(exam)
    return exam
