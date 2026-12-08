from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.room_availability import RoomAvailability
from app.models.section_availability import SectionAvailability
from app.models.teacher_availability import TeacherAvailability
from app.models.timetable_constraint import TimetableConstraint
from app.models.timetable_entry import TimetableEntry
from app.models.timetable_version import TimetableVersion
from app.schemas.timetable import (
    BulkRoomAvailabilityCreate,
    BulkSectionAvailabilityCreate,
    RoomAvailabilityCreate,
    SectionAvailabilityCreate,
    TeacherAvailabilityCreate,
    TimetableConstraintCreate,
    TimetableVersionCreate,
)


# --- Teacher Availability ---

def get_teacher_availability(db: Session, school_id: int, teacher_id: int | None = None, day_id: int | None = None) -> list[TeacherAvailability]:
    query = db.query(TeacherAvailability).filter(TeacherAvailability.school_id == school_id)
    if teacher_id is not None:
        query = query.filter(TeacherAvailability.teacher_id == teacher_id)
    if day_id is not None:
        query = query.filter(TeacherAvailability.day_id == day_id)
    return query.all()


def is_teacher_available(db: Session, teacher_id: int, day_id: int, period_id: int, school_id: int) -> bool:
    """Check if a teacher is available. Returns True if no blocking record exists."""
    record = (
        db.query(TeacherAvailability)
        .filter(
            TeacherAvailability.teacher_id == teacher_id,
            TeacherAvailability.day_id == day_id,
            TeacherAvailability.period_id == period_id,
            TeacherAvailability.school_id == school_id,
        )
        .first()
    )
    if record is None:
        return True  # No record = available by default
    return record.is_available


def create_teacher_availability(db: Session, data: TeacherAvailabilityCreate, school_id: int) -> TeacherAvailability:
    existing = (
        db.query(TeacherAvailability)
        .filter(
            TeacherAvailability.teacher_id == data.teacher_id,
            TeacherAvailability.day_id == data.day_id,
            TeacherAvailability.period_id == data.period_id,
            TeacherAvailability.school_id == school_id,
        )
        .first()
    )
    if existing:
        existing.is_available = data.is_available
        db.commit()
        db.refresh(existing)
        return existing
    record = TeacherAvailability(**data.model_dump(), school_id=school_id)
    db.add(record)
    db.commit()
    db.refresh(record)
    return record


def bulk_create_availability(db: Session, teacher_id: int, day_ids: list[int], period_ids: list[int], is_available: bool, school_id: int) -> int:
    count = 0
    for day_id in day_ids:
        for period_id in period_ids:
            data = TeacherAvailabilityCreate(teacher_id=teacher_id, day_id=day_id, period_id=period_id, is_available=is_available)
            create_teacher_availability(db, data, school_id)
            count += 1
    return count


def delete_teacher_availability(db: Session, availability_id: int) -> bool:
    record = db.query(TeacherAvailability).filter(TeacherAvailability.id == availability_id).first()
    if not record:
        return False
    db.delete(record)
    db.commit()
    return True


# --- Room Availability ---

def get_room_availability(db: Session, school_id: int, room_id: int | None = None, day_id: int | None = None) -> list[RoomAvailability]:
    query = db.query(RoomAvailability).filter(RoomAvailability.school_id == school_id)
    if room_id is not None:
        query = query.filter(RoomAvailability.room_id == room_id)
    if day_id is not None:
        query = query.filter(RoomAvailability.day_id == day_id)
    return query.all()


def is_room_available(db: Session, room_id: int, day_id: int, period_id: int, school_id: int) -> bool:
    record = (
        db.query(RoomAvailability)
        .filter(
            RoomAvailability.room_id == room_id,
            RoomAvailability.day_id == day_id,
            RoomAvailability.period_id == period_id,
            RoomAvailability.school_id == school_id,
        )
        .first()
    )
    if record is None:
        return True
    return record.is_available


def create_room_availability(db: Session, data: RoomAvailabilityCreate, school_id: int) -> RoomAvailability:
    existing = (
        db.query(RoomAvailability)
        .filter(
            RoomAvailability.room_id == data.room_id,
            RoomAvailability.day_id == data.day_id,
            RoomAvailability.period_id == data.period_id,
            RoomAvailability.school_id == school_id,
        )
        .first()
    )
    if existing:
        existing.is_available = data.is_available
        db.commit()
        db.refresh(existing)
        return existing
    record = RoomAvailability(**data.model_dump(), school_id=school_id)
    db.add(record)
    db.commit()
    db.refresh(record)
    return record


