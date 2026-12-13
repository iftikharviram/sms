"""Multi-exam final result: average of admin-selected earlier exams.

Rules:
- Only *published* exams of the class can be selected (results already
  calculated/verified per exam elsewhere in the exams module).
- A student's final percentage is the plain average of their Result
  percentages in the selected exams (exams where the student has no result
  are left out and reported via ``exams_included``).
- Pass/fail is decided from that average against the chosen threshold.
- Positions are class-wise and section-wise, using the same competition
  ranking (ties share a rank) as the per-exam result engine.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.crud.grade import get_grade_for_percentage
from app.models.award_sheet import AwardSheet, AwardSheetMark
from app.models.exam import Exam, ExamSubject
from app.models.exam_result import ExamResult
from app.models.final_result import FinalResult
from app.models.result import Result
from app.models.school_class import SchoolClass
from app.models.section import Section
from app.models.student import Student


def _class_or_error(db: Session, school_id: int, class_id: int) -> SchoolClass:
    school_class = db.get(SchoolClass, class_id)
    if school_class is None or school_class.school_id != school_id:
        raise ValueError("Class not found")
    return school_class


def _resolve_exams(db: Session, school_id: int, class_id: int, exam_ids: list[int]) -> list[int]:
    """Validate a ticked set of exams: unique, existing, this class, published.

    Shared by the overall average and the per-paper view so both refuse the
    same selections with the same words.
    """
    unique_ids = list(dict.fromkeys(exam_ids))
    if not unique_ids:
        raise ValueError("Select at least one exam")
    exams = db.query(Exam).filter(Exam.id.in_(unique_ids)).all()
    exams_by_id = {e.id: e for e in exams}
    for exam_id in unique_ids:
        exam = exams_by_id.get(exam_id)
        if exam is None or exam.school_id != school_id:
            raise ValueError("One or more selected exams were not found")
        if exam.class_id != class_id:
            raise ValueError(f"Exam '{exam.name}' does not belong to this class")
        if not exam.is_published:
            raise ValueError(f"Exam '{exam.name}' is not published yet")
    return unique_ids


def available_exams(db: Session, school_id: int, class_id: int) -> list[dict]:
    """Published (conducted) exams of this class, with how many results exist."""
    _class_or_error(db, school_id, class_id)
    exams = (
        db.query(Exam)
        .filter(
            Exam.school_id == school_id,
            Exam.class_id == class_id,
            Exam.is_published.is_(True),
        )
        .order_by(Exam.start_date.asc(), Exam.id.asc())
        .all()
    )
    if not exams:
        return []
    counts = dict(
        db.query(Result.exam_id, func.count(Result.id))
        .filter(Result.exam_id.in_([e.id for e in exams]))
        .group_by(Result.exam_id)
        .all()
    )
    return [
        {
            "exam_id": e.id,
            "name": e.name,
            "exam_type": e.exam_type,
            "start_date": e.start_date,
            "end_date": e.end_date,
            "is_published": bool(e.is_published),
            "results_count": int(counts.get(e.id, 0)),
        }
        for e in exams
    ]


def calculate_final_result(
    db: Session,
    school_id: int,
    class_id: int,
    exam_ids: list[int],
    pass_threshold: float = 33.0,
) -> dict:
    """Recompute the class's final results from the ticked exams."""
    school_class = _class_or_error(db, school_id, class_id)

    unique_ids = _resolve_exams(db, school_id, class_id, exam_ids)

    results = (
        db.query(Result)
        .join(Student, Student.id == Result.student_id)
        .filter(
            Result.exam_id.in_(unique_ids),
            Student.school_id == school_id,
            Student.enrollment_status == "active",
        )
        .all()
    )
    if not results:
        raise ValueError("No published results found for the selected exams")

    results_by_student: dict[int, dict[int, Result]] = {}
    for row in results:
        results_by_student.setdefault(row.student_id, {})[row.exam_id] = row

    students = {
        s.id: s
        for s in db.query(Student)
        .filter(Student.id.in_(list(results_by_student)), Student.school_id == school_id)
        .all()
    }

    # One final result per (school, class): a recalculation replaces the old set.
    db.query(FinalResult).filter(FinalResult.school_id == school_id, FinalResult.class_id == class_id).delete(
        synchronize_session=False
    )
    db.flush()

    now = datetime.now(timezone.utc)
    rows: list[FinalResult] = []
    for student_id, per_exam in results_by_student.items():
        student = students.get(student_id)
        if student is None:
            continue
        present = [per_exam[exam_id] for exam_id in unique_ids if exam_id in per_exam]
        if not present:
            continue
        average = round(sum(r.percentage for r in present) / len(present), 2)
        grade_obj = get_grade_for_percentage(db, average, school_id)
        rows.append(
            FinalResult(
                school_id=school_id,
                class_id=class_id,
                section_id=student.section_id,
                student_id=student_id,
                exam_ids=unique_ids,
                exams_included=len(present),
                average_percentage=average,
                grade=grade_obj.name if grade_obj else None,
                grade_point=grade_obj.grade_point if grade_obj else None,
                pass_status="pass" if average >= pass_threshold else "fail",
                pass_threshold=pass_threshold,
                calculated_at=now,
            )
        )

    db.add_all(rows)
    db.flush()

    # Section-wise positions (competition ranking; ties share a rank).
    by_section: dict[int | None, list[FinalResult]] = {}
    for row in rows:
        by_section.setdefault(row.section_id, []).append(row)
    for section_rows in by_section.values():
        section_rows.sort(key=lambda r: r.average_percentage, reverse=True)
        previous = None
        rank = 0
        for i, row in enumerate(section_rows, start=1):
            if row.average_percentage != previous:
                rank = i
                previous = row.average_percentage
            row.section_rank = rank

    # Class-wise positions.
    rows.sort(key=lambda r: r.average_percentage, reverse=True)
    previous = None
    rank = 0
    for i, row in enumerate(rows, start=1):
        if row.average_percentage != previous:
            rank = i
            previous = row.average_percentage
        row.position = rank

    db.commit()

    return _build_response(db, school_class, rows, unique_ids, pass_threshold)


