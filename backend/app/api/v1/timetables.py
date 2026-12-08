from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, require_permission
from app.crud.fixed_timetable_slot import create_slot, delete_slot, get_slot, list_slots
from app.crud.fixed_timetable_slot import to_response as fixed_slot_response
from app.crud.fixed_timetable_slot import update_slot, validate_fixed_conflicts
from app.crud.section import get_section
from app.crud.timetable import create_entry, delete_entry, delete_section_entries, get_entries, get_entry, update_entry
from app.crud.timetable_advanced import ensure_working_version, get_latest_version, resolve_version_id
from app.models.student import Student
from app.models.timetable_entry import TimetableEntry
from app.models.user import User
from app.schemas.timetable import (
    ConflictCheckRequest,
    FixedTimetableSlotCreate,
    FixedTimetableSlotResponse,
    FixedTimetableSlotUpdate,
    FreeRoomReport,
    FreeTeacherReport,
    PreflightIssue,
    PreflightRequest,
    PreflightResult,
    SwapRequest,
    SwapResult,
    TimetableEntryCreate,
    TimetableEntryResponse,
    TimetableEntryUpdate,
    TimetableGenerateRequest,
    TimetableGenerateResult,
    TimetableValidateRequest,
    TimetableValidateResult,
)
from app.services.timetable_generator import generate_section_timetable
from app.services.timetable_validator import (
    CONFLICT_DETAILS,
    free_rooms_at,
    free_teachers_at,
    validate_slot,
    validate_timetable,
)

router = APIRouter(prefix="/timetable", tags=["Timetable"])


def _to_response(entry: TimetableEntry) -> TimetableEntryResponse:
    resp = TimetableEntryResponse.model_validate(entry)
    resp.day_name = entry.day.day_name if entry.day else None
    resp.period_name = entry.period.name if entry.period else None
    resp.period_start = entry.period.start_time if entry.period else None
    resp.period_end = entry.period.end_time if entry.period else None
    resp.is_break = entry.period.is_break if entry.period else None
    resp.subject_name = entry.subject.name if entry.subject else None
    resp.subject_code = entry.subject.code if entry.subject else None
    resp.teacher_name = f"{entry.teacher.first_name} {entry.teacher.last_name}" if entry.teacher else None
    resp.room_name = entry.room.room_name if entry.room else None
    resp.class_name = entry.school_class.name if entry.school_class else None
    resp.section_name = entry.section.name if entry.section else None
    return resp


def _entry_academic_year(db: Session, section_id: int, explicit: int | None = None) -> int | None:
    if explicit is not None:
        return explicit
    section = get_section(db, section_id)
    if section and section.school_class:
        return section.school_class.academic_year_id
    return None


def _raise_conflicts(conflicts: list[str]) -> None:
    if conflicts:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="; ".join(CONFLICT_DETAILS.get(c, c) for c in conflicts),
        )


def _resolve_version_or_404(db: Session, version_id: int, school_id: int):
    from app.models.timetable_version import TimetableVersion

    version = (
        db.query(TimetableVersion)
        .filter(TimetableVersion.id == version_id, TimetableVersion.school_id == school_id)
        .first()
    )
    if not version:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Timetable version not found")
    return version


def _assert_unlocked_for_move(entry: TimetableEntry, data: TimetableEntryUpdate) -> None:
    """Locked entries require an explicit Unlock before day/period can change."""
    if not entry.is_fixed:
        return
    moves_slot = (data.day_id is not None and data.day_id != entry.day_id) or (
        data.period_id is not None and data.period_id != entry.period_id
    )
    if moves_slot:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Entry is locked (fixed). Unlock it before moving to another slot.",
        )


# --- Fixed / preferred period locks ---


@router.get("/fixed-slots", response_model=list[FixedTimetableSlotResponse])
def list_fixed_slots(
    academic_year_id: int | None = Query(default=None),
    section_id: int | None = Query(default=None),
    teacher_id: int | None = Query(default=None),
    status: str | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_timetable")),
):
    rows = list_slots(
        db,
        current_user.school_id,
        academic_year_id=academic_year_id,
        section_id=section_id,
        teacher_id=teacher_id,
        status=status,
    )
    return [FixedTimetableSlotResponse(**fixed_slot_response(r)) for r in rows]