def bulk_create_room_availability(db: Session, room_id: int, day_ids: list[int], period_ids: list[int], is_available: bool, school_id: int) -> int:
    count = 0
    for day_id in day_ids:
        for period_id in period_ids:
            data = RoomAvailabilityCreate(room_id=room_id, day_id=day_id, period_id=period_id, is_available=is_available)
            create_room_availability(db, data, school_id)
            count += 1
    return count


def delete_room_availability(db: Session, availability_id: int) -> bool:
    record = db.query(RoomAvailability).filter(RoomAvailability.id == availability_id).first()
    if not record:
        return False
    db.delete(record)
    db.commit()
    return True


# --- Section Availability ---

def get_section_availability(db: Session, school_id: int, section_id: int | None = None, day_id: int | None = None) -> list[SectionAvailability]:
    query = db.query(SectionAvailability).filter(SectionAvailability.school_id == school_id)
    if section_id is not None:
        query = query.filter(SectionAvailability.section_id == section_id)
    if day_id is not None:
        query = query.filter(SectionAvailability.day_id == day_id)
    return query.all()


def is_section_available(db: Session, section_id: int, day_id: int, period_id: int, school_id: int) -> bool:
    record = (
        db.query(SectionAvailability)
        .filter(
            SectionAvailability.section_id == section_id,
            SectionAvailability.day_id == day_id,
            SectionAvailability.period_id == period_id,
            SectionAvailability.school_id == school_id,
        )
        .first()
    )
    if record is None:
        return True
    return record.is_available


def create_section_availability(db: Session, data: SectionAvailabilityCreate, school_id: int) -> SectionAvailability:
    existing = (
        db.query(SectionAvailability)
        .filter(
            SectionAvailability.section_id == data.section_id,
            SectionAvailability.day_id == data.day_id,
            SectionAvailability.period_id == data.period_id,
            SectionAvailability.school_id == school_id,
        )
        .first()
    )
    if existing:
        existing.is_available = data.is_available
        db.commit()
        db.refresh(existing)
        return existing
    record = SectionAvailability(**data.model_dump(), school_id=school_id)
    db.add(record)
    db.commit()
    db.refresh(record)
    return record


def bulk_create_section_availability(db: Session, section_id: int, day_ids: list[int], period_ids: list[int], is_available: bool, school_id: int) -> int:
    count = 0
    for day_id in day_ids:
        for period_id in period_ids:
            data = SectionAvailabilityCreate(section_id=section_id, day_id=day_id, period_id=period_id, is_available=is_available)
            create_section_availability(db, data, school_id)
            count += 1
    return count


def delete_section_availability(db: Session, availability_id: int) -> bool:
    record = db.query(SectionAvailability).filter(SectionAvailability.id == availability_id).first()
    if not record:
        return False
    db.delete(record)
    db.commit()
    return True


# --- Timetable Constraints ---

def get_constraints(db: Session, school_id: int, constraint_type: str | None = None, priority: str | None = None) -> list[TimetableConstraint]:
    query = db.query(TimetableConstraint).filter(TimetableConstraint.school_id == school_id)
    if constraint_type is not None:
        query = query.filter(TimetableConstraint.constraint_type == constraint_type)
    if priority is not None:
        query = query.filter(TimetableConstraint.priority == priority)
    return query.order_by(TimetableConstraint.constraint_type).all()


def create_constraint(db: Session, data: TimetableConstraintCreate, school_id: int) -> TimetableConstraint:
    constraint = TimetableConstraint(**data.model_dump(), school_id=school_id)
    db.add(constraint)
    db.commit()
    db.refresh(constraint)
    return constraint


def update_constraint(db: Session, constraint: TimetableConstraint, data: dict) -> TimetableConstraint:
    for field, value in data.items():
        if value is not None:
            setattr(constraint, field, value)
    db.commit()
    db.refresh(constraint)
    return constraint


def delete_constraint(db: Session, constraint_id: int) -> bool:
    constraint = db.query(TimetableConstraint).filter(TimetableConstraint.id == constraint_id).first()
    if not constraint:
        return False
    db.delete(constraint)
    db.commit()
    return True


