from sqlalchemy.orm import Session

from app.models.room import Room
from app.schemas.room import RoomCreate, RoomUpdate


def get_room(db: Session, room_id: int) -> Room | None:
    return db.query(Room).filter(Room.id == room_id).first()


def get_room_by_name(db: Session, room_name: str, school_id: int) -> Room | None:
    return db.query(Room).filter(Room.room_name == room_name, Room.school_id == school_id).first()


def get_rooms(db: Session, school_id: int | None = None, active_only: bool = False) -> list[Room]:
    query = db.query(Room)
    if school_id is not None:
        query = query.filter(Room.school_id == school_id)
    if active_only:
        query = query.filter(Room.is_active.is_(True))
    return query.order_by(Room.room_name).all()


def create_room(db: Session, data: RoomCreate, school_id: int) -> Room:
    room = Room(**data.model_dump(), school_id=school_id)
    db.add(room)
    db.commit()
    db.refresh(room)
    return room


def update_room(db: Session, room: Room, data: RoomUpdate) -> Room:
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(room, field, value)
    db.commit()
    db.refresh(room)
    return room


def delete_room(db: Session, room: Room) -> None:
    db.delete(room)
    db.commit()
