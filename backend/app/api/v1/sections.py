from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, require_permission
from app.crud.section import (
    create_section,
    delete_section,
    get_section,
    get_sections,
    get_sections_by_class,
    update_section,
)
from app.models.section import Section
from app.models.user import User
from app.schemas.section import SectionCreate, SectionResponse, SectionUpdate

router = APIRouter(prefix="/sections", tags=["Sections"])


def _to_response(section: Section) -> SectionResponse:
    resp = SectionResponse.model_validate(section)
    resp.room_name = section.room.room_name if section.room else None
    return resp


@router.get("/", response_model=list[SectionResponse])
def list_sections(
    skip: int = 0,
    limit: int = 100,
    class_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_section")),
):
    if class_id:
        return [_to_response(s) for s in get_sections_by_class(db, class_id, school_id=current_user.school_id)]
    return [_to_response(s) for s in get_sections(db, skip=skip, limit=limit, school_id=current_user.school_id)]


@router.get("/{section_id}", response_model=SectionResponse)
def read_section(
    section_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("view_section"))
):
    section = get_section(db, section_id)
    if not section or section.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Section not found")
    return _to_response(section)


@router.post("/", response_model=SectionResponse, status_code=status.HTTP_201_CREATED)
def create_new_section(
    data: SectionCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_section")),
):
    return _to_response(create_section(db, data, school_id=current_user.school_id))


@router.patch("/{section_id}", response_model=SectionResponse)
def update_existing_section(
    section_id: int,
    data: SectionUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_section")),
):
    section = get_section(db, section_id)
    if not section or section.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Section not found")
    return _to_response(update_section(db, section, data))


@router.delete("/{section_id}", response_model=SectionResponse)
def delete_existing_section(
    section_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("delete_section"))
):
    section = get_section(db, section_id)
    if not section or section.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Section not found")
    from app.models.attendance import Attendance
    from app.models.student import Student

    if db.query(Student.id).filter(Student.section_id == section_id).first():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Cannot delete: section still has enrolled students"
        )
    if db.query(Attendance.id).filter(Attendance.section_id == section_id).first():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Cannot delete: section has attendance history"
        )
    delete_section(db, section)
    return _to_response(section)
