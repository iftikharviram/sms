"""Examination preparation desk: date-sheet rules, generation and roll slips.

Three related jobs the Examination Controller does once per exam:

1. **Rules** - which weekdays may hold a paper, the daily sessions, the gap
   between papers, the difficult subjects, the closures. Stored per exam so
   the same policy is reused by the next regeneration instead of retyped.
2. **Generation** - run the constraint solver over those rules and write the
   result back as *draft* ``exam_schedules`` rows. Draft matters: the existing
   publish gate stays the only thing that makes a sheet visible to students,
   and a regeneration of an already-published sheet drops it back to draft so
   nobody reads a schedule that just moved.
3. **Roll numbers and slips** - issue per-examination roll numbers and render
   them as printable A4 admit cards, individually or in one bulk PDF.

Permissions reuse the date-sheet codenames on purpose. Roll numbers and slips
are steps 4 and 5 of the same preparation workflow, owned by the same person,
so splitting them into new codenames would only mean editing the exact
permission-set assertions in the portal tests for no gain. The useful
consequence: the Principal's read-only ``view_datesheet`` means they can
download slips but cannot regenerate them.
"""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_permission
from app.models.academic_year import AcademicYear
from app.models.exam import Exam
from app.models.exam_roll import ExamDateSheetRule, ExamRollNumber, SchoolHoliday
from app.models.exam_schedule import ExamSchedule
from app.models.fee_invoice import FeeInvoice
from app.models.school import School
from app.models.school_day import SchoolDay
from app.models.student import Student
from app.models.user import User
from app.schemas.exam_roll import (
    DateSheetGenerateIn,
    DateSheetGenerateOut,
    DateSheetRulesIn,
    DateSheetRulesOut,
    HolidayIn,
    HolidayOut,
    RollAssignOut,
    RollNumberOut,
    RollNumberUpdate,
    RollSettingsIn,
    ScheduleConflict,
    ScheduledPaper,
)
from app.services.date_sheet import WEEKDAY_NAMES, Rules, ScheduleError
from app.services.date_sheet import Session as ExamSession
from app.services.date_sheet import day_name, generate_date_sheet
from app.services.roll_numbers import RollError, RollSettings, assign_roll_numbers
from app.services.roll_slip_pdf import build_roll_slip, build_roll_slip_book

router = APIRouter(prefix="/exam-rolls", tags=["Exam Roll Numbers"])
holiday_router = APIRouter(prefix="/holidays", tags=["Exam Holidays"])


# --------------------------------------------------------------------------- #
# Shared helpers
# --------------------------------------------------------------------------- #
def _exam(db: Session, exam_id: int, school_id: int) -> Exam:
    exam = db.get(Exam, exam_id)
    if not exam or exam.school_id != school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Exam not found")
    return exam


def _school(db: Session, school_id: int) -> School:
    school = db.get(School, school_id)
    if not school:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="School not found")
    return school


def _holiday_dates(db: Session, school_id: int) -> set[date]:
    return {
        row.holiday_date
        for row in db.query(SchoolHoliday.holiday_date).filter(SchoolHoliday.school_id == school_id).all()
    }


def _default_exam_days(db: Session, school_id: int) -> list[int]:
    """The school's own working days, as weekday numbers (0=Monday)."""
    index = {name: i for i, name in enumerate(WEEKDAY_NAMES)}
    rows = db.query(SchoolDay.day_name).filter(SchoolDay.school_id == school_id, SchoolDay.is_working.is_(True)).all()
    days = sorted(index[name] for (name,) in rows if name in index)
    # Mon-Sat when the school has never configured its week.
    return days or [0, 1, 2, 3, 4, 5]


def _stored_rules(db: Session, exam_id: int) -> ExamDateSheetRule | None:
    return db.query(ExamDateSheetRule).filter(ExamDateSheetRule.exam_id == exam_id).first()


