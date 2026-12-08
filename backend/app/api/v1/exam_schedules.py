"""Exam date sheets (the Examination Controller's schedule desk).

`exams` only stores a date RANGE; the date sheet says which subject is sat
on which day, at what time and where. Rows are drafted freely, then the
whole sheet for an exam is published in one action - only then can students
and parents read it.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_permission
from app.models.exam import Exam
from app.models.exam_schedule import ExamSchedule
from app.models.section import Section
from app.models.student import Student
from app.models.subject import Subject
from app.models.user import User
from app.schemas.exam_schedule import ExamScheduleCreate, ExamSchedulePublish, ExamScheduleResponse, ExamScheduleUpdate

router = APIRouter(prefix="/exam-schedules", tags=["Exam Schedules"])


def _exam(db: Session, exam_id: int, school_id: int) -> Exam:
    exam = db.get(Exam, exam_id)
    if not exam or exam.school_id != school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Exam not found")
    return exam


def _payload(row: ExamSchedule) -> dict:
    return ExamScheduleResponse.model_validate(row).model_dump()


def _check_double_booking(db: Session, exam_id: int, school_id: int) -> list[ExamSchedule]:
    """Rows of one exam that start at the same moment - the sheet is unusable."""
    rows = db.query(ExamSchedule).filter(ExamSchedule.school_id == school_id, ExamSchedule.exam_id == exam_id).all()
    seen: dict[tuple, ExamSchedule] = {}
    clashes: list[ExamSchedule] = []
    for row in rows:
        key = (row.exam_date, row.start_time or "")
        if key in seen:
            clashes.append(row)
        else:
            seen[key] = row
    return clashes


@router.get("/", response_model=list[ExamScheduleResponse])
def list_schedules(
    exam_id: int | None = None,
    class_id: int | None = None,
    status_filter: str | None = Query(default=None, alias="status"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_datesheet")),
):
    school_id = current_user.school_id
    query = db.query(ExamSchedule).filter(ExamSchedule.school_id == school_id)
    if exam_id:
        query = query.filter(ExamSchedule.exam_id == exam_id)
    if status_filter:
        query = query.filter(ExamSchedule.status == status_filter)
    rows = query.order_by(ExamSchedule.exam_date, ExamSchedule.start_time, ExamSchedule.id).all()
    if class_id:
        rows = [r for r in rows if r.exam and r.exam.class_id == class_id]
    return [_payload(r) for r in rows]


@router.post("/", response_model=list[ExamScheduleResponse], status_code=status.HTTP_201_CREATED)
def save_schedule(
    payload: ExamScheduleCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_datesheet")),
):
    school_id = current_user.school_id
    exam = _exam(db, payload.exam_id, school_id)

    # Every subject must actually be part of this exam's paper list.
    exam_subject_ids = {es.subject_id for es in exam.subjects}
    unknown = [i.subject_id for i in payload.items if i.subject_id not in exam_subject_ids]
    if unknown:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Subjects not part of this exam: {unknown}",
        )
    # ... and every subject must belong to this school (tenant check).
    subject_ids = [i.subject_id for i in payload.items]
    school_subjects = (
        {s.id for s in db.query(Subject.id).filter(Subject.school_id == school_id, Subject.id.in_(subject_ids)).all()}
        if subject_ids
        else set()
    )
    foreign = [sid for sid in subject_ids if sid not in school_subjects]
    if foreign:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Unknown subjects: {foreign}")

    saved: list[ExamSchedule] = []
    for item in payload.items:
        row = (
            db.query(ExamSchedule)
            .filter(ExamSchedule.exam_id == exam.id, ExamSchedule.subject_id == item.subject_id)
            .first()
        )
        if row is None:
            row = ExamSchedule(
                school_id=school_id,
                exam_id=exam.id,
                subject_id=item.subject_id,
                created_by=current_user.id,
                status="draft",
            )
            db.add(row)
        row.exam_date = item.exam_date
        row.start_time = item.start_time
        row.end_time = item.end_time
        row.venue = item.venue
        row.notes = item.notes
        # Editing a published sheet drops it back to draft: students only
        # ever see a sheet the controller has signed off again.
        if row.status == "published":
            row.status = "draft"
        saved.append(row)
    db.commit()
    for row in saved:
        db.refresh(row)
    return [_payload(r) for r in saved]


@router.patch("/{schedule_id}", response_model=ExamScheduleResponse)
def update_schedule(
    schedule_id: int,
    payload: ExamScheduleUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_datesheet")),
):
    row = db.get(ExamSchedule, schedule_id)
    if not row or row.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Schedule entry not found")
    data = payload.model_dump(exclude_unset=True)
    for key, value in data.items():
        setattr(row, key, value)
    if row.status == "published":
        row.status = "draft"
    db.commit()
    db.refresh(row)
    return _payload(row)


@router.delete("/{schedule_id}", response_model=ExamScheduleResponse)
def delete_schedule(
    schedule_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_datesheet")),
):
    row = db.get(ExamSchedule, schedule_id)
    if not row or row.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Schedule entry not found")
    payload = _payload(row)
    db.delete(row)
    db.commit()
    return payload


@router.post("/publish", response_model=dict)
def publish_schedule(
    payload: ExamSchedulePublish,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_datesheet")),
):
    school_id = current_user.school_id
    _exam(db, payload.exam_id, school_id)
    rows = (
        db.query(ExamSchedule)
        .filter(ExamSchedule.school_id == school_id, ExamSchedule.exam_id == payload.exam_id)
        .all()
    )
    if not rows:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Build the date sheet before publishing it",
        )
    if payload.publish:
        clashes = _check_double_booking(db, payload.exam_id, school_id)
        if clashes:
            clash = clashes[0]
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Two papers start at the same time "
                    f"({clash.exam_date} {clash.start_time or 'unspecified'}) - fix the clash first"
                ),
            )
        for row in rows:
            row.status = "published"
    else:
        for row in rows:
            row.status = "draft"
    db.commit()
    return {
        "exam_id": payload.exam_id,
        "status": "published" if payload.publish else "draft",
        "entries": len(rows),
    }


@router.get("/student")
def my_date_sheet(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_ownstudent")),
):
    """The published date sheet for the logged-in student's class (or a parent's children)."""
    from app.services.leave import get_children_for_user, get_student_for_user

    student = get_student_for_user(db, current_user.id)
    students = [student] if student else list(get_children_for_user(db, current_user.id))
    students = [s for s in students if s and s.enrollment_status == "active"]
    if not students:
        return {"published": [], "exams": []}

    class_ids = {s.class_id for s in students if s.class_id}
    rows = (
        db.query(ExamSchedule)
        .filter(
            ExamSchedule.school_id == current_user.school_id,
            ExamSchedule.status == "published",
        )
        .order_by(ExamSchedule.exam_date, ExamSchedule.start_time)
        .all()
    )
    visible = [r for r in rows if r.exam and r.exam.class_id in class_ids]
    exams = {}
    for row in visible:
        entry = exams.setdefault(
            row.exam_id,
            {
                "exam_id": row.exam_id,
                "exam_name": row.exam.name if row.exam else "",
                "start_date": row.exam.start_date if row.exam else None,
                "end_date": row.exam.end_date if row.exam else None,
                "class_name": row.exam.class_name if row.exam else None,
                "entries": [],
            },
        )
        entry["entries"].append(_payload(row))
    return {"published": list(exams.values())}


# The class roster used by the date-sheet screen (sections of one class).
@router.get("/sections", response_model=list[dict])
def sections_of_class(
    class_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_datesheet")),
):
    sections = (
        db.query(Section)
        .filter(Section.school_id == current_user.school_id, Section.class_id == class_id)
        .order_by(Section.name)
        .all()
    )
    return [{"id": s.id, "name": s.name, "capacity": s.capacity} for s in sections]
