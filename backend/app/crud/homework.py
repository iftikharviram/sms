from datetime import date

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.homework import Homework
from app.models.homework_submission import HomeworkSubmission
from app.schemas.homework import HomeworkCreate, HomeworkUpdate


def get_homework(db: Session, homework_id: int) -> Homework | None:
    return db.query(Homework).filter(Homework.id == homework_id).first()


def get_homeworks(
    db: Session,
    school_id: int | None = None,
    teacher_id: int | None = None,
    class_id: int | None = None,
    section_id: int | None = None,
    subject_id: int | None = None,
    academic_year_id: int | None = None,
    status: str | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
    lesson_plan_id: int | None = None,
    skip: int = 0,
    limit: int = 200,
) -> list[Homework]:
    query = db.query(Homework)
    if school_id is not None:
        query = query.filter(Homework.school_id == school_id)
    if teacher_id is not None:
        query = query.filter(Homework.teacher_id == teacher_id)
    if class_id is not None:
        query = query.filter(Homework.class_id == class_id)
    if section_id is not None:
        query = query.filter(Homework.section_id == section_id)
    if subject_id is not None:
        query = query.filter(Homework.subject_id == subject_id)
    if academic_year_id is not None:
        query = query.filter(Homework.academic_year_id == academic_year_id)
    if status is not None:
        query = query.filter(Homework.status == status)
    if from_date is not None:
        query = query.filter(Homework.due_date >= from_date)
    if to_date is not None:
        query = query.filter(Homework.due_date <= to_date)
    if lesson_plan_id is not None:
        # Only homework this lesson plan published - the publish/withdraw
        # cycle keys on it, and it is what makes ticking idempotent.
        query = query.filter(Homework.lesson_plan_id == lesson_plan_id)
    return (
        query.order_by(Homework.due_date.desc(), Homework.id.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )


def create_homework(db: Session, data: HomeworkCreate, school_id: int, academic_year_id: int, teacher_id: int) -> Homework:
    homework = Homework(
        **data.model_dump(exclude={"academic_year_id", "teacher_id", "assigned_date"}),
        assigned_date=data.assigned_date or date.today(),
        school_id=school_id,
        academic_year_id=academic_year_id,
        teacher_id=teacher_id,
    )
    db.add(homework)
    db.commit()
    db.refresh(homework)
    return homework


def update_homework(db: Session, homework: Homework, data: HomeworkUpdate) -> Homework:
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(homework, field, value)
    db.commit()
    db.refresh(homework)
    return homework


def delete_homework(db: Session, homework: Homework) -> None:
    db.delete(homework)
    db.commit()


def count_homework(db: Session, school_id: int | None = None, teacher_id: int | None = None) -> int:
    query = db.query(Homework)
    if school_id is not None:
        query = query.filter(Homework.school_id == school_id)
    if teacher_id is not None:
        query = query.filter(Homework.teacher_id == teacher_id)
    return query.count()


def get_homework_submission_count(db: Session, homework_id: int) -> int:
    return (
        db.query(func.count(HomeworkSubmission.id))
        .filter(HomeworkSubmission.homework_id == homework_id)
        .scalar()
        or 0
    )