def _rules_payload(db: Session, exam: Exam) -> DateSheetRulesOut:
    """The stored policy, or the derived defaults when none has been saved."""
    row = _stored_rules(db, exam.id)
    if row is not None:
        return DateSheetRulesOut.model_validate(row)

    return DateSheetRulesOut(
        id=None,
        exam_id=exam.id,
        school_id=exam.school_id,
        exam_days=_default_exam_days(db, exam.school_id),
        sessions=[{"label": "Morning", "start": "09:00", "end": "11:00"}],
        papers_per_day=1,
        gap_days=1,
        hard_subject_ids=[],
        hard_gap_days=2,
        blackout_dates=[],
        skip_holidays=True,
        venue=None,
        created_at=None,
        updated_at=None,
    )


def _apply_rules(db: Session, exam: Exam, payload: DateSheetRulesIn, user: User) -> ExamDateSheetRule:
    row = _stored_rules(db, exam.id)
    if row is None:
        row = ExamDateSheetRule(school_id=exam.school_id, exam_id=exam.id)
        db.add(row)
    for key, value in payload.model_dump().items():
        setattr(row, key, value)
    db.flush()
    return row


def _to_rules(payload: DateSheetRulesIn) -> Rules:
    sessions = [
        ExamSession(
            label=str(s.get("label") or s.get("start") or "Session"),
            start=str(s["start"]),
            end=str(s.get("end") or s["start"]),
        )
        for s in payload.sessions
    ]
    return Rules(
        exam_days=list(payload.exam_days),
        sessions=sessions,
        papers_per_day=payload.papers_per_day,
        gap_days=payload.gap_days,
        hard_subject_ids=set(payload.hard_subject_ids),
        hard_gap_days=payload.hard_gap_days,
        blackout_dates={date.fromisoformat(str(d)[:10]) for d in payload.blackout_dates if str(d)[:10]},
        skip_holidays=payload.skip_holidays,
        venue=(payload.venue or "").strip() or None,
    )


def _schedules(db: Session, exam_id: int, school_id: int) -> list[ExamSchedule]:
    return (
        db.query(ExamSchedule)
        .filter(ExamSchedule.school_id == school_id, ExamSchedule.exam_id == exam_id)
        .order_by(ExamSchedule.exam_date, ExamSchedule.start_time, ExamSchedule.id)
        .all()
    )


def _qr_url(db: Session, school_id: int, student_id: int) -> str | None:
    """The student's existing verification QR, created on first use."""
    try:
        from app.services.qr import qr_url_for

        _row, url = qr_url_for(db, school_id, student_id, "student", student_id)
        return url
    except Exception:  # noqa: BLE001 - a slip must print even without a QR
        return None


def _withhold_unpaid(db: Session, school_id: int) -> bool:
    """Has this campus opted in to withholding slips over unpaid fees?"""
    school = db.get(School, school_id)
    return bool(school and school.exam_slip_withhold_unpaid)


def _outstanding_fees(db: Session, student_id: int) -> float:
    """What one student still owes, to the paisa."""
    total = (
        db.query(func.coalesce(func.sum(FeeInvoice.amount - FeeInvoice.paid_amount), 0.0))
        .filter(
            FeeInvoice.student_id == student_id,
            FeeInvoice.status.in_(("pending", "partially_paid", "overdue")),
        )
        .scalar()
    )
    return round(float(total or 0.0), 2)


def _refuse_withheld_slip(db: Session, school_id: int, student_id: int) -> None:
    """Raise 403 when the campus opted in AND this student owes money.

    The default path returns on the first line: an unpaid fee must never block
    a slip unless the school has turned the setting on. Only a slip aimed at
    one student is gated - the controller's bulk and section print runs are a
    deliberate act and stay available either way, so a setting can never stop
    a school printing the hall's slips.
    """
    if not _withhold_unpaid(db, school_id):
        return
    owed = _outstanding_fees(db, student_id)
    if owed > 0.009:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                f"Fees outstanding: {owed:,.2f}. This campus withholds roll slips "
                "until the balance is cleared - meet the school office to release it."
            ),
        )


# --------------------------------------------------------------------------- #
# Date-sheet rules
# --------------------------------------------------------------------------- #
@router.get("/rules/{exam_id}", response_model=DateSheetRulesOut)
def read_rules(
    exam_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_datesheet")),
):
    exam = _exam(db, exam_id, current_user.school_id)
    return _rules_payload(db, exam)


