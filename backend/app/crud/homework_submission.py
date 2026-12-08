from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.models.homework import Homework
from app.models.homework_submission import HomeworkSubmission
from app.schemas.homework_submission import HomeworkSubmissionCreate, HomeworkSubmissionUpdate


def get_submission(db: Session, submission_id: int) -> HomeworkSubmission | None:
    return db.query(HomeworkSubmission).filter(HomeworkSubmission.id == submission_id).first()


def get_student_submission(db: Session, homework_id: int, student_id: int) -> HomeworkSubmission | None:
    return (
        db.query(HomeworkSubmission)
        .filter(HomeworkSubmission.homework_id == homework_id, HomeworkSubmission.student_id == student_id)
        .first()
    )


def get_submissions(db: Session, homework_id: int) -> list[HomeworkSubmission]:
    return (
        db.query(HomeworkSubmission)
        .filter(HomeworkSubmission.homework_id == homework_id)
        .order_by(HomeworkSubmission.submitted_at.desc())
        .all()
    )


def create_submission(
    db: Session,
    homework: Homework,
    student_id: int,
    data: HomeworkSubmissionCreate,
    attachment: str | None = None,
) -> HomeworkSubmission:
    now = datetime.now(UTC)
    status = "late" if homework.due_date < now.date() else "submitted"
    submission = HomeworkSubmission(
        homework_id=homework.id,
        student_id=student_id,
        submitted_at=now,
        attachment=attachment,
        remarks=data.remarks,
        status=status,
    )
    db.add(submission)
    db.commit()
    db.refresh(submission)
    return submission


def update_submission(db: Session, submission: HomeworkSubmission, data: HomeworkSubmissionUpdate) -> HomeworkSubmission:
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(submission, field, value)
    db.commit()
    db.refresh(submission)
    return submission