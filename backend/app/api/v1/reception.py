"""Receptionist portal: the front desk's own records.

Everything a desk clerk does between phones ringing: who is standing in the
lobby (visitor log), what was said on the call (phone log), what was promised
(appointments), what a current parent asked (parent inquiries) plus a compact
student lookup and the admission-inquiry front door the role already shares
with the Registrar. Money, users, settings, promotions and exams are not
reachable from here - each endpoint is gated by its own front-desk codename.
"""

from __future__ import annotations

from datetime import UTC, date, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import Date, cast, func, or_
from sqlalchemy.orm import Session, joinedload

from app.core.database import get_db
from app.core.deps import require_permission
from app.models.admission import AdmissionInquiry
from app.models.parent import Parent
from app.models.reception import Appointment, ParentInquiry, PhoneCall, VisitorLog
from app.models.student import Student
from app.models.user import User
from app.schemas.reception import (
    AppointmentCreate,
    AppointmentResponse,
    AppointmentUpdate,
    ParentInquiryCreate,
    ParentInquiryResponse,
    ParentInquiryUpdate,
    PhoneCallCreate,
    PhoneCallResponse,
    PhoneCallUpdate,
    ReceptionDashboard,
    ReceptionStudentRow,
    VisitorCreate,
    VisitorResponse,
    VisitorUpdate,
)

router = APIRouter(prefix="/reception", tags=["Receptionist"])

DIRECTIONS = ("incoming", "outgoing")
APPOINTMENT_STATUSES = ("scheduled", "completed", "cancelled", "no_show")
INQUIRY_STATUSES = ("open", "follow_up", "resolved")
CHANNELS = ("phone", "walk_in", "email", "whatsapp", "other")
# The three admission-inquiry states the desk treats as still being worked.
OPEN_ADMISSION_STATUSES = ("new", "contacted", "visit_scheduled")


def _require_school(user: User) -> int:
    if user.school_id is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="School context required")
    return user.school_id


def func_date(column):
    """SQL-side date() so bucketing matches the database's own notion of today."""
    return cast(func.date(column), Date)


def _validate_inquiry_payload(status_value: str | None, channel: str | None) -> None:
    if status_value is not None and status_value not in INQUIRY_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"status must be one of {', '.join(INQUIRY_STATUSES)}",
        )
    if channel is not None and channel not in CHANNELS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"channel must be one of {', '.join(CHANNELS)}",
        )


# ----------------------------------------------------------- link guards


def _student_for(db: Session, school_id: int, student_id: int | None) -> None:
    """A linked student must exist in THIS school (or the id must be empty)."""
    if student_id is None:
        return
    student = db.get(Student, student_id)
    if not student or student.school_id != school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Student not found")


def _parent_for(db: Session, school_id: int, parent_id: int | None) -> None:
    if parent_id is None:
        return
    parent = db.get(Parent, parent_id)
    if not parent or parent.school_id != school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parent not found")


def _inquiry_for(db: Session, school_id: int, inquiry_id: int | None) -> None:
    if inquiry_id is None:
        return
    inquiry = db.get(AdmissionInquiry, inquiry_id)
    if not inquiry or inquiry.school_id != school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Admission inquiry not found")


# -------------------------------------------------------------- dashboard


