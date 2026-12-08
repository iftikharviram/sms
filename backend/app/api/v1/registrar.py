"""Registrar Portal: dashboard, records, allocation, transfers, withdrawals,
certificates, document verification, ID cards, read-only attendance/fee
views, the promotion approval queue and parent/guardian management.

Everything is tenant-scoped by `current_user.school_id` and gated by the
Registrar's permission set; money stays behind the Accountant's permissions.
"""

from datetime import UTC, date, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import Response
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_permission
from app.crud.parent import create_parent, get_parent
from app.crud.role import get_role_by_name
from app.crud.user import create_user, get_user_by_username
from app.models.academic_year import AcademicYear
from app.models.admission import (
    AdmissionInquiry,
    StudentAdmission,
    StudentCertificate,
    StudentChange,
    StudentTransfer,
    StudentWithdrawal,
)
from app.models.attendance import Attendance, AttendanceDetail
from app.models.family import Family
from app.models.fee_invoice import FeeInvoice
from app.models.parent import Parent, student_parent
from app.models.school import School
from app.models.school_class import SchoolClass
from app.models.section import Section
from app.models.student import Student
from app.models.student_document import StudentDocument
from app.models.student_enrollment import StudentEnrollment
from app.models.student_promotion import PromotionRequest
from app.models.user import User
from app.schemas.admission import (
    AllocationRequest,
    CertificateResponse,
    DecisionRequest,
    DocumentStatusUpdate,
    ParentLinkRequest,
    ParentPortalRequest,
    PromotionRequestCreate,
    PromotionRequestResponse,
    StudentChangeResponse,
    TransferCreate,
    TransferResponse,
    WithdrawalCreate,
    WithdrawalResponse,
    WithdrawalUpdate,
)
from app.schemas.parent import ParentCreate, ParentResponse
from app.schemas.promotion import PromotionConfirmRequest
from app.schemas.user import UserCreate
from app.services import admissions as service
from app.services.admission_numbers import next_certificate_number
from app.services.promotion import confirm_promotion
from app.services.report_export import build_pdf

router = APIRouter(prefix="/registrar", tags=["Registrar Portal"])


def _require_school(user: User) -> int:
    if user.school_id is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="School context required")
    return user.school_id


def _school(db: Session, school_id: int) -> School:
    school = db.get(School, school_id)
    if school is None:
        raise HTTPException(status_code=404, detail="School not found")
    return school


