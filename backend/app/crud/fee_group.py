from sqlalchemy.orm import Session, joinedload

from app.models.fee_group import FeeGroup, fee_group_classes
from app.models.school_class import SchoolClass
from app.schemas.fee_group import FeeGroupCreate, FeeGroupUpdate


def get_fee_group(db: Session, fee_group_id: int) -> FeeGroup | None:
    return (
        db.query(FeeGroup)
        .options(joinedload(FeeGroup.classes), joinedload(FeeGroup.academic_year), joinedload(FeeGroup.structures))
        .filter(FeeGroup.id == fee_group_id)
        .first()
    )


def get_fee_groups(db: Session, school_id: int | None = None, academic_year_id: int | None = None) -> list[FeeGroup]:
    query = db.query(FeeGroup).options(
        joinedload(FeeGroup.classes), joinedload(FeeGroup.academic_year), joinedload(FeeGroup.structures)
    )
    if school_id is not None:
        query = query.filter(FeeGroup.school_id == school_id)
    if academic_year_id is not None:
        query = query.filter(FeeGroup.academic_year_id == academic_year_id)
    return query.order_by(FeeGroup.name).all()


def get_fee_group_for_class(db: Session, class_id: int, academic_year_id: int, school_id: int) -> FeeGroup | None:
    return (
        db.query(FeeGroup)
        .join(fee_group_classes, fee_group_classes.c.fee_group_id == FeeGroup.id)
        .filter(
            fee_group_classes.c.class_id == class_id,
            FeeGroup.academic_year_id == academic_year_id,
            FeeGroup.school_id == school_id,
        )
        .first()
    )


def create_fee_group(db: Session, data: FeeGroupCreate, school_id: int) -> FeeGroup:
    class_ids = data.class_ids or []
    create_data = data.model_dump(exclude={"class_ids"})
    fee_group = FeeGroup(**create_data, school_id=school_id)
    if class_ids:
        fee_group.classes = db.query(SchoolClass).filter(SchoolClass.id.in_(class_ids), SchoolClass.school_id == school_id).all()
    db.add(fee_group)
    db.commit()
    db.refresh(fee_group)
    return fee_group


def update_fee_group(db: Session, fee_group: FeeGroup, data: FeeGroupUpdate) -> FeeGroup:
    update_data = data.model_dump(exclude_unset=True)
    if "class_ids" in update_data:
        class_ids = update_data.pop("class_ids")
        if class_ids is not None:
            fee_group.classes = db.query(SchoolClass).filter(SchoolClass.id.in_(class_ids), SchoolClass.school_id == fee_group.school_id).all()
    for field, value in update_data.items():
        setattr(fee_group, field, value)
    db.commit()
    db.refresh(fee_group)
    return fee_group


def set_fee_group_classes(db: Session, fee_group: FeeGroup, class_ids: list[int]) -> FeeGroup:
    fee_group.classes = db.query(SchoolClass).filter(SchoolClass.id.in_(class_ids), SchoolClass.school_id == fee_group.school_id).all()
    db.commit()
    db.refresh(fee_group)
    return fee_group


def delete_fee_group(db: Session, fee_group: FeeGroup) -> None:
    db.delete(fee_group)
    db.commit()