@router.put("/rules/{exam_id}", response_model=DateSheetRulesOut)
def save_rules(
    exam_id: int,
    payload: DateSheetRulesIn,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_datesheet")),
):
    exam = _exam(db, exam_id, current_user.school_id)
    row = _apply_rules(db, exam, payload, current_user)
    db.commit()
    db.refresh(row)
    return DateSheetRulesOut.model_validate(row)


# --------------------------------------------------------------------------- #
# Generation + conflict reporting
# --------------------------------------------------------------------------- #
@router.post("/generate-datesheet", response_model=DateSheetGenerateOut)
def generate(
    payload: DateSheetGenerateIn,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_datesheet")),
):
    """Solve the exam's date sheet and save it as draft rows.

    Any rules supplied are persisted first, so what the controller reviewed is
    exactly what the next regeneration will use - and they stay persisted even
    when the solver then reports the window is too tight, because retyping the
    rules after an error message would be the wrong thing to ask of someone.
    Existing rows are updated in place rather than deleted: notes the
    controller wrote by hand survive a regeneration, only the dates move. Every
    row returns to ``draft``.
    """
    exam = _exam(db, payload.exam_id, current_user.school_id)

    if payload.rules is not None:
        _apply_rules(db, exam, payload.rules, current_user)
        db.commit()
        rules_in = payload.rules
    else:
        rules_in = _rules_payload(db, exam)

    rules = _to_rules(rules_in)
    paper_ids = [es.subject_id for es in exam.subjects]
    if not paper_ids:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Add subjects to this exam before building a date sheet",
        )

    try:
        placed = generate_date_sheet(
            paper_ids,
            rules,
            exam.start_date,
            exam.end_date,
            _holiday_dates(db, exam.school_id),
        )
    except ScheduleError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    existing = {row.subject_id: row for row in _schedules(db, exam.id, exam.school_id)}
    entries: list[ScheduledPaper] = []

    for subject_id, slot in placed:
        session = rules.sessions[slot.session_index]
        row = existing.get(subject_id)
        if row is None:
            row = ExamSchedule(
                school_id=exam.school_id,
                exam_id=exam.id,
                subject_id=subject_id,
                created_by=current_user.id,
            )
            db.add(row)
        row.exam_date = slot.day
        row.start_time = session.start
        row.end_time = session.end
        if rules.venue:
            row.venue = rules.venue
        # A regenerated sheet must be re-signed-off before students see it.
        row.status = "draft"
        entries.append(
            ScheduledPaper(
                subject_id=subject_id,
                subject_name=_subject_name(exam, subject_id),
                exam_date=slot.day,
                day_name=day_name(slot.day),
                start_time=session.start,
                end_time=session.end,
                venue=row.venue,
                notes=row.notes,
            )
        )

    db.commit()
    used_days = sorted({e.exam_date for e in entries})
    return DateSheetGenerateOut(
        exam_id=exam.id,
        entries=entries,
        window_days=(exam.end_date - exam.start_date).days + 1,
        exam_days_used=len(used_days),
    )


def _subject_name(exam: Exam, subject_id: int) -> str | None:
    for exam_subject in exam.subjects:
        if exam_subject.subject_id == subject_id:
            return exam_subject.subject.name
    return None