def by_paper_averages(db: Session, school_id: int, class_id: int, exam_ids: list[int]) -> dict:
    """Per-paper (per-subject) averages across the ticked published exams.

    Read-only on purpose: nothing is written, so a school can compare any set
    of exams before deciding to save the overall final result.

    A paper's average is the mean of that paper's PERCENTAGE in each ticked
    exam where the student has a mark - percentages rather than raw marks, so
    a paper set out of 50 stays comparable with the same paper set out of 100.
    Marks come from the verified award sheets first and fall back to the
    legacy per-subject rows, the same precedence the report card uses, so the
    numbers here match what a report card prints.
    """
    school_class = _class_or_error(db, school_id, class_id)
    unique_ids = _resolve_exams(db, school_id, class_id, exam_ids)

    # The same roster rule as the overall average, so both views list the
    # same students in the same class.
    results = (
        db.query(Result)
        .join(Student, Student.id == Result.student_id)
        .filter(
            Result.exam_id.in_(unique_ids),
            Student.school_id == school_id,
            Student.enrollment_status == "active",
        )
        .all()
    )
    if not results:
        raise ValueError("No published results found for the selected exams")

    results_by_student: dict[int, dict[int, Result]] = {}
    for row in results:
        results_by_student.setdefault(row.student_id, {})[row.exam_id] = row

    students = {
        s.id: s
        for s in db.query(Student)
        .filter(Student.id.in_(list(results_by_student)), Student.school_id == school_id)
        .all()
    }

    # The papers of every ticked exam, kept in the order they were ticked
    # (then by subject id) so the table reads left to right like the papers
    # were set. A paper a student never sat simply has no cell.
    tick_order = {exam_id: i for i, exam_id in enumerate(unique_ids)}
    exam_subjects = sorted(
        db.query(ExamSubject).filter(ExamSubject.exam_id.in_(unique_ids)).all(),
        key=lambda es: (tick_order[es.exam_id], es.id),
    )
    es_by_id = {es.id: es for es in exam_subjects}
    subject_order: list[int] = []
    subject_names: dict[int, str] = {}
    paper_of: dict[tuple[int, int], ExamSubject] = {}
    for es in exam_subjects:
        paper_of[(es.exam_id, es.subject_id)] = es
        if es.subject_id not in subject_names:
            subject_order.append(es.subject_id)
            subject_names[es.subject_id] = es.subject.name if es.subject else ""

    # (exam_subject_id, student_id) -> marks. A verified award sheet wins,
    # the legacy per-subject row is the fallback.
    award_marks: dict[tuple[int, int], float] = {}
    sheets = db.query(AwardSheet).filter(AwardSheet.exam_id.in_(unique_ids), AwardSheet.status == "verified").all()
    if sheets:
        sheet_subject = {s.id: s.exam_subject_id for s in sheets}
        for mark in db.query(AwardSheetMark).filter(AwardSheetMark.award_sheet_id.in_([s.id for s in sheets])).all():
            award_marks[(sheet_subject[mark.award_sheet_id], mark.student_id)] = mark.marks_obtained

    legacy_marks: dict[tuple[int, int], float] = {}
    if es_by_id:
        for er in db.query(ExamResult).filter(ExamResult.exam_subject_id.in_(list(es_by_id))).all():
            legacy_marks[(er.exam_subject_id, er.student_id)] = er.marks_obtained

    section_names = (
        {
            s.id: s.name
            for s in db.query(Section).filter(
                Section.id.in_({st.section_id for st in students.values() if st.section_id})
            )
        }
        if any(st.section_id for st in students.values())
        else {}
    )
    exams_by_id = {e.id: e for e in db.query(Exam).filter(Exam.id.in_(unique_ids)).all()}

    rows: list[dict] = []
    for student_id, per_exam in results_by_student.items():
        student = students.get(student_id)
        if student is None:
            continue
        present = [per_exam[exam_id] for exam_id in unique_ids if exam_id in per_exam]
        if not present:
            continue
        # The student's overall average, computed exactly like the stored
        # final result so the two views never disagree.
        overall = round(sum(r.percentage for r in present) / len(present), 2)

        cells: list[dict] = []
        for subject_id in subject_order:
            entries: list[tuple[int, float, float]] = []
            for exam_id in unique_ids:
                es = paper_of.get((exam_id, subject_id))
                if es is None:
                    continue
                mark = award_marks.get((es.id, student_id))
                if mark is None:
                    mark = legacy_marks.get((es.id, student_id))
                if mark is None:
                    continue
                entries.append((exam_id, float(mark), float(es.total_marks)))
            if not entries:
                continue
            percentages = [mark / total * 100 for _, mark, total in entries if total]
            cells.append(
                {
                    "subject_id": subject_id,
                    "subject_name": subject_names.get(subject_id, ""),
                    "marks": [
                        {
                            "exam_id": exam_id,
                            "marks_obtained": mark,
                            "total_marks": total,
                            "percentage": round(mark / total * 100, 2) if total else 0.0,
                        }
                        for exam_id, mark, total in entries
                    ],
                    "average_marks": round(sum(m for _, m, _ in entries) / len(entries), 2),
                    "average_percentage": round(sum(percentages) / len(percentages), 2) if percentages else 0.0,
                    "exams_included": len(entries),
                }
            )

        rows.append(
            {
                "student_id": student_id,
                "student_no": student.student_id,
                "student_name": f"{student.first_name} {student.last_name}",
                "section_id": student.section_id,
                "section_name": section_names.get(student.section_id) if student.section_id else None,
                "average_percentage": overall,
                "exams_included": len(present),
                "subjects": cells,
            }
        )

    rows.sort(key=lambda r: (-r["average_percentage"], r["student_name"]))

    return {
        "class_id": school_class.id,
        "class_name": school_class.name,
        "exam_ids": unique_ids,
        "exams": [
            {
                "exam_id": exam_id,
                "name": exams_by_id[exam_id].name,
                "start_date": exams_by_id[exam_id].start_date,
            }
            for exam_id in unique_ids
            if exam_id in exams_by_id
        ],
        "subjects": [
            {"subject_id": subject_id, "subject_name": subject_names[subject_id]} for subject_id in subject_order
        ],
        "students": len(rows),
        "rows": rows,
    }