@router.post("/fixed-slots", response_model=FixedTimetableSlotResponse, status_code=status.HTTP_201_CREATED)
def create_fixed_slot(
    data: FixedTimetableSlotCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_timetable")),
):
    if data.status not in ("fixed", "preferred"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="status must be fixed or preferred")
    conflicts = validate_fixed_conflicts(
        db, current_user.school_id, academic_year_id=data.academic_year_id, exclude_slot_id=None
    )
    # Temporarily reject if this exact section+day+period already locked
    existing = [
        s
        for s in list_slots(db, current_user.school_id, academic_year_id=data.academic_year_id)
        if s.section_id == data.section_id and s.day_id == data.day_id and s.period_id == data.period_id
    ]
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Section already has a fixed/preferred lock at this day and period",
        )
    # Check proposed slot against other fixed locks
    other_fixed = [
        s for s in list_slots(db, current_user.school_id, academic_year_id=data.academic_year_id, status="fixed")
    ]
    if data.status == "fixed":
        for s in other_fixed:
            if s.day_id != data.day_id or s.period_id != data.period_id:
                continue
            if s.teacher_id == data.teacher_id:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Teacher already has a fixed lock at this day and period",
                )
            if s.section_id == data.section_id:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Section already has a fixed lock at this day and period",
                )
            if data.room_id is not None and s.room_id == data.room_id:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Room already has a fixed lock at this day and period",
                )
    if conflicts:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="; ".join(conflicts))
    row = create_slot(db, data, school_id=current_user.school_id)
    return FixedTimetableSlotResponse(**fixed_slot_response(row))


@router.patch("/fixed-slots/{slot_id}", response_model=FixedTimetableSlotResponse)
def update_fixed_slot(
    slot_id: int,
    data: FixedTimetableSlotUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_timetable")),
):
    row = get_slot(db, slot_id)
    if not row or row.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Fixed slot not found")
    if data.status is not None and data.status not in ("fixed", "preferred"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="status must be fixed or preferred")
    updated = update_slot(db, row, data)
    conflicts = validate_fixed_conflicts(
        db, current_user.school_id, academic_year_id=updated.academic_year_id, exclude_slot_id=updated.id
    )
    if conflicts:
        # roll back is hard after commit; surface conflict and keep row
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="; ".join(conflicts))
    return FixedTimetableSlotResponse(**fixed_slot_response(updated))


@router.delete("/fixed-slots/{slot_id}", response_model=FixedTimetableSlotResponse)
def delete_fixed_slot(
    slot_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_timetable")),
):
    row = get_slot(db, slot_id)
    if not row or row.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Fixed slot not found")
    resp = FixedTimetableSlotResponse(**fixed_slot_response(row))
    delete_slot(db, row)
    return resp


@router.post("/{entry_id}/unlock", response_model=TimetableEntryResponse)
def unlock_entry(
    entry_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_timetable")),
):
    """Explicit Unlock: clear is_fixed so the entry can be moved/edited."""
    entry = get_entry(db, entry_id)
    if not entry or entry.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Timetable entry not found")
    entry.is_fixed = False
    db.commit()
    db.refresh(entry)
    return _to_response(entry)


@router.get("/", response_model=list[TimetableEntryResponse])
def list_timetable_entries(
    academic_year_id: int | None = Query(default=None),
    class_id: int | None = Query(default=None),
    section_id: int | None = Query(default=None),
    teacher_id: int | None = Query(default=None),
    room_id: int | None = Query(default=None),
    day_id: int | None = Query(default=None),
    version_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_timetable")),
):
    resolved_version = version_id
    if resolved_version is None and academic_year_id is not None:
        resolved_version = resolve_version_id(
            db, academic_year_id, current_user.school_id, None, prefer_published=False
        )
    entries = get_entries(
        db,
        school_id=current_user.school_id,
        academic_year_id=academic_year_id,
        class_id=class_id,
        section_id=section_id,
        teacher_id=teacher_id,
        room_id=room_id,
        day_id=day_id,
        version_id=resolved_version,
    )
    return [_to_response(e) for e in entries]


@router.post("/check-conflicts", response_model=dict)
def conflict_check(
    data: ConflictCheckRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_timetable")),
):
    academic_year_id = _entry_academic_year(db, data.section_id, data.academic_year_id)
    version_id = data.version_id
    if version_id is None and academic_year_id is not None:
        version_id = resolve_version_id(db, academic_year_id, current_user.school_id, None, prefer_published=False)
    conflicts = validate_slot(
        db,
        school_id=current_user.school_id,
        academic_year_id=academic_year_id or 0,
        section_id=data.section_id,
        day_id=data.day_id,
        period_id=data.period_id,
        teacher_id=data.teacher_id,
        room_id=data.room_id,
        version_id=version_id,
        exclude_entry_id=data.exclude_entry_id,
    )
    return {"conflicts": conflicts, "details": [CONFLICT_DETAILS.get(c, c) for c in conflicts]}


