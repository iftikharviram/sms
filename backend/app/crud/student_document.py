from sqlalchemy.orm import Session

from app.models.student import Student
from app.models.student_document import StudentDocument
from app.schemas.student_document import StudentDocumentCreate, StudentDocumentUpdate


def get_student_document(db: Session, document_id: int) -> StudentDocument | None:
    return db.query(StudentDocument).filter(StudentDocument.id == document_id).first()


def get_student_documents(db: Session, student_id: int) -> list[StudentDocument]:
    return db.query(StudentDocument).filter(StudentDocument.student_id == student_id).all()


def create_student_document(db: Session, data: StudentDocumentCreate, student_id: int) -> StudentDocument:
    document = StudentDocument(**data.model_dump(), student_id=student_id)
    # Documents are tenant records too: inherit the student's school so the
    # Registrar's verification queue can never show another school's files.
    student = db.get(Student, student_id)
    document.school_id = student.school_id if student else None
    db.add(document)
    db.commit()
    db.refresh(document)
    return document


def update_student_document(db: Session, document: StudentDocument, data: StudentDocumentUpdate) -> StudentDocument:
    update_data = data.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(document, field, value)
    db.commit()
    db.refresh(document)
    return document


def delete_student_document(db: Session, document: StudentDocument) -> None:
    db.delete(document)
    db.commit()
