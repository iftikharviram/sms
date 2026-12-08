from sqlalchemy.orm import Session

from app.models.timetable_entry import TimetableEntry
from app.schemas.timetable import TimetableEntryCreate, TimetableEntryUpdate


def get_entry(db: Session, entry_id: int) -> TimetableEntry | None:
    return db.query(TimetableEntry).filter(TimetableEntry.id == entry_id).first()


def get_entries(
    db: Session,
    school_id: int | None = None,
    academic_year_id: int | None = None,
    class_id: int | None = None,
    section_id: int | None = None,
    teacher_id: int | None = None,
    room_id: int | None = None,
    day_id: int | None = None,
    version_id: int | None = None,
) -> list[TimetableEntry]:
    query = db.query(TimetableEntry)
    if school_id is not None:
        query = query.filter(TimetableEntry.school_id == school_id)
    if academic_year_id is not None:
        query = query.filter(TimetableEntry.academic_year_id == academic_year_id)
    if version_id is not None:
        query = query.filter(TimetableEntry.version_id == version_id)
    if class_id is not None:
        query = query.filter(TimetableEntry.class_id == class_id)
    if section_id is not None:
        query = query.filter(TimetableEntry.section_id == section_id)
    if teacher_id is not None:
        query = query.filter(TimetableEntry.teacher_id == teacher_id)
    if room_id is not None:
        query = query.filter(TimetableEntry.room_id == room_id)
    if day_id is not None:
        query = query.filter(TimetableEntry.day_id == day_id)
    return query.order_by(TimetableEntry.day_id, TimetableEntry.period_id).all()


def get_section_slot(
    db: Session,
    section_id: int,
    day_id: int,
    period_id: int,
    academic_year_id: int,
    version_id: int | None = None,
) -> TimetableEntry | None:
    query = (
        db.query(TimetableEntry)
        .filter(
            TimetableEntry.academic_year_id == academic_year_id,
            TimetableEntry.section_id == section_id,
            TimetableEntry.day_id == day_id,
            TimetableEntry.period_id == period_id,
        )
    )
    if version_id is not None:
        query = query.filter(TimetableEntry.version_id == version_id)
    return query.first()


def check_conflicts(
    db: Session,
    section_id: int,
    day_id: int,
    period_id: int,
    teacher_id: int,
    room_id: int,
    academic_year_id: int,
    exclude_entry_id: int | None = None,
    version_id: int | None = None,
) -> list[str]:
    conflicts: list[str] = []

    def _find(**filters) -> TimetableEntry | None:
        query = db.query(TimetableEntry).filter_by(**filters)
        query = query.filter(TimetableEntry.academic_year_id == academic_year_id)
        if version_id is not None:
            query = query.filter(TimetableEntry.version_id == version_id)
        if exclude_entry_id is not None:
            query = query.filter(TimetableEntry.id != exclude_entry_id)
        return query.first()

    if _find(section_id=section_id, day_id=day_id, period_id=period_id):
        conflicts.append("section")
    if _find(teacher_id=teacher_id, day_id=day_id, period_id=period_id):
        conflicts.append("teacher")
    if _find(room_id=room_id, day_id=day_id, period_id=period_id):
        conflicts.append("room")

    return conflicts


def create_entry(db: Session, data: TimetableEntryCreate, school_id: int) -> TimetableEntry:
    entry = TimetableEntry(**data.model_dump(), school_id=school_id)
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return entry


def update_entry(db: Session, entry: TimetableEntry, data: TimetableEntryUpdate) -> TimetableEntry:
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(entry, field, value)
    db.commit()
    db.refresh(entry)
    return entry


def delete_entry(db: Session, entry: TimetableEntry) -> None:
    db.delete(entry)
    db.commit()


def delete_section_entries(
    db: Session,
    section_id: int,
    academic_year_id: int,
    version_id: int | None = None,
) -> int:
    query = db.query(TimetableEntry).filter(
        TimetableEntry.section_id == section_id,
        TimetableEntry.academic_year_id == academic_year_id,
    )
    if version_id is not None:
        query = query.filter(TimetableEntry.version_id == version_id)
    deleted = query.delete(synchronize_session=False)
    db.commit()
    return deleted