@router.post("/", response_model=TimetableEntryResponse, status_code=status.HTTP_201_CREATED)
def create_new_entry(
    data: TimetableEntryCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_timetable")),
):
    section = get_section(db, data.section_id)
    if not section or section.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Section not found")
    academic_year_id = data.academic_year_id or section.school_class.academic_year_id

    # Manual edits land in the working (latest draft) version unless specified
    if data.version_id is not None:
        _resolve_version_or_404(db, data.version_id, current_user.school_id)
        version_id = data.version_id
    else:
        version = ensure_working_version(db, academic_year_id, current_user.school_id, label="Working draft")
        version_id = version.id
        data.version_id = version_id

    conflicts = validate_slot(
        db,
        school_id=current_user.school_id,
        academic_year_id=academic_year_id,
        section_id=data.section_id,
        day_id=data.day_id,
        period_id=data.period_id,
        teacher_id=data.teacher_id,
        room_id=data.room_id,
        version_id=version_id,
        subject_id=data.subject_id,
    )
    _raise_conflicts(conflicts)
    entry = create_entry(db, data, school_id=current_user.school_id)
    return _to_response(get_entry(db, entry.id))


@router.post("/generate", response_model=TimetableGenerateResult)
def generate_timetable(
    data: TimetableGenerateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("generate_timetable")),
):
    from app.crud.school_class import get_school_class
    from app.crud.timetable_advanced import create_version as crud_create_version
    from app.schemas.timetable import TimetableVersionCreate

    school_class = None
    section = None
    if data.section_id is not None:
        section = get_section(db, data.section_id)
        if not section or section.school_id != current_user.school_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Section not found")
        academic_year_id = data.academic_year_id or section.school_class.academic_year_id
    elif data.class_id is not None:
        school_class = get_school_class(db, data.class_id)
        if not school_class or school_class.school_id != current_user.school_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Class not found")
        academic_year_id = data.academic_year_id or school_class.academic_year_id
    elif data.academic_year_id is not None:
        academic_year_id = data.academic_year_id
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Provide section_id, class_id, or academic_year_id",
        )

    # Target version: explicit > existing working draft > new draft.
    # Previous versions are never destroyed (§28).
    if data.version_id is not None:
        version = _resolve_version_or_404(db, data.version_id, current_user.school_id)
    else:
        from app.crud.timetable_advanced import get_latest_version as _latest

        latest = _latest(db, academic_year_id, current_user.school_id)
        if latest is not None and latest.status == "draft":
            version = latest
        else:
            version = crud_create_version(
                db, TimetableVersionCreate(label="Auto-generated"), academic_year_id, current_user.school_id
            )

    if data.section_id is not None:
        try:
            placed, requested, unplaced, deleted = generate_section_timetable(
                db, section, academic_year_id, current_user.school_id, version.id
            )
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
        return TimetableGenerateResult(
            section_id=section.id,
            requested=requested,
            placed=placed,
            skipped=requested - placed,
            unplaced_subjects=unplaced,
            existing_deleted=deleted,
            version_id=version.id,
        )

    # Multi-section scopes: clear every target section first so fixed locks
    # are not blocked by stale entries from sections that will be regenerated.
    if school_class is not None:
        target_sections = list(school_class.sections)
    else:
        from app.models.school_class import SchoolClass as _SchoolClass
        from app.models.section import Section as _Section

        target_sections = (
            db.query(_Section)
            .join(_SchoolClass, _Section.class_id == _SchoolClass.id)
            .filter(
                _SchoolClass.school_id == current_user.school_id,
                _SchoolClass.academic_year_id == academic_year_id,
            )
            .all()
        )
        if not target_sections:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No sections found")

    for sec in target_sections:
        delete_section_entries(db, sec.id, academic_year_id, version.id)

    if school_class is not None:
        total_placed = 0
        total_requested = 0
        total_deleted = 0
        unplaced_all: list[str] = []
        class_sections = sorted(
            school_class.sections,
            key=lambda s: -sum(sub.weekly_periods or 0 for sub in school_class.subjects),
        )
        for class_section in class_sections:
            try:
                placed, requested, unplaced, deleted = generate_section_timetable(
                    db, class_section, academic_year_id, current_user.school_id, version.id
                )
            except ValueError as exc:
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
            total_placed += placed
            total_requested += requested
            total_deleted += deleted
            unplaced_all.extend(unplaced)
        return TimetableGenerateResult(
            requested=total_requested,
            placed=total_placed,
            skipped=total_requested - total_placed,
            unplaced_subjects=sorted(set(unplaced_all)),
            existing_deleted=total_deleted,
            version_id=version.id,
        )

    # Whole-year generation (academic_year_id only): process the tightest
    # sections first — dense schedules pack more reliably into a shared grid.
    total_placed = 0
    total_requested = 0
    total_deleted = 0
    unplaced_all: list[str] = []
    for sec in sorted(target_sections, key=lambda s: -sum(sub.weekly_periods or 0 for sub in s.school_class.subjects)):
        try:
            placed, requested, unplaced, deleted = generate_section_timetable(
                db, sec, academic_year_id, current_user.school_id, version.id
            )
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
        total_placed += placed
        total_requested += requested
        total_deleted += deleted
        unplaced_all.extend(unplaced)
    return TimetableGenerateResult(
        requested=total_requested,
        placed=total_placed,
        skipped=total_requested - total_placed,
        unplaced_subjects=sorted(set(unplaced_all)),
        existing_deleted=total_deleted,
        version_id=version.id,
    )


