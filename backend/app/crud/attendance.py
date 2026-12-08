from datetime import date

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.attendance import Attendance, AttendanceDetail
from app.models.leave_application import LeaveApplication
from app.models.student import Student
from app.schemas.attendance import AttendanceCreate, AttendanceMarkRow, AttendanceMarkSheet, StudentAttendanceReport


def get_attendance(db: Session, attendance_id: int) -> Attendance | None:
    return db.query(Attendance).filter(Attendance.id == attendance_id).first()


def get_attendance_by_section_date(
    db: Session, section_id: int, attendance_date: date, school_id: int
) -> Attendance | None:
    return (
        db.query(Attendance)
        .filter(
            Attendance.section_id == section_id,
            Attendance.date == attendance_date,
            Attendance.school_id == school_id,
        )
        .first()
    )


def get_attendance_records(
    db: Session,
    school_id: int,
    section_id: int | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
    skip: int = 0,
    limit: int = 100,
) -> list[Attendance]:
    query = db.query(Attendance).filter(Attendance.school_id == school_id)
    if section_id is not None:
        query = query.filter(Attendance.section_id == section_id)
    if from_date is not None:
        query = query.filter(Attendance.date >= from_date)
    if to_date is not None:
        query = query.filter(Attendance.date <= to_date)
    return query.order_by(Attendance.date.desc()).offset(skip).limit(limit).all()


def create_attendance_bulk(
    db: Session, data: AttendanceCreate, school_id: int, academic_year_id: int, created_by: int
) -> Attendance:
    attendance = Attendance(
        date=data.date,
        section_id=data.section_id,
        academic_year_id=academic_year_id,
        school_id=school_id,
        created_by=created_by,
    )
    db.add(attendance)
    db.flush()

    details = [
        AttendanceDetail(
            attendance_id=attendance.id,
            student_id=r.student_id,
            status=r.status,
            remarks=r.remarks,
            marked_by=created_by,
        )
        for r in data.records
    ]
    db.bulk_save_objects(details)
    db.commit()
    db.refresh(attendance)
    return attendance


def update_attendance_records(
    db: Session, attendance: Attendance, records: list, marked_by: int | None = None
) -> Attendance:
    """Merge the payload over the day's ledger; rows not mentioned are left untouched.

    ``marked_by`` records who made the (correction) change on each touched row.
    """
    existing = {
        d.student_id: d
        for d in db.query(AttendanceDetail).filter(AttendanceDetail.attendance_id == attendance.id).all()
    }
    for r in records:
        detail = existing.get(r.student_id)
        if detail is None:
            db.add(
                AttendanceDetail(
                    attendance_id=attendance.id,
                    student_id=r.student_id,
                    status=r.status,
                    remarks=r.remarks,
                    marked_by=marked_by,
                )
            )
        else:
            detail.status = r.status
            detail.remarks = r.remarks
            if marked_by is not None:
                detail.marked_by = marked_by
    db.commit()
    db.refresh(attendance)
    return attendance


def upsert_attendance_records(
    db: Session,
    date: date,
    section_id: int,
    records: list,
    school_id: int,
    academic_year_id: int,
    marked_by: int,
) -> Attendance:
    """Create (or update) the daily attendance ledger for a section and merge records for each student."""
    attendance = get_attendance_by_section_date(db, section_id, date, school_id)
    if attendance is None:
        attendance = Attendance(
            date=date,
            section_id=section_id,
            academic_year_id=academic_year_id,
            school_id=school_id,
            created_by=marked_by,
        )
        db.add(attendance)
        db.flush()

    existing = {
        d.student_id: d
        for d in db.query(AttendanceDetail).filter(AttendanceDetail.attendance_id == attendance.id).all()
    }
    for r in records:
        detail = existing.get(r.student_id)
        if detail is None:
            detail = AttendanceDetail(
                attendance_id=attendance.id,
                student_id=r.student_id,
                status=r.status,
                remarks=r.remarks,
                marked_by=marked_by,
            )
            db.add(detail)
        else:
            detail.status = r.status
            detail.remarks = r.remarks
            detail.marked_by = marked_by
    db.commit()
    db.refresh(attendance)
    return attendance


