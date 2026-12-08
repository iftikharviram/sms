"""Timetable validation: hard conflicts, soft warnings, free-slot reports.

Used by manual entry create/update, the /validate endpoint, the publish guard,
and the free-room / free-teacher reports.
"""
from sqlalchemy.orm import Session

from app.crud.timetable import check_conflicts
from app.crud.timetable_advanced import (
    get_constraints,
    is_room_available,
    is_section_available,
    is_teacher_available,
)
from app.models.period import Period
from app.models.room import Room
from app.models.school_day import SchoolDay
from app.models.section import Section
from app.models.student import Student
from app.models.teacher import Teacher
from app.models.timetable_entry import TimetableEntry
from app.schemas.timetable import (
    FreeRoomReport,
    FreeTeacherReport,
    TimetableIssue,
    TimetableValidateResult,
)

CONFLICT_DETAILS = {
    "section": "This section already has a class in this slot",
    "teacher": "This teacher is already busy in this slot",
    "room": "This room is already booked in this slot",
    "teacher_unavailable": "Teacher is marked unavailable in this slot",
    "room_unavailable": "Room is marked unavailable in this slot",
    "section_unavailable": "Section is marked unavailable in this slot",
    "capacity": "Room capacity is too small for this section",
    "room_type": "Room type does not meet the subject's requirement",
}


def section_strength(db: Session, section: Section | None) -> int:
    """Active student count; falls back to section capacity when no students recorded."""
    if section is None:
        return 0
    count = (
        db.query(Student)
        .filter(Student.section_id == section.id, Student.enrollment_status == "active")
        .count()
    )
    if count:
        return count
    return section.capacity or 0


def required_room_type_for(db: Session, subject, assignment=None) -> str | None:
    """Resolve the hard room-type requirement for a placement (assignment > subject.requires_lab)."""
    if assignment is not None and assignment.required_room_type:
        return assignment.required_room_type
    if subject is not None and subject.requires_lab:
        return "lab"
    return None


def room_type_ok(room: Room, required_type: str | None) -> bool:
    """Exact match, or compatible subtype: required 'lab' matches 'computer_lab' etc."""
    if not required_type:
        return True
    rt = (room.room_type or "").lower()
    req = required_type.lower()
    if rt == req:
        return True
    # subtype compatibility: 'lab' ~ 'computer_lab', 'computer_lab' ~ 'lab'
    return rt.endswith("_" + req) or req.endswith("_" + rt)


def capacity_ok(room: Room, strength: int) -> bool:
    if not room.capacity or strength <= 0:
        return True
    return strength <= room.capacity


def validate_slot(
    db: Session,
    *,
    school_id: int,
    academic_year_id: int,
    section_id: int,
    day_id: int,
    period_id: int,
    teacher_id: int,
    room_id: int,
    version_id: int | None = None,
    exclude_entry_id: int | None = None,
    subject_id: int | None = None,
) -> list[str]:
    """All hard-conflict codes for placing this slot. Empty list = allowed."""
    conflicts = check_conflicts(
        db,
        section_id=section_id,
        day_id=day_id,
        period_id=period_id,
        teacher_id=teacher_id,
        room_id=room_id,
        academic_year_id=academic_year_id,
        exclude_entry_id=exclude_entry_id,
        version_id=version_id,
    )

    if is_teacher_available(db, teacher_id, day_id, period_id, school_id):
        pass
    else:
        conflicts.append("teacher_unavailable")

    if is_room_available(db, room_id, day_id, period_id, school_id):
        pass
    else:
        conflicts.append("room_unavailable")

    if is_section_available(db, section_id, day_id, period_id, school_id):
        pass
    else:
        conflicts.append("section_unavailable")

    room = db.get(Room, room_id)
    section = db.get(Section, section_id)
    if room is not None:
        if not capacity_ok(room, section_strength(db, section)):
            conflicts.append("capacity")

        required_type = None
        if subject_id is not None and section is not None:
            from app.models.subject import Subject
            from app.models.teacher_subject_assignment import TeacherSubjectAssignment

            subject = db.get(Subject, subject_id)
            assignment = (
                db.query(TeacherSubjectAssignment)
                .filter(
                    TeacherSubjectAssignment.school_id == school_id,
                    TeacherSubjectAssignment.teacher_id == teacher_id,
                    TeacherSubjectAssignment.subject_id == subject_id,
                    TeacherSubjectAssignment.section_id == section_id,
                )
                .first()
            )
            if assignment is None:
                assignment = (
                    db.query(TeacherSubjectAssignment)
                    .filter(
                        TeacherSubjectAssignment.school_id == school_id,
                        TeacherSubjectAssignment.teacher_id == teacher_id,
                        TeacherSubjectAssignment.subject_id == subject_id,
                        TeacherSubjectAssignment.class_id == section.class_id,
                        TeacherSubjectAssignment.section_id.is_(None),
                    )
                    .first()
                )
            required_type = required_room_type_for(db, subject, assignment)
        elif subject_id is not None:
            from app.models.subject import Subject

            subject = db.get(Subject, subject_id)
            required_type = required_room_type_for(db, subject, None)
        if not room_type_ok(room, required_type):
            conflicts.append("room_type")

    # de-duplicate preserving order
    seen: set[str] = set()
    ordered = []
    for c in conflicts:
        if c not in seen:
            seen.add(c)
            ordered.append(c)
    return ordered


