import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.deps import get_current_user, require_permission
from app.crud.family import get_family
from app.crud.student import create_student, delete_student, get_student, get_students, update_student
from app.crud.student_document import (
    create_student_document,
    delete_student_document,
    get_student_document,
    get_student_documents,
    update_student_document,
)
from app.models.user import User
from app.schemas.student import MyChildResponse, StudentCreate, StudentPerformanceItem, StudentResponse, StudentUpdate
from app.schemas.student_document import StudentDocumentCreate, StudentDocumentResponse, StudentDocumentUpdate

router = APIRouter(prefix="/students", tags=["Students"])

ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".webp"}


@router.get("/", response_model=list[StudentResponse])
def list_students(
    skip: int = 0,
    limit: int = 100,
    class_id: int | None = None,
    section_id: int | None = None,
    q: str | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_student")),
):
    # A teacher only ever lists the students of the sections they teach.
    from app.services.visibility import teacher_section_scope

    allowed_sections = teacher_section_scope(db, current_user)
    if allowed_sections is not None:
        if section_id is not None and section_id not in allowed_sections:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You can only view students in your assigned classes",
            )
        if not allowed_sections:
            return []
        return get_students(
            db,
            skip=skip,
            limit=limit,
            school_id=current_user.school_id,
            class_id=class_id,
            section_id=section_id,
            section_ids=sorted(allowed_sections),
            q=q,
        )
    return get_students(
        db,
        skip=skip,
        limit=limit,
        school_id=current_user.school_id,
        class_id=class_id,
        section_id=section_id,
        q=q,
    )


@router.get("/my-children", response_model=list[MyChildResponse])
def my_children(db: Session = Depends(get_db), current_user: User = Depends(require_permission("view_ownstudent"))):
    from app.services.leave import get_children_for_user, get_family_for_user, get_parent_for_user

    # Parents and family logins only - a student's own record is /students/me.
    if not (get_parent_for_user(db, current_user.id) or get_family_for_user(db, current_user.id)):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only parents can view their children")

    # A family the school admin just created may have no children linked yet -
    # that is an empty list, not a permission error.
    children = get_children_for_user(db, current_user.id)
    return [
        MyChildResponse(
            id=s.id,
            student_id=s.student_id,
            first_name=s.first_name,
            last_name=s.last_name,
            roll_number=s.roll_number,
            photo=s.photo,
            class_id=s.class_id,
            section_id=s.section_id,
            enrollment_status=s.enrollment_status,
            class_name=s.school_class.name if s.school_class else None,
            section_name=s.section.name if s.section else None,
        )
        for s in children
        if s.enrollment_status == "active"
    ]


@router.get("/me", response_model=MyChildResponse)
def my_student_profile(
    db: Session = Depends(get_db), current_user: User = Depends(require_permission("view_ownstudent"))
):
    from app.services.leave import get_student_for_user

    student = get_student_for_user(db, current_user.id)
    if not student:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only students can view their profile")
    return MyChildResponse(
        id=student.id,
        student_id=student.student_id,
        first_name=student.first_name,
        last_name=student.last_name,
        roll_number=student.roll_number,
        photo=student.photo,
        class_id=student.class_id,
        section_id=student.section_id,
        enrollment_status=student.enrollment_status,
        class_name=student.school_class.name if student.school_class else None,
        section_name=student.section.name if student.section else None,
    )


