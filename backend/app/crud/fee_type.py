from sqlalchemy.orm import Session

from app.models.fee_type import FeeType
from app.schemas.fee_type import FeeTypeCreate, FeeTypeUpdate


def get_fee_type(db: Session, fee_type_id: int) -> FeeType | None:
    return db.query(FeeType).filter(FeeType.id == fee_type_id).first()


def get_fee_types(db: Session, school_id: int | None = None) -> list[FeeType]:
    query = db.query(FeeType)
    if school_id is not None:
        query = query.filter(FeeType.school_id == school_id)
    return query.all()


def create_fee_type(db: Session, data: FeeTypeCreate, school_id: int) -> FeeType:
    fee_type = FeeType(**data.model_dump(), school_id=school_id)
    db.add(fee_type)
    db.commit()
    db.refresh(fee_type)
    return fee_type


def update_fee_type(db: Session, fee_type: FeeType, data: FeeTypeUpdate) -> FeeType:
    update_data = data.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(fee_type, field, value)
    db.commit()
    db.refresh(fee_type)
    return fee_type


def delete_fee_type(db: Session, fee_type: FeeType) -> None:
    db.delete(fee_type)
    db.commit()
