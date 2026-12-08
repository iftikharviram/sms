from datetime import date

from sqlalchemy.orm import Session

from app.crud.attendance_policy import get_active_policy
from app.crud.notification import create_notification
from app.models.student import Student
from app.models.student_penalty import StudentPenalty


def _has_approved_leave(db: Session, student_id: int, attendance_date: date) -> bool:
    from app.models.leave_application import LeaveApplication

    return (
        db.query(LeaveApplication.id)
        .filter(
            LeaveApplication.student_id == student_id,
            LeaveApplication.status == "approved",
            LeaveApplication.from_date <= attendance_date,
            LeaveApplication.to_date >= attendance_date,
        )
        .first()
        is not None
    )


def enforce_policy_after_marking(
    db: Session,
    school_id: int,
    attendance_id: int | None,
    attendance_date: date,
    statuses: dict[int, str],
    marked_by: int,
) -> None:
    """Auto-issue fines and absence warnings per the active attendance policy.

    Only invoked for records newly set to a charging status; approved leaves
    are never charged, and (student, attendance) duplicates are skipped.
    """
    from app.models.attendance import Attendance

    policy = get_active_policy(db, school_id)
    if policy is None:
        return
    if attendance_id is None:
        attendance = (
            db.query(Attendance)
            .filter(Attendance.school_id == school_id, Attendance.date == attendance_date)
            .first()
        )
        attendance_id = attendance.id if attendance else None
    if attendance_id is None:
        return

    absent_ids = [sid for sid, st in statuses.items() if st == "absent"]
    late_ids = [sid for sid, st in statuses.items() if st == "late"]
    fine_map: list[tuple[int, str, float]] = []
    if policy.unauthorized_absence_fine > 0:
        fine_map.extend((sid, "unauthorized_absence", float(policy.unauthorized_absence_fine)) for sid in absent_ids)
    if policy.late_fine > 0:
        fine_map.extend((sid, "late", float(policy.late_fine)) for sid in late_ids)
    if not fine_map:
        return

    existing = {
        p.attendance_id: p.student_id
        for p in db.query(StudentPenalty)
        .filter(StudentPenalty.attendance_id == attendance_id, StudentPenalty.school_id == school_id)
        .all()
    }
    for student_id, penalty_type, amount in fine_map:
        if student_id in statuses and _has_approved_leave(db, student_id, attendance_date):
            continue
        if student_id in existing.values():
            continue
        db.add(
            StudentPenalty(
                student_id=student_id,
                attendance_id=attendance_id,
                penalty_type=penalty_type,
                reason=f"Auto fine: {penalty_type.replace('_', ' ')} {attendance_date}",
                amount=amount,
                status="unpaid",
                created_by=marked_by,
                school_id=school_id,
            )
        )

    # absence warnings -------------------------------------------------
    if policy.warning_after_days > 0:
        for sid in absent_ids:
            if _has_approved_leave(db, sid, attendance_date):
                continue
            count = _unauthorized_absence_count(db, school_id, sid, attendance_date)
            if count > 0 and count % policy.warning_after_days == 0:
                student = db.query(Student).filter(Student.id == sid).first()
                if student:
                    message = (
                        f"Warning: {student.first_name} {student.last_name} has {count} "
                        f"unexplained absence(s). Please contact the school office."
                    )
                    if student.user_id:
                        create_notification(db, student.user_id, "Attendance Warning", message)
                    for parent in student.parents:
                        if parent.user_id:
                            create_notification(db, parent.user_id, "Attendance Warning", message)
    db.commit()


def _unauthorized_absence_count(db: Session, school_id: int, student_id: int, through_date: date) -> int:
    from app.crud.attendance import get_student_attendance_report
    from app.models.leave_application import LeaveApplication

    from datetime import date as _date_cls
    from datetime import timedelta

    first = _date_cls(through_date.year, through_date.month, 1)
    report = get_student_attendance_report(db, student_id, school_id, from_date=first, to_date=through_date)
    if not report:
        return 0
    return max(0, report.absent - _covered_by_leave(db, student_id, first, through_date))


def _covered_by_leave(db: Session, student_id: int, from_date: date, to_date: date) -> int:
    """Count of days in [from, to] covered by approved leaves (approx, in days)."""
    from app.models.leave_application import LeaveApplication

    leaves = (
        db.query(LeaveApplication)
        .filter(
            LeaveApplication.student_id == student_id,
            LeaveApplication.status == "approved",
            LeaveApplication.from_date <= to_date,
            LeaveApplication.to_date >= from_date,
        )
        .all()
    )
    total = 0
    for la in leaves:
        start = max(la.from_date, from_date)
        end = min(la.to_date, to_date)
        total += (end - start).days + 1
    return total