"""Constraint-based timetable scheduling engine.

Implements three constraint levels (per design):
- HARD: must never be violated — teacher/section/room double-booking,
  teacher/room/section unavailable, room capacity, required room type.
  Configurable constraints whose priority is "hard" are also enforced here.
- SOFT: system tries to satisfy — subject spread, preferred periods/rooms,
  max periods/day & consecutive (unless promoted to hard), workload limits.
- OPTIONAL: administrator can enable/disable via is_active on the constraint.
"""
import json
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from app.crud.fixed_timetable_slot import list_slots, validate_fixed_conflicts
from app.crud.timetable import delete_section_entries
from app.crud.timetable_advanced import get_constraints
from app.models.fixed_timetable_slot import FixedTimetableSlot  # noqa: F401 — used in type hints
from app.models.period import Period
from app.models.room import Room
from app.models.room_availability import RoomAvailability
from app.models.school_class import SchoolClass
from app.models.school_day import SchoolDay
from app.models.section import Section
from app.models.section_availability import SectionAvailability
from app.models.teacher import Teacher
from app.models.teacher_availability import TeacherAvailability
from app.models.teacher_subject_assignment import TeacherSubjectAssignment
from app.models.timetable_entry import TimetableEntry
from app.services.timetable_validator import capacity_ok, room_type_ok, section_strength


@dataclass
class SchedulingContext:
    days: list[SchoolDay] = field(default_factory=list)
    periods: list[Period] = field(default_factory=list)
    class_rooms: list[Room] = field(default_factory=list)
    lab_rooms: list[Room] = field(default_factory=list)
    all_rooms: list[Room] = field(default_factory=list)
    teacher_load: dict[int, int] = field(default_factory=dict)  # teacher_id -> total periods assigned
    teacher_daily: dict[int, dict[int, int]] = field(default_factory=dict)  # teacher_id -> {day_id: count}
    teacher_consecutive: dict[int, dict[int, list[int]]] = field(default_factory=dict)  # teacher_id -> {day_id: [period_order]}
    subject_daily: dict[int, dict[int, int]] = field(default_factory=dict)  # section_id -> {day_id: {subject_id: count}}
    section_daily: dict[int, int] = field(default_factory=dict)  # day_id -> lessons placed for this section
    constraints: dict = field(default_factory=dict)
    strength: int = 0
    version_id: int | None = None
    # (entity_id, day_id, period_id) triples — preloaded once, updated in-memory.
    # The app runs with autoflush=False, so DB busy-checks cannot see pending
    # entries; sets make hard checks O(1) instead of 3 queries per candidate.
    busy_sections: set[tuple[int, int, int]] = field(default_factory=set)
    busy_teachers: set[tuple[int, int, int]] = field(default_factory=set)
    busy_rooms: set[tuple[int, int, int]] = field(default_factory=set)
    unavail_sections: set[tuple[int, int, int]] = field(default_factory=set)
    unavail_teachers: set[tuple[int, int, int]] = field(default_factory=set)
    unavail_rooms: set[tuple[int, int, int]] = field(default_factory=set)
    # (section_id, day_id, period_id) cells claimed by a hard fixed lock
    locked_cells: set[tuple[int, int, int]] = field(default_factory=set)
    # preferred locks: (section_id, subject_id) -> {(day_id, period_id)}
    preferred_slots: dict[tuple[int, int], set[tuple[int, int]]] = field(default_factory=dict)
    # fixed slots for this section keyed by (day_id, period_id) -> (slot, resolved_room_id)
    fixed_by_slot: dict[tuple[int, int], tuple[FixedTimetableSlot, int]] = field(default_factory=dict)


def _load_constraints(db: Session, school_id: int) -> dict:
    """Load all active constraints into a fast-lookup dict."""
    raw = get_constraints(db, school_id)
    result: dict = {}
    for c in raw:
        if not c.is_active:
            continue
        key = c.constraint_type
        result.setdefault(key, [])
        try:
            value = json.loads(c.value)
        except (json.JSONDecodeError, TypeError):
            value = c.value
        result[key].append({
            "target_type": c.target_type,
            "target_id": c.target_id,
            "value": value,
            "priority": c.priority,
        })
    return result


def _constraint_meta(constraints: dict, ctype: str, target_type: str = "global", target_id: int | None = None) -> dict | None:
    for c in constraints.get(ctype, []):
        if c["target_type"] == target_type and c["target_id"] == target_id:
            return c
        if c["target_type"] == "global" and target_id is None:
            return c
    return None