@router.post("/preflight", response_model=PreflightResult)
def preflight_check(
    data: PreflightRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("generate_timetable")),
):
    """Pre-generation setup validation: missing rooms/teachers/capacity."""
    from app.models.period import Period
    from app.models.room import Room as _Room
    from app.models.school_class import SchoolClass as _SchoolClass
    from app.models.school_day import SchoolDay as _SchoolDay
    from app.models.section import Section as _Section
    from app.models.section_subject import SectionSubject as _SectionSubject
    from app.models.teacher import Teacher as _Teacher
    from app.models.teacher_subject_assignment import TeacherSubjectAssignment as _TSA
    from app.services.timetable_validator import capacity_ok, section_strength

    school_id = current_user.school_id
    errors: list[PreflightIssue] = []
    warnings: list[PreflightIssue] = []

    query = (
        db.query(_Section)
        .join(_SchoolClass, _Section.class_id == _SchoolClass.id)
        .filter(_SchoolClass.school_id == school_id)
    )
    if data.academic_year_id is not None:
        query = query.filter(_SchoolClass.academic_year_id == data.academic_year_id)
    if data.class_id is not None:
        query = query.filter(_Section.class_id == data.class_id)
    if data.section_id is not None:
        query = query.filter(_Section.id == data.section_id)
    sections = query.all()

    if not sections:
        errors.append(
            PreflightIssue(
                severity="error",
                code="no_sections",
                message="No sections found for the selected scope",
            )
        )
        return PreflightResult(ready=False, errors=errors, warnings=warnings)

    working_days = [
        d for d in db.query(_SchoolDay).filter(_SchoolDay.school_id == school_id, _SchoolDay.is_working.is_(True)).all()
    ]
    periods = [p for p in db.query(Period).filter(Period.school_id == school_id, Period.is_break.is_(False)).all()]
    slots_per_section = len(working_days) * len(periods)

    if not working_days:
        errors.append(PreflightIssue(severity="error", code="no_days", message="No working school days defined"))
    if not periods:
        errors.append(
            PreflightIssue(severity="error", code="no_periods", message="No class periods defined (only breaks found?)")
        )
    if slots_per_section <= 0:
        errors.append(
            PreflightIssue(
                severity="error", code="no_slots", message="Zero schedulable slots — configure days and periods"
            )
        )

    class_ids = {s.class_id for s in sections}
    section_ids = {s.id for s in sections}

    section_subject_rows = (
        db.query(_SectionSubject)
        .filter(
            _SectionSubject.school_id == school_id,
            _SectionSubject.section_id.in_(section_ids) if section_ids else False,
        )
        .all()
        if section_ids
        else []
    )
    ss_by_section: dict[int, list] = {}
    for row in section_subject_rows:
        ss_by_section.setdefault(row.section_id, []).append(row)

    tsas = db.query(_TSA).filter(_TSA.school_id == school_id).all()
    teachers = {
        t.id: t
        for t in db.query(_Teacher)
        .filter(_Teacher.school_id == school_id, _Teacher.employment_status == "active")
        .all()
    }

    total_demand = 0
    for section in sections:
        label = section.name
        class_name = section.school_class.name if section.school_class else None
        full = f"{class_name}-{label}" if class_name else label

        if section.room_id is None:
            warnings.append(
                PreflightIssue(
                    severity="warning",
                    code="section_no_room",
                    message=f"{full} has no assigned room — scheduler will pick a free room",
                    section_name=label,
                    class_name=class_name,
                    detail_id=section.id,
                )
            )
        else:
            room = section.room
            if room is None or not room.is_active:
                errors.append(
                    PreflightIssue(
                        severity="error",
                        code="section_room_missing",
                        message=f"{full} assigned room is missing or inactive",
                        section_name=label,
                        class_name=class_name,
                        detail_id=section.id,
                    )
                )
            elif not capacity_ok(room, section_strength(db, section)):
                errors.append(
                    PreflightIssue(
                        severity="error",
                        code="section_room_capacity",
                        message=f"{full} room '{room.room_name}' capacity {room.capacity or 0} < section strength",
                        section_name=label,
                        class_name=class_name,
                        detail_id=section.id,
                    )
                )

        class_subjects = section.school_class.subjects if section.school_class else []
        if not class_subjects:
            errors.append(
                PreflightIssue(
                    severity="error",
                    code="class_no_subjects",
                    message=f"{full} class has no subjects mapped",
                    section_name=label,
                    class_name=class_name,
                    detail_id=section.id,
                )
            )
            continue

        ss_map = {r.subject_id: r for r in ss_by_section.get(section.id, [])}
        section_demand = 0
        for subject in class_subjects:
            ss = ss_map.get(subject.id)
            matching = [
                a
                for a in tsas
                if a.subject_id == subject.id
                and (
                    (a.section_id == section.id)
                    or (a.section_id is None and a.class_id == section.class_id)
                    or (a.section_id is None and a.class_id is None)
                )
            ]
            if ss is not None and ss.periods_per_week is not None:
                demand = ss.periods_per_week
            else:
                ppw = next((a.periods_per_week for a in matching if a.periods_per_week is not None), None)
                demand = ppw if ppw is not None else (subject.weekly_periods or 0)
            if demand <= 0:
                continue
            section_demand += demand

            if not matching:
                errors.append(
                    PreflightIssue(
                        severity="error",
                        code="missing_teacher",
                        message=f"{full}: no teacher assigned for {subject.name}",
                        section_name=label,
                        class_name=class_name,
                        subject_name=subject.name,
                        detail_id=subject.id,
                    )
                )
            elif not any((a.teacher_id in teachers) for a in matching):
                errors.append(
                    PreflightIssue(
                        severity="error",
                        code="teacher_inactive",
                        message=f"{full}: assigned teacher for {subject.name} is inactive or missing",
                        section_name=label,
                        class_name=class_name,
                        subject_name=subject.name,
                        detail_id=subject.id,
                    )
                )
            else:
                active_teacher_ids = [a.teacher_id for a in matching if a.teacher_id in teachers]
                for tid in active_teacher_ids:
                    weekly_load = db.query(_TSA).filter(_TSA.school_id == school_id, _TSA.teacher_id == tid).count()
                    if weekly_load > slots_per_section:
                        warnings.append(
                            PreflightIssue(
                                severity="warning",
                                code="teacher_overloaded",
                                message=f"Teacher {teachers[tid].first_name} {teachers[tid].last_name} has many subjects — may not fit {slots_per_section} slots",
                                section_name=label,
                                class_name=class_name,
                                subject_name=subject.name,
                                detail_id=tid,
                            )
                        )
                        break

            if subject.requires_lab:
                lab_count = db.query(_Room).filter(_Room.school_id == school_id, _Room.is_active.is_(True)).count()
                if lab_count == 0:
                    errors.append(
                        PreflightIssue(
                            severity="error",
                            code="no_lab_room",
                            message=f"{subject.name} requires a lab but no active labs exist",
                            section_name=label,
                            class_name=class_name,
                            subject_name=subject.name,
                            detail_id=subject.id,
                        )
                    )

        total_demand += section_demand
        if section_demand > slots_per_section:
            errors.append(
                PreflightIssue(
                    severity="error",
                    code="over_capacity",
                    message=f"{full} needs {section_demand} periods but only has {slots_per_section} slots",
                    section_name=label,
                    class_name=class_name,
                    detail_id=section.id,
                )
            )
        elif section_demand > slots_per_section * 0.9:
            warnings.append(
                PreflightIssue(
                    severity="warning",
                    code="near_capacity",
                    message=f"{full} demand {section_demand}/{slots_per_section} is tight",
                    section_name=label,
                    class_name=class_name,
                    detail_id=section.id,
                )
            )

    room_count = db.query(_Room).filter(_Room.school_id == school_id, _Room.is_active.is_(True)).count()
    if room_count == 0:
        errors.append(PreflightIssue(severity="error", code="no_rooms", message="No active rooms configured"))

    # Fixed / preferred lock conflicts (teacher / section / room double-booking)
    for msg in validate_fixed_conflicts(
        db,
        school_id,
        academic_year_id=data.academic_year_id,
        section_ids=list(section_ids) if section_ids else None,
    ):
        errors.append(
            PreflightIssue(
                severity="error",
                code="fixed_slot_conflict",
                message=msg,
            )
        )

    return PreflightResult(
        ready=not errors,
        sections=len(sections),
        slots_per_section=slots_per_section,
        demand=total_demand,
        capacity=len(sections) * slots_per_section,
        errors=errors,
        warnings=warnings,
    )