@router.get("/performance", response_model=list[StudentPerformanceItem])
def list_student_performance(
    class_id: int | None = None,
    section_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_student")),
):
    """Attendance %, published-exam average, homework completion, penalties and
    open risk alerts for every student this login may see (a teacher's watchlist
    is limited to the sections they teach).
    """
    from sqlalchemy import case, func

    from app.models.attendance import AttendanceDetail
    from app.models.exam import Exam
    from app.models.homework import Homework
    from app.models.homework_submission import HomeworkSubmission
    from app.models.result import Result
    from app.models.student_penalty import StudentPenalty
    from app.models.student_risk_alert import StudentRiskAlert
    from app.services.visibility import teacher_section_scope

    allowed_sections = teacher_section_scope(db, current_user)
    if allowed_sections is not None:
        if section_id is not None and section_id not in allowed_sections:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="You can only view students in your assigned classes"
            )
        if not allowed_sections:
            return []
        section_filter = sorted(allowed_sections)
    else:
        section_filter = None

    students = get_students(
        db,
        limit=500,
        school_id=current_user.school_id,
        class_id=class_id,
        section_id=section_id,
        section_ids=section_filter,
    )
    ids = [s.id for s in students]
    if not ids:
        return []

    attendance: dict[int, dict] = {}
    for student_id, total, absent in (
        db.query(
            AttendanceDetail.student_id,
            func.count(AttendanceDetail.id),
            func.sum(case((AttendanceDetail.status == "absent", 1), else_=0)),
        )
        .filter(AttendanceDetail.student_id.in_(ids))
        .group_by(AttendanceDetail.student_id)
        .all()
    ):
        attendance[student_id] = {"total": total, "absent": int(absent or 0)}

    averages: dict[int, tuple[float, int]] = {}
    for student_id, avg, count in (
        db.query(Result.student_id, func.avg(Result.percentage), func.count(Result.id))
        .join(Exam, Exam.id == Result.exam_id)
        .filter(Result.student_id.in_(ids), Exam.school_id == current_user.school_id, Exam.is_published.is_(True))
        .group_by(Result.student_id)
        .all()
    ):
        averages[student_id] = (float(avg or 0.0), int(count))

    submitted: dict[int, int] = {}
    for student_id, count in (
        db.query(HomeworkSubmission.student_id, func.count(HomeworkSubmission.id))
        .filter(HomeworkSubmission.student_id.in_(ids))
        .group_by(HomeworkSubmission.student_id)
        .all()
    ):
        submitted[student_id] = count

    assigned: dict[tuple[int | None, int | None], int] = {}
    for class_key, section_key, count in (
        db.query(Homework.class_id, Homework.section_id, func.count(Homework.id))
        .filter(
            Homework.school_id == current_user.school_id,
            Homework.class_id.in_([s.class_id for s in students if s.class_id is not None] or [-1]),
            Homework.section_id.in_([s.section_id for s in students if s.section_id is not None] or [-1]),
        )
        .group_by(Homework.class_id, Homework.section_id)
        .all()
    ):
        assigned[(class_key, section_key)] = count

    penalties: dict[int, int] = {}
    for student_id, count in (
        db.query(StudentPenalty.student_id, func.count(StudentPenalty.id))
        .filter(StudentPenalty.student_id.in_(ids), StudentPenalty.school_id == current_user.school_id)
        .group_by(StudentPenalty.student_id)
        .all()
    ):
        penalties[student_id] = count

    risks: dict[int, int] = {}
    for student_id, count in (
        db.query(StudentRiskAlert.student_id, func.count(StudentRiskAlert.id))
        .filter(
            StudentRiskAlert.student_id.in_(ids),
            StudentRiskAlert.school_id == current_user.school_id,
            StudentRiskAlert.status == "open",
        )
        .group_by(StudentRiskAlert.student_id)
        .all()
    ):
        risks[student_id] = count

    items = []
    for student in students:
        att = attendance.get(student.id, {"total": 0, "absent": 0})
        avg, results_count = averages.get(student.id, (None, 0))
        items.append(
            StudentPerformanceItem(
                id=student.id,
                student_no=student.student_id,
                first_name=student.first_name,
                last_name=student.last_name,
                roll_number=student.roll_number,
                photo=student.photo,
                class_id=student.class_id,
                class_name=student.school_class.name if student.school_class else None,
                section_id=student.section_id,
                section_name=student.section.name if student.section else None,
                attendance_total=att["total"],
                attendance_absent=att["absent"],
                attendance_percentage=(
                    round(100.0 * (att["total"] - att["absent"]) / att["total"], 1) if att["total"] else None
                ),
                average_percentage=round(avg, 1) if avg is not None else None,
                results_count=results_count,
                homework_assigned=assigned.get((student.class_id, student.section_id), 0),
                homework_submitted=submitted.get(student.id, 0),
                penalties=penalties.get(student.id, 0),
                open_risk_alerts=risks.get(student.id, 0),
            )
        )
    return items


@router.get("/{student_id}", response_model=StudentResponse)
def read_student(
    student_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("view_student"))
):
    student = get_student(db, student_id)
    if not student or student.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Student not found")
    from app.services.visibility import can_view_student

    if not can_view_student(db, current_user, student):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="You can only view students in your assigned classes"
        )
    return student


@router.post("/", response_model=StudentResponse, status_code=status.HTTP_201_CREATED)
def create_new_student(
    data: StudentCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_student")),
):
    if data.family_id is not None:
        family = get_family(db, data.family_id)
        if not family or family.school_id != current_user.school_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Family not found")
    if data.transport is not None:
        from app.crud.transport import validate_transport_input

        try:
            validate_transport_input(db, current_user.school_id, data.transport)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    student = create_student(db, data, school_id=current_user.school_id)
    # Registrar Portal change history: who created the record, and when.
    if current_user.school_id:
        from app.services.admissions import log_student_change

        log_student_change(
            db,
            current_user.school_id,
            student.id,
            current_user,
            "admission",
            {"created": True, "admission_number": student.admission_number},
            note="Student record created",
        )
        db.commit()
    return student