# --- Timetable Versions ---

def get_versions(db: Session, academic_year_id: int, school_id: int) -> list[TimetableVersion]:
    versions = (
        db.query(TimetableVersion)
        .filter(
            TimetableVersion.academic_year_id == academic_year_id,
            TimetableVersion.school_id == school_id,
        )
        .order_by(TimetableVersion.version_number.desc())
        .all()
    )
    for v in versions:
        v.entry_count = db.query(func.count(TimetableEntry.id)).filter(TimetableEntry.version_id == v.id).scalar() or 0
    return versions


def get_published_version(db: Session, academic_year_id: int, school_id: int) -> TimetableVersion | None:
    return (
        db.query(TimetableVersion)
        .filter(
            TimetableVersion.academic_year_id == academic_year_id,
            TimetableVersion.school_id == school_id,
            TimetableVersion.status == "published",
        )
        .first()
    )


def get_latest_version(db: Session, academic_year_id: int, school_id: int) -> TimetableVersion | None:
    return (
        db.query(TimetableVersion)
        .filter(
            TimetableVersion.academic_year_id == academic_year_id,
            TimetableVersion.school_id == school_id,
        )
        .order_by(TimetableVersion.version_number.desc())
        .first()
    )


def resolve_version_id(
    db: Session,
    academic_year_id: int,
    school_id: int,
    requested_version_id: int | None = None,
    prefer_published: bool = False,
) -> int | None:
    """Resolve which timetable version to read/write.

    Priority: explicit request > (published if prefer_published) > latest > None (legacy).
    Admin flows default to the latest version (working set); student/parent flows
    pass prefer_published=True so only the published timetable is visible.
    """
    if requested_version_id is not None:
        version = (
            db.query(TimetableVersion)
            .filter(
                TimetableVersion.id == requested_version_id,
                TimetableVersion.school_id == school_id,
            )
            .first()
        )
        return version.id if version else requested_version_id
    if prefer_published:
        published = get_published_version(db, academic_year_id, school_id)
        if published:
            return published.id
    latest = get_latest_version(db, academic_year_id, school_id)
    return latest.id if latest else None


def ensure_working_version(db: Session, academic_year_id: int, school_id: int, label: str = "Draft") -> TimetableVersion:
    """Return the latest draft version, or create one if none exists."""
    latest = get_latest_version(db, academic_year_id, school_id)
    if latest and latest.status == "draft":
        return latest
    if latest is None:
        return create_version(db, TimetableVersionCreate(label=label), academic_year_id, school_id)
    return create_version(db, TimetableVersionCreate(label=label), academic_year_id, school_id)


def create_version(db: Session, data: TimetableVersionCreate, academic_year_id: int, school_id: int) -> TimetableVersion:
    max_ver = db.query(func.max(TimetableVersion.version_number)).filter(
        TimetableVersion.academic_year_id == academic_year_id,
        TimetableVersion.school_id == school_id,
    ).scalar() or 0
    version = TimetableVersion(
        version_number=max_ver + 1,
        label=data.label,
        notes=data.notes,
        academic_year_id=academic_year_id,
        school_id=school_id,
    )
    db.add(version)
    db.commit()
    db.refresh(version)
    return version


def publish_version(db: Session, version_id: int, school_id: int) -> TimetableVersion | None:
    version = db.query(TimetableVersion).filter(
        TimetableVersion.id == version_id,
        TimetableVersion.school_id == school_id,
    ).first()
    if not version:
        return None
    # Unpublish any currently published version
    db.query(TimetableVersion).filter(
        TimetableVersion.academic_year_id == version.academic_year_id,
        TimetableVersion.school_id == school_id,
        TimetableVersion.status == "published",
    ).update({"status": "archived"})
    from datetime import datetime
    version.status = "published"
    version.published_at = datetime.utcnow()
    db.commit()
    db.refresh(version)
    return version


def delete_version(db: Session, version_id: int, school_id: int) -> bool:
    version = db.query(TimetableVersion).filter(
        TimetableVersion.id == version_id,
        TimetableVersion.school_id == school_id,
    ).first()
    if not version:
        return False
    if version.status == "published":
        return False  # Cannot delete published version
    db.query(TimetableEntry).filter(TimetableEntry.version_id == version_id).delete(synchronize_session=False)
    db.delete(version)
    db.commit()
    return True