def get_attendance_mark_sheet(
    db: Session,
    school_id: int,
    section_id: int,
    attendance_date: date,
    academic_year_id: int,
) -> AttendanceMarkSheet | None:
    from app.models.school_class import SchoolClass
    from app.models.section import Section

    section = db.query(Section).filter(Section.id == section_id, Section.school_id == school_id).first()
    if not section:
        return None
    school_class = db.query(SchoolClass).filter(SchoolClass.id == section.class_id).first()

    attendance = get_attendance_by_section_date(db, section_id, attendance_date, school_id)
    existing = {d.student_id: d for d in attendance.details} if attendance else {}

    approved_leaves = {
        la.student_id
        for la in db.query(LeaveApplication)
        .filter(
            LeaveApplication.section_id == section_id,
            LeaveApplication.status == "approved",
            LeaveApplication.from_date <= attendance_date,
            LeaveApplication.to_date >= attendance_date,
        )
        .all()
    }

    students = (
        db.query(Student)
        .filter(
            Student.school_id == school_id,
            Student.section_id == section_id,
            Student.enrollment_status == "active",
        )
        .order_by(Student.roll_number.asc().nulls_last(), Student.first_name.asc())
        .all()
    )

    rows: list[AttendanceMarkRow] = []
    for st in students:
        detail = existing.get(st.id)
        rows.append(
            AttendanceMarkRow(
                student_id=st.id,
                student_no=st.student_id,
                roll_number=st.roll_number,
                student_name=f"{st.first_name} {st.last_name}",
                status=detail.status if detail else "present",
                remarks=detail.remarks if detail else None,
                approved_leave=st.id in approved_leaves,
            )
        )

    return AttendanceMarkSheet(
        attendance_id=attendance.id if attendance else None,
        date=attendance_date,
        section_id=section_id,
        class_name=school_class.name if school_class else None,
        section_name=section.name,
        already_marked=attendance is not None,
        rows=rows,
    )


def get_attendance_monthly_summary(
    db: Session,
    school_id: int,
    section_id: int,
    year: int,
    month: int,
) -> dict:
    """Monthly totals per status plus a per-day breakdown for a section."""
    from datetime import date as _date_cls

    first = _date_cls(year, month, 1)
    next_month = _date_cls(year + 1, 1, 1) if month == 12 else _date_cls(year, month + 1, 1)

    attendances = (
        db.query(Attendance)
        .filter(
            Attendance.school_id == school_id,
            Attendance.section_id == section_id,
            Attendance.date >= first,
            Attendance.date < next_month,
        )
        .order_by(Attendance.date.asc())
        .all()
    )

    counters = {"present": 0, "absent": 0, "late": 0, "leave": 0, "excused": 0}
    daily: list[dict] = []
    for att in attendances:
        day: dict = {"date": att.date.isoformat(), "present": 0, "absent": 0, "late": 0, "leave": 0, "excused": 0}
        for d in att.details:
            status = d.status if d.status in counters else "present"
            counters[status] += 1
            if status in day:
                day[status] += 1
        daily.append(day)

    return {
        "section_id": section_id,
        "year": year,
        "month": month,
        "total_school_days": len(attendances),
        "stats": [{"status": k, "count": v} for k, v in counters.items() if v > 0],
        "daily": daily,
    }


def delete_attendance(db: Session, attendance: Attendance) -> None:
    db.delete(attendance)
    db.commit()


def get_student_attendance_report(
    db: Session, student_id: int, school_id: int, from_date: date | None = None, to_date: date | None = None
) -> StudentAttendanceReport:
    student = db.query(Student).filter(Student.id == student_id, Student.school_id == school_id).first()
    if not student:
        return None

    query = (
        db.query(AttendanceDetail)
        .join(Attendance)
        .filter(
            AttendanceDetail.student_id == student_id,
            Attendance.school_id == school_id,
        )
    )
    if from_date is not None:
        query = query.filter(Attendance.date >= from_date)
    if to_date is not None:
        query = query.filter(Attendance.date <= to_date)

    details = query.all()
    total = len(details)
    present = sum(1 for d in details if d.status == "present")
    absent = sum(1 for d in details if d.status == "absent")
    late = sum(1 for d in details if d.status == "late")
    leave = sum(1 for d in details if d.status == "leave")
    excused = sum(1 for d in details if d.status == "excused")
    counted_days = total - leave - excused
    percentage = round((present + late) / counted_days * 100, 2) if counted_days > 0 else 100.0

    return StudentAttendanceReport(
        student_id=student_id,
        student_name=f"{student.first_name} {student.last_name}",
        total_days=total,
        present=present,
        absent=absent,
        late=late,
        leave=leave,
        percentage=percentage,
    )
