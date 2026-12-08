from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, require_permission
from app.crud.academic_year import (
    create_academic_year,
    delete_academic_year,
    get_academic_year,
    get_academic_year_by_name,
    get_academic_years,
    get_current_academic_year,
    update_academic_year,
)
from app.models.user import User
from app.schemas.academic_year import AcademicYearCreate, AcademicYearResponse, AcademicYearUpdate

router = APIRouter(prefix="/academic-years", tags=["Academic Years"])


@router.get("/", response_model=list[AcademicYearResponse])
def list_academic_years(
    skip: int = 0, limit: int = 100, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)
):
    return get_academic_years(db, skip=skip, limit=limit, school_id=current_user.school_id)


@router.get("/current", response_model=AcademicYearResponse)
def read_current_academic_year(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    academic_year = get_current_academic_year(db, school_id=current_user.school_id)
    if not academic_year:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No current academic year set")
    return academic_year


@router.get("/{academic_year_id}", response_model=AcademicYearResponse)
def read_academic_year(
    academic_year_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)
):
    academic_year = get_academic_year(db, academic_year_id)
    if not academic_year or academic_year.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Academic year not found")
    return academic_year


@router.post("/", response_model=AcademicYearResponse, status_code=status.HTTP_201_CREATED)
def create_new_academic_year(
    data: AcademicYearCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_academicyear")),
):
    # `school_id` is NOT NULL, so a school-less login (platform superadmin)
    # would otherwise insert a NULL and surface as a confusing 409 from the
    # integrity handler. Say what is actually wrong.
    if current_user.school_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This account has no school. Ask the school's admin to set its academic year.",
        )
    if get_academic_year_by_name(db, data.name, school_id=current_user.school_id):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Academic year name already exists")
    return create_academic_year(db, data, school_id=current_user.school_id)


@router.patch("/{academic_year_id}", response_model=AcademicYearResponse)
def update_existing_academic_year(
    academic_year_id: int,
    data: AcademicYearUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_academicyear")),
):
    academic_year = get_academic_year(db, academic_year_id)
    if not academic_year or academic_year.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Academic year not found")

    # PATCH is partial, so a lone end_date cannot be validated in the schema
    # against a start_date it never saw. Merge over the stored row first - the
    # same invariant the create path enforces.
    start = data.start_date or academic_year.start_date
    end = data.end_date or academic_year.end_date
    if end <= start:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"End date ({end.isoformat()}) must be after the start date ({start.isoformat()})",
        )
    return update_academic_year(db, academic_year, data)


@router.delete("/{academic_year_id}", response_model=AcademicYearResponse)
def delete_existing_academic_year(
    academic_year_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("delete_academicyear")),
):
    academic_year = get_academic_year(db, academic_year_id)
    if not academic_year or academic_year.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Academic year not found")

    from app.models.school_class import SchoolClass

    if db.query(SchoolClass.id).filter(SchoolClass.academic_year_id == academic_year_id).first():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot delete: academic year still has classes. Delete or move those classes first.",
        )
    delete_academic_year(db, academic_year)
    return academic_year
