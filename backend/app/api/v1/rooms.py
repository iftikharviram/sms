from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_permission
from app.crud.room import create_room, delete_room, get_room, get_room_by_name, get_rooms, update_room
from app.models.user import User
from app.schemas.room import RoomCreate, RoomResponse, RoomUpdate

router = APIRouter(prefix="/rooms", tags=["Rooms"])


@router.get("/", response_model=list[RoomResponse])
def list_rooms(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_room")),
):
    return get_rooms(db, school_id=current_user.school_id)


@router.get("/{room_id}", response_model=RoomResponse)
def read_room(
    room_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_room")),
):
    room = get_room(db, room_id)
    if not room or room.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Room not found")
    return room


@router.post("/", response_model=RoomResponse, status_code=status.HTTP_201_CREATED)
def create_new_room(
    data: RoomCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_room")),
):
    if get_room_by_name(db, data.room_name, current_user.school_id):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Room name already exists")
    return create_room(db, data, school_id=current_user.school_id)


@router.patch("/{room_id}", response_model=RoomResponse)
def update_existing_room(
    room_id: int,
    data: RoomUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_room")),
):
    room = get_room(db, room_id)
    if not room or room.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Room not found")
    return update_room(db, room, data)


@router.delete("/{room_id}", response_model=RoomResponse)
def delete_existing_room(
    room_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("delete_room")),
):
    room = get_room(db, room_id)
    if not room or room.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Room not found")
    delete_room(db, room)
    return room
