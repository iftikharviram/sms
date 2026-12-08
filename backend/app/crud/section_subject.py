from sqlalchemy.orm import Session

from app.models.section_subject import SectionSubject
from app.schemas.section_subject import SectionSubjectCreate, SectionSubjectUpdate


def get_section_subject(db: Session, row_id: int) -> SectionSubject | None:
    return db.query(SectionSubject).filter(SectionSubject.id == row_id).first()


def get_section_subjects(
    db: Session,
    school_id: int | None = None,
    section_id: int | None = None,
    subject_id: int | None = None,
) -> list[SectionSubject]:
    query = db.query(SectionSubject)
    if school_id is not None:
        query = query.filter(SectionSubject.school_id == school_id)
    if section_id is not None:
        query = query.filter(SectionSubject.section_id == section_id)
    if subject_id is not None:
        query = query.filter(SectionSubject.subject_id == subject_id)
    return query.order_by(SectionSubject.id).all()


def section_subject_exists(
    db: Session, school_id: int, section_id: int, subject_id: int, exclude_id: int | None = None
) -> SectionSubject | None:
    query = db.query(SectionSubject).filter(
        SectionSubject.school_id == school_id,
        SectionSubject.section_id == section_id,
        SectionSubject.subject_id == subject_id,
    )
    if exclude_id is not None:
        query = query.filter(SectionSubject.id != exclude_id)
    return query.first()


def create_section_subject(
    db: Session, data: SectionSubjectCreate, school_id: int
) -> SectionSubject:
    row = SectionSubject(**data.model_dump(), school_id=school_id)
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def update_section_subject(
    db: Session, row: SectionSubject, data: SectionSubjectUpdate
) -> SectionSubject:
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(row, field, value)
    db.commit()
    db.refresh(row)
    return row


def delete_section_subject(db: Session, row: SectionSubject) -> None:
    db.delete(row)
    db.commit()
