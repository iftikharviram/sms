from sqlalchemy.orm import Session

from app.models.homework_attachment import HomeworkAttachment


def get_attachment(db: Session, attachment_id: int) -> HomeworkAttachment | None:
    return db.query(HomeworkAttachment).filter(HomeworkAttachment.id == attachment_id).first()


def create_attachment(
    db: Session,
    homework_id: int,
    file_name: str,
    file_path: str,
    file_type: str | None = None,
) -> HomeworkAttachment:
    attachment = HomeworkAttachment(
        homework_id=homework_id,
        file_name=file_name,
        file_path=file_path,
        file_type=file_type,
    )
    db.add(attachment)
    db.commit()
    db.refresh(attachment)
    return attachment


def delete_attachment(db: Session, attachment: HomeworkAttachment) -> None:
    db.delete(attachment)
    db.commit()