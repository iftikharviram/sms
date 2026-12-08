from sqlalchemy.orm import Session

from app.models.teacher_document import TeacherDocument
from app.schemas.teacher_document import TeacherDocumentCreate, TeacherDocumentUpdate


def get_teacher_document(db: Session, document_id: int) -> TeacherDocument | None:
    return db.query(TeacherDocument).filter(TeacherDocument.id == document_id).first()


def get_teacher_documents(db: Session, teacher_id: int) -> list[TeacherDocument]:
    return db.query(TeacherDocument).filter(TeacherDocument.teacher_id == teacher_id).all()


def create_teacher_document(db: Session, data: TeacherDocumentCreate, teacher_id: int) -> TeacherDocument:
    document = TeacherDocument(**data.model_dump(), teacher_id=teacher_id)
    db.add(document)
    db.commit()
    db.refresh(document)
    return document


def update_teacher_document(db: Session, document: TeacherDocument, data: TeacherDocumentUpdate) -> TeacherDocument:
    update_data = data.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(document, field, value)
    db.commit()
    db.refresh(document)
    return document


def delete_teacher_document(db: Session, document: TeacherDocument) -> None:
    db.delete(document)
    db.commit()