@router.get("/dashboard", response_model=ReceptionDashboard)
def reception_dashboard(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_dashboard")),
):
    """The desk at a glance: who is here, who called, what is promised."""
    school_id = _require_school(current_user)
    today = func.current_date()

    def count(model, *extra):
        query = db.query(func.count(model.id)).filter(model.school_id == school_id)
        for clause in extra:
            query = query.filter(clause)
        return int(query.scalar() or 0)

    visitors_today = count(VisitorLog, func.date(VisitorLog.checked_in_at) == today)
    visitors_on_site = count(
        VisitorLog,
        func.date(VisitorLog.checked_in_at) == today,
        VisitorLog.checked_out_at.is_(None),
    )
    calls_today = count(PhoneCall, func.date(PhoneCall.called_at) == today)
    calls_incoming = count(PhoneCall, func.date(PhoneCall.called_at) == today, PhoneCall.direction == "incoming")
    appointments_today = count(Appointment, Appointment.appointment_date == today)
    appointments_pending = count(
        Appointment,
        Appointment.status == "scheduled",
        Appointment.appointment_date >= today,
    )
    parent_inquiries_open = count(ParentInquiry, ParentInquiry.status.in_(("open", "follow_up")))
    admission_inquiries_open = count(AdmissionInquiry, AdmissionInquiry.status.in_(OPEN_ADMISSION_STATUSES))

    recent_visitors = (
        db.query(VisitorLog)
        .options(joinedload(VisitorLog.student), joinedload(VisitorLog.recorder))
        .filter(VisitorLog.school_id == school_id)
        .order_by(VisitorLog.checked_in_at.desc(), VisitorLog.id.desc())
        .limit(5)
        .all()
    )
    recent_calls = (
        db.query(PhoneCall)
        .options(
            joinedload(PhoneCall.student),
            joinedload(PhoneCall.inquiry),
            joinedload(PhoneCall.recorder),
        )
        .filter(PhoneCall.school_id == school_id)
        .order_by(PhoneCall.called_at.desc(), PhoneCall.id.desc())
        .limit(5)
        .all()
    )
    upcoming_appointments = (
        db.query(Appointment)
        .options(joinedload(Appointment.student), joinedload(Appointment.recorder))
        .filter(
            Appointment.school_id == school_id,
            Appointment.status == "scheduled",
            Appointment.appointment_date >= today,
        )
        .order_by(Appointment.appointment_date, Appointment.start_time, Appointment.id)
        .limit(5)
        .all()
    )
    open_parent_inquiries = (
        db.query(ParentInquiry)
        .options(
            joinedload(ParentInquiry.student),
            joinedload(ParentInquiry.parent),
            joinedload(ParentInquiry.recorder),
        )
        .filter(
            ParentInquiry.school_id == school_id,
            ParentInquiry.status.in_(("open", "follow_up")),
        )
        .order_by(ParentInquiry.updated_at.desc(), ParentInquiry.id.desc())
        .limit(5)
        .all()
    )
    open_admission_inquiries = (
        db.query(AdmissionInquiry)
        .filter(
            AdmissionInquiry.school_id == school_id,
            AdmissionInquiry.status.in_(OPEN_ADMISSION_STATUSES),
        )
        .order_by(AdmissionInquiry.inquiry_date.desc(), AdmissionInquiry.id.desc())
        .limit(5)
        .all()
    )

    return ReceptionDashboard(
        kpis={
            "visitors_today": visitors_today,
            "visitors_on_site": visitors_on_site,
            "calls_today": calls_today,
            "calls_incoming": calls_incoming,
            "calls_outgoing": calls_today - calls_incoming,
            "appointments_today": appointments_today,
            "appointments_pending": appointments_pending,
            "parent_inquiries_open": parent_inquiries_open,
            "admission_inquiries_open": admission_inquiries_open,
        },
        recent_visitors=[VisitorResponse.model_validate(v) for v in recent_visitors],
        recent_calls=[PhoneCallResponse.model_validate(c) for c in recent_calls],
        upcoming_appointments=[AppointmentResponse.model_validate(a) for a in upcoming_appointments],
        open_parent_inquiries=[ParentInquiryResponse.model_validate(i) for i in open_parent_inquiries],
        open_admission_inquiries=open_admission_inquiries,
        quick_actions=[
            {"label": "Log a visitor", "href": "/front-desk"},
            {"label": "Log a phone call", "href": "/phone-calls"},
            {"label": "Book an appointment", "href": "/appointments"},
            {"label": "Record a parent inquiry", "href": "/parent-inquiries"},
            {"label": "Look up a student", "href": "/student-search"},
            {"label": "Record an admission inquiry", "href": "/admission-inquiries"},
        ],
    )


# --------------------------------------------------------------- visitors


