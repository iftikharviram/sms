from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_permission
from app.crud.timetable_advanced import (
    bulk_create_availability,
    bulk_create_room_availability,
    bulk_create_section_availability,
    create_constraint,
    create_room_availability,
    create_section_availability,
    create_teacher_availability,
    create_version,
    delete_constraint,
    delete_room_availability,
    delete_section_availability,
    delete_teacher_availability,
    delete_version,
    get_constraints,
    get_room_availability,
    get_section_availability,
    get_teacher_availability,
    get_versions,
    publish_version,
)
from app.models.room import Room
from app.models.section import Section
from app.models.teacher import Teacher
from app.models.user import User
from app.schemas.timetable import (
    BulkAvailabilityCreate,
    BulkRoomAvailabilityCreate,
    BulkSectionAvailabilityCreate,
    RoomAvailabilityCreate,
    RoomAvailabilityResponse,
    SectionAvailabilityCreate,
    SectionAvailabilityResponse,
    TeacherAvailabilityCreate,
    TeacherAvailabilityResponse,
    TimetableConstraintCreate,
    TimetableConstraintResponse,
    TimetableConstraintUpdate,
    TimetableVersionCreate,
    TimetableVersionResponse,
)

router = APIRouter(prefix="/timetable", tags=["Timetable Advanced"])


def _avail_response(record, db: Session) -> TeacherAvailabilityResponse:
    resp = TeacherAvailabilityResponse.model_validate(record)
    teacher = db.get(Teacher, record.teacher_id)
    resp.teacher_name = f"{teacher.first_name} {teacher.last_name}" if teacher else None
    resp.day_name = record.day.day_name if record.day else None
    resp.period_name = record.period.name if record.period else None
    return resp


def _room_avail_response(record, db: Session) -> RoomAvailabilityResponse:
    resp = RoomAvailabilityResponse.model_validate(record)
    room = db.get(Room, record.room_id)
    resp.room_name = room.room_name if room else None
    resp.day_name = record.day.day_name if record.day else None
    resp.period_name = record.period.name if record.period else None
    return resp


def _section_avail_response(record, db: Session) -> SectionAvailabilityResponse:
    resp = SectionAvailabilityResponse.model_validate(record)
    section = db.get(Section, record.section_id)
    resp.section_name = section.name if section else None
    resp.day_name = record.day.day_name if record.day else None
    resp.period_name = record.period.name if record.period else None
    return resp


# --- Teacher Availability ---


@router.get("/availability", response_model=list[TeacherAvailabilityResponse])
def list_availability(
    teacher_id: int | None = Query(default=None),
    day_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_timetable")),
):
    records = get_teacher_availability(db, current_user.school_id, teacher_id, day_id)
    return [_avail_response(r, db) for r in records]


@router.post("/availability", response_model=TeacherAvailabilityResponse, status_code=status.HTTP_201_CREATED)
def create_availability(
    data: TeacherAvailabilityCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_timetable")),
):
    teacher = db.get(Teacher, data.teacher_id)
    if not teacher or teacher.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Teacher not found")
    record = create_teacher_availability(db, data, current_user.school_id)
    return _avail_response(record, db)


@router.post("/availability/bulk", response_model=dict)
def bulk_availability(
    data: BulkAvailabilityCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_timetable")),
):
    teacher = db.get(Teacher, data.teacher_id)
    if not teacher or teacher.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Teacher not found")
    count = bulk_create_availability(
        db, data.teacher_id, data.day_ids, data.period_ids, data.is_available, current_user.school_id
    )
    return {"created": count}