@router.post("/swap", response_model=SwapResult)
def swap_entries(
    data: SwapRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_timetable")),
):
    """Swap two timetable entries' slots (day/period) after validating both placements."""
    entry_a = get_entry(db, data.entry_a_id)
    entry_b = get_entry(db, data.entry_b_id)
    if not entry_a or entry_a.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Entry A not found")
    if not entry_b or entry_b.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Entry B not found")
    if entry_a.id == entry_b.id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot swap an entry with itself")
    if entry_a.is_fixed or entry_b.is_fixed:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Locked entry involved — unlock it before swapping",
        )
    if entry_a.version_id != entry_b.version_id:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Entries belong to different versions")

    conflicts: list[str] = []
    details: list[str] = []

    # After swap: A goes to B's slot, B goes to A's slot
    for label, entry, day_id, period_id, section_id, teacher_id, room_id, subject_id in (
        (
            "A",
            entry_a,
            entry_b.day_id,
            entry_b.period_id,
            entry_a.section_id,
            entry_a.teacher_id,
            entry_a.room_id,
            entry_a.subject_id,
        ),
        (
            "B",
            entry_b,
            entry_a.day_id,
            entry_a.period_id,
            entry_b.section_id,
            entry_b.teacher_id,
            entry_b.room_id,
            entry_b.subject_id,
        ),
    ):
        # Same slot for both (e.g. same day/period already) still needs full checks
        found = validate_slot(
            db,
            school_id=current_user.school_id,
            academic_year_id=entry.academic_year_id,
            section_id=section_id,
            day_id=day_id,
            period_id=period_id,
            teacher_id=teacher_id,
            room_id=room_id,
            version_id=entry.version_id,
            exclude_entry_id=entry.id,
            subject_id=subject_id,
        )
        # If A and B swap into each other's slots, the other entry occupying
        # the target slot is expected — exclude it when validating the swap.
        # Re-run excluding both entries' original occupancy by temporarily
        # filtering codes that only arise because the partner still sits there.
        if found:
            partner = entry_b if label == "A" else entry_a
            # Ignore conflicts that are purely the partner's presence in the
            # destination slot (they will move simultaneously).
            filtered = []
            for code in found:
                if (
                    code == "section"
                    and partner.section_id == section_id
                    and partner.day_id == day_id
                    and partner.period_id == period_id
                ):
                    continue
                if (
                    code == "teacher"
                    and partner.teacher_id == teacher_id
                    and partner.day_id == day_id
                    and partner.period_id == period_id
                ):
                    continue
                if (
                    code == "room"
                    and partner.room_id == room_id
                    and partner.day_id == day_id
                    and partner.period_id == period_id
                ):
                    continue
                filtered.append(code)
            found = filtered
        for c in found:
            msg = CONFLICT_DETAILS.get(c, c)
            if c not in conflicts:
                conflicts.append(c)
            details.append(f"Entry {label}: {msg}")

    if conflicts:
        return SwapResult(ok=False, conflicts=conflicts, details=details)

    a_day, a_period = entry_a.day_id, entry_a.period_id
    b_day, b_period = entry_b.day_id, entry_b.period_id

    # Stage both updates: null version_id temporarily so UNIQUE
    # (ay, version_id, ...) treats rows as distinct mid-swap, then restore.
    saved_va, saved_vb = entry_a.version_id, entry_b.version_id
    entry_a.version_id = None
    db.flush()
    entry_b.version_id = None
    db.flush()
    entry_a.day_id, entry_a.period_id = b_day, b_period
    db.flush()
    entry_b.day_id, entry_b.period_id = a_day, a_period
    entry_a.version_id = saved_va
    entry_b.version_id = saved_vb
    db.commit()
    db.refresh(entry_a)
    db.refresh(entry_b)

    return SwapResult(ok=True, entry_a=_to_response(entry_a), entry_b=_to_response(entry_b))


