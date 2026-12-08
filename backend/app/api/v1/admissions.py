"""New Student Admission: the five-step application and its workflow.

draft -> submitted -> under_review -> approved -> enrolled (or rejected).
Approval materialises the student record; whether the Registrar may approve
directly or the Principal must sign off is a per-school setting.
"""

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.deps import require_permission
from app.models.admission import StudentAdmission
from app.models.school import School
from app.models.student_document import StudentDocument
from app.models.user import User
from app.schemas.admission import (
    AdmissionActionRequest,
    AdmissionCreate,
    AdmissionDocumentResponse,
    AdmissionResponse,
    AdmissionUpdate,
)
from app.services import admissions as service

router = APIRouter(prefix="/admissions", tags=["Student Admissions"])

ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".pdf"}


def _require_school(user: User) -> int:
    if user.school_id is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="School context required")
    return user.school_id


def _has_perm(user: User, codename: str) -> bool:
    if user.is_superuser:
        return True
    return user.has_permission(codename)


def _school(db: Session, school_id: int) -> School:
    school = db.get(School, school_id)
    if school is None:
        raise HTTPException(status_code=404, detail="School not found")
    return school


# ------------------------------------------------------------- reads


@router.get("/sections/seats", response_model=list[dict])
def section_seats(
    class_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_section")),
):
    """Capacity / occupied / free seats per section (allocation + step 3)."""
    school_id = _require_school(current_user)
    return service.seat_options(db, school_id, class_id)


@router.get("/", response_model=list[AdmissionResponse])
def list_admissions(
    status_filter: str | None = Query(default=None, alias="status"),
    class_id: int | None = None,
    academic_year_id: int | None = None,
    q: str | None = None,
    limit: int = Query(default=200, le=500),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_admission")),
):
    school_id = _require_school(current_user)
    query = db.query(StudentAdmission).filter(StudentAdmission.school_id == school_id)
    if status_filter:
        query = query.filter(StudentAdmission.status == status_filter)
    if class_id:
        query = query.filter(StudentAdmission.class_id == class_id)
    if academic_year_id:
        query = query.filter(StudentAdmission.academic_year_id == academic_year_id)
    if q:
        like = f"%{q.strip()}%"
        query = query.filter(
            StudentAdmission.first_name.ilike(like) | StudentAdmission.last_name.ilike(like)
            | StudentAdmission.admission_number.ilike(like)
            | StudentAdmission.father_name.ilike(like)
        )
    return query.order_by(StudentAdmission.id.desc()).limit(limit).all()


@router.get("/{admission_id}", response_model=AdmissionResponse)
def read_admission(
    admission_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_admission")),
):
    return service.get_admission(db, _require_school(current_user), admission_id)


# ------------------------------------------------------------ writes


@router.post("/", response_model=AdmissionResponse, status_code=status.HTTP_201_CREATED)
def create_admission(
    payload: AdmissionCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_admission")),
):
    school_id = _require_school(current_user)
    return service.create_admission(db, _school(db, school_id), current_user, payload)


@router.put("/{admission_id}", response_model=AdmissionResponse)
def update_admission(
    admission_id: int,
    payload: AdmissionUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_admission")),
):
    admission = service.get_admission(db, _require_school(current_user), admission_id)
    return service.update_admission(db, admission, payload)


@router.post("/{admission_id}/submit", response_model=AdmissionResponse)
def submit_admission(
    admission_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_admission")),
):
    admission = service.get_admission(db, _require_school(current_user), admission_id)
    return service.transition(db, admission, "submitted", current_user)


@router.post("/{admission_id}/review", response_model=AdmissionResponse)
def review_admission(
    admission_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_admission")),
):
    admission = service.get_admission(db, _require_school(current_user), admission_id)
    return service.transition(db, admission, "under_review", current_user)


@router.post("/{admission_id}/approve", response_model=AdmissionResponse)
def approve_admission(
    admission_id: int,
    payload: AdmissionActionRequest | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("approve_admission")),
):
    school_id = _require_school(current_user)
    school = _school(db, school_id)
    # School config: when approvals must come from the top, only a holder of
    # `manage_admission` (Principal / School Admin) may approve.
    if school.admission_requires_approval and not _has_perm(current_user, "manage_admission"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This school requires Principal/Admin approval for admissions",
        )
    admission = service.get_admission(db, school_id, admission_id)
    if payload and payload.note:
        admission.review_notes = payload.note
        db.commit()
    return service.approve_admission(db, school, admission, current_user)


@router.post("/{admission_id}/reject", response_model=AdmissionResponse)
def reject_admission(
    admission_id: int,
    payload: AdmissionActionRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("approve_admission")),
):
    school_id = _require_school(current_user)
    if _school(db, school_id).admission_requires_approval and not _has_perm(current_user, "manage_admission"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This school requires Principal/Admin approval for admissions",
        )
    admission = service.get_admission(db, school_id, admission_id)
    return service.reject_admission(db, admission, current_user, payload.reason)


@router.post("/{admission_id}/enroll", response_model=AdmissionResponse)
def enroll_admission(
    admission_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("approve_admission")),
):
    admission = service.get_admission(db, _require_school(current_user), admission_id)
    return service.enroll_admission(db, admission, current_user)


# ----------------------------------------------------------- documents


@router.post("/{admission_id}/documents", response_model=AdmissionDocumentResponse, status_code=status.HTTP_201_CREATED)
async def upload_document(
    admission_id: int,
    file: UploadFile = File(...),
    document_type: str = Form(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_studentdocument")),
):
    school_id = _require_school(current_user)
    admission = service.get_admission(db, school_id, admission_id)
    if admission.status in ("approved", "enrolled", "rejected"):
        raise HTTPException(status_code=409, detail="This application is already final")
    if admission.student_id:
        raise HTTPException(status_code=409, detail="Use the student's record for further documents")

    ext = (file.filename or "").rsplit(".", 1)
    suffix = f".{ext[-1].lower()}" if len(ext) > 1 else ""
    if suffix not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail=f"Invalid file type. Allowed: {', '.join(sorted(ALLOWED_EXTENSIONS))}")
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Empty file")
    if len(content) > 10 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Document must be smaller than 10MB")

    import uuid
    from pathlib import Path

    upload_dir = Path(settings.UPLOAD_DIR) / "admissions" / str(school_id)
    upload_dir.mkdir(parents=True, exist_ok=True)
    stored = f"{uuid.uuid4().hex}{suffix}"
    (upload_dir / stored).write_bytes(content)

    document = StudentDocument(
        student_id=None,  # linked when the application is approved
        school_id=school_id,
        admission_id=admission.id,
        document_type=document_type,
        document_url=f"/uploads/admissions/{school_id}/{stored}",
        file_name=file.filename,
        status="pending",
    )
    db.add(document)
    db.commit()
    db.refresh(document)
    return document


@router.get("/{admission_id}/documents", response_model=list[AdmissionDocumentResponse])
def list_documents(
    admission_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_studentdocument")),
):
    admission = service.get_admission(db, _require_school(current_user), admission_id)
    return (
        db.query(StudentDocument)
        .filter(StudentDocument.admission_id == admission.id)
        .order_by(StudentDocument.id)
        .all()
    )
