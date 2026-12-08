from sqlalchemy.orm import Session

from app.crud.homework import get_homework_submission_count
from app.crud.homework_submission import get_student_submission
from app.crud.notification import create_notification
from app.models.homework import Homework
from app.models.section import Section
from app.models.student import Student
from app.models.teacher import Teacher
from app.models.teacher_subject_assignment import TeacherSubjectAssignment
from app.schemas.homework import HomeworkResponse
from app.services.leave import (  # noqa: F401  (re-export: one canonical resolver)
    get_children_for_user,
    get_family_for_user,
    get_parent_for_user,
    get_student_for_user,
)


def get_teacher_for_user(db: Session, user_id: int) -> Teacher | None:
    return db.query(Teacher).filter(Teacher.user_id == user_id).first()


def is_teacher_assigned(db: Session, teacher_id: int, class_id: int, section_id: int, subject_id: int) -> bool:
    assignment = (
        db.query(TeacherSubjectAssignment)
        .filter(
            TeacherSubjectAssignment.teacher_id == teacher_id,
            TeacherSubjectAssignment.class_id == class_id,
            TeacherSubjectAssignment.section_id == section_id,
            TeacherSubjectAssignment.subject_id == subject_id,
        )
        .first()
    )
    if assignment:
        return True
    assignment = (
        db.query(TeacherSubjectAssignment)
        .filter(
            TeacherSubjectAssignment.teacher_id == teacher_id,
            TeacherSubjectAssignment.subject_id == subject_id,
            TeacherSubjectAssignment.class_id == class_id,
            TeacherSubjectAssignment.section_id.is_(None),
        )
        .first()
    )
    if assignment:
        return True
    assignment = (
        db.query(TeacherSubjectAssignment)
        .filter(
            TeacherSubjectAssignment.teacher_id == teacher_id,
            TeacherSubjectAssignment.subject_id == subject_id,
            TeacherSubjectAssignment.class_id.is_(None),
            TeacherSubjectAssignment.section_id.is_(None),
        )
        .first()
    )
    return assignment is not None


def get_teacher_assigned_combos(db: Session, teacher_id: int) -> list[tuple[int, int, int]]:
    assignments = db.query(TeacherSubjectAssignment).filter(TeacherSubjectAssignment.teacher_id == teacher_id).all()
    combos: set[tuple[int, int, int]] = set()
    for a in assignments:
        if a.section_id is None:
            sections = (
                db.query(Section).filter(Section.class_id == a.class_id).all()
                if a.class_id
                else db.query(Section).filter(Section.school_id == a.school_id).all()
            )
            for s in sections:
                combos.add((s.class_id, s.id, a.subject_id))
        else:
            combos.add((a.class_id, a.section_id, a.subject_id))
    return sorted(combos)


def notify_homework(db: Session, homework: Homework) -> None:
    students = (
        db.query(Student)
        .filter(
            Student.school_id == homework.school_id,
            Student.class_id == homework.class_id,
            Student.section_id == homework.section_id,
            Student.enrollment_status == "active",
        )
        .all()
    )
    message = f"{homework.subject.name if homework.subject else 'Subject'} - {homework.title}"
    for student in students:
        if student.user_id:
            create_notification(db, student.user_id, "New Homework", message, homework_id=homework.id)
        for parent in student.parents:
            if parent.user_id:
                create_notification(
                    db,
                    parent.user_id,
                    "New Homework",
                    f"{student.first_name}: {message}",
                    homework_id=homework.id,
                )
    db.commit()


def to_homework_response(db: Session, homework: Homework, student: Student | None = None) -> HomeworkResponse:
    response = HomeworkResponse.model_validate(homework)
    response.academic_year_name = homework.academic_year.name if homework.academic_year else None
    response.class_name = homework.school_class.name if homework.school_class else None
    response.section_name = homework.section.name if homework.section else None
    response.subject_name = homework.subject.name if homework.subject else None
    response.teacher_name = f"{homework.teacher.first_name} {homework.teacher.last_name}" if homework.teacher else None
    response.submission_count = get_homework_submission_count(db, homework.id)
    if student is not None:
        submission = get_student_submission(db, homework.id, student.id)
        response.my_submission = submission
        response.my_status = submission.status if submission else None
    return response