def _teacher_name(teacher: Teacher | None) -> str | None:
    if teacher is None:
        return None
    return f"{teacher.first_name} {teacher.last_name}"


def validate_timetable(
    db: Session,
    *,
    school_id: int,
    academic_year_id: int,
    version_id: int | None = None,
) -> TimetableValidateResult:
    """Scan a whole timetable version: hard conflicts + soft warnings."""
    result = TimetableValidateResult(version_id=version_id)

    query = db.query(TimetableEntry).filter(
        TimetableEntry.school_id == school_id,
        TimetableEntry.academic_year_id == academic_year_id,
    )
    if version_id is not None:
        query = query.filter(TimetableEntry.version_id == version_id)
    entries = query.all()
    result.checked = len(entries)

    days = {d.id: d for d in db.query(SchoolDay).filter(SchoolDay.school_id == school_id).all()}
    periods = {p.id: p for p in db.query(Period).filter(Period.school_id == school_id).all()}
    rooms = {r.id: r for r in db.query(Room).filter(Room.school_id == school_id).all()}
    sections = {s.id: s for s in db.query(Section).filter(Section.school_id == school_id).all()}
    teachers = {t.id: t for t in db.query(Teacher).filter(Teacher.school_id == school_id).all()}
    constraints = _constraint_lookup(db, school_id)

    # --- HARD: duplicate slots (defensive — DB unique constraints should prevent) ---
    def _dupes(key_fn, code, label_fn):
        buckets: dict = {}
        for e in entries:
            key = key_fn(e)
            buckets.setdefault(key, []).append(e)
        for _key, group in buckets.items():
            if len(group) > 1:
                for e in group[1:]:
                    result.conflicts.append(_issue(
                        code, CONFLICT_DETAILS.get(code, code), e, days, periods, sections, teachers, rooms,
                        extra=label_fn(group[0]),
                    ))

    _dupes(
        lambda e: (e.day_id, e.period_id, e.section_id),
        "section",
        lambda e: f"section slot duplicated ({e.section.name if e.section else e.section_id})",
    )
    _dupes(
        lambda e: (e.day_id, e.period_id, e.teacher_id),
        "teacher",
        lambda e: f"teacher slot duplicated ({_teacher_name(e.teacher)})",
    )
    _dupes(
        lambda e: (e.day_id, e.period_id, e.room_id),
        "room",
        lambda e: f"room slot duplicated ({e.room.room_name if e.room else e.room_id})",
    )

    # --- HARD: availability / capacity / room type per entry ---
    for e in entries:
        if not is_teacher_available(db, e.teacher_id, e.day_id, e.period_id, school_id):
            result.conflicts.append(_issue(
                "teacher_unavailable", CONFLICT_DETAILS["teacher_unavailable"], e, days, periods, sections, teachers, rooms,
            ))
        if not is_room_available(db, e.room_id, e.day_id, e.period_id, school_id):
            result.conflicts.append(_issue(
                "room_unavailable", CONFLICT_DETAILS["room_unavailable"], e, days, periods, sections, teachers, rooms,
            ))
        if not is_section_available(db, e.section_id, e.day_id, e.period_id, school_id):
            result.conflicts.append(_issue(
                "section_unavailable", CONFLICT_DETAILS["section_unavailable"], e, days, periods, sections, teachers, rooms,
            ))
        room = rooms.get(e.room_id)
        section = sections.get(e.section_id)
        if room is not None:
            strength = section_strength(db, section)
            if not capacity_ok(room, strength):
                result.conflicts.append(_issue(
                    "capacity",
                    f"{CONFLICT_DETAILS['capacity']} (capacity {room.capacity}, students {strength})",
                    e, days, periods, sections, teachers, rooms,
                ))
            required_type = required_room_type_for(db, e.subject, None)
            if required_type and not room_type_ok(room, required_type):
                result.conflicts.append(_issue(
                    "room_type", CONFLICT_DETAILS["room_type"], e, days, periods, sections, teachers, rooms,
                ))

    # --- SOFT: workload / distribution / preferences ---
    _soft_checks(db, entries, constraints, result, days, periods, sections, teachers, rooms)

    result.is_valid = len(result.conflicts) == 0
    return result