def _get_constraint_value(constraints: dict, ctype: str, target_type: str = "global", target_id: int | None = None, default=None):
    meta = _constraint_meta(constraints, ctype, target_type, target_id)
    return meta["value"] if meta is not None else default


def _is_hard(constraints: dict, ctype: str, target_type: str = "global", target_id: int | None = None, default_priority: str = "soft") -> bool:
    meta = _constraint_meta(constraints, ctype, target_type, target_id)
    priority = meta["priority"] if meta is not None else default_priority
    return priority == "hard"


def _as_int(value, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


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


def _teacher_busy_at(db: Session, teacher_id: int, day_id: int, period_id: int, academic_year_id: int, school_id: int, version_id: int | None) -> bool:
    query = (
        db.query(TimetableEntry)
        .filter(
            TimetableEntry.academic_year_id == academic_year_id,
            TimetableEntry.school_id == school_id,
            TimetableEntry.teacher_id == teacher_id,
            TimetableEntry.day_id == day_id,
            TimetableEntry.period_id == period_id,
        )
    )
    if version_id is not None:
        query = query.filter(TimetableEntry.version_id == version_id)
    return query.first() is not None


def _room_busy_at(db: Session, room_id: int, day_id: int, period_id: int, academic_year_id: int, school_id: int, version_id: int | None) -> bool:
    query = (
        db.query(TimetableEntry)
        .filter(
            TimetableEntry.academic_year_id == academic_year_id,
            TimetableEntry.school_id == school_id,
            TimetableEntry.room_id == room_id,
            TimetableEntry.day_id == day_id,
            TimetableEntry.period_id == period_id,
        )
    )
    if version_id is not None:
        query = query.filter(TimetableEntry.version_id == version_id)
    return query.first() is not None


def _load_busy_and_unavailable(
    db: Session,
    *,
    academic_year_id: int,
    school_id: int,
    version_id: int | None,
) -> tuple[set, set, set, set, set, set]:
    """Preload occupancy (existing entries) and unavailable slots once."""
    entry_q = (
        db.query(
            TimetableEntry.section_id,
            TimetableEntry.teacher_id,
            TimetableEntry.room_id,
            TimetableEntry.day_id,
            TimetableEntry.period_id,
        )
        .filter(
            TimetableEntry.academic_year_id == academic_year_id,
            TimetableEntry.school_id == school_id,
        )
    )
    if version_id is not None:
        entry_q = entry_q.filter(TimetableEntry.version_id == version_id)

    busy_sections: set = set()
    busy_teachers: set = set()
    busy_rooms: set = set()
    for section_id, teacher_id, room_id, day_id, period_id in entry_q.all():
        busy_sections.add((section_id, day_id, period_id))
        busy_teachers.add((teacher_id, day_id, period_id))
        busy_rooms.add((room_id, day_id, period_id))

    def _blocked(model, id_col) -> set:
        rows = (
            db.query(getattr(model, id_col), model.day_id, model.period_id)
            .filter(model.school_id == school_id, model.is_available.is_(False))
            .all()
        )
        return {(r[0], r[1], r[2]) for r in rows}

    return (
        busy_sections,
        busy_teachers,
        busy_rooms,
        _blocked(SectionAvailability, "section_id"),
        _blocked(TeacherAvailability, "teacher_id"),
        _blocked(RoomAvailability, "room_id"),
    )


def _assignments_for_subject(db: Session, subject_id: int, school_id: int) -> list[TeacherSubjectAssignment]:
    return (
        db.query(TeacherSubjectAssignment)
        .filter(
            TeacherSubjectAssignment.subject_id == subject_id,
            TeacherSubjectAssignment.school_id == school_id,
            TeacherSubjectAssignment.teacher.has(Teacher.employment_status == "active"),
        )
        .all()
    )


def _matching_assignments(assignments: list, class_id: int, section_id: int) -> list:
    exact = [a for a in assignments if a.class_id == class_id and a.section_id == section_id]
    if exact:
        return exact
    class_wide = [a for a in assignments if a.class_id == class_id and a.section_id is None]
    if class_wide:
        return class_wide
    return [a for a in assignments if a.class_id is None and a.section_id is None]


def _required_type(assignment: TeacherSubjectAssignment | None, requires_lab: bool) -> str | None:
    if assignment is not None and assignment.required_room_type:
        return assignment.required_room_type
    if requires_lab:
        return "lab"
    return None


def _room_pool(ctx: SchedulingContext, required_type: str | None) -> list[Room]:
    if not required_type:
        # non-lab: classrooms + general rooms (library) as overflow — never
        # steal a lab that a practical subject may need later
        return [r for r in ctx.all_rooms if not _room_type_compatible(r, "lab")]
    matched = [r for r in ctx.all_rooms if _room_type_compatible(r, required_type)]
    return matched


def _room_type_compatible(room: Room, required_type: str) -> bool:
    rt = (room.room_type or "").lower()
    req = required_type.lower()
    if rt == req:
        return True
    return rt.endswith("_" + req) or req.endswith("_" + rt)


def _check_hard_constraints(
    db: Session,
    teacher_id: int,
    section_id: int,
    room_id: int,
    day_id: int,
    period_id: int,
    period_order: int,
    academic_year_id: int,
    school_id: int,
    ctx: SchedulingContext,
    room: Room,
) -> bool:
    """Returns True if ALL hard constraints are satisfied."""

    # 0. Section already occupied in this slot (prevents phase-2 re-entry)
    if (section_id, day_id, period_id) in ctx.busy_sections:
        return False

    # 1. Teacher already teaching at this slot (within the same version)
    if (teacher_id, day_id, period_id) in ctx.busy_teachers:
        return False

    # 2. Teacher unavailable (HARD)
    if (teacher_id, day_id, period_id) in ctx.unavail_teachers:
        return False

    # 3. Room already booked (within the same version)
    if (room_id, day_id, period_id) in ctx.busy_rooms:
        return False

    # 4. Room unavailable (HARD)
    if (room_id, day_id, period_id) in ctx.unavail_rooms:
        return False

    # 5. Section unavailable / class unavailable (HARD)
    if (section_id, day_id, period_id) in ctx.unavail_sections:
        return False

    # 6. Room capacity (HARD)
    if not capacity_ok(room, ctx.strength):
        return False

    # 7. Teacher max periods per day — HARD only when priority == "hard"
    if _is_hard(ctx.constraints, "teacher_max_periods_day", "teacher", teacher_id):
        max_day = _as_int(_get_constraint_value(ctx.constraints, "teacher_max_periods_day", "teacher", teacher_id,
                                                _get_constraint_value(ctx.constraints, "teacher_max_periods_day", default=6)), 6)
        daily = ctx.teacher_daily.get(teacher_id, {}).get(day_id, 0)
        if daily >= max_day:
            return False

    # 8. Teacher max consecutive periods — HARD only when priority == "hard"
    if _is_hard(ctx.constraints, "teacher_max_consecutive", "teacher", teacher_id):
        max_consec = _as_int(_get_constraint_value(ctx.constraints, "teacher_max_consecutive", "teacher", teacher_id,
                                                   _get_constraint_value(ctx.constraints, "teacher_max_consecutive", default=3)), 3)
        if _adjacent_run_length(ctx.teacher_consecutive.get(teacher_id, {}).get(day_id, []), period_order) > max_consec:
            return False

    return True


def _adjacent_run_length(existing_orders: list[int], new_order: int) -> int:
    """Length of the consecutive run that would result from adding new_order."""
    orders = sorted(set(existing_orders) | {new_order})
    run = best = 1
    for a, b in zip(orders, orders[1:]):
        run = run + 1 if b == a + 1 else 1
        best = max(best, run)
    return best


def _score_soft_constraints(
    section_id: int,
    room_id: int,
    subject_id: int,
    day_id: int,
    period: Period,
    teacher_id: int,
    ctx: SchedulingContext,
    assignment: TeacherSubjectAssignment | None,
    over_max_subject: bool,
) -> int:
    """Score a placement. Higher = better. Satisfies soft constraints."""
    score = 0
    period_id = period.id
    period_order = period.order

    # 1. Subject max per day (SOFT) — heavy penalty instead of a hard skip so
    #    the generator can still place lessons when nothing else fits.
    max_subj = _as_int(_get_constraint_value(ctx.constraints, "subject_max_per_day", default=1), 1)
    subj_daily = ctx.subject_daily.get(section_id, {}).get(day_id, {}).get(subject_id, 0)
    if subj_daily >= max_subj:
        score -= 500 if over_max_subject else 0

    # 2. Spread subjects across the week — prefer days where this subject is not yet placed
    if subj_daily == 0:
        score += 8
    else:
        score -= 10

    # 3. Spread the section's lessons so free periods are distributed (§17)
    placed_today = ctx.section_daily.get(day_id, 0)
    score += max(0, 3 - placed_today)

    # 4. Teacher max periods per week (SOFT unless promoted to hard elsewhere)
    max_week = _as_int(_get_constraint_value(ctx.constraints, "teacher_max_periods_week", "teacher", teacher_id,
                                             _get_constraint_value(ctx.constraints, "teacher_max_periods_week", default=30)), 30)
    load = ctx.teacher_load.get(teacher_id, 0)
    if load >= max_week:
        score -= 1000

    # 5. Teacher max periods per day (SOFT by default)
    max_day = _as_int(_get_constraint_value(ctx.constraints, "teacher_max_periods_day", "teacher", teacher_id,
                                            _get_constraint_value(ctx.constraints, "teacher_max_periods_day", default=6)), 6)
    daily = ctx.teacher_daily.get(teacher_id, {}).get(day_id, 0)
    if daily >= max_day:
        score -= 80

    # 6. Avoid too many consecutive periods (SOFT)
    max_consec = _as_int(_get_constraint_value(ctx.constraints, "teacher_max_consecutive", "teacher", teacher_id,
                                               _get_constraint_value(ctx.constraints, "teacher_max_consecutive", default=3)), 3)
    run = _adjacent_run_length(ctx.teacher_consecutive.get(teacher_id, {}).get(day_id, []), period_order)
    if run > max_consec:
        score -= 60
    elif run == max_consec:
        score -= 20

    # 7. Teacher preferred periods (SOFT, §21)
    prefs = _get_constraint_value(ctx.constraints, "teacher_preferred_period", "teacher", teacher_id, None)
    preferred = _period_ids(prefs)
    if preferred:
        score += 15 if period_id in preferred else -10

    # 8. Subject preferred periods / morning-afternoon (SOFT, §20)
    subj_pref = _get_constraint_value(ctx.constraints, "subject_preferred_period", "subject", subject_id, None)
    mid_order = _mid_order(ctx.periods)
    if isinstance(subj_pref, str) and subj_pref in ("morning", "afternoon"):
        if subj_pref == "morning":
            score += 8 if period_order <= mid_order else -8
        else:
            score += 8 if period_order > mid_order else -8
    else:
        subj_pref_ids = _period_ids(subj_pref)
        if subj_pref_ids:
            score += 15 if period_id in subj_pref_ids else -10

    # 9. Preferred room from the teaching assignment (SOFT, §10)
    if assignment is not None and assignment.preferred_room_id:
        score += 12 if room_id == assignment.preferred_room_id else -5

    # 10. Mild morning preference by default (§20)
    if mid_order and period_order <= mid_order:
        score += 3

    # 11. Preferred fixed-slot lock (strong soft — § preferred level)
    if (section_id, subject_id) in ctx.preferred_slots and (day_id, period_id) in ctx.preferred_slots[(section_id, subject_id)]:
        score += 400

    return score


def _mid_order(periods: list[Period]) -> int:
    orders = sorted(p.order for p in periods if not p.is_break)
    if not orders:
        return 0
    return orders[len(orders) // 2]


def _best_placement(
    db: Session,
    *,
    section: Section,
    school_class: SchoolClass,
    day,
    period,
    subjects: list,
    remaining: dict[int, int],
    assignments_cache: dict[int, list],
    academic_year_id: int,
    school_id: int,
    ctx: SchedulingContext,
    allow_subject_over_max: bool,
) -> tuple | None:
    """Find the best (subject, teacher, room, assignment) for one slot.

    Two-phase strategy (§17/§18):
    - allow_subject_over_max=False → only place if the subject is still under
      subject_max_per_day today (spread across the week; free slots stay free).
    - allow_subject_over_max=True  → backfill pass that may repeat a subject
      on the same day, with a heavy soft penalty.
    """
    subject_ids = [sid for sid, count in remaining.items() if count > 0]
    if not subject_ids:
        return None
    subject_ids.sort(key=lambda sid: -remaining[sid])

    best_score = -999999
    best_placement = None

    for subject_id in subject_ids:
        max_subj = _as_int(_get_constraint_value(ctx.constraints, "subject_max_per_day", default=1), 1)
        subj_daily = ctx.subject_daily.get(section.id, {}).get(day.id, {}).get(subject_id, 0)
        if subj_daily >= max_subj and not allow_subject_over_max:
            continue

        subject = next((s for s in subjects if s.id == subject_id), None)
        if subject is None:
            continue

        matching = _matching_assignments(assignments_cache.get(subject_id, []), school_class.id, section.id)
        if not matching:
            continue

        for a in matching:
            teacher_id = a.teacher_id
            teacher = db.get(Teacher, teacher_id)
            if teacher is None:
                continue

            required_type = _required_type(a, subject.requires_lab)
            room_candidates = _room_pool(ctx, required_type)
            if not room_candidates:
                continue

            # Soft preference: section's assigned room first for non-lab,
            # then assignment preferred room — lab subjects still force lab pool.
            preferred_room_ids: list[int] = []
            if not required_type and section.room_id:
                preferred_room_ids.append(section.room_id)
            if a.preferred_room_id:
                preferred_room_ids.append(a.preferred_room_id)
            if preferred_room_ids:
                preferred_rank = {rid: i for i, rid in enumerate(dict.fromkeys(preferred_room_ids))}
                room_candidates = sorted(
                    room_candidates,
                    key=lambda r: preferred_rank.get(r.id, len(preferred_rank)),
                )

            for room in room_candidates:
                if not capacity_ok(room, ctx.strength):
                    continue
                if required_type and not room_type_ok(room, required_type):
                    continue
                if not _check_hard_constraints(
                    db, teacher_id, section.id, room.id, day.id, period.id, period.order,
                    academic_year_id, school_id, ctx, room,
                ):
                    continue

                score = _score_soft_constraints(
                    section.id, room.id, subject_id, day.id, period, teacher_id, ctx, a,
                    over_max_subject=subj_daily >= max_subj,
                )
                # Soft preference: section home room, then subject-matched lab rooms
                if section.room_id and room.id == section.room_id:
                    score += 5
                # Soft preference: subject-matched lab rooms (§6/§10)
                # e.g. Chemistry → Chemistry Lab, Computer Science → Computer Lab
                subject_key = (subject.name or "").lower().split()
                room_name = (room.room_name or "").lower()
                if any(len(tok) > 3 and tok in room_name for tok in subject_key):
                    score += 10
                if score > best_score:
                    best_score = score
                    best_placement = (subject_id, teacher_id, room.id, a)

    return best_placement


def _commit_placement(
    db: Session,
    *,
    section: Section,
    school_class: SchoolClass,
    day,
    period,
    placement: tuple,
    academic_year_id: int,
    school_id: int,
    ctx: SchedulingContext,
    remaining: dict[int, int],
) -> TimetableEntry:
    subject_id, teacher_id, room_id, _assignment = placement
    entry = TimetableEntry(
        academic_year_id=academic_year_id,
        class_id=school_class.id,
        section_id=section.id,
        day_id=day.id,
        period_id=period.id,
        subject_id=subject_id,
        teacher_id=teacher_id,
        room_id=room_id,
        version_id=ctx.version_id,
        school_id=school_id,
    )
    db.add(entry)

    # Update occupancy sets (autoflush is off — busy checks are set-based)
    ctx.busy_sections.add((section.id, day.id, period.id))
    ctx.busy_teachers.add((teacher_id, day.id, period.id))
    ctx.busy_rooms.add((room_id, day.id, period.id))

    remaining[subject_id] -= 1

    # Update context (store period ORDER for correct consecutive runs across breaks)
    ctx.teacher_load[teacher_id] = ctx.teacher_load.get(teacher_id, 0) + 1
    ctx.teacher_daily.setdefault(teacher_id, {})[day.id] = ctx.teacher_daily.get(teacher_id, {}).get(day.id, 0) + 1
    ctx.teacher_consecutive.setdefault(teacher_id, {}).setdefault(day.id, []).append(period.order)
    ctx.subject_daily.setdefault(section.id, {}).setdefault(day.id, {})[subject_id] = (
        ctx.subject_daily.get(section.id, {}).get(day.id, {}).get(subject_id, 0) + 1
    )
    ctx.section_daily[day.id] = ctx.section_daily.get(day.id, 0) + 1
    return entry


def generate_section_timetable(
    db: Session,
    section: Section,
    academic_year_id: int,
    school_id: int,
    version_id: int | None = None,
) -> tuple[int, int, list[str], int]:
    """Constraint-based timetable generator.

    Writes entries into `version_id` (creating an isolated snapshot — earlier
    versions are never destroyed).

    Fixed locks are validated then pre-placed first; flexible demand is
    scheduled around them. Preferred locks get a strong soft score bonus.

    Returns (placed, requested, unplaced_subject_names, deleted_entries).
    Raises ValueError if fixed-lock conflicts block generation.
    """
    conflict_errors = validate_fixed_conflicts(
        db, school_id, academic_year_id=academic_year_id, section_ids=[section.id]
    )
    # Also surface cross-section fixed conflicts for this academic year when
    # generating a single section (other sections' locks still reserve teachers).
    if not conflict_errors:
        conflict_errors = validate_fixed_conflicts(db, school_id, academic_year_id=academic_year_id)
    if conflict_errors:
        raise ValueError("; ".join(conflict_errors))

    deleted = delete_section_entries(db, section.id, academic_year_id, version_id)

    days = (
        db.query(SchoolDay)
        .filter(SchoolDay.school_id == school_id, SchoolDay.is_working.is_(True))
        .order_by(SchoolDay.order)
        .all()
    )
    periods = (
        db.query(Period)
        .filter(Period.school_id == school_id, Period.is_break.is_(False))
        .order_by(Period.order, Period.start_time)
        .all()
    )
    school_class = db.query(SchoolClass).filter(SchoolClass.id == section.class_id).first()
    if school_class is None or not days or not periods:
        return 0, 0, [], deleted

    constraints = _load_constraints(db, school_id)

    all_rooms = (
        db.query(Room)
        .filter(Room.school_id == school_id, Room.is_active.is_(True))
        .order_by(Room.room_name)
        .all()
    )
    class_rooms = [r for r in all_rooms if r.room_type == "class"]
    lab_rooms = [r for r in all_rooms if _room_type_compatible(r, "lab")]
    if not class_rooms:
        class_rooms = all_rooms

    ctx = SchedulingContext(
        days=days,
        periods=periods,
        class_rooms=class_rooms,
        lab_rooms=lab_rooms,
        all_rooms=all_rooms,
        constraints=constraints,
        strength=section_strength(db, section),
        version_id=version_id,
    )
    (
        ctx.busy_sections,
        ctx.busy_teachers,
        ctx.busy_rooms,
        ctx.unavail_sections,
        ctx.unavail_teachers,
        ctx.unavail_rooms,
    ) = _load_busy_and_unavailable(
        db, academic_year_id=academic_year_id, school_id=school_id, version_id=version_id
    )
    # Reserve OTHER sections' fixed locks so flexible scheduling for this
    # section cannot steal a teacher/room/slot that a later section will lock.
    for other in list_slots(db, school_id, academic_year_id=academic_year_id, status="fixed"):
        if other.section_id == section.id:
            continue
        ctx.busy_sections.add((other.section_id, other.day_id, other.period_id))
        ctx.busy_teachers.add((other.teacher_id, other.day_id, other.period_id))
        if other.room_id is not None:
            ctx.busy_rooms.add((other.room_id, other.day_id, other.period_id))
    # Seed teacher workload stats from entries already in this version (other
    # sections) so the soft max-week/day penalties balance load across sections.
    period_order_by_id = {p.id: p.order for p in periods}
    for teacher_id, day_id, period_id in ctx.busy_teachers:
        ctx.teacher_load[teacher_id] = ctx.teacher_load.get(teacher_id, 0) + 1
        day_map = ctx.teacher_daily.setdefault(teacher_id, {})
        day_map[day_id] = day_map.get(day_id, 0) + 1
        ctx.teacher_consecutive.setdefault(teacher_id, {}).setdefault(day_id, []).append(
            period_order_by_id.get(period_id, 0)
        )

    # Build assignments cache per subject
    assignments_cache: dict[int, list] = {}
    for s in school_class.subjects:
        assignments_cache[s.id] = _assignments_for_subject(db, s.id, school_id)

    # Demand: section curriculum periods/week > assignment ppw > subject default
    remaining: dict[int, int] = {}
    subjects: list = []
    section_ppw: dict[int, int] = {}
    from app.models.section_subject import SectionSubject as _SectionSubject

    for ss in (
        db.query(_SectionSubject)
        .filter(
            _SectionSubject.section_id == section.id,
            _SectionSubject.school_id == school_id,
        )
        .all()
    ):
        if ss.periods_per_week is not None:
            section_ppw[ss.subject_id] = ss.periods_per_week

    for s in school_class.subjects:
        if s.id in section_ppw:
            demand = section_ppw[s.id]
        else:
            matching = _matching_assignments(assignments_cache[s.id], school_class.id, section.id)
            ppw = next((a.periods_per_week for a in matching if a.periods_per_week is not None), None)
            demand = ppw if ppw is not None else (s.weekly_periods or 0)
        if demand > 0:
            subjects.append(s)
            remaining[s.id] = demand
    if not subjects:
        return 0, 0, [], deleted
    total_per_week = sum(remaining.values())

    subject_ids_set = {s.id for s in subjects}
    day_ids = {d.id for d in days}
    period_ids = {p.id for p in periods}
    fixed_errors: list[str] = []
    for slot in list_slots(db, school_id, academic_year_id=academic_year_id, section_id=section.id):
        if slot.day_id not in day_ids or slot.period_id not in period_ids:
            if slot.status == "fixed":
                fixed_errors.append(
                    f"Fixed lock for section {section.id} subject {slot.subject_id} "
                    f"uses a non-working day or break period"
                )
            continue
        if slot.subject_id not in subject_ids_set:
            if slot.status == "fixed":
                fixed_errors.append(
                    f"Fixed lock subject {slot.subject_id} is not in section {section.id} curriculum"
                )
            continue
        if slot.status == "preferred":
            ctx.preferred_slots.setdefault((section.id, slot.subject_id), set()).add(
                (slot.day_id, slot.period_id)
            )
            continue
        # status == fixed
        key = (slot.day_id, slot.period_id)
        if key in ctx.fixed_by_slot:
            fixed_errors.append(
                f"Two fixed locks compete for section {section.id} at day {slot.day_id} period {slot.period_id}"
            )
            continue
        if (section.id, slot.day_id, slot.period_id) in ctx.unavail_sections:
            fixed_errors.append(
                f"Fixed lock for subject {slot.subject_id} falls on unavailable section slot"
            )
            continue
        if (slot.teacher_id, slot.day_id, slot.period_id) in ctx.busy_teachers:
            fixed_errors.append(
                f"Teacher {slot.teacher_id} already busy at fixed lock day {slot.day_id} period {slot.period_id}"
            )
            continue
        if (slot.teacher_id, slot.day_id, slot.period_id) in ctx.unavail_teachers:
            fixed_errors.append(
                f"Teacher {slot.teacher_id} unavailable at fixed lock day {slot.day_id} period {slot.period_id}"
            )
            continue
        room_id = slot.room_id
        if room_id is None:
            # Auto-room: pick any free compatible room for this cell
            required_type = None
            matching = _matching_assignments(
                assignments_cache.get(slot.subject_id, []), school_class.id, section.id
            )
            subject_obj = next((s for s in subjects if s.id == slot.subject_id), None)
            if matching:
                required_type = _required_type(matching[0], bool(subject_obj and subject_obj.requires_lab))
            pool = _room_pool(ctx, required_type)
            free = next(
                (
                    r.id
                    for r in pool
                    if (r.id, slot.day_id, slot.period_id) not in ctx.busy_rooms
                    and (r.id, slot.day_id, slot.period_id) not in ctx.unavail_rooms
                    and capacity_ok(r, ctx.strength)
                ),
                None,
            )
            if free is None:
                fixed_errors.append(
                    f"No free room for fixed lock subject {slot.subject_id} "
                    f"day {slot.day_id} period {slot.period_id}"
                )
                continue
            room_id = free
        elif (room_id, slot.day_id, slot.period_id) in ctx.busy_rooms or (
            room_id, slot.day_id, slot.period_id
        ) in ctx.unavail_rooms:
            fixed_errors.append(
                f"Room {room_id} unavailable at fixed lock day {slot.day_id} period {slot.period_id}"
            )
            continue
        ctx.fixed_by_slot[key] = (slot, room_id)
        ctx.locked_cells.add((section.id, slot.day_id, slot.period_id))

    if fixed_errors:
        raise ValueError("; ".join(fixed_errors))

    placed = 0
    entries_created: list[TimetableEntry] = []

    # Phase 0: pre-place fixed locks before flexible scheduling
    for (day_id, period_id), (slot, room_id) in sorted(ctx.fixed_by_slot.items()):
        period = next(p for p in periods if p.id == period_id)
        teacher_id = slot.teacher_id
        entry = TimetableEntry(
            academic_year_id=academic_year_id,
            class_id=school_class.id,
            section_id=section.id,
            day_id=day_id,
            period_id=period_id,
            subject_id=slot.subject_id,
            teacher_id=teacher_id,
            room_id=room_id,
            version_id=version_id,
            school_id=school_id,
            is_fixed=True,
        )
        db.add(entry)
        entries_created.append(entry)
        ctx.busy_sections.add((section.id, day_id, period_id))
        ctx.busy_teachers.add((teacher_id, day_id, period_id))
        ctx.busy_rooms.add((room_id, day_id, period_id))
        if remaining.get(slot.subject_id, 0) > 0:
            remaining[slot.subject_id] -= 1
        ctx.teacher_load[teacher_id] = ctx.teacher_load.get(teacher_id, 0) + 1
        ctx.teacher_daily.setdefault(teacher_id, {})[day_id] = (
            ctx.teacher_daily.get(teacher_id, {}).get(day_id, 0) + 1
        )
        ctx.teacher_consecutive.setdefault(teacher_id, {}).setdefault(day_id, []).append(period.order)
        ctx.subject_daily.setdefault(section.id, {}).setdefault(day_id, {})[slot.subject_id] = (
            ctx.subject_daily.get(section.id, {}).get(day_id, {}).get(slot.subject_id, 0) + 1
        )
        ctx.section_daily[day_id] = ctx.section_daily.get(day_id, 0) + 1
        placed += 1

    for day in days:
        ctx.subject_daily.setdefault(section.id, {}).setdefault(day.id, {})

        for period in periods:
            # HARD: section unavailable → leave slot free
            if (section.id, day.id, period.id) in ctx.unavail_sections:
                continue

            if all(count <= 0 for count in remaining.values()):
                break

            # Phase 1: spread — respect subject_max_per_day; leave the slot
            # free (§17) rather than stacking the same subject on one day.
            placement = _best_placement(
                db,
                section=section,
                school_class=school_class,
                day=day,
                period=period,
                subjects=subjects,
                remaining=remaining,
                assignments_cache=assignments_cache,
                academic_year_id=academic_year_id,
                school_id=school_id,
                ctx=ctx,
                allow_subject_over_max=False,
            )
            if placement is None:
                continue

            entries_created.append(_commit_placement(
                db,
                section=section,
                school_class=school_class,
                day=day,
                period=period,
                placement=placement,
                academic_year_id=academic_year_id,
                school_id=school_id,
                ctx=ctx,
                remaining=remaining,
            ))
            placed += 1

    # Phase 2: backfill anything still unplaced, allowing same-day repeats
    # with a heavy soft penalty so constraints never cause under-placement.
    if any(count > 0 for count in remaining.values()):
        for day in days:
            if all(count <= 0 for count in remaining.values()):
                break
            ctx.subject_daily.setdefault(section.id, {}).setdefault(day.id, {})
            for period in periods:
                if all(count <= 0 for count in remaining.values()):
                    break
                if (section.id, day.id, period.id) in ctx.unavail_sections:
                    continue
                placement = _best_placement(
                    db,
                    section=section,
                    school_class=school_class,
                    day=day,
                    period=period,
                    subjects=subjects,
                    remaining=remaining,
                    assignments_cache=assignments_cache,
                    academic_year_id=academic_year_id,
                    school_id=school_id,
                    ctx=ctx,
                    allow_subject_over_max=True,
                )
                if placement is None:
                    continue
                entries_created.append(_commit_placement(
                    db,
                    section=section,
                    school_class=school_class,
                    day=day,
                    period=period,
                    placement=placement,
                    academic_year_id=academic_year_id,
                    school_id=school_id,
                    ctx=ctx,
                    remaining=remaining,
                ))
                placed += 1

    db.commit()
    for entry in entries_created:
        db.refresh(entry)

    unplaced = [s.name for s in subjects if remaining.get(s.id, 0) > 0]
    return placed, total_per_week, unplaced, deleted
