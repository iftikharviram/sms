from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_permission
from app.crud.board_fee import (
    create_board_fee_schedule,
    delete_board_fee_schedule,
    get_board_fee_schedule,
    get_board_fee_schedules,
    update_board_fee_schedule,
)
from app.crud.fee_operations import generate_board_fee_invoices
from app.models.user import User
from app.schemas.board_fee_schedule import BoardFeeScheduleCreate, BoardFeeScheduleResponse, BoardFeeScheduleUpdate
from app.schemas.fee_operations import GenerateResult

router = APIRouter(prefix="/board-fee-schedules", tags=["Board Fee Schedules"])


def _to_response(schedule) -> BoardFeeScheduleResponse:
    resp = BoardFeeScheduleResponse.model_validate(schedule)
    resp.class_name = schedule.school_class.name if schedule.school_class else None
    return resp


@router.get("/", response_model=list[BoardFeeScheduleResponse])
def list_board_fee_schedules(
    db: Session = Depends(get_db), current_user: User = Depends(require_permission("view_boardfee"))
):
    return [_to_response(s) for s in get_board_fee_schedules(db, school_id=current_user.school_id)]


@router.get("/{schedule_id}", response_model=BoardFeeScheduleResponse)
def read_board_fee_schedule(
    schedule_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("view_boardfee"))
):
    schedule = get_board_fee_schedule(db, schedule_id)
    if not schedule or schedule.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Board fee schedule not found")
    return _to_response(schedule)


@router.post("/", response_model=BoardFeeScheduleResponse, status_code=status.HTTP_201_CREATED)
def create_new_board_fee_schedule(
    data: BoardFeeScheduleCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_boardfee")),
):
    schedule = create_board_fee_schedule(db, data, school_id=current_user.school_id)
    return _to_response(get_board_fee_schedule(db, schedule.id))


@router.post("/{schedule_id}/generate", response_model=GenerateResult)
def generate_board_fee_invoice(
    schedule_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("generate_feeinvoice")),
):
    schedule = get_board_fee_schedule(db, schedule_id)
    if not schedule or schedule.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Board fee schedule not found")
    return generate_board_fee_invoices(db, schedule, current_user.school_id)


@router.patch("/{schedule_id}", response_model=BoardFeeScheduleResponse)
def update_existing_board_fee_schedule(
    schedule_id: int,
    data: BoardFeeScheduleUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_boardfee")),
):
    schedule = get_board_fee_schedule(db, schedule_id)
    if not schedule or schedule.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Board fee schedule not found")
    return _to_response(update_board_fee_schedule(db, schedule, data))


@router.delete("/{schedule_id}", response_model=BoardFeeScheduleResponse)
def delete_existing_board_fee_schedule(
    schedule_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("delete_boardfee"))
):
    schedule = get_board_fee_schedule(db, schedule_id)
    if not schedule or schedule.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Board fee schedule not found")
    delete_board_fee_schedule(db, schedule)
    return _to_response(schedule)
