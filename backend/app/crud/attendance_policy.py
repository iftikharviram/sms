from sqlalchemy.orm import Session

from app.models.attendance_policy import AttendancePolicy
from app.schemas.attendance_policy import AttendancePolicyCreate, AttendancePolicyUpdate


def get_policy(db: Session, policy_id: int) -> AttendancePolicy | None:
    return db.query(AttendancePolicy).filter(AttendancePolicy.id == policy_id).first()


def get_active_policy(db: Session, school_id: int) -> AttendancePolicy | None:
    return (
        db.query(AttendancePolicy)
        .filter(AttendancePolicy.school_id == school_id, AttendancePolicy.is_active.is_(True))
        .order_by(AttendancePolicy.id.desc())
        .first()
    )


def get_policies(db: Session, school_id: int) -> list[AttendancePolicy]:
    return db.query(AttendancePolicy).filter(AttendancePolicy.school_id == school_id).order_by(AttendancePolicy.id.desc()).all()


def create_policy(db: Session, data: AttendancePolicyCreate, school_id: int) -> AttendancePolicy:
    policy = AttendancePolicy(**data.model_dump(), school_id=school_id)
    db.add(policy)
    db.commit()
    db.refresh(policy)
    return policy


def update_policy(db: Session, policy: AttendancePolicy, data: AttendancePolicyUpdate) -> AttendancePolicy:
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(policy, field, value)
    db.commit()
    db.refresh(policy)
    return policy


def delete_policy(db: Session, policy: AttendancePolicy) -> None:
    db.delete(policy)
    db.commit()