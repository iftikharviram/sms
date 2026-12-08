from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.exam import ExamSubject
from app.models.exam_result import ExamResult
from app.models.result import Result
from app.models.student import Student


def get_results_by_exam(db: Session, exam_id: int, school_id: int) -> list[Result]:
    return db.query(Result).filter(Result.exam_id == exam_id, Result.school_id == school_id).order_by(Result.percentage.desc()).all()


def get_student_result(db: Session, exam_id: int, student_id: int) -> Result | None:
    return db.query(Result).filter(Result.exam_id == exam_id, Result.student_id == student_id).first()


def calculate_and_save_results(db: Session, exam_id: int, school_id: int) -> list[Result]:
    from app.models.exam import Exam

    exam_subjects = db.query(ExamSubject).filter(ExamSubject.exam_id == exam_id).all()
    if not exam_subjects:
        return []

    exam = db.query(Exam).filter(Exam.id == exam_id).first()
    overall_pass_pct = exam.overall_pass_percentage if exam else 33.0

    exam_subject_ids = [es.id for es in exam_subjects]
    subject_totals = {es.id: es.total_marks for es in exam_subjects}
    subject_pass_marks = {es.id: es.pass_marks for es in exam_subjects}
    total_marks_all = sum(subject_totals.values())

    exam_results = db.query(ExamResult).filter(ExamResult.exam_subject_id.in_(exam_subject_ids)).all()

    student_marks: dict[int, dict] = {}
    for er in exam_results:
        if er.student_id not in student_marks:
            student_marks[er.student_id] = {}
        student_marks[er.student_id][er.exam_subject_id] = er.marks_obtained

    from app.crud.grade import get_grade_for_percentage

    db.query(Result).filter(Result.exam_id == exam_id).delete()
    results = []
    for student_id, marks in student_marks.items():
        marks_obtained = sum(marks.values())
        percentage = round((marks_obtained / total_marks_all) * 100, 2) if total_marks_all > 0 else 0.0
        grade_obj = get_grade_for_percentage(db, percentage, school_id)
        grade = grade_obj.name if grade_obj else None
        grade_point = grade_obj.grade_point if grade_obj else None

        overall_pass = percentage >= overall_pass_pct
        failed_subjects = [
            es.subject.name if es.subject else f"subject#{es.subject_id}"
            for es in exam_subjects
            if marks.get(es.id, 0) < subject_pass_marks[es.id]
        ]
        pass_status = "pass" if (overall_pass and not failed_subjects) else "fail"

        result = Result(
            exam_id=exam_id,
            student_id=student_id,
            total_marks=float(total_marks_all),
            marks_obtained=marks_obtained,
            percentage=percentage,
            grade=grade,
            grade_point=grade_point,
            pass_status=pass_status,
            school_id=school_id,
        )
        db.add(result)
        results.append(result)

    db.flush()

    sorted_results = sorted(results, key=lambda r: r.percentage, reverse=True)
    for i, r in enumerate(sorted_results, start=1):
        r.position = i

    db.commit()
    for r in results:
        db.refresh(r)
    return results
