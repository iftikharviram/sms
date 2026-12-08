from datetime import timedelta

from sqlalchemy.orm import Session

from app.crud.attendance import get_attendance_by_section_date, upsert_attendance_records
from app.crud.notification import create_notification
from app.models.family import Family
from app.models.leave_application import LeaveApplication
from app.models.parent import Parent
from app.models.student import Student
from app.models.teacher import Teacher
from app.models.teacher_subject_assignment import TeacherSubjectAssignment
from app.models.user import User
from app.schemas.attendance import AttendanceDetailCreate
from app.schemas.leave_application import LeaveApplicationResponse


def get_teacher_for_user(db: Session, user_id: int) -> Teacher | None:
    return db.query(Teacher).filter(Teacher.user_id == user_id).first()


def get_student_for_user(db: Session, user_id: int) -> Student | None:
    return db.query(Student).filter(Student.user_id == user_id).first()


def get_parent_for_user(db: Session, user_id: int) -> Parent | None:
    parent = db.query(Parent).filter(Parent.user_id == user_id).first()
    if parent:
        return parent
    # Family login: the school admin creates ONE id/password per family. There
    # may be no guardian row carrying this user at all (or several guardians
    # that never got one), so fall back to the family itself.
    return _family_guardian(db, user_id)


def get_family_for_user(db: Session, user_id: int) -> Family | None:
    """The family this login belongs to (family account, or a guardian of one)."""
    family = db.query(Family).filter(Family.user_id == user_id).first()
    if family:
        return family
    parent = db.query(Parent).filter(Parent.user_id == user_id).first()
    if parent and parent.family_id:
        return db.get(Family, parent.family_id)
    return None


def _family_guardian(db: Session, user_id: int) -> Parent | None:
    """Any guardian row linked to the family this login manages."""
    family = db.query(Family).filter(Family.user_id == user_id).first()
    if not family:
        return None
    return db.query(Parent).filter(Parent.family_id == family.id).order_by(Parent.is_primary.desc(), Parent.id).first()


def get_children_for_user(db: Session, user_id: int) -> list[Student]:
    """Every student this login may see - one set for students, parents AND families.

    A family account must see ALL its children, so the union is built from
    three sources: the user's own student record, the children of a guardian
    carrying this user, and the children of the family carrying this user.
    """
    seen: dict[int, Student] = {}

    own = db.query(Student).filter(Student.user_id == user_id).first()
    if own:
        seen[own.id] = own

    parent = db.query(Parent).filter(Parent.user_id == user_id).first()
    if parent:
        for s in parent.students:
            seen.setdefault(s.id, s)

    for family_id in db.query(Family.id).filter(Family.user_id == user_id):
        fam = db.get(Family, family_id[0])
        if not fam:
            continue
        for s in fam.students:
            seen.setdefault(s.id, s)
        for g in fam.guardians:
            for s in g.students:
                seen.setdefault(s.id, s)

    return list(seen.values())


def get_teacher_section_ids(db: Session, teacher_id: int) -> list[int]:
    rows = db.query(TeacherSubjectAssignment).filter(TeacherSubjectAssignment.teacher_id == teacher_id).all()
    section_ids: set[int] = set()
    for row in rows:
        if row.section_id is not None:
            section_ids.add(row.section_id)
        else:
            from app.models.section import Section

            sections = (
                db.query(Section).filter(Section.class_id == row.class_id, Section.school_id == row.school_id).all()
            )
            section_ids.update(s.id for s in sections)
    return sorted(section_ids)


def _teachers_for_section(db: Session, section_id: int) -> list[Teacher]:
    teacher_ids = [
        row.teacher_id
        for row in db.query(TeacherSubjectAssignment).filter(TeacherSubjectAssignment.section_id == section_id).all()
    ]
    if not teacher_ids:
        teacher_ids = [
            row.teacher_id
            for row in db.query(TeacherSubjectAssignment).filter(TeacherSubjectAssignment.section_id.is_(None)).all()
        ]
    if not teacher_ids:
        return []
    return db.query(Teacher).filter(Teacher.id.in_(teacher_ids)).all()


