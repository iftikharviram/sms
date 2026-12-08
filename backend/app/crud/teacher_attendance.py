from datetime import date

from sqlalchemy.orm import Session

from app.models.teacher_attendance import TeacherAttendance
from app.schemas.teacher_attendance import TeacherAttendanceCreate, TeacherAttendanceUpdate


def get_teacher_attendance(db: Session, attendance_id: int) -> TeacherAttendance | None:
    return db.query(TeacherAttendance).filter(TeacherAttendance.id == attendance_id).first()


def get_teacher_attendance_by_date(db: Session, teacher_id: int, attendance_date: date, school_id: int) -> TeacherAttendance | None:
    return db.query(TeacherAttendance).filter(
        TeacherAttendance.teacher_id == teacher_id,
        TeacherAttendance.date == attendance_date,
        TeacherAttendance.school_id == school_id,
    ).first()


def get_teacher_attendance_records(db: Session, school_id: int, teacher_id: int | None = None, from_date: date | None = None, to_date: date | None = None, skip: int = 0, limit: int = 100) -> list[TeacherAttendance]:
    query = db.query(TeacherAttendance).filter(TeacherAttendance.school_id == school_id)
    if teacher_id is not None:
        query = query.filter(TeacherAttendance.teacher_id == teacher_id)
    if from_date is not None:
        query = query.filter(TeacherAttendance.date >= from_date)
    if to_date is not None:
        query = query.filter(TeacherAttendance.date <= to_date)
    return query.order_by(TeacherAttendance.date.desc()).offset(skip).limit(limit).all()


def create_teacher_attendance(db: Session, data: TeacherAttendanceCreate, school_id: int) -> TeacherAttendance:
    attendance = TeacherAttendance(**data.model_dump(), school_id=school_id)
    db.add(attendance)
    db.commit()
    db.refresh(attendance)
    return attendance


def update_teacher_attendance(db: Session, attendance: TeacherAttendance, data: TeacherAttendanceUpdate) -> TeacherAttendance:
    update_data = data.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(attendance, field, value)
    db.commit()
    db.refresh(attendance)
    return attendance


def delete_teacher_attendance(db: Session, attendance: TeacherAttendance) -> None:
    db.delete(attendance)
    db.commit()