@router.get("/visitors", response_model=list[VisitorResponse])
def list_visitors(
    q: str | None = Query(default=None, description="name, phone or purpose search"),
    from_date: date | None = None,
    to_date: date | None = None,
    on_site: bool | None = Query(default=None, description="true = still inside, false = left"),
    limit: int = Query(default=200, le=500),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_visitorlog")),
):
    school_id = _require_school(current_user)
    query = db.query(VisitorLog).options(joinedload(VisitorLog.student), joinedload(VisitorLog.recorder))
    query = query.filter(VisitorLog.school_id == school_id)
    if q:
        like = f"%{q.strip()}%"
        query = query.filter(
            or_(
                VisitorLog.visitor_name.ilike(like),
                VisitorLog.phone.ilike(like),
                VisitorLog.purpose.ilike(like),
                VisitorLog.person_to_meet.ilike(like),
            )
        )
    if from_date:
        query = query.filter(func_date(VisitorLog.checked_in_at) >= from_date)
    if to_date:
        query = query.filter(func_date(VisitorLog.checked_in_at) <= to_date)
    if on_site is not None:
        query = query.filter(VisitorLog.checked_out_at.is_(None) if on_site else VisitorLog.checked_out_at.isnot(None))
    return query.order_by(VisitorLog.checked_in_at.desc(), VisitorLog.id.desc()).limit(limit).all()


@router.post("/visitors", response_model=VisitorResponse, status_code=status.HTTP_201_CREATED)
def create_visitor(
    data: VisitorCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_visitorlog")),
):
    school_id = _require_school(current_user)
    _student_for(db, school_id, data.student_id)
    row = VisitorLog(
        school_id=school_id,
        visitor_name=data.visitor_name.strip(),
        phone=data.phone,
        purpose=data.purpose.strip(),
        person_to_meet=data.person_to_meet,
        student_id=data.student_id,
        notes=data.notes,
        checked_in_at=data.checked_in_at or datetime.now(UTC),
        recorded_by=current_user.id,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


@router.patch("/visitors/{visitor_id}", response_model=VisitorResponse)
def update_visitor(
    visitor_id: int,
    data: VisitorUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_visitorlog")),
):
    school_id = _require_school(current_user)
    row = db.get(VisitorLog, visitor_id)
    if not row or row.school_id != school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Visitor record not found")
    payload = data.model_dump(exclude_unset=True)
    if "student_id" in payload:
        _student_for(db, school_id, payload["student_id"])
    if "visitor_name" in payload and payload["visitor_name"] is not None:
        payload["visitor_name"] = payload["visitor_name"].strip()
    for field, value in payload.items():
        setattr(row, field, value)
    db.commit()
    db.refresh(row)
    return row


# ------------------------------------------------------------- phone calls


@router.get("/calls", response_model=list[PhoneCallResponse])
def list_calls(
    q: str | None = Query(default=None, description="name, phone or topic search"),
    direction: str | None = Query(default=None, pattern="^(incoming|outgoing)$"),
    from_date: date | None = None,
    to_date: date | None = None,
    limit: int = Query(default=200, le=500),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_phonecall")),
):
    school_id = _require_school(current_user)
    query = db.query(PhoneCall).options(
        joinedload(PhoneCall.student),
        joinedload(PhoneCall.inquiry),
        joinedload(PhoneCall.recorder),
    )
    query = query.filter(PhoneCall.school_id == school_id)
    if q:
        like = f"%{q.strip()}%"
        query = query.filter(
            or_(
                PhoneCall.caller_name.ilike(like),
                PhoneCall.phone.ilike(like),
                PhoneCall.topic.ilike(like),
                PhoneCall.notes.ilike(like),
            )
        )
    if direction:
        query = query.filter(PhoneCall.direction == direction)
    if from_date:
        query = query.filter(func_date(PhoneCall.called_at) >= from_date)
    if to_date:
        query = query.filter(func_date(PhoneCall.called_at) <= to_date)
    return query.order_by(PhoneCall.called_at.desc(), PhoneCall.id.desc()).limit(limit).all()


@router.post("/calls", response_model=PhoneCallResponse, status_code=status.HTTP_201_CREATED)
def create_call(
    data: PhoneCallCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_phonecall")),
):
    school_id = _require_school(current_user)
    if data.direction not in DIRECTIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"direction must be one of {', '.join(DIRECTIONS)}",
        )
    _student_for(db, school_id, data.student_id)
    _inquiry_for(db, school_id, data.inquiry_id)
    row = PhoneCall(
        school_id=school_id,
        direction=data.direction,
        caller_name=data.caller_name,
        phone=data.phone.strip(),
        topic=data.topic,
        duration_minutes=data.duration_minutes,
        notes=data.notes,
        inquiry_id=data.inquiry_id,
        student_id=data.student_id,
        called_at=data.called_at or datetime.now(UTC),
        recorded_by=current_user.id,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


@router.patch("/calls/{call_id}", response_model=PhoneCallResponse)
def update_call(
    call_id: int,
    data: PhoneCallUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_phonecall")),
):
    school_id = _require_school(current_user)
    row = db.get(PhoneCall, call_id)
    if not row or row.school_id != school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Call record not found")
    payload = data.model_dump(exclude_unset=True)
    if "direction" in payload and payload["direction"] not in DIRECTIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"direction must be one of {', '.join(DIRECTIONS)}",
        )
    if "student_id" in payload:
        _student_for(db, school_id, payload["student_id"])
    if "inquiry_id" in payload:
        _inquiry_for(db, school_id, payload["inquiry_id"])
    for field, value in payload.items():
        setattr(row, field, value)
    db.commit()
    db.refresh(row)
    return row


