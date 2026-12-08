from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_permission
from app.crud.school_day import (
    create_school_day,
    delete_school_day,
    get_school_day,
    get_school_day_by_name,
    get_school_days,
    update_school_day,
)
from app.models.user import User
from app.schemas.school_day import SchoolDayCreate, SchoolDayResponse, SchoolDayUpdate

router = APIRouter(prefix="/school-days", tags=["School Days"])


@router.get("/", response_model=list[SchoolDayResponse])
def list_school_days(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_schoolday")),
):
    return get_school_days(db, school_id=current_user.school_id)


@router.post("/", response_model=SchoolDayResponse, status_code=status.HTTP_201_CREATED)
def create_new_school_day(
    data: SchoolDayCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_schoolday")),
):
    if get_school_day_by_name(db, data.day_name, current_user.school_id):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Day already exists")
    return create_school_day(db, data, school_id=current_user.school_id)


@router.patch("/{day_id}", response_model=SchoolDayResponse)
def update_existing_school_day(
    day_id: int,
    data: SchoolDayUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_schoolday")),
):
    school_day = get_school_day(db, day_id)
    if not school_day or school_day.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Day not found")
    return update_school_day(db, school_day, data)


@router.delete("/{day_id}", response_model=SchoolDayResponse)
def delete_existing_school_day(
    day_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("delete_schoolday")),
):
    school_day = get_school_day(db, day_id)
    if not school_day or school_day.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Day not found")
    delete_school_day(db, school_day)
    return school_day