def _issue(code, message, entry, days, periods, sections, teachers, rooms, extra=None) -> TimetableIssue:
    if extra:
        message = f"{message} — {extra}"
    return TimetableIssue(
        severity="conflict",
        code=code,
        message=message,
        entry_id=entry.id,
        day_name=days.get(entry.day_id).day_name if entry.day_id in days else None,
        period_name=periods.get(entry.period_id).name if entry.period_id in periods else None,
        section_name=(f"{entry.school_class.name}-{entry.section.name}"
                      if entry.school_class and entry.section else None),
        teacher_name=_teacher_name(teachers.get(entry.teacher_id) or entry.teacher),
        subject_name=entry.subject.name if entry.subject else None,
        room_name=rooms.get(entry.room_id).room_name if entry.room_id in rooms else None,
    )


def _warn(code, message, entry, days, periods, sections, teachers, rooms) -> TimetableIssue:
    issue = _issue(code, message, entry, days, periods, sections, teachers, rooms)
    issue.severity = "warning"
    return issue


def _constraint_lookup(db: Session, school_id: int) -> dict:
    import json

    raw = get_constraints(db, school_id)
    out: dict = {}
    for c in raw:
        if not c.is_active:
            continue
        try:
            value = json.loads(c.value)
        except (json.JSONDecodeError, TypeError):
            value = c.value
        out.setdefault(c.constraint_type, []).append({
            "target_type": c.target_type,
            "target_id": c.target_id,
            "value": value,
            "priority": c.priority,
        })
    return out


def _cvalue(constraints: dict, ctype: str, target_type: str = "global", target_id: int | None = None, default=None):
    for c in constraints.get(ctype, []):
        if c["target_type"] == target_type and c["target_id"] == target_id:
            return c["value"]
        if c["target_type"] == "global" and target_id is None:
            return c["value"]
    return default


