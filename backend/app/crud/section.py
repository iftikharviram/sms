from sqlalchemy.orm import Session

from app.models.section import Section
from app.schemas.section import SectionCreate, SectionUpdate


def get_section(db: Session, section_id: int) -> Section | None:
    return db.query(Section).filter(Section.id == section_id).first()


def get_sections(db: Session, skip: int = 0, limit: int = 100, school_id: int | None = None) -> list[Section]:
    query = db.query(Section)
    if school_id is not None:
        query = query.filter(Section.school_id == school_id)
    return query.offset(skip).limit(limit).all()


def get_sections_by_class(db: Session, class_id: int, school_id: int | None = None) -> list[Section]:
    query = db.query(Section).filter(Section.class_id == class_id)
    if school_id is not None:
        query = query.filter(Section.school_id == school_id)
    return query.all()


def create_section(db: Session, data: SectionCreate, school_id: int) -> Section:
    section = Section(**data.model_dump(), school_id=school_id)
    db.add(section)
    db.commit()
    db.refresh(section)
    return section


def update_section(db: Session, section: Section, data: SectionUpdate) -> Section:
    update_data = data.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(section, field, value)
    db.commit()
    db.refresh(section)
    return section


def delete_section(db: Session, section: Section) -> None:
    db.delete(section)
    db.commit()