@router.post("/validate", response_model=TimetableValidateResult)
def validate_full_timetable(
    data: TimetableValidateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_timetable")),
):
    """GENERATE → VALIDATE → REVIEW: return all hard conflicts + soft warnings."""
    academic_year_id = data.academic_year_id
    if academic_year_id is None:
        from app.models.academic_year import AcademicYear

        year = (
            db.query(AcademicYear)
            .filter(AcademicYear.school_id == current_user.school_id, AcademicYear.is_current.is_(True))
            .first()
        )
        academic_year_id = year.id if year else 0
    version_id = resolve_version_id(
        db, academic_year_id, current_user.school_id, data.version_id, prefer_published=False
    )
    return validate_timetable(
        db,
        school_id=current_user.school_id,
        academic_year_id=academic_year_id,
        version_id=version_id,
    )


@router.get("/reports/free-rooms", response_model=list[FreeRoomReport])
def free_rooms_report(
    day_id: int = Query(...),
    period_id: int = Query(...),
    academic_year_id: int | None = Query(default=None),
    version_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_timetable")),
):
    resolved = version_id
    if resolved is None and academic_year_id is not None:
        resolved = resolve_version_id(db, academic_year_id, current_user.school_id, None, prefer_published=False)
    return free_rooms_at(
        db,
        school_id=current_user.school_id,
        academic_year_id=academic_year_id or 0,
        day_id=day_id,
        period_id=period_id,
        version_id=resolved,
    )