# ----------------------------------------------------------- appointments


@router.get("/appointments", response_model=list[AppointmentResponse])
def list_appointments(
    q: str | None = Query(default=None, description="title or person search"),
    status_filter: str | None = Query(default=None, alias="status"),
    from_date: date | None = None,
    to_date: date | None = None,
    limit: int = Query(default=200, le=500),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_appointment")),
):
    school_id = _require_school(current_user)
    if status_filter and status_filter not in APPOINTMENT_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"status must be one of {', '.join(APPOINTMENT_STATUSES)}",
        )
    query = db.query(Appointment).options(joinedload(Appointment.student), joinedload(Appointment.recorder))
    query = query.filter(Appointment.school_id == school_id)
    if q:
        like = f"%{q.strip()}%"
        query = query.filter(
            or_(
                Appointment.title.ilike(like),
                Appointment.person_name.ilike(like),
                Appointment.phone.ilike(like),
                Appointment.notes.ilike(like),
            )
        )
    if status_filter:
        query = query.filter(Appointment.status == status_filter)
    if from_date:
        query = query.filter(Appointment.appointment_date >= from_date)
    if to_date:
        query = query.filter(Appointment.appointment_date <= to_date)
    return query.order_by(Appointment.appointment_date, Appointment.start_time, Appointment.id).limit(limit).all()


@router.post("/appointments", response_model=AppointmentResponse, status_code=status.HTTP_201_CREATED)
def create_appointment(
    data: AppointmentCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_appointment")),
):
    school_id = _require_school(current_user)
    if data.status not in APPOINTMENT_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"status must be one of {', '.join(APPOINTMENT_STATUSES)}",
        )
    _student_for(db, school_id, data.student_id)
    _inquiry_for(db, school_id, data.inquiry_id)
    row = Appointment(
        school_id=school_id,
        title=data.title.strip(),
        person_name=data.person_name.strip(),
        phone=data.phone,
        appointment_date=data.appointment_date,
        start_time=data.start_time,
        end_time=data.end_time,
        status=data.status,
        notes=data.notes,
        inquiry_id=data.inquiry_id,
        student_id=data.student_id,
        recorded_by=current_user.id,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


@router.patch("/appointments/{appointment_id}", response_model=AppointmentResponse)
def update_appointment(
    appointment_id: int,
    data: AppointmentUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_appointment")),
):
    school_id = _require_school(current_user)
    row = db.get(Appointment, appointment_id)
    if not row or row.school_id != school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Appointment not found")
    payload = data.model_dump(exclude_unset=True)
    if "status" in payload and payload["status"] not in APPOINTMENT_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"status must be one of {', '.join(APPOINTMENT_STATUSES)}",
        )
    if "student_id" in payload:
        _student_for(db, school_id, payload["student_id"])
    if "inquiry_id" in payload:
        _inquiry_for(db, school_id, payload["inquiry_id"])
    for field, value in payload.items():
        setattr(row, field, value)
    db.commit()
    db.refresh(row)
    return row


# ------------------------------------------------------- parent inquiries