@router.delete("/availability/{availability_id}")
def remove_availability(
    availability_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("delete_timetable")),
):
    if not delete_teacher_availability(db, availability_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Record not found")
    return {"deleted": True}


# --- Room Availability (HARD: room unavailable) ---


@router.get("/room-availability", response_model=list[RoomAvailabilityResponse])
def list_room_availability(
    room_id: int | None = Query(default=None),
    day_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_timetable")),
):
    records = get_room_availability(db, current_user.school_id, room_id, day_id)
    return [_room_avail_response(r, db) for r in records]


@router.post("/room-availability", response_model=RoomAvailabilityResponse, status_code=status.HTTP_201_CREATED)
def create_room_avail(
    data: RoomAvailabilityCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_timetable")),
):
    room = db.get(Room, data.room_id)
    if not room or room.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Room not found")
    record = create_room_availability(db, data, current_user.school_id)
    return _room_avail_response(record, db)


@router.post("/room-availability/bulk", response_model=dict)
def bulk_room_avail(
    data: BulkRoomAvailabilityCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_timetable")),
):
    room = db.get(Room, data.room_id)
    if not room or room.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Room not found")
    count = bulk_create_room_availability(
        db, data.room_id, data.day_ids, data.period_ids, data.is_available, current_user.school_id
    )
    return {"created": count}


@router.delete("/room-availability/{availability_id}")
def remove_room_avail(
    availability_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("delete_timetable")),
):
    if not delete_room_availability(db, availability_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Record not found")
    return {"deleted": True}


# --- Section Availability (HARD: class unavailable) ---


@router.get("/section-availability", response_model=list[SectionAvailabilityResponse])
def list_section_availability(
    section_id: int | None = Query(default=None),
    day_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_timetable")),
):
    records = get_section_availability(db, current_user.school_id, section_id, day_id)
    return [_section_avail_response(r, db) for r in records]


@router.post("/section-availability", response_model=SectionAvailabilityResponse, status_code=status.HTTP_201_CREATED)
def create_section_avail(
    data: SectionAvailabilityCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_timetable")),
):
    section = db.get(Section, data.section_id)
    if not section or section.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Section not found")
    record = create_section_availability(db, data, current_user.school_id)
    return _section_avail_response(record, db)


@router.post("/section-availability/bulk", response_model=dict)
def bulk_section_avail(
    data: BulkSectionAvailabilityCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_timetable")),
):
    section = db.get(Section, data.section_id)
    if not section or section.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Section not found")
    count = bulk_create_section_availability(
        db, data.section_id, data.day_ids, data.period_ids, data.is_available, current_user.school_id
    )
    return {"created": count}


@router.delete("/section-availability/{availability_id}")
def remove_section_avail(
    availability_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("delete_timetable")),
):
    if not delete_section_availability(db, availability_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Record not found")
    return {"deleted": True}


# --- Timetable Constraints ---


@router.get("/constraints", response_model=list[TimetableConstraintResponse])
def list_constraints(
    constraint_type: str | None = Query(default=None),
    priority: str | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_timetable")),
):
    return get_constraints(db, current_user.school_id, constraint_type, priority)


@router.post("/constraints", response_model=TimetableConstraintResponse, status_code=status.HTTP_201_CREATED)
def create_new_constraint(
    data: TimetableConstraintCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_timetable")),
):
    return create_constraint(db, data, current_user.school_id)


@router.patch("/constraints/{constraint_id}", response_model=TimetableConstraintResponse)
def update_constraint_route(
    constraint_id: int,
    data: TimetableConstraintUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_timetable")),
):
    from app.models.timetable_constraint import TimetableConstraint

    constraint = (
        db.query(TimetableConstraint)
        .filter(
            TimetableConstraint.id == constraint_id,
            TimetableConstraint.school_id == current_user.school_id,
        )
        .first()
    )
    if not constraint:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Constraint not found")
    update_data = data.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(constraint, field, value)
    db.commit()
    db.refresh(constraint)
    return constraint


@router.delete("/constraints/{constraint_id}")
def delete_constraint_route(
    constraint_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("delete_timetable")),
):
    if not delete_constraint(db, constraint_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Constraint not found")
    return {"deleted": True}


# --- Timetable Versions ---


@router.get("/versions", response_model=list[TimetableVersionResponse])
def list_versions(
    academic_year_id: int = Query(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_timetable")),
):
    return get_versions(db, academic_year_id, current_user.school_id)


@router.post("/versions", response_model=TimetableVersionResponse, status_code=status.HTTP_201_CREATED)
def create_new_version(
    data: TimetableVersionCreate,
    academic_year_id: int = Query(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_timetable")),
):
    return create_version(db, data, academic_year_id, current_user.school_id)


@router.post("/versions/{version_id}/publish", response_model=TimetableVersionResponse)
def publish_timetable_version(
    version_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_timetable")),
):
    from app.models.timetable_version import TimetableVersion

    existing = (
        db.query(TimetableVersion)
        .filter(TimetableVersion.id == version_id, TimetableVersion.school_id == current_user.school_id)
        .first()
    )
    if not existing:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Version not found")

    # VALIDATE before publish: never publish a timetable with hard conflicts (§33)
    from app.services.timetable_validator import validate_timetable

    report = validate_timetable(
        db,
        school_id=current_user.school_id,
        academic_year_id=existing.academic_year_id,
        version_id=existing.id,
    )
    if not report.is_valid:
        details = "; ".join(f"[{c.code}] {c.message}" for c in report.conflicts[:10])
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot publish: {len(report.conflicts)} hard conflict(s) found. {details}",
        )

    version = publish_version(db, version_id, current_user.school_id)
    if not version:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Version not found")
    return version


@router.delete("/versions/{version_id}")
def delete_timetable_version(
    version_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("delete_timetable")),
):
    if not delete_version(db, version_id, current_user.school_id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot delete: version not found or is published"
        )
    return {"deleted": True}
