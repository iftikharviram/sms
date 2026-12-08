from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session, joinedload

from app.core.database import get_db
from app.core.deps import require_permission
from app.crud.section import get_section
from app.crud.section_subject import (
    create_section_subject,
    delete_section_subject,
    get_section_subject,
    get_section_subjects,
    section_subject_exists,
    update_section_subject,
)
from app.models.section_subject import SectionSubject
from app.models.user import User
from app.schemas.section_subject import SectionSubjectCreate, SectionSubjectResponse, SectionSubjectUpdate

router = APIRouter(prefix="/section-subjects", tags=["Section Subjects"])


def _to_response(row: SectionSubject) -> SectionSubjectResponse:
    resp = SectionSubjectResponse.model_validate(row)
    resp.section_name = row.section.name if row.section else None
    resp.class_name = row.section.school_class.name if row.section and row.section.school_class else None
    if row.subject:
        resp.subject_name = row.subject.name
        resp.subject_code = row.subject.code
        resp.subject_weekly_periods = row.subject.weekly_periods
        resp.requires_lab = row.subject.requires_lab
    return resp


def _query(db: Session):
    return db.query(SectionSubject).options(
        joinedload(SectionSubject.section),
        joinedload(SectionSubject.subject),
    )


@router.get("/", response_model=list[SectionSubjectResponse])
def list_section_subjects(
    section_id: int | None = Query(default=None),
    subject_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_section")),
):
    rows = get_section_subjects(db, school_id=current_user.school_id, section_id=section_id, subject_id=subject_id)
    ids = [r.id for r in rows]
    if not ids:
        return []
    loaded = _query(db).filter(SectionSubject.id.in_(ids)).all()
    return [_to_response(r) for r in loaded]


@router.post("/", response_model=SectionSubjectResponse, status_code=status.HTTP_201_CREATED)
def create_new_section_subject(
    data: SectionSubjectCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_section")),
):
    section = get_section(db, data.section_id)
    if not section or section.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Section not found")
    if section_subject_exists(db, current_user.school_id, data.section_id, data.subject_id):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Subject already assigned to this section")
    row = create_section_subject(db, data, school_id=current_user.school_id)
    return _to_response(_query(db).filter(SectionSubject.id == row.id).first())


@router.patch("/{row_id}", response_model=SectionSubjectResponse)
def update_existing_section_subject(
    row_id: int,
    data: SectionSubjectUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_section")),
):
    row = get_section_subject(db, row_id)
    if not row or row.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Section subject not found")
    update_section_subject(db, row, data)
    return _to_response(_query(db).filter(SectionSubject.id == row.id).first())


@router.delete("/{row_id}", response_model=SectionSubjectResponse)
def delete_existing_section_subject(
    row_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_section")),
):
    row = get_section_subject(db, row_id)
    if not row or row.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Section subject not found")
    resp = _to_response(row)
    delete_section_subject(db, row)
    return resp