@router.get("/reports/free-teachers", response_model=list[FreeTeacherReport])
def free_teachers_report(
    day_id: int = Query(...),
    period_id: int = Query(...),
    academic_year_id: int | None = Query(default=None),
    version_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_timetable")),
):
    resolved = version_id
    if resolved is None and academic_year_id is not None:
        resolved = resolve_version_id(db, academic_year_id, current_user.school_id, None, prefer_published=False)
    return free_teachers_at(
        db,
        school_id=current_user.school_id,
        academic_year_id=academic_year_id or 0,
        day_id=day_id,
        period_id=period_id,
        version_id=resolved,
    )


@router.delete("/clear", response_model=dict)
def clear_section_timetable(
    section_id: int = Query(...),
    academic_year_id: int | None = Query(default=None),
    version_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("delete_timetable")),
):
    section = get_section(db, section_id)
    if not section or section.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Section not found")
    academic_year_id = academic_year_id or section.school_class.academic_year_id
    resolved = resolve_version_id(db, academic_year_id, current_user.school_id, version_id, prefer_published=False)
    deleted = delete_section_entries(db, section_id, academic_year_id, resolved)
    return {"deleted": deleted, "version_id": resolved}


@router.patch("/{entry_id}", response_model=TimetableEntryResponse)
def update_existing_entry(
    entry_id: int,
    data: TimetableEntryUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_timetable")),
):
    entry = get_entry(db, entry_id)
    if not entry or entry.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Timetable entry not found")

    _assert_unlocked_for_move(entry, data)
    conflicts = validate_slot(
        db,
        school_id=current_user.school_id,
        academic_year_id=entry.academic_year_id,
        section_id=entry.section_id,
        day_id=data.day_id if data.day_id is not None else entry.day_id,
        period_id=data.period_id if data.period_id is not None else entry.period_id,
        teacher_id=data.teacher_id if data.teacher_id is not None else entry.teacher_id,
        room_id=data.room_id if data.room_id is not None else entry.room_id,
        version_id=entry.version_id,
        exclude_entry_id=entry.id,
        subject_id=data.subject_id if data.subject_id is not None else entry.subject_id,
    )
    _raise_conflicts(conflicts)
    return _to_response(update_entry(db, entry, data))