def list_final_results(
    db: Session,
    school_id: int,
    class_id: int,
    *,
    section_id: int | None = None,
    pass_status: str | None = None,
) -> dict:
    school_class = _class_or_error(db, school_id, class_id)
    query = db.query(FinalResult).filter(FinalResult.school_id == school_id, FinalResult.class_id == class_id)
    if section_id is not None:
        query = query.filter(FinalResult.section_id == section_id)
    if pass_status:
        query = query.filter(FinalResult.pass_status == pass_status)
    rows = query.order_by(FinalResult.position.asc().nullslast(), FinalResult.average_percentage.desc()).all()
    exam_ids = rows[0].exam_ids if rows else []
    pass_threshold = rows[0].pass_threshold if rows else 33.0
    return _build_response(db, school_class, rows, exam_ids, pass_threshold)


def clear_final_results(db: Session, school_id: int, class_id: int) -> int:
    _class_or_error(db, school_id, class_id)
    deleted = (
        db.query(FinalResult)
        .filter(FinalResult.school_id == school_id, FinalResult.class_id == class_id)
        .delete(synchronize_session=False)
    )
    db.commit()
    return int(deleted)


def _build_response(
    db: Session,
    school_class: SchoolClass,
    rows: list[FinalResult],
    exam_ids: list[int],
    pass_threshold: float,
) -> dict:
    exams_by_id = {e.id: e for e in db.query(Exam).filter(Exam.id.in_(exam_ids)).all()} if exam_ids else {}

    result_maps: dict[int, dict[int, Result]] = {}
    if rows and exam_ids:
        student_ids = [r.student_id for r in rows]
        for res in db.query(Result).filter(Result.exam_id.in_(exam_ids), Result.student_id.in_(student_ids)).all():
            result_maps.setdefault(res.student_id, {})[res.exam_id] = res

    section_ids = [r.section_id for r in rows if r.section_id is not None]
    section_names = {}
    if section_ids:
        section_names = {s.id: s.name for s in db.query(Section).filter(Section.id.in_(section_ids)).all()}

    payload_rows = []
    for row in sorted(rows, key=lambda r: (r.position is None, r.position or 0, -(r.average_percentage))):
        per_exam = result_maps.get(row.student_id, {})
        breakdown = []
        for exam_id in exam_ids:
            res = per_exam.get(exam_id)
            exam = exams_by_id.get(exam_id)
            if res is None or exam is None:
                continue
            breakdown.append(
                {
                    "exam_id": exam_id,
                    "exam_name": exam.name,
                    "percentage": res.percentage,
                    "marks_obtained": res.marks_obtained,
                    "total_marks": res.total_marks,
                }
            )
        student = row.student
        payload_rows.append(
            {
                "id": row.id,
                "student_id": row.student_id,
                "student_no": student.student_id if student else None,
                "student_name": (f"{student.first_name} {student.last_name}" if student else ""),
                "section_id": row.section_id,
                "section_name": section_names.get(row.section_id) if row.section_id else None,
                "average_percentage": row.average_percentage,
                "exams_included": row.exams_included,
                "grade": row.grade,
                "grade_point": row.grade_point,
                "position": row.position,
                "section_rank": row.section_rank,
                "pass_status": row.pass_status,
                "pass_threshold": row.pass_threshold,
                "breakdown": breakdown,
            }
        )

    return {
        "class_id": school_class.id,
        "class_name": school_class.name,
        "exam_ids": list(exam_ids),
        "pass_threshold": pass_threshold,
        "calculated": len(payload_rows),
        "passed": sum(1 for r in payload_rows if r["pass_status"] == "pass"),
        "failed": sum(1 for r in payload_rows if r["pass_status"] == "fail"),
        "rows": payload_rows,
    }