@router.patch("/{student_id}", response_model=StudentResponse)
def update_existing_student(
    student_id: int,
    data: StudentUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_student")),
):
    student = get_student(db, student_id)
    if not student or student.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Student not found")
    if data.family_id is not None:
        family = get_family(db, data.family_id)
        if not family or family.school_id != current_user.school_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Family not found")

    from datetime import date as _date
    from datetime import datetime as _datetime

    supplied = data.model_dump(exclude_unset=True)
    before = {k: getattr(student, k) for k in supplied if k not in ("parent_ids",) and hasattr(student, k)}
    updated = update_student(db, student, data)

    def _jsonable(value):
        return value.isoformat() if isinstance(value, (_date, _datetime)) else value

    changed = {
        key: {"from": _jsonable(old), "to": _jsonable(getattr(updated, key))}
        for key, old in before.items()
        if old != getattr(updated, key)
    }
    if (changed or "parent_ids" in supplied) and current_user.school_id:
        from app.services.admissions import log_student_change

        if "class_id" in changed or "section_id" in changed:
            section = "allocation"
        elif any(key.startswith(("father_", "mother_")) for key in changed) or "parent_ids" in supplied:
            section = "guardian"
        elif "address" in changed:
            section = "address"
        elif "enrollment_status" in changed:
            section = "status"
        else:
            section = "personal"
        log_student_change(
            db,
            current_user.school_id,
            updated.id,
            current_user,
            section,
            changed or {"parent_ids": supplied.get("parent_ids")},
            note="Student record updated",
        )
        db.commit()
    return updated


@router.delete("/{student_id}")
def delete_existing_student(
    student_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("delete_student"))
):
    student = get_student(db, student_id)
    if not student or student.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Student not found")
    from app.models.attendance import AttendanceDetail
    from app.models.exam_result import ExamResult
    from app.models.fee_invoice import FeeInvoice
    from app.models.leave_application import LeaveApplication
    from app.models.result import Result
    from app.models.student_penalty import StudentPenalty

    history = {
        "attendance": db.query(AttendanceDetail.id).filter(AttendanceDetail.student_id == student_id).first(),
        "fee invoices": db.query(FeeInvoice.id).filter(FeeInvoice.student_id == student_id).first(),
        "penalties": db.query(StudentPenalty.id).filter(StudentPenalty.student_id == student_id).first(),
        "exam marks": db.query(ExamResult.id).filter(ExamResult.student_id == student_id).first(),
        "results": db.query(Result.id).filter(Result.student_id == student_id).first(),
        "leave applications": db.query(LeaveApplication.id).filter(LeaveApplication.student_id == student_id).first(),
    }
    attached = [name for name, found in history.items() if found]
    if attached:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot delete: student has linked {', '.join(attached)}. Mark the student inactive instead.",
        )
    delete_student(db, student)
    return {"message": "Student deleted"}


@router.post("/{student_id}/photo", response_model=StudentResponse)
def upload_student_photo(
    student_id: int,
    file: UploadFile,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_student")),
):
    student = get_student(db, student_id)
    if not student or student.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Student not found")

    ext = Path(file.filename).suffix.lower() if file.filename else ""
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail=f"Invalid file type. Allowed: {', '.join(ALLOWED_EXTENSIONS)}")

    upload_dir = Path(settings.UPLOAD_DIR) / "students"
    upload_dir.mkdir(parents=True, exist_ok=True)

    filename = f"{uuid.uuid4().hex}{ext}"
    filepath = upload_dir / filename

    content = file.file.read()
    filepath.write_bytes(content)

    student.photo = f"/uploads/students/{filename}"
    db.commit()
    db.refresh(student)
    return student


@router.get("/{student_id}/documents", response_model=list[StudentDocumentResponse])
def list_student_documents(
    student_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("view_student"))
):
    student = get_student(db, student_id)
    if not student or student.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Student not found")
    return get_student_documents(db, student_id)


@router.post("/{student_id}/documents", response_model=StudentDocumentResponse, status_code=status.HTTP_201_CREATED)
def create_new_student_document(
    student_id: int,
    data: StudentDocumentCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_student")),
):
    student = get_student(db, student_id)
    if not student or student.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Student not found")
    return create_student_document(db, data, student_id=student_id)


@router.delete("/{student_id}/documents/{document_id}")
def delete_existing_student_document(
    student_id: int,
    document_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_student")),
):
    student = get_student(db, student_id)
    if not student or student.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Student not found")
    document = get_student_document(db, document_id)
    if not document or document.student_id != student_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
    delete_student_document(db, document)
    return {"message": "Document deleted"}