@router.get("/parent-inquiries", response_model=list[ParentInquiryResponse])
def list_parent_inquiries(
    q: str | None = Query(default=None, description="subject, detail or phone search"),
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=200, le=500),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_parentinquiry")),
):
    school_id = _require_school(current_user)
    if status_filter and status_filter not in INQUIRY_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"status must be one of {', '.join(INQUIRY_STATUSES)}",
        )
    query = db.query(ParentInquiry).options(
        joinedload(ParentInquiry.student),
        joinedload(ParentInquiry.parent),
        joinedload(ParentInquiry.recorder),
    )
    query = query.filter(ParentInquiry.school_id == school_id)
    if q:
        like = f"%{q.strip()}%"
        query = query.filter(
            or_(
                ParentInquiry.subject.ilike(like),
                ParentInquiry.detail.ilike(like),
                ParentInquiry.phone.ilike(like),
                ParentInquiry.resolution.ilike(like),
            )
        )
    if status_filter:
        query = query.filter(ParentInquiry.status == status_filter)
    return query.order_by(ParentInquiry.updated_at.desc(), ParentInquiry.id.desc()).limit(limit).all()


@router.post("/parent-inquiries", response_model=ParentInquiryResponse, status_code=status.HTTP_201_CREATED)
def create_parent_inquiry(
    data: ParentInquiryCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_parentinquiry")),
):
    school_id = _require_school(current_user)
    _validate_inquiry_payload(data.status, data.channel)
    _student_for(db, school_id, data.student_id)
    _parent_for(db, school_id, data.parent_id)
    row = ParentInquiry(
        school_id=school_id,
        subject=data.subject.strip(),
        channel=data.channel,
        detail=data.detail,
        status=data.status,
        resolution=data.resolution,
        phone=data.phone,
        student_id=data.student_id,
        parent_id=data.parent_id,
        recorded_by=current_user.id,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


@router.patch("/parent-inquiries/{inquiry_id}", response_model=ParentInquiryResponse)
def update_parent_inquiry(
    inquiry_id: int,
    data: ParentInquiryUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_parentinquiry")),
):
    school_id = _require_school(current_user)
    row = db.get(ParentInquiry, inquiry_id)
    if not row or row.school_id != school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parent inquiry not found")
    payload = data.model_dump(exclude_unset=True)
    _validate_inquiry_payload(payload.get("status", row.status), payload.get("channel", row.channel))
    if "student_id" in payload:
        _student_for(db, school_id, payload["student_id"])
    if "parent_id" in payload:
        _parent_for(db, school_id, payload["parent_id"])
    for field, value in payload.items():
        setattr(row, field, value)
    db.commit()
    db.refresh(row)
    return row


# ---------------------------------------------------------- student lookup


@router.get("/students", response_model=list[ReceptionStudentRow])
def search_students(
    q: str | None = Query(default=None, description="name, admission number or phone search"),
    limit: int = Query(default=25, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_student")),
):
    """The desk's compact lookup - who is this child, which class, who do we call?"""
    school_id = _require_school(current_user)
    query = db.query(Student).options(joinedload(Student.school_class), joinedload(Student.section))
    query = query.filter(Student.school_id == school_id)
    if q:
        like = f"%{q.strip()}%"
        query = query.filter(
            or_(
                Student.first_name.ilike(like),
                Student.last_name.ilike(like),
                # The desk types full names: "Ali Ahmed" must find Ali Ahmed.
                func.concat(Student.first_name, " ", Student.last_name).ilike(like),
                Student.student_id.ilike(like),
                Student.admission_number.ilike(like),
                Student.father_name.ilike(like),
                Student.father_phone.ilike(like),
                Student.phone.ilike(like),
            )
        )
    rows = query.order_by(Student.first_name, Student.last_name).limit(limit).all()
    return [
        ReceptionStudentRow(
            id=s.id,
            student_no=s.student_id,
            admission_number=s.admission_number,
            name=f"{s.first_name} {s.last_name}".strip(),
            class_name=s.school_class.name if s.school_class else None,
            section_name=s.section.name if s.section else None,
            roll_number=s.roll_number,
            gender=s.gender,
            father_name=s.father_name,
            father_phone=s.father_phone,
            mother_name=s.mother_name,
            mother_phone=s.mother_phone,
        )
        for s in rows
    ]