def _as_int(value, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _soft_checks(db, entries, constraints, result, days, periods, sections, teachers, rooms) -> None:
    from collections import defaultdict

    # teacher load per day / week
    teacher_day: dict = defaultdict(int)
    teacher_week: dict = defaultdict(int)
    teacher_day_period: dict = defaultdict(list)
    subject_day: dict = defaultdict(int)
    entry_by_teacher_day: dict = defaultdict(list)

    for e in entries:
        teacher_week[e.teacher_id] += 1
        teacher_day[(e.teacher_id, e.day_id)] += 1
        teacher_day_period[(e.teacher_id, e.day_id)].append(e.period_id)
        subject_day[(e.section_id, e.day_id, e.subject_id)] += 1
        entry_by_teacher_day[(e.teacher_id, e.day_id)].append(e)

    # max periods / day + consecutive runs
    for e in entries:
        max_day = _as_int(_cvalue(constraints, "teacher_max_periods_day", "teacher", e.teacher_id,
                                  _cvalue(constraints, "teacher_max_periods_day", default=6)), 6)
        day_count = teacher_day[(e.teacher_id, e.day_id)]
        if day_count > max_day:
            result.warnings.append(_warn(
                "teacher_max_day",
                f"Teacher exceeds max periods/day ({day_count} > {max_day})",
                e, days, periods, sections, teachers, rooms,
            ))

        max_consec = _as_int(_cvalue(constraints, "teacher_max_consecutive", "teacher", e.teacher_id,
                                     _cvalue(constraints, "teacher_max_consecutive", default=3)), 3)
        sorted_periods = sorted(set(teacher_day_period[(e.teacher_id, e.day_id)]))
        run = best_run = 1
        for a, b in zip(sorted_periods, sorted_periods[1:]):
            run = run + 1 if b == a + 1 else 1
            best_run = max(best_run, run)
        if best_run > max_consec and e.period_id in sorted_periods:
            result.warnings.append(_warn(
                "teacher_consecutive",
                f"Teacher has {best_run} consecutive periods (max {max_consec})",
                e, days, periods, sections, teachers, rooms,
            ))

        # teacher preferred periods (soft): entry outside preferred list
        prefs = _cvalue(constraints, "teacher_preferred_period", "teacher", e.teacher_id, None)
        if prefs is not None:
            preferred_ids = _period_ids(prefs)
            if preferred_ids and e.period_id not in preferred_ids:
                result.warnings.append(_warn(
                    "teacher_preferred_period",
                    "Entry is outside teacher's preferred periods",
                    e, days, periods, sections, teachers, rooms,
                ))

        # subject max per day (soft)
        max_subj = _as_int(_cvalue(constraints, "subject_max_per_day", default=1), 1)
        if subject_day[(e.section_id, e.day_id, e.subject_id)] > max_subj:
            result.warnings.append(_warn(
                "subject_max_day",
                f"Subject scheduled more than {max_subj}x on the same day",
                e, days, periods, sections, teachers, rooms,
            ))

        # subject morning/afternoon preference (soft)
        pref = _cvalue(constraints, "subject_preferred_period", "subject", e.subject_id, None)
        if pref is not None:
            period_order = e.period.order if e.period else (periods.get(e.period_id).order if e.period_id in periods else 0)
            if isinstance(pref, str) and pref in ("morning", "afternoon"):
                mid = _mid_period_order(periods)
                if pref == "morning" and period_order > mid:
                    result.warnings.append(_warn(
                        "subject_preference",
                        "Subject preferred in the morning but scheduled later",
                        e, days, periods, sections, teachers, rooms,
                    ))
                if pref == "afternoon" and period_order <= mid:
                    result.warnings.append(_warn(
                        "subject_preference",
                        "Subject preferred in the afternoon but scheduled earlier",
                        e, days, periods, sections, teachers, rooms,
                    ))
            else:
                preferred_ids = _period_ids(pref)
                if preferred_ids and e.period_id not in preferred_ids:
                    result.warnings.append(_warn(
                        "subject_preference",
                        "Entry is outside the subject's preferred periods",
                        e, days, periods, sections, teachers, rooms,
                    ))

    # teacher max per week
    for teacher_id, count in teacher_week.items():
        max_week = _as_int(_cvalue(constraints, "teacher_max_periods_week", "teacher", teacher_id,
                                   _cvalue(constraints, "teacher_max_periods_week", default=30)), 30)
        if count > max_week:
            sample = next((e for e in entries if e.teacher_id == teacher_id), None)
            if sample is not None:
                result.warnings.append(_warn(
                    "teacher_max_week",
                    f"Teacher exceeds max periods/week ({count} > {max_week})",
                    sample, days, periods, sections, teachers, rooms,
                ))


def _period_ids(value) -> list[int] | None:
    if isinstance(value, list):
        try:
            return [int(v) for v in value]
        except (TypeError, ValueError):
            return None
    if isinstance(value, dict) and "period_ids" in value:
        try:
            return [int(v) for v in value["period_ids"]]
        except (TypeError, ValueError, KeyError):
            return None
    if isinstance(value, (int, str)):
        try:
            return [int(value)]
        except (TypeError, ValueError):
            return None
    return None


def _mid_period_order(periods: dict) -> int:
    if not periods:
        return 0
    orders = sorted(p.order for p in periods.values() if not p.is_break)
    if not orders:
        return 0
    return orders[len(orders) // 2]


def free_rooms_at(
    db: Session,
    *,
    school_id: int,
    academic_year_id: int,
    day_id: int,
    period_id: int,
    version_id: int | None = None,
) -> list[FreeRoomReport]:
    busy = {
        e.room_id
        for e in db.query(TimetableEntry)
        .filter(
            TimetableEntry.school_id == school_id,
            TimetableEntry.academic_year_id == academic_year_id,
            TimetableEntry.day_id == day_id,
            TimetableEntry.period_id == period_id,
        )
        .all()
        if version_id is None or e.version_id == version_id
    }
    rooms = (
        db.query(Room)
        .filter(Room.school_id == school_id, Room.is_active.is_(True))
        .order_by(Room.room_name)
        .all()
    )
    out = []
    for room in rooms:
        if room.id in busy:
            continue
        if not is_room_available(db, room.id, day_id, period_id, school_id):
            continue
        out.append(FreeRoomReport(
            room_id=room.id,
            room_name=room.room_name,
            room_type=room.room_type,
            capacity=room.capacity,
        ))
    return out


def free_teachers_at(
    db: Session,
    *,
    school_id: int,
    academic_year_id: int,
    day_id: int,
    period_id: int,
    version_id: int | None = None,
) -> list[FreeTeacherReport]:
    busy = {
        e.teacher_id
        for e in db.query(TimetableEntry)
        .filter(
            TimetableEntry.school_id == school_id,
            TimetableEntry.academic_year_id == academic_year_id,
            TimetableEntry.day_id == day_id,
            TimetableEntry.period_id == period_id,
        )
        .all()
        if version_id is None or e.version_id == version_id
    }
    teachers = (
        db.query(Teacher)
        .filter(Teacher.school_id == school_id, Teacher.employment_status == "active")
        .order_by(Teacher.first_name)
        .all()
    )
    out = []
    for teacher in teachers:
        available = is_teacher_available(db, teacher.id, day_id, period_id, school_id)
        if teacher.id in busy or not available:
            continue
        out.append(FreeTeacherReport(
            teacher_id=teacher.id,
            teacher_name=f"{teacher.first_name} {teacher.last_name}",
            available=True,
        ))
    return out
