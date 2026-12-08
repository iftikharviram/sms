from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_permission
from app.crud.period import create_period, delete_period, get_period, get_period_by_name, get_periods, update_period
from app.models.user import User
from app.schemas.period import PeriodCreate, PeriodResponse, PeriodUpdate

router = APIRouter(prefix="/periods", tags=["Periods"])


@router.get("/", response_model=list[PeriodResponse])
def list_periods(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_period")),
):
    return get_periods(db, school_id=current_user.school_id)


@router.post("/", response_model=PeriodResponse, status_code=status.HTTP_201_CREATED)
def create_new_period(
    data: PeriodCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_period")),
):
    if get_period_by_name(db, data.name, current_user.school_id):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Period name already exists")
    return create_period(db, data, school_id=current_user.school_id)


@router.patch("/{period_id}", response_model=PeriodResponse)
def update_existing_period(
    period_id: int,
    data: PeriodUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_period")),
):
    period = get_period(db, period_id)
    if not period or period.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Period not found")
    return update_period(db, period, data)


@router.delete("/{period_id}", response_model=PeriodResponse)
def delete_existing_period(
    period_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("delete_period")),
):
    period = get_period(db, period_id)
    if not period or period.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Period not found")
    delete_period(db, period)
    return period
