from datetime import UTC, date, datetime

from sqlalchemy.orm import Session

from app.models.leave_application import LeaveApplication
from app.schemas.leave_application import LeaveApplicationCreate


def get_leave_application(db: Session, application_id: int) -> LeaveApplication | None:
    return db.query(LeaveApplication).filter(LeaveApplication.id == application_id).first()


def get_leave_applications(
    db: Session,
    school_id: int,
    student_id: int | None = None,
    section_id: int | None = None,
    section_ids: list[int] | None = None,
    status_filter: str | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
    skip: int = 0,
    limit: int = 100,
) -> list[LeaveApplication]:
    query = db.query(LeaveApplication).filter(LeaveApplication.school_id == school_id)
    if student_id is not None:
        query = query.filter(LeaveApplication.student_id == student_id)
    if section_id is not None:
        query = query.filter(LeaveApplication.section_id == section_id)
    if section_ids is not None:
        query = query.filter(LeaveApplication.section_id.in_(section_ids))
    if status_filter is not None:
        query = query.filter(LeaveApplication.status == status_filter)
    if from_date is not None:
        query = query.filter(LeaveApplication.to_date >= from_date)
    if to_date is not None:
        query = query.filter(LeaveApplication.from_date <= to_date)
    # Pending first, then newest. The `.desc()` on the boolean matters: without
    # it Postgres sorts False before True and a long history pushes the pending
    # rows - the ones someone still has to act on - past the limit.
    return (
        query.order_by(
            (LeaveApplication.status == "pending").desc(),
            LeaveApplication.created_at.desc(),
        )
        .offset(skip)
        .limit(limit)
        .all()
    )


def has_overlapping_application(
    db: Session,
    student_id: int,
    from_date: date,
    to_date: date,
    exclude_id: int | None = None,
) -> bool:
    query = db.query(LeaveApplication).filter(
        LeaveApplication.student_id == student_id,
        LeaveApplication.status.in_(["pending", "approved"]),
        LeaveApplication.from_date <= to_date,
        LeaveApplication.to_date >= from_date,
    )
    if exclude_id is not None:
        query = query.filter(LeaveApplication.id != exclude_id)
    return query.first() is not None


def create_leave_application(
    db: Session,
    data: LeaveApplicationCreate,
    school_id: int,
    academic_year_id: int,
    applied_by: int,
    applicant_type: str,
) -> LeaveApplication:
    from app.models.student import Student

    student = db.query(Student).filter(Student.id == data.student_id).first()
    application = LeaveApplication(
        student_id=data.student_id,
        academic_year_id=academic_year_id,
        class_id=student.class_id if student else None,
        section_id=student.section_id if student else None,
        school_id=school_id,
        applied_by=applied_by,
        applicant_type=applicant_type,
        from_date=data.from_date,
        to_date=data.to_date,
        reason=data.reason,
        attachment=data.attachment,
        status="pending",
    )
    db.add(application)
    db.commit()
    db.refresh(application)
    return application


def review_leave_application(
    db: Session,
    application: LeaveApplication,
    new_status: str,
    reviewer_id: int,
    remarks: str | None = None,
) -> LeaveApplication:
    application.status = new_status
    application.reviewed_by = reviewer_id
    application.reviewed_at = datetime.now(UTC)
    if remarks:
        application.review_remarks = remarks
    db.commit()
    db.refresh(application)
    return application


def cancel_leave_application(db: Session, application: LeaveApplication) -> LeaveApplication:
    application.status = "cancelled"
    db.commit()
    db.refresh(application)
    return application
