from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, require_permission
from app.crud.subject import (
    create_subject,
    delete_subject,
    get_subject,
    get_subject_by_code,
    get_subjects,
    update_subject,
)
from app.models.user import User
from app.schemas.subject import SubjectCreate, SubjectResponse, SubjectUpdate

router = APIRouter(prefix="/subjects", tags=["Subjects"])


@router.get("/", response_model=list[SubjectResponse])
def list_subjects(
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_subject")),
):
    return get_subjects(db, skip=skip, limit=limit, school_id=current_user.school_id)


@router.get("/{subject_id}", response_model=SubjectResponse)
def read_subject(
    subject_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("view_subject"))
):
    subject = get_subject(db, subject_id)
    if not subject or subject.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Subject not found")
    return subject


@router.post("/", response_model=SubjectResponse, status_code=status.HTTP_201_CREATED)
def create_new_subject(
    data: SubjectCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_subject")),
):
    if get_subject_by_code(db, data.code, school_id=current_user.school_id):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Subject code already exists")
    return create_subject(db, data, school_id=current_user.school_id)


@router.patch("/{subject_id}", response_model=SubjectResponse)
def update_existing_subject(
    subject_id: int,
    data: SubjectUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_subject")),
):
    subject = get_subject(db, subject_id)
    if not subject or subject.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Subject not found")
    return update_subject(db, subject, data)


@router.delete("/{subject_id}", response_model=SubjectResponse)
def delete_existing_subject(
    subject_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("delete_subject"))
):
    subject = get_subject(db, subject_id)
    if not subject or subject.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Subject not found")
    delete_subject(db, subject)
    return subject