def _transfer_out(db: Session, school_id: int, transfer_id: int) -> StudentTransfer:
    row = (
        db.query(StudentTransfer)
        .filter(StudentTransfer.id == transfer_id, StudentTransfer.school_id == school_id)
        .first()
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Transfer not found")
    return row


def _withdrawal_out(db: Session, school_id: int, withdrawal_id: int) -> StudentWithdrawal:
    row = (
        db.query(StudentWithdrawal)
        .filter(StudentWithdrawal.id == withdrawal_id, StudentWithdrawal.school_id == school_id)
        .first()
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Withdrawal not found")
    return row


def _student_out(db: Session, school_id: int, student_id: int) -> Student:
    student = db.query(Student).filter(Student.id == student_id, Student.school_id == school_id).first()
    if student is None:
        raise HTTPException(status_code=404, detail="Student not found")
    return student


def _student_name(student: Student | None) -> str:
    if student is None:
        return ""
    return f"{student.first_name} {student.last_name}".strip()


# ------------------------------------------------------------- dashboard


@router.get("/dashboard")
def dashboard(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_dashboard")),
):
    school_id = _require_school(current_user)
    today = date.today()
    month_start = today.replace(day=1)

    active = db.query(Student).filter(Student.school_id == school_id, Student.enrollment_status == "active")

    total_students = active.count()
    new_admissions = (
        db.query(Student).filter(Student.school_id == school_id, Student.admission_date >= month_start).count()
    )
    pending_inquiries = (
        db.query(AdmissionInquiry)
        .filter(
            AdmissionInquiry.school_id == school_id,
            AdmissionInquiry.status.in_(service.INQUIRY_PENDING),
        )
        .count()
    )
    applications_pending = (
        db.query(StudentAdmission)
        .filter(
            StudentAdmission.school_id == school_id,
            StudentAdmission.status.in_(("draft", "submitted", "under_review")),
        )
        .count()
    )
    documents_pending = (
        db.query(StudentDocument)
        .filter(StudentDocument.school_id == school_id, StudentDocument.status == "pending")
        .count()
    )
    awaiting_allocation = active.filter(Student.section_id.is_(None)).count()
    withdrawn_students = (
        db.query(Student)
        .filter(Student.school_id == school_id, Student.enrollment_status.in_(("withdrawn", "transferred")))
        .count()
    )

    def _brief(student: Student) -> dict:
        return {
            "id": student.id,
            "student_id": student.student_id,
            "admission_number": student.admission_number,
            "name": _student_name(student),
            "class_name": student.school_class.name if student.school_class else None,
            "section_name": student.section.name if student.section else None,
            "admission_date": student.admission_date.isoformat() if student.admission_date else None,
        }

    recent_students = [_brief(s) for s in active.order_by(Student.id.desc()).limit(6).all()]
    pending_applications = [
        {
            "id": a.id,
            "name": a.full_name,
            "status": a.status,
            "admission_number": a.admission_number,
            "admission_date": a.admission_date.isoformat() if a.admission_date else None,
            "updated_at": a.updated_at.isoformat() if a.updated_at else None,
        }
        for a in (
            db.query(StudentAdmission)
            .filter(
                StudentAdmission.school_id == school_id,
                StudentAdmission.status.in_(("draft", "submitted", "under_review")),
            )
            .order_by(StudentAdmission.updated_at.desc())
            .limit(6)
            .all()
        )
    ]
    recent_inquiries = [
        {
            "id": i.id,
            "student_name": i.student_name,
            "guardian_name": i.guardian_name,
            "contact_number": i.contact_number,
            "status": i.status,
            "source": i.source,
            "inquiry_date": i.inquiry_date.isoformat() if i.inquiry_date else None,
        }
        for i in (
            db.query(AdmissionInquiry)
            .filter(AdmissionInquiry.school_id == school_id)
            .order_by(AdmissionInquiry.id.desc())
            .limit(6)
            .all()
        )
    ]

    return {
        "total_students": total_students,
        "new_admissions_this_month": new_admissions,
        "pending_inquiries": pending_inquiries,
        "applications_pending": applications_pending,
        "documents_pending": documents_pending,
        "awaiting_allocation": awaiting_allocation,
        "withdrawn_students": withdrawn_students,
        "recent_students": recent_students,
        "pending_applications": pending_applications,
        "recent_inquiries": recent_inquiries,
        "config": {"admission_requires_approval": bool(_school(db, school_id).admission_requires_approval)},
    }


# ------------------------------------------------------- student records


@router.get("/students/{student_id}/history")
def student_history(
    student_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_student")),
):
    school_id = _require_school(current_user)
    history = service.student_history(db, school_id, student_id)
    changes = (
        db.query(StudentChange)
        .filter(StudentChange.school_id == school_id, StudentChange.student_id == student_id)
        .order_by(StudentChange.id.desc())
        .limit(50)
        .all()
    )
    history["changes"] = [
        {
            "id": c.id,
            "changed_by": c.changed_by,
            "changed_by_name": (
                f"{c.changed_by_user.first_name} {c.changed_by_user.last_name}".strip() if c.changed_by_user else None
            ),
            "section": c.section,
            "changes": c.changes,
            "note": c.note,
            "created_at": c.created_at.isoformat() if c.created_at else None,
        }
        for c in changes
    ]
    return history


# ----------------------------------------------------------- allocation


@router.get("/allocations")
def allocation_overview(
    academic_year_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_class")),
):
    school_id = _require_school(current_user)
    year_id = academic_year_id
    year = None
    if year_id:
        year = db.get(AcademicYear, year_id)
        if year is None or year.school_id != school_id:
            raise HTTPException(status_code=404, detail="Academic year not found")
    else:
        year = service.current_academic_year(db, school_id)
        year_id = year.id if year else None

    class_query = db.query(SchoolClass).filter(SchoolClass.school_id == school_id)
    if year_id:
        class_query = class_query.filter(SchoolClass.academic_year_id == year_id)
    classes = class_query.order_by(SchoolClass.id).all()
    occupied = service.section_occupancy(db, school_id)

    awaiting = [
        {
            "id": s.id,
            "student_id": s.student_id,
            "admission_number": s.admission_number,
            "name": _student_name(s),
            "class_name": s.school_class.name if s.school_class else None,
            "admission_date": s.admission_date.isoformat() if s.admission_date else None,
        }
        for s in (
            db.query(Student)
            .filter(
                Student.school_id == school_id,
                Student.enrollment_status == "active",
                Student.section_id.is_(None),
            )
            .order_by(Student.id.desc())
            .limit(100)
            .all()
        )
    ]

    return {
        "academic_year": {"id": year.id, "name": year.name} if year else None,
        "classes": [
            {
                "id": cls.id,
                "name": cls.name,
                "code": cls.code,
                "sections": [
                    {
                        "id": sec.id,
                        "name": sec.name,
                        "capacity": sec.capacity,
                        "occupied": occupied.get(sec.id, 0),
                        "free": None if sec.capacity is None else max(sec.capacity - occupied.get(sec.id, 0), 0),
                        "is_full": sec.capacity is not None and occupied.get(sec.id, 0) >= sec.capacity,
                    }
                    for sec in sorted(cls.sections, key=lambda s: s.id)
                ],
            }
            for cls in classes
        ],
        "awaiting": awaiting,
    }


@router.post("/allocations/assign")
def assign_student(
    payload: AllocationRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("manage_studentallocation")),
):
    school_id = _require_school(current_user)
    student = service.assign_section(
        db, school_id, payload.student_id, payload.section_id, payload.academic_year_id, current_user
    )
    return {
        "message": "Student allocated",
        "student": {
            "id": student.id,
            "student_id": student.student_id,
            "admission_number": student.admission_number,
            "name": _student_name(student),
            "class_id": student.class_id,
            "section_id": student.section_id,
            "roll_number": student.roll_number,
        },
    }


# ------------------------------------------------------------- transfers


@router.get("/transfers", response_model=list[TransferResponse])
def list_transfers(
    status_filter: str | None = Query(default=None, alias="status"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_studenttransfer")),
):
    school_id = _require_school(current_user)
    query = db.query(StudentTransfer).filter(StudentTransfer.school_id == school_id)
    if status_filter:
        query = query.filter(StudentTransfer.status == status_filter)
    rows = query.order_by(StudentTransfer.id.desc()).limit(300).all()
    return [_transfer_payload(db, row) for row in rows]


def _transfer_payload(db: Session, row: StudentTransfer) -> dict:
    student = db.get(Student, row.student_id)
    data = row.__dict__.copy()
    data.pop("_sa_instance_state", None)
    data["student_name"] = _student_name(student)
    data["student_number"] = student.student_id if student else None
    data["from_class_name"] = row.from_class.name if row.from_class else None
    data["from_section_name"] = row.from_section.name if row.from_section else None
    data["to_class_name"] = row.to_class.name if row.to_class else None
    data["to_section_name"] = row.to_section.name if row.to_section else None
    return data


@router.post("/transfers", response_model=TransferResponse, status_code=status.HTTP_201_CREATED)
def create_transfer(
    payload: TransferCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_studenttransfer")),
):
    school_id = _require_school(current_user)
    student = _student_out(db, school_id, payload.student_id)
    if student.enrollment_status != "active":
        raise HTTPException(status_code=409, detail=f"Student is {student.enrollment_status}")
    if payload.transfer_type == "school" and not payload.to_school_name:
        raise HTTPException(status_code=400, detail="Destination school is required")
    if payload.transfer_type in ("class", "section") and not payload.to_section_id:
        raise HTTPException(status_code=400, detail="Destination section is required")
    if payload.to_section_id:
        service.assert_seat_available(db, school_id, payload.to_section_id)
    if payload.to_class_id:
        cls = db.get(SchoolClass, payload.to_class_id)
        if cls is None or cls.school_id != school_id:
            raise HTTPException(status_code=404, detail="Class not found")

    row = StudentTransfer(
        school_id=school_id,
        student_id=student.id,
        transfer_type=payload.transfer_type,
        academic_year_id=payload.academic_year_id,
        from_class_id=student.class_id,
        from_section_id=student.section_id,
        to_class_id=payload.to_class_id,
        to_section_id=payload.to_section_id,
        to_school_name=payload.to_school_name,
        effective_date=payload.effective_date,
        reason=payload.reason,
        status="submitted",
        requested_by=current_user.id,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _transfer_payload(db, row)


@router.post("/transfers/{transfer_id}/decide", response_model=TransferResponse)
def decide_transfer(
    transfer_id: int,
    payload: DecisionRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("approve_studenttransfer")),
):
    school_id = _require_school(current_user)
    row = _transfer_out(db, school_id, transfer_id)
    if row.status != "submitted":
        raise HTTPException(status_code=409, detail=f"Transfer already {row.status}")
    student = _student_out(db, school_id, row.student_id)

    if payload.action == "reject":
        row.status = "rejected"
        row.decided_by = current_user.id
        row.decided_at = datetime.now(UTC)
        row.decision_note = payload.note
        db.commit()
        db.refresh(row)
        return _transfer_payload(db, row)

    # Approve
    if row.transfer_type == "school":
        student.enrollment_status = "transferred"
        year = service.current_academic_year(db, school_id)
        if year:
            enrollment = (
                db.query(StudentEnrollment)
                .filter(
                    StudentEnrollment.student_id == student.id,
                    StudentEnrollment.academic_year_id == year.id,
                )
                .first()
            )
            if enrollment:
                enrollment.status = "withdrawn"
    else:
        if row.to_section_id:
            service.assign_section(
                db,
                school_id,
                student.id,
                row.to_section_id,
                row.academic_year_id,
                current_user,
                record_transfer=False,
            )
            db.refresh(student)
    row.status = "approved"
    row.decided_by = current_user.id
    row.decided_at = datetime.now(UTC)
    row.decision_note = payload.note
    service.log_student_change(
        db,
        school_id,
        student.id,
        current_user,
        "allocation" if row.transfer_type != "school" else "status",
        {"transfer": row.transfer_type, "to": row.to_school_name or row.to_section_id},
        note=payload.note or "Transfer approved",
    )
    db.commit()
    db.refresh(row)
    return _transfer_payload(db, row)


# ----------------------------------------------------------- withdrawals


def _withdrawal_payload(db: Session, row: StudentWithdrawal) -> dict:
    student = db.get(Student, row.student_id)
    outstanding = 0.0
    if student is not None:
        outstanding = float(
            db.query(func.coalesce(func.sum(func.greatest(FeeInvoice.amount - FeeInvoice.paid_amount, 0.0)), 0.0))
            .filter(FeeInvoice.student_id == student.id)
            .scalar()
            or 0.0
        )
    data = row.__dict__.copy()
    data.pop("_sa_instance_state", None)
    data["student_name"] = _student_name(student)
    data["student_number"] = student.student_id if student else None
    data["last_class_name"] = row.last_class.name if row.last_class else None
    data["outstanding_dues"] = round(outstanding, 2)
    data["certificates"] = [
        {
            "id": c.id,
            "student_id": c.student_id,
            "withdrawal_id": c.withdrawal_id,
            "certificate_type": c.certificate_type,
            "certificate_number": c.certificate_number,
            "issued_date": c.issued_date,
            "status": c.status,
            "content": c.content,
            "issued_by": c.issued_by,
            "created_at": c.created_at,
            "updated_at": c.updated_at,
            "student_name": _student_name(student),
            "student_number": student.student_id if student else None,
        }
        for c in row.certificates
    ]
    return data


@router.get("/withdrawals")
def list_withdrawals(
    status_filter: str | None = Query(default=None, alias="status"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_studentwithdrawal")),
):
    school_id = _require_school(current_user)
    query = db.query(StudentWithdrawal).filter(StudentWithdrawal.school_id == school_id)
    if status_filter:
        query = query.filter(StudentWithdrawal.status == status_filter)
    rows = query.order_by(StudentWithdrawal.id.desc()).limit(300).all()
    return [_withdrawal_payload(db, row) for row in rows]


@router.post("/withdrawals", response_model=WithdrawalResponse, status_code=status.HTTP_201_CREATED)
def create_withdrawal(
    payload: WithdrawalCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_studentwithdrawal")),
):
    school_id = _require_school(current_user)
    student = _student_out(db, school_id, payload.student_id)
    if student.enrollment_status != "active":
        raise HTTPException(status_code=409, detail=f"Student is {student.enrollment_status}")
    existing = (
        db.query(StudentWithdrawal)
        .filter(
            StudentWithdrawal.school_id == school_id,
            StudentWithdrawal.student_id == student.id,
            StudentWithdrawal.status == "submitted",
        )
        .first()
    )
    if existing:
        raise HTTPException(status_code=409, detail="A withdrawal request is already pending for this student")
    row = StudentWithdrawal(
        school_id=school_id,
        student_id=student.id,
        leaving_date=payload.leaving_date,
        reason=payload.reason,
        last_class_id=payload.last_class_id or student.class_id,
        transfer_to_school=payload.transfer_to_school,
        dues_status=payload.dues_status,
        dues_note=payload.dues_note,
        property_returned=payload.property_returned,
        property_note=payload.property_note,
        status="submitted",
        requested_by=current_user.id,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _withdrawal_payload(db, row)


@router.put("/withdrawals/{withdrawal_id}", response_model=WithdrawalResponse)
def update_withdrawal(
    withdrawal_id: int,
    payload: WithdrawalUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_studentwithdrawal")),
):
    school_id = _require_school(current_user)
    row = _withdrawal_out(db, school_id, withdrawal_id)
    if row.status != "submitted":
        raise HTTPException(status_code=409, detail=f"A {row.status} withdrawal can no longer be edited")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(row, field, value)
    db.commit()
    db.refresh(row)
    return _withdrawal_payload(db, row)


@router.post("/withdrawals/{withdrawal_id}/decide", response_model=WithdrawalResponse)
def decide_withdrawal(
    withdrawal_id: int,
    payload: DecisionRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("approve_studentwithdrawal")),
):
    school_id = _require_school(current_user)
    row = _withdrawal_out(db, school_id, withdrawal_id)
    if row.status != "submitted":
        raise HTTPException(status_code=409, detail=f"Withdrawal already {row.status}")
    student = _student_out(db, school_id, row.student_id)

    if payload.action == "reject":
        row.status = "rejected"
        row.decided_by = current_user.id
        row.decided_at = datetime.now(UTC)
        row.decision_note = payload.note
        db.commit()
        db.refresh(row)
        return _withdrawal_payload(db, row)

    if row.dues_status == "pending":
        raise HTTPException(
            status_code=409,
            detail="Outstanding dues must be cleared (or waived) before approval",
        )
    row.status = "approved"
    row.decided_by = current_user.id
    row.decided_at = datetime.now(UTC)
    row.decision_note = payload.note

    # Archive, never delete: academic + financial history stays intact.
    student.enrollment_status = "withdrawn"
    year = service.current_academic_year(db, school_id)
    if year:
        enrollment = (
            db.query(StudentEnrollment)
            .filter(StudentEnrollment.student_id == student.id, StudentEnrollment.academic_year_id == year.id)
            .first()
        )
        if enrollment:
            enrollment.status = "withdrawn"
    service.log_student_change(
        db,
        school_id,
        student.id,
        current_user,
        "status",
        {"enrollment_status": "withdrawn"},
        note=payload.note or "Withdrawal approved",
    )
    db.commit()
    db.refresh(row)
    return _withdrawal_payload(db, row)


@router.post("/withdrawals/{withdrawal_id}/certificate", response_model=CertificateResponse, status_code=201)
def issue_certificate(
    withdrawal_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_studentcertificate")),
):
    school_id = _require_school(current_user)
    row = _withdrawal_out(db, school_id, withdrawal_id)
    if row.status != "approved":
        raise HTTPException(status_code=409, detail="Certificates are issued only after approval")
    already = (
        db.query(StudentCertificate)
        .filter(StudentCertificate.withdrawal_id == row.id, StudentCertificate.status == "issued")
        .first()
    )
    if already:
        raise HTTPException(status_code=409, detail="A certificate was already issued for this withdrawal")

    school = _school(db, school_id)
    student = _student_out(db, school_id, row.student_id)
    certificate_type = "transfer" if row.transfer_to_school else "leaving"
    content = {
        "school_name": school.name,
        "school_code": school.code,
        "school_address": school.address,
        "student_name": _student_name(student),
        "admission_number": student.admission_number,
        "student_id": student.student_id,
        "date_of_birth": student.date_of_birth.isoformat() if student.date_of_birth else None,
        "gender": student.gender,
        "last_class": row.last_class.name if row.last_class else None,
        "leaving_date": row.leaving_date.isoformat() if row.leaving_date else date.today().isoformat(),
        "reason": row.reason,
        "transfer_to_school": row.transfer_to_school,
        "dues_status": row.dues_status,
        "property_returned": row.property_returned,
        "issued_to": current_user.username,
    }
    certificate = StudentCertificate(
        school_id=school_id,
        student_id=student.id,
        withdrawal_id=row.id,
        certificate_type=certificate_type,
        certificate_number=next_certificate_number(db, school_id),
        issued_date=date.today(),
        status="issued",
        content=content,
        issued_by=current_user.id,
    )
    db.add(certificate)
    db.commit()
    db.refresh(certificate)
    return certificate


@router.get("/certificates")
def list_certificates(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_studentcertificate")),
):
    school_id = _require_school(current_user)
    rows = (
        db.query(StudentCertificate)
        .filter(StudentCertificate.school_id == school_id)
        .order_by(StudentCertificate.id.desc())
        .limit(300)
        .all()
    )
    return [
        {
            **{k: v for k, v in row.__dict__.items() if not k.startswith("_")},
            "student_name": _student_name(db.get(Student, row.student_id)),
            "student_number": (db.get(Student, row.student_id).student_id if db.get(Student, row.student_id) else None),
        }
        for row in rows
    ]


@router.get("/certificates/{certificate_id}")
def read_certificate(
    certificate_id: int,
    format: str = Query(default="json", pattern="^(json|pdf)$"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_studentcertificate")),
):
    school_id = _require_school(current_user)
    row = (
        db.query(StudentCertificate)
        .filter(StudentCertificate.id == certificate_id, StudentCertificate.school_id == school_id)
        .first()
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Certificate not found")
    student = db.get(Student, row.student_id)
    if format == "pdf":
        title = f"{row.certificate_type.title()} Certificate - {_student_name(student)}"
        labels = [
            ("School", row.content.get("school_name")),
            ("Certificate No.", row.certificate_number),
            ("Student", row.content.get("student_name")),
            ("Admission No.", row.content.get("admission_number")),
            ("Date of Birth", row.content.get("date_of_birth")),
            ("Last Class", row.content.get("last_class")),
            ("Leaving Date", row.content.get("leaving_date")),
            ("Reason", row.content.get("reason")),
            ("Transferred To", row.content.get("transfer_to_school") or "-"),
            ("Dues Status", row.content.get("dues_status")),
            ("School Property Returned", "Yes" if row.content.get("property_returned") else "No"),
            ("Issued On", row.issued_date.isoformat()),
        ]
        rows = [{"item": f"{label}: {value if value not in (None, '') else '-'}"} for label, value in labels]
        content = build_pdf(
            title, [{"key": "item", "label": "Detail"}], rows, subtitle=f"Certificate {row.certificate_number}"
        )
        return Response(
            content=content,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{row.certificate_number}.pdf"'},
        )
    return {
        **{k: v for k, v in row.__dict__.items() if not k.startswith("_")},
        "student_name": _student_name(student),
        "student_number": student.student_id if student else None,
    }


# ------------------------------------------------------ documents queue


@router.get("/documents")
def list_documents(
    status_filter: str | None = Query(default=None, alias="status"),
    q: str | None = None,
    limit: int = Query(default=300, le=500),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_studentdocument")),
):
    school_id = _require_school(current_user)
    query = db.query(StudentDocument).filter(StudentDocument.school_id == school_id)
    if status_filter:
        query = query.filter(StudentDocument.status == status_filter)
    rows = query.order_by(StudentDocument.id.desc()).limit(limit).all()
    student_ids = {r.student_id for r in rows if r.student_id}
    students = {s.id: s for s in db.query(Student).filter(Student.id.in_(student_ids or {-1})).all()}
    out = []
    for row in rows:
        student = students.get(row.student_id) if row.student_id else None
        if q and student is not None:
            needle = q.strip().lower()
            if needle not in _student_name(student).lower() and needle not in (student.student_id or "").lower():
                continue
        out.append(
            {
                **{k: v for k, v in row.__dict__.items() if not k.startswith("_")},
                "student_name": _student_name(student),
                "student_number": student.student_id if student else None,
                "admission_id": row.admission_id,
            }
        )
    return out


@router.put("/documents/{document_id}")
def verify_document(
    document_id: int,
    payload: DocumentStatusUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_studentdocument")),
):
    school_id = _require_school(current_user)
    row = (
        db.query(StudentDocument)
        .filter(StudentDocument.id == document_id, StudentDocument.school_id == school_id)
        .first()
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Document not found")
    row.status = payload.status
    row.verified_by = current_user.id
    row.verified_at = datetime.now(UTC)
    db.commit()
    db.refresh(row)
    student = db.get(Student, row.student_id) if row.student_id else None
    if student is not None:
        service.log_student_change(
            db,
            school_id,
            student.id,
            current_user,
            "document",
            {"document": row.document_type, "status": payload.status},
            note=payload.note,
        )
        db.commit()
    # `commit()` expires the row, so refresh before serialising it by hand.
    db.refresh(row)
    return {**{k: v for k, v in row.__dict__.items() if not k.startswith("_")}, "student_name": _student_name(student)}


# ------------------------------------------------------------- ID cards


@router.get("/id-cards")
def id_cards(
    class_id: int | None = None,
    section_id: int | None = None,
    q: str | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_student")),
):
    school_id = _require_school(current_user)
    school = _school(db, school_id)
    year = service.current_academic_year(db, school_id)
    query = db.query(Student).filter(Student.school_id == school_id, Student.enrollment_status == "active")
    if class_id:
        query = query.filter(Student.class_id == class_id)
    if section_id:
        query = query.filter(Student.section_id == section_id)
    if q:
        like = f"%{q.strip()}%"
        query = query.filter(
            or_(
                Student.first_name.ilike(like),
                Student.last_name.ilike(like),
                Student.student_id.ilike(like),
                Student.admission_number.ilike(like),
            )
        )
    students = query.order_by(Student.roll_number.is_(None), Student.roll_number, Student.id).limit(500).all()
    return {
        "school": {
            "name": school.name,
            "code": school.code,
            "address": school.address,
            "phone": school.phone,
            "logo_url": school.logo_url,
        },
        "session": year.name if year else None,
        "cards": [
            {
                "id": s.id,
                "student_id": s.student_id,
                "admission_number": s.admission_number,
                "name": _student_name(s),
                "photo": s.photo,
                "date_of_birth": s.date_of_birth.isoformat() if s.date_of_birth else None,
                "gender": s.gender,
                "blood_group": s.blood_group,
                "roll_number": s.roll_number,
                "class_name": s.school_class.name if s.school_class else None,
                "section_name": s.section.name if s.section else None,
                "valid_till": (year.end_date.isoformat() if year and year.end_date else None),
            }
            for s in students
        ],
    }


# ------------------------------------------------- attendance (read-only)


@router.get("/attendance-overview")
def attendance_overview(
    month: str | None = Query(default=None, pattern="^\\d{4}-\\d{2}$"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_attendance")),
):
    """Per-section attendance summary - read only, marking stays with teachers."""
    school_id = _require_school(current_user)
    try:
        year_num, month_num = (int(p) for p in (month or date.today().strftime("%Y-%m")).split("-"))
        start = date(year_num, month_num, 1)
        end = date(year_num + (month_num == 12), (month_num % 12) + 1, 1)
    except ValueError:
        raise HTTPException(status_code=400, detail="month must be YYYY-MM")

    rows = (
        db.query(
            Attendance.section_id,
            Attendance.date,
            AttendanceDetail.status,
            func.count(AttendanceDetail.id),
        )
        .join(AttendanceDetail, AttendanceDetail.attendance_id == Attendance.id)
        .filter(Attendance.school_id == school_id, Attendance.date >= start, Attendance.date < end)
        .group_by(Attendance.section_id, Attendance.date, AttendanceDetail.status)
        .all()
    )
    sections = {s.id: s for s in db.query(Section).filter(Section.school_id == school_id).all()}
    per_section: dict[int, dict] = {}
    for section_id, day, status_value, count in rows:
        bucket = per_section.setdefault(
            section_id,
            {"section_id": section_id, "days": set(), "present": 0, "absent": 0, "late": 0, "leave": 0, "marked": 0},
        )
        bucket["days"].add(day.isoformat())
        bucket[status_value] = bucket.get(status_value, 0) + int(count)
        bucket["marked"] += int(count)

    out = []
    totals = {"days": set(), "present": 0, "absent": 0, "late": 0, "leave": 0, "marked": 0}
    for section_id, bucket in sorted(per_section.items()):
        section = sections.get(section_id)
        marked = bucket["marked"] or 0
        percentage = round(100.0 * bucket["present"] / marked, 1) if marked else None
        out.append(
            {
                "section_id": section_id,
                "section_name": section.name if section else None,
                "class_name": section.school_class.name if section and section.school_class else None,
                "days": len(bucket["days"]),
                "present": bucket["present"],
                "absent": bucket["absent"],
                "late": bucket["late"],
                "leave": bucket["leave"],
                "marked": marked,
                "percentage": percentage,
            }
        )
        totals["days"].update(bucket["days"])
        for key in ("present", "absent", "late", "leave", "marked"):
            totals[key] += bucket[key]
    overall_marked = totals["marked"] or 0
    return {
        "month": month or date.today().strftime("%Y-%m"),
        "sessions": len(totals["days"]),
        "overall": {
            "present": totals["present"],
            "absent": totals["absent"],
            "late": totals["late"],
            "leave": totals["leave"],
            "marked": overall_marked,
            "percentage": round(100.0 * totals["present"] / overall_marked, 1) if overall_marked else None,
        },
        "sections": out,
    }


# --------------------------------------------- admission fee status (RO)


@router.get("/admission-fees")
def admission_fee_status(
    limit: int = Query(default=50, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_feeinvoice")),
):
    """Financial clearance view for recent admissions - strictly read-only."""
    school_id = _require_school(current_user)
    students = db.query(Student).filter(Student.school_id == school_id).order_by(Student.id.desc()).limit(limit).all()
    ids = [s.id for s in students]
    invoices = db.query(FeeInvoice).filter(FeeInvoice.student_id.in_(ids or [-1])).all() if ids else []
    by_student: dict[int, list[FeeInvoice]] = {}
    for invoice in invoices:
        by_student.setdefault(invoice.student_id, []).append(invoice)

    out = []
    for student in students:
        rows = by_student.get(student.id, [])
        invoiced = sum(float(i.amount or 0) for i in rows)
        paid = sum(float(i.paid_amount or 0) for i in rows)
        outstanding = round(max(invoiced - paid, 0.0), 2)
        pending = sum(1 for i in rows if i.status != "paid")
        out.append(
            {
                "student_id": student.id,
                "name": _student_name(student),
                "student_number": student.student_id,
                "admission_number": student.admission_number,
                "class_name": student.school_class.name if student.school_class else None,
                "section_name": student.section.name if student.section else None,
                "admission_date": student.admission_date.isoformat() if student.admission_date else None,
                "invoices": len(rows),
                "invoiced": round(invoiced, 2),
                "paid": round(paid, 2),
                "outstanding": outstanding,
                "pending_invoices": pending,
                "clearance": "cleared" if rows and outstanding <= 0 else ("pending" if rows else "no-invoices"),
            }
        )
    return {"rows": out, "read_only": True}


# --------------------------------------------------- promotion approval


@router.post("/promotion-requests", response_model=PromotionRequestResponse, status_code=201)
def create_promotion_request(
    payload: PromotionRequestCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("submit_promotion")),
):
    """Registrar submits the previewed batch; only an approver may apply it."""
    school_id = _require_school(current_user)
    try:
        PromotionConfirmRequest.model_validate(payload.payload)
    except Exception as exc:  # pydantic ValidationError
        raise HTTPException(status_code=400, detail=f"Invalid promotion payload: {exc}") from exc
    row = PromotionRequest(
        school_id=school_id,
        from_academic_year_id=payload.payload.get("from_academic_year_id"),
        to_academic_year_id=payload.payload.get("to_academic_year_id"),
        payload=payload.payload,
        note=payload.note,
        status="pending",
        requested_by=current_user.id,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _promotion_payload(db, row)


def _promotion_payload(db: Session, row: PromotionRequest) -> dict:
    data = {k: v for k, v in row.__dict__.items() if not k.startswith("_")}
    if row.requested_by_user:
        data["requested_by_name"] = f"{row.requested_by_user.first_name} {row.requested_by_user.last_name}".strip()
    else:
        data["requested_by_name"] = None
    return data


@router.get("/promotion-requests", response_model=list[PromotionRequestResponse])
def list_promotion_requests(
    status_filter: str | None = Query(default=None, alias="status"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_promotion")),
):
    school_id = _require_school(current_user)
    query = db.query(PromotionRequest).filter(PromotionRequest.school_id == school_id)
    if status_filter:
        query = query.filter(PromotionRequest.status == status_filter)
    return [_promotion_payload(db, row) for row in query.order_by(PromotionRequest.id.desc()).limit(100).all()]


@router.post("/promotion-requests/{request_id}/decide", response_model=PromotionRequestResponse)
def decide_promotion_request(
    request_id: int,
    payload: DecisionRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("manage_promotion")),
):
    school_id = _require_school(current_user)
    row = (
        db.query(PromotionRequest)
        .filter(PromotionRequest.id == request_id, PromotionRequest.school_id == school_id)
        .first()
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Request not found")
    if row.status != "pending":
        raise HTTPException(status_code=409, detail=f"Request already {row.status}")

    row.decided_by = current_user.id
    row.decided_at = datetime.now(UTC)
    row.decision_note = payload.note
    if payload.action == "reject":
        row.status = "rejected"
        db.commit()
        db.refresh(row)
        return _promotion_payload(db, row)

    try:
        confirm_request = PromotionConfirmRequest.model_validate(row.payload)
        result = confirm_promotion(db, school_id, confirm_request, current_user)
    except (HTTPException, ValueError) as exc:
        detail = exc.detail if isinstance(exc, HTTPException) else str(exc)
        row.status = "rejected"
        row.decision_note = f"{payload.note or ''} | approval failed: {detail}".strip(" |")
        db.commit()
        db.refresh(row)
        if isinstance(exc, HTTPException):
            raise exc
        raise HTTPException(status_code=400, detail=detail) from exc
    row.status = "approved"
    row.result = result
    db.commit()
    db.refresh(row)
    return _promotion_payload(db, row)


# --------------------------------------------- parent & guardian desk


def _parent_payload(db: Session, parent: Parent) -> dict:
    students = [
        {
            "id": s.id,
            "student_id": s.student_id,
            "admission_number": s.admission_number,
            "name": _student_name(s),
            "class_name": s.school_class.name if s.school_class else None,
            "section_name": s.section.name if s.section else None,
            "enrollment_status": s.enrollment_status,
        }
        for s in parent.students
    ]
    portal_user = db.get(User, parent.user_id) if parent.user_id else None
    return {
        "id": parent.id,
        "first_name": parent.first_name,
        "last_name": parent.last_name,
        "phone": parent.phone,
        "email": parent.email,
        "address": parent.address,
        "cnic": parent.cnic,
        "occupation": parent.occupation,
        "guardian_relationship": parent.guardian_relationship,
        "is_primary": parent.is_primary,
        "family_id": parent.family_id,
        "family_name": parent.family.family_name if parent.family else None,
        "students": students,
        "portal": (
            {
                "active": portal_user.is_active if portal_user else False,
                "username": portal_user.username if portal_user else None,
                "user_id": portal_user.id if portal_user else None,
            }
            if portal_user or parent.user_id
            else {"active": False, "username": None, "user_id": None}
        ),
    }


@router.get("/parents")
def search_parents(
    q: str | None = Query(default=None, description="name or phone search"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_parent")),
):
    school_id = _require_school(current_user)
    query = db.query(Parent).filter(Parent.school_id == school_id)
    if q:
        needle = f"%{q.strip()}%"
        query = query.filter(
            or_(
                Parent.first_name.ilike(needle),
                Parent.last_name.ilike(needle),
                Parent.phone.ilike(needle),
                Parent.cnic.ilike(needle),
                Parent.email.ilike(needle),
            )
        )
    parents = query.order_by(Parent.is_primary.desc(), Parent.id).limit(300).all()
    return [_parent_payload(db, p) for p in parents]


@router.post("/parents", response_model=ParentResponse, status_code=201)
def register_parent(
    payload: ParentCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_parent")),
):
    school_id = _require_school(current_user)
    # Tenant check on any student the registrar tries to link.
    if payload.student_ids:
        count = (
            db.query(func.count(Student.id))
            .filter(Student.id.in_(payload.student_ids), Student.school_id == school_id)
            .scalar()
            or 0
        )
        if count != len(set(payload.student_ids)):
            raise HTTPException(status_code=404, detail="One or more students not found in this school")
    return create_parent(db, payload, school_id=school_id)


@router.post("/parents/{parent_id}/link", response_model=ParentResponse)
def link_students(
    parent_id: int,
    payload: ParentLinkRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_parent")),
):
    school_id = _require_school(current_user)
    parent = get_parent(db, parent_id)
    if parent is None or parent.school_id != school_id:
        raise HTTPException(status_code=404, detail="Parent not found")
    if payload.family_id is not None:
        family = db.get(Family, payload.family_id)
        if family is None or family.school_id != school_id:
            raise HTTPException(status_code=404, detail="Family not found")
        parent.family_id = family.id
    if payload.student_ids:
        students = db.query(Student).filter(Student.id.in_(payload.student_ids), Student.school_id == school_id).all()
        if len(students) != len(set(payload.student_ids)):
            raise HTTPException(status_code=404, detail="One or more students not found in this school")
        linked = {s.id for s in parent.students}
        for student in students:
            if student.id not in linked:
                parent.students.append(student)
    db.commit()
    db.refresh(parent)
    return parent


@router.post("/parents/{parent_id}/portal")
def activate_parent_portal(
    parent_id: int,
    payload: ParentPortalRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_parent")),
):
    """Create (or reuse) the family login so the guardian can sign in."""
    school_id = _require_school(current_user)
    parent = get_parent(db, parent_id)
    if parent is None or parent.school_id != school_id:
        raise HTTPException(status_code=404, detail="Parent not found")
    if parent.user_id:
        raise HTTPException(status_code=409, detail="This guardian already has a portal login")
    school = _school(db, school_id)
    family = db.get(Family, parent.family_id) if parent.family_id else None

    user = None
    if family is not None and family.user_id:
        user = db.get(User, family.user_id)  # one family login, shared
    if user is None:
        if get_user_by_username(db, payload.username):
            raise HTTPException(status_code=409, detail="Username already taken")
        role = get_role_by_name(db, "Parent")
        if role is None:
            raise HTTPException(status_code=500, detail="Parent role is missing")
        user = create_user(
            db,
            UserCreate(
                email=f"{payload.username}@{school.code.lower()}.parents.edu",
                username=payload.username,
                first_name=parent.first_name,
                last_name=parent.last_name,
                phone=parent.phone,
                password=payload.password,
                role_id=role.id,
            ),
            school_id=school_id,
        )
    parent.user_id = user.id
    if family is not None and family.user_id is None:
        family.user_id = user.id
    db.commit()
    return {"message": "Portal activated", "username": user.username, "user_id": user.id}


@router.delete("/parents/{parent_id}/portal")
def deactivate_parent_portal(
    parent_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_parent")),
):
    school_id = _require_school(current_user)
    parent = get_parent(db, parent_id)
    if parent is None or parent.school_id != school_id:
        raise HTTPException(status_code=404, detail="Parent not found")
    user_id = parent.user_id
    parent.user_id = None
    family = db.get(Family, parent.family_id) if parent.family_id else None
    if family is not None and family.user_id == user_id:
        family.user_id = None
    db.commit()
    if user_id:
        still_linked = (
            db.query(Parent.id).filter(Parent.user_id == user_id).first()
            or db.query(Family.id).filter(Family.user_id == user_id).first()
        )
        if not still_linked:
            user = db.get(User, user_id)
            if user is not None and user.id != current_user.id:
                user.is_active = False
                db.commit()
    return {"message": "Portal deactivated"}


@router.get("/changes", response_model=list[StudentChangeResponse])
def recent_changes(
    student_id: int | None = None,
    limit: int = Query(default=100, le=300),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_student")),
):
    school_id = _require_school(current_user)
    query = db.query(StudentChange).filter(StudentChange.school_id == school_id)
    if student_id:
        query = query.filter(StudentChange.student_id == student_id)
    rows = query.order_by(StudentChange.id.desc()).limit(limit).all()
    return [
        {
            **{k: v for k, v in row.__dict__.items() if not k.startswith("_")},
            "changed_by_name": (
                f"{row.changed_by_user.first_name} {row.changed_by_user.last_name}".strip()
                if row.changed_by_user
                else None
            ),
        }
        for row in rows
    ]