def _applicants_for_student(db: Session, student: Student) -> list[User]:
    users: list[User] = []
    if student.user_id:
        user = db.query(User).filter(User.id == student.user_id).first()
        if user:
            users.append(user)
    for parent in student.parents:
        if parent.user_id:
            user = db.query(User).filter(User.id == parent.user_id).first()
            if user:
                users.append(user)
    return users


def notify_leave_applied(db: Session, application: LeaveApplication) -> None:
    student = application.student
    if not student:
        return
    message = (
        f"Leave request {application.from_date} to {application.to_date}"
        f" from {student.first_name} {student.last_name} ({student.student_id})"
        f" - {application.reason[:80]}"
    )
    teachers = _teachers_for_section(db, application.section_id)
    notified: set[int] = set()
    for teacher in teachers:
        if not teacher.user_id or teacher.user_id in notified:
            continue
        notified.add(teacher.user_id)
        create_notification(db, teacher.user_id, "New Leave Application", message, leave_application_id=application.id)
    db.commit()


def notify_leave_reviewed(db: Session, application: LeaveApplication) -> None:
    student = application.student
    if not student:
        return
    verb = "approved" if application.status == "approved" else "rejected"
    message = f"Leave {verb}: {application.from_date} to {application.to_date}" + (
        f". Remarks: {application.review_remarks}" if application.review_remarks else ""
    )
    for user in _applicants_for_student(db, student):
        create_notification(db, user.id, f"Leave {verb.title()}", message, leave_application_id=application.id)
    db.commit()


def apply_leave_to_attendance(
    db: Session,
    application: LeaveApplication,
    school_id: int,
    academic_year_id: int,
    marked_by: int,
) -> None:
    """Create/mark attendance as LEAVE for each working school day in the approved leave range."""
    if application.section_id is None:
        return
    from app.models.school_day import SchoolDay

    working_days = {
        day.day_name
        for day in db.query(SchoolDay).filter(SchoolDay.school_id == school_id, SchoolDay.is_working.is_(True)).all()
    }
    if not working_days:
        return
    current = application.from_date
    while current <= application.to_date:
        if current.strftime("%A") not in working_days:
            current += timedelta(days=1)
            continue
        existing_record = get_attendance_by_section_date(db, application.section_id, current, school_id)
        if existing_record:
            detail = next(
                (d for d in existing_record.details if d.student_id == application.student_id),
                None,
            )
            if detail is not None and detail.status == "leave":
                current += timedelta(days=1)
                continue
        upsert_attendance_records(
            db,
            date=current,
            section_id=application.section_id,
            records=[
                AttendanceDetailCreate(
                    student_id=application.student_id,
                    status="leave",
                    remarks=f"Approved leave #{application.id}",
                )
            ],
            school_id=school_id,
            academic_year_id=academic_year_id,
            marked_by=marked_by,
        )
        current += timedelta(days=1)
    return


def to_leave_response(db: Session, application: LeaveApplication) -> LeaveApplicationResponse:
    response = LeaveApplicationResponse.model_validate(application)
    response.student_name = (
        f"{application.student.first_name} {application.student.last_name}" if application.student else None
    )
    response.student_no = application.student.student_id if application.student else None
    response.class_name = application.school_class.name if application.school_class else None
    response.section_name = application.section.name if application.section else None
    if application.applied_by:
        user = db.query(User).filter(User.id == application.applied_by).first()
        response.applied_by_name = f"{user.first_name} {user.last_name}" if user else None
    if application.reviewed_by:
        user = db.query(User).filter(User.id == application.reviewed_by).first()
        response.reviewer_name = f"{user.first_name} {user.last_name}" if user else None
    return response
