from sqlalchemy.orm import Session

from app.models.exam_result import ExamResult
from app.schemas.exam_result import ExamResultCreate


def get_exam_results_by_subject(db: Session, exam_subject_id: int) -> list[ExamResult]:
    return db.query(ExamResult).filter(ExamResult.exam_subject_id == exam_subject_id).all()


def get_student_exam_results(db: Session, exam_id: int, student_id: int) -> list[ExamResult]:
    from app.models.exam import ExamSubject
    return db.query(ExamResult).join(ExamSubject).filter(
        ExamSubject.exam_id == exam_id,
        ExamResult.student_id == student_id,
    ).all()


def create_exam_results_bulk(db: Session, exam_subject_id: int, marks_list: list[ExamResultCreate]) -> list[ExamResult]:
    existing = {r.student_id: r for r in get_exam_results_by_subject(db, exam_subject_id)}
    results = []
    for m in marks_list:
        if m.student_id in existing:
            existing_r = existing[m.student_id]
            existing_r.marks_obtained = m.marks_obtained
            existing_r.remarks = m.remarks
            results.append(existing_r)
        else:
            result = ExamResult(exam_subject_id=exam_subject_id, **m.model_dump())
            db.add(result)
            results.append(result)
    db.commit()
    for r in results:
        db.refresh(r)
    return results


def delete_exam_result(db: Session, result: ExamResult) -> None:
    db.delete(result)
    db.commit()