@router.delete("/{entry_id}", response_model=TimetableEntryResponse)
def delete_existing_entry(
    entry_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("delete_timetable")),
):
    entry = get_entry(db, entry_id)
    if not entry or entry.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Timetable entry not found")
    if entry.is_fixed:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Entry is locked (fixed). Unlock it before deleting.",
        )
    delete_entry(db, entry)
    return _to_response(entry)


@router.get("/class/{class_id}", response_model=list[TimetableEntryResponse])
def class_timetable(
    class_id: int,
    section_id: int | None = Query(default=None),
    academic_year_id: int | None = Query(default=None),
    version_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_timetable")),
):
    resolved = version_id
    if resolved is None and academic_year_id is not None:
        resolved = resolve_version_id(db, academic_year_id, current_user.school_id, None, prefer_published=False)
    entries = get_entries(
        db,
        school_id=current_user.school_id,
        academic_year_id=academic_year_id,
        class_id=class_id,
        section_id=section_id,
        version_id=resolved,
    )
    return [_to_response(e) for e in entries]


@router.get("/teacher/{teacher_id}", response_model=list[TimetableEntryResponse])
def teacher_timetable(
    teacher_id: int,
    academic_year_id: int | None = Query(default=None),
    version_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    from app.models.teacher import Teacher

    teacher = db.query(Teacher).filter(Teacher.id == teacher_id).first()
    if not teacher or teacher.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Teacher not found")

    has_perm = current_user.is_superuser or current_user.has_permission("view_timetable")
    is_self = teacher.user_id == current_user.id
    if not (has_perm or is_self):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not allowed to view this timetable")

    # Teachers viewing their own schedule see the published version;
    # admins reviewing loads see the latest working version.
    prefer_published = is_self and not has_perm
    resolved = version_id
    if resolved is None and academic_year_id is not None:
        resolved = resolve_version_id(
            db, academic_year_id, current_user.school_id, None, prefer_published=prefer_published
        )
    entries = get_entries(
        db,
        school_id=current_user.school_id,
        academic_year_id=academic_year_id,
        teacher_id=teacher_id,
        version_id=resolved,
    )
    return [_to_response(e) for e in entries]


@router.get("/room/{room_id}", response_model=list[TimetableEntryResponse])
def room_timetable(
    room_id: int,
    academic_year_id: int | None = Query(default=None),
    version_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_timetable")),
):
    resolved = version_id
    if resolved is None and academic_year_id is not None:
        resolved = resolve_version_id(db, academic_year_id, current_user.school_id, None, prefer_published=False)
    entries = get_entries(
        db,
        school_id=current_user.school_id,
        academic_year_id=academic_year_id,
        room_id=room_id,
        version_id=resolved,
    )
    return [_to_response(e) for e in entries]


@router.get("/student/{student_id}", response_model=list[TimetableEntryResponse])
def student_timetable(
    student_id: int,
    academic_year_id: int | None = Query(default=None),
    version_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Students/parents only ever see the PUBLISHED timetable (§28).

    Access: admins (view_timetable), the student themself, or a linked parent.
    """
    student = db.query(Student).filter(Student.id == student_id).first()
    if not student or student.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Student not found")

    has_perm = current_user.is_superuser or current_user.has_permission("view_timetable")
    is_self = student.user_id == current_user.id
    is_parent = any(pa.user_id == current_user.id for pa in student.parents)
    if not is_parent:
        # Family login: one family id/password opens every child of the family.
        from app.services.leave import get_family_for_user

        family = get_family_for_user(db, current_user.id)
        is_parent = family is not None and student.family_id == family.id
    if not (has_perm or is_self or is_parent):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not allowed to view this timetable")

    if not student.section_id:
        return []
    resolved = version_id
    if resolved is None:
        if academic_year_id is None:
            section = get_section(db, student.section_id)
            academic_year_id = section.school_class.academic_year_id if section and section.school_class else None
        if academic_year_id is not None:
            resolved = resolve_version_id(db, academic_year_id, current_user.school_id, None, prefer_published=True)
        if resolved is None:
            resolved = get_latest_version(db, academic_year_id or 0, current_user.school_id)
            resolved = resolved.id if resolved else None
    entries = get_entries(
        db,
        school_id=current_user.school_id,
        academic_year_id=academic_year_id,
        section_id=student.section_id,
        version_id=resolved,
    )
    return [_to_response(e) for e in entries]
