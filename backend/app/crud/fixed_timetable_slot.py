from sqlalchemy.orm import Session

from app.models.fixed_timetable_slot import FixedTimetableSlot
from app.schemas.timetable import FixedTimetableSlotCreate, FixedTimetableSlotUpdate


def to_response(row: FixedTimetableSlot) -> dict:
    section = row.section
    school_class = section.school_class if section else None
    return {
        "id": row.id,
        "academic_year_id": row.academic_year_id,
        "section_id": row.section_id,
        "subject_id": row.subject_id,
        "teacher_id": row.teacher_id,
        "day_id": row.day_id,
        "period_id": row.period_id,
        "room_id": row.room_id,
        "status": row.status,
        "school_id": row.school_id,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
        "section_name": section.name if section else None,
        "class_name": school_class.name if school_class else None,
        "subject_name": row.subject.name if row.subject else None,
        "teacher_name": (
            f"{row.teacher.first_name} {row.teacher.last_name}".strip() if row.teacher else None
        ),
        "day_name": row.day.day_name if row.day else None,
        "period_name": row.period.name if row.period else None,
        "room_name": row.room.room_name if row.room else None,
    }


def list_slots(
    db: Session,
    school_id: int,
    academic_year_id: int | None = None,
    section_id: int | None = None,
    teacher_id: int | None = None,
    status: str | None = None,
) -> list[FixedTimetableSlot]:
    q = db.query(FixedTimetableSlot).filter(FixedTimetableSlot.school_id == school_id)
    if academic_year_id is not None:
        q = q.filter(FixedTimetableSlot.academic_year_id == academic_year_id)
    if section_id is not None:
        q = q.filter(FixedTimetableSlot.section_id == section_id)
    if teacher_id is not None:
        q = q.filter(FixedTimetableSlot.teacher_id == teacher_id)
    if status is not None:
        q = q.filter(FixedTimetableSlot.status == status)
    return q.order_by(FixedTimetableSlot.day_id, FixedTimetableSlot.period_id).all()


def get_slot(db: Session, slot_id: int) -> FixedTimetableSlot | None:
    return db.query(FixedTimetableSlot).filter(FixedTimetableSlot.id == slot_id).first()


def create_slot(db: Session, data: FixedTimetableSlotCreate, school_id: int) -> FixedTimetableSlot:
    row = FixedTimetableSlot(**data.model_dump(), school_id=school_id)
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def update_slot(db: Session, row: FixedTimetableSlot, data: FixedTimetableSlotUpdate) -> FixedTimetableSlot:
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(row, field, value)
    db.commit()
    db.refresh(row)
    return row


def delete_slot(db: Session, row: FixedTimetableSlot) -> None:
    db.delete(row)
    db.commit()


def validate_fixed_conflicts(
    db: Session,
    school_id: int,
    academic_year_id: int | None = None,
    section_ids: list[int] | None = None,
    exclude_slot_id: int | None = None,
) -> list[str]:
    """Hard conflicts among fixed/preferred locks: teacher / section / fixed-room double-booking."""
    slots = list_slots(db, school_id, academic_year_id=academic_year_id)
    if section_ids is not None:
        slots = [s for s in slots if s.section_id in section_ids]
    if exclude_slot_id is not None:
        slots = [s for s in slots if s.id != exclude_slot_id]

    errors: list[str] = []
    # Pairwise check — only "fixed" rows claim exclusive occupancy of a slot.
    fixed = [s for s in slots if s.status == "fixed"]
    for i, a in enumerate(fixed):
        for b in fixed[i + 1 :]:
            if a.day_id != b.day_id or a.period_id != b.period_id:
                continue
            day = a.day.day_name if a.day else str(a.day_id)
            period = a.period.name if a.period else str(a.period_id)
            where = f"{day} {period}"
            if a.teacher_id == b.teacher_id:
                t = a.teacher
                tname = f"{t.first_name} {t.last_name}".strip() if t else str(a.teacher_id)
                errors.append(
                    f"Teacher {tname} is fixed twice at {where} "
                    f"({a.section_id}/{a.subject_id} and {b.section_id}/{b.subject_id})"
                )
            if a.section_id == b.section_id:
                errors.append(
                    f"Section {a.section_id} has two fixed lessons at {where} "
                    f"(subjects {a.subject_id} and {b.subject_id})"
                )
            if a.room_id is not None and a.room_id == b.room_id:
                r = a.room
                rname = r.room_name if r else str(a.room_id)
                errors.append(f"Room {rname} is fixed twice at {where}")

    # Preferred rows never claim exclusive space, but a preferred that collides
    # with a fixed lock of the same teacher is unreachable → report as error.
    preferred = [s for s in slots if s.status == "preferred"]
    for p in preferred:
        for f in fixed:
            if (
                p.day_id == f.day_id
                and p.period_id == f.period_id
                and p.teacher_id == f.teacher_id
                and not (p.section_id == f.section_id and p.subject_id == f.subject_id)
            ):
                t = p.teacher
                tname = f"{t.first_name} {t.last_name}".strip() if t else str(p.teacher_id)
                where = f"{p.day.day_name if p.day else p.day_id} {p.period.name if p.period else p.period_id}"
                errors.append(
                    f"Preferred slot for teacher {tname} at {where} conflicts with a fixed lock"
                )
                break
    return errors