@router.get("/conflicts", response_model=list[ScheduleConflict])
def conflicts(
    exam_id: int = Query(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_datesheet")),
):
    """What is wrong with the sheet as it currently stands.

    ``error`` means the publish gate will refuse it (two papers at the same
    moment). ``warning`` means it is legal but worth a look - a paper parked on
    a holiday, on a non-working day, or two difficult subjects back to back.
    Those stay warnings rather than refusals: the generator already avoids
    them, so reaching one means the controller moved it deliberately, and a
    school that really does sit a paper on a declared holiday should be able
    to.
    """
    exam = _exam(db, exam_id, current_user.school_id)
    rows = _schedules(db, exam.id, exam.school_id)
    issues: list[ScheduleConflict] = []

    holidays = _holiday_dates(db, exam.school_id)
    working = set(_default_exam_days(db, exam.school_id))
    rules_in = _rules_payload(db, exam)
    rules = _to_rules(rules_in)
    by_date: dict[date, list[ExamSchedule]] = {}
    for row in rows:
        by_date.setdefault(row.exam_date, []).append(row)

    # 1. Two papers at the same moment - the one publish refuses.
    seen: dict[tuple, ExamSchedule] = {}
    for row in rows:
        key = (row.exam_date, row.start_time or "")
        if key in seen:
            issues.append(
                ScheduleConflict(
                    severity="error",
                    subject_id=row.subject_id,
                    message=(
                        f"{row.subject_name or 'A paper'} starts at the same time as "
                        f"{seen[key].subject_name or 'another paper'} "
                        f"({day_name(row.exam_date)} {row.exam_date.strftime('%d/%m/%Y')}"
                        f"{', ' + row.start_time if row.start_time else ''}) - publish will refuse this"
                    ),
                )
            )
        else:
            seen[key] = row

    # 2. Papers on days nobody should be sitting an exam.
    for row in rows:
        if rules.skip_holidays and row.exam_date in holidays:
            issues.append(
                ScheduleConflict(
                    severity="warning",
                    subject_id=row.subject_id,
                    message=(
                        f"{row.subject_name or 'A paper'} is scheduled on a school holiday "
                        f"({row.exam_date.strftime('%d/%m/%Y')})"
                    ),
                )
            )
        if row.exam_date.weekday() not in working:
            issues.append(
                ScheduleConflict(
                    severity="warning",
                    subject_id=row.subject_id,
                    message=(
                        f"{row.subject_name or 'A paper'} is on {day_name(row.exam_date)}, "
                        f"which is not a working day for this school"
                    ),
                )
            )

    # 3. Spacing rules the generator enforces but a manual edit can break.
    ordered = sorted(rows, key=lambda r: (r.exam_date, r.start_time or ""))
    for previous, current in zip(ordered, ordered[1:]):
        if previous.exam_date == current.exam_date:
            continue
        delta = (current.exam_date - previous.exam_date).days
        both_hard = previous.subject_id in rules.hard_subject_ids and current.subject_id in rules.hard_subject_ids
        required = rules.hard_gap_days if both_hard else rules.gap_days
        if delta < required:
            what = "two difficult papers are" if both_hard else "these papers are"
            issues.append(
                ScheduleConflict(
                    severity="warning",
                    subject_id=current.subject_id,
                    message=(
                        f"{what} only {delta} day(s) apart "
                        f"({previous.subject_name} {previous.exam_date.strftime('%d/%m/%Y')} -> "
                        f"{current.subject_name} {current.exam_date.strftime('%d/%m/%Y')}), "
                        f"the rules ask for {required}"
                    ),
                )
            )

    # 4. A day holding more papers than the rules allow.
    for day, day_rows in sorted(by_date.items()):
        if len(day_rows) > rules.papers_per_day:
            issues.append(
                ScheduleConflict(
                    severity="warning",
                    subject_id=day_rows[-1].subject_id,
                    message=(
                        f"{len(day_rows)} papers are on {day.strftime('%d/%m/%Y')} but the rules "
                        f"allow {rules.papers_per_day} per day"
                    ),
                )
            )

    return issues


# --------------------------------------------------------------------------- #
# Roll numbers
# --------------------------------------------------------------------------- #
@router.get("/my-slip.pdf")
def my_slip(
    exam_id: int = Query(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_ownstudent")),
):
    """The logged-in student's (or a parent's child's) own slip.

    Only published schedules appear here - a student must never see draft
    dates the controller has not signed off.
    """
    from app.services.leave import get_children_for_user, get_student_for_user

    student = get_student_for_user(db, current_user.id)
    if student is None:
        children = [c for c in get_children_for_user(db, current_user.id) if c]
        student = children[0] if children else None
    if student is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No student found for this account")

    exam = _exam(db, exam_id, current_user.school_id)
    _refuse_withheld_slip(db, exam.school_id, student.id)
    row = (
        db.query(ExamRollNumber)
        .filter(ExamRollNumber.exam_id == exam.id, ExamRollNumber.student_id == student.id)
        .first()
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No roll number has been issued for you in this examination",
        )

    schedules = [s for s in _schedules(db, exam.id, exam.school_id) if s.status == "published"]
    school = _school(db, exam.school_id)
    url = _qr_url(db, exam.school_id, row.student_id)
    db.commit()

    content = build_roll_slip(school, exam, row, schedules, _academic_year(db, exam), url)
    filename = f"roll-slip-{_slug(row.roll_number)}.pdf"
    return Response(
        content=content,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/{exam_id}", response_model=list[RollNumberOut])
def list_rolls(
    exam_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_datesheet")),
):
    exam = _exam(db, exam_id, current_user.school_id)
    rows = (
        db.query(ExamRollNumber)
        .filter(ExamRollNumber.exam_id == exam.id, ExamRollNumber.school_id == exam.school_id)
        .order_by(ExamRollNumber.section_name, ExamRollNumber.roll_number)
        .all()
    )
    return [RollNumberOut.model_validate(r) for r in rows]


@router.post("/{exam_id}/assign", response_model=RollAssignOut)
def assign(
    exam_id: int,
    payload: RollSettingsIn,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_datesheet")),
):
    """Issue roll numbers for every eligible student of this exam."""
    exam = _exam(db, exam_id, current_user.school_id)
    settings = RollSettings(
        prefix_mode=payload.prefix_mode,
        prefix=payload.prefix,
        class_prefix_len=payload.class_prefix_len,
        start=payload.start,
        padding=payload.padding,
        preserve=payload.preserve,
        student_ids=list(payload.student_ids),
    )
    try:
        result = assign_roll_numbers(db, exam, settings, assigned_by=current_user.id)
    except RollError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    db.commit()

    rows = result.pop("rows")
    return RollAssignOut(
        **result,
        entries=[RollNumberOut.model_validate(r) for r in rows],
    )


@router.patch("/roll/{roll_id}", response_model=RollNumberOut)
def update_roll(
    roll_id: int,
    payload: RollNumberUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_datesheet")),
):
    row = db.get(ExamRollNumber, roll_id)
    if not row or row.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Roll number not found")

    wanted = payload.roll_number.strip()
    clash = (
        db.query(ExamRollNumber.id)
        .filter(
            ExamRollNumber.exam_id == row.exam_id,
            ExamRollNumber.roll_number == wanted,
            ExamRollNumber.id != row.id,
        )
        .first()
    )
    if clash:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Roll number {wanted} is already issued in this examination",
        )
    row.roll_number = wanted
    db.commit()
    db.refresh(row)
    return RollNumberOut.model_validate(row)


@router.delete("/{exam_id}")
def clear_rolls(
    exam_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_datesheet")),
):
    """Withdraw every roll number issued for an exam (numbers are not reused)."""
    exam = _exam(db, exam_id, current_user.school_id)
    deleted = (
        db.query(ExamRollNumber)
        .filter(ExamRollNumber.exam_id == exam.id, ExamRollNumber.school_id == exam.school_id)
        .delete(synchronize_session=False)
    )
    db.commit()
    return {"exam_id": exam.id, "deleted": deleted}


# --------------------------------------------------------------------------- #
# Slip PDFs
# --------------------------------------------------------------------------- #
def _academic_year(db: Session, exam: Exam) -> AcademicYear | None:
    return db.get(AcademicYear, exam.academic_year_id)


def _slip_rows(
    db: Session, exam: Exam, student_id: int | None = None, section_id: int | None = None
) -> list[ExamRollNumber]:
    query = db.query(ExamRollNumber).filter(
        ExamRollNumber.exam_id == exam.id,
        ExamRollNumber.school_id == exam.school_id,
    )
    if student_id is not None:
        query = query.filter(ExamRollNumber.student_id == student_id)
    if section_id is not None:
        query = query.filter(ExamRollNumber.section_id == section_id)
    return query.order_by(ExamRollNumber.section_name, ExamRollNumber.roll_number).all()


@router.get("/{exam_id}/slips.pdf")
def download_slips(
    exam_id: int,
    student_id: int | None = Query(default=None),
    section_id: int | None = Query(default=None, description="Only this section - the class-wise run"),
    qr: bool = Query(default=True),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_datesheet")),
):
    """All of an exam's slips in one PDF (or one student's, with ``student_id``).

    ``section_id`` narrows the run to one section, which is how a controller
    prints a class-wise batch when several sections sit the same exam.

    The controller sees draft dates too: they are printing these *before*
    publishing, and a slip that claimed "not published yet" would be wrong to
    hand out. Students fetching their own slip only ever get published rows.
    """
    exam = _exam(db, exam_id, current_user.school_id)
    # A single student's run is gated; the whole-exam and section runs are the
    # controller's print job and deliberately are not.
    if student_id is not None:
        _refuse_withheld_slip(db, exam.school_id, student_id)
    rows = _slip_rows(db, exam, student_id, section_id)
    if not rows:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No roll numbers have been issued for this exam yet",
        )

    school = _school(db, exam.school_id)
    schedules = _schedules(db, exam.id, exam.school_id)
    qr_urls = {r.student_id: _qr_url(db, exam.school_id, r.student_id) for r in rows} if qr else {}
    if qr:
        db.commit()  # get_or_create_qr writes; commit once rather than per student

    content = build_roll_slip_book(
        school,
        exam,
        rows,
        {r.student_id: schedules for r in rows},
        _academic_year(db, exam),
        qr_urls,
    )
    suffix = f"-student-{student_id}" if student_id else f"-section-{section_id}" if section_id else ""
    filename = f"roll-slips-{_slug(exam.name)}{suffix}.pdf"
    return Response(
        content=content,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/roll/{roll_id}/slip.pdf")
def download_slip(
    roll_id: int,
    qr: bool = Query(default=True),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_datesheet")),
):
    row = db.get(ExamRollNumber, roll_id)
    if not row or row.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Roll number not found")
    exam = _exam(db, row.exam_id, current_user.school_id)
    _refuse_withheld_slip(db, exam.school_id, row.student_id)
    school = _school(db, exam.school_id)
    schedules = _schedules(db, exam.id, exam.school_id)
    url = _qr_url(db, exam.school_id, row.student_id) if qr else None
    if qr:
        db.commit()

    content = build_roll_slip(school, exam, row, schedules, _academic_year(db, exam), url)
    filename = f"roll-slip-{_slug(row.roll_number)}-{_slug(exam.name)}.pdf"
    return Response(
        content=content,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _slug(value: str) -> str:
    keep = [c if c.isalnum() else "-" for c in str(value)]
    return "".join(keep).strip("-").lower() or "slip"


# --------------------------------------------------------------------------- #
# Holidays (separate prefix so the literal path never fights /{exam_id})
# --------------------------------------------------------------------------- #
@holiday_router.get("/", response_model=list[HolidayOut])
def list_holidays(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_datesheet")),
):
    rows = (
        db.query(SchoolHoliday)
        .filter(SchoolHoliday.school_id == current_user.school_id)
        .order_by(SchoolHoliday.holiday_date)
        .all()
    )
    return [HolidayOut.model_validate(r) for r in rows]


@holiday_router.post("/", response_model=HolidayOut, status_code=status.HTTP_201_CREATED)
def create_holiday(
    payload: HolidayIn,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_datesheet")),
):
    clash = (
        db.query(SchoolHoliday.id)
        .filter(
            SchoolHoliday.school_id == current_user.school_id,
            SchoolHoliday.holiday_date == payload.holiday_date,
        )
        .first()
    )
    if clash:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"{payload.holiday_date.strftime('%d/%m/%Y')} is already marked as a holiday",
        )
    row = SchoolHoliday(school_id=current_user.school_id, **payload.model_dump())
    db.add(row)
    db.commit()
    db.refresh(row)
    return HolidayOut.model_validate(row)


@holiday_router.delete("/{holiday_id}", response_model=HolidayOut)
def delete_holiday(
    holiday_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_datesheet")),
):
    row = db.get(SchoolHoliday, holiday_id)
    if not row or row.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Holiday not found")
    payload = HolidayOut.model_validate(row)
    db.delete(row)
    db.commit()
    return payload
