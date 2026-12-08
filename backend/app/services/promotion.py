"""Student promotion / academic-year closing workflow.

Promotion is deliberately *not* an edit of the student record: it closes the
student's placement for the source academic year, opens a placement for the
destination year, and writes an audit row. Previous placements, results,
attendance and fee invoices keep pointing at the year they were created under.

Criteria used to SUGGEST a decision (an authorized admin can override any
of them per student):

1. Class mapping has no destination class for the source class  -> Graduated
   (only when the mapping explicitly says "this is the last class")
2. No destination class configured at all (mapping missing)      -> Review
3. No final result for the student                               -> Review
4. Subject marks missing for the exams behind the final result   -> Review
5. Final result pass AND every subject >= its pass marks         -> Promoted
6. Anything else (average below threshold or a subject failed)   -> Repeated

Destination class comes from the class mapping; destination section defaults to
the section with the same name in the destination class and can be changed per
student. A section whose capacity is already reached is reported in the preview
and refused at confirmation.
"""

from __future__ import annotations
import re
from collections import Counter
from datetime import datetime, timezone

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.academic_year import AcademicYear
from app.models.class_progression import ClassProgression
from app.models.exam import ExamSubject
from app.models.exam_result import ExamResult
from app.models.final_result import FinalResult
from app.models.school_class import SchoolClass
from app.models.section import Section
from app.models.section_subject import SectionSubject
from app.models.student import Student
from app.models.student_enrollment import StudentEnrollment
from app.models.student_promotion import StudentPromotion
from app.models.subject import Subject, class_subjects
from app.models.user import User
from app.schemas.promotion import (
    PromotionConfirmRequest,
    PromotionMappingRequest,
    SetupNextYearRequest,
)

DECISIONS = ("promoted", "repeated", "graduated", "withdrawn")
# How the destination year's enrollment for a closed placement ends up.
CLOSED_STATUS = {
    "promoted": "completed",
    "repeated": "completed",
    "graduated": "graduated",
    "withdrawn": "withdrawn",
}


# --------------------------------------------------------------------- helpers
def _year(db: Session, school_id: int, year_id: int) -> AcademicYear:
    year = db.get(AcademicYear, year_id)
    if year is None or year.school_id != school_id:
        raise ValueError("Academic year not found")
    return year


def _student_name(student: Student) -> str:
    return f"{student.first_name} {student.last_name}".strip() or student.student_id


def _name_of_class(db: Session, class_id: int | None) -> str | None:
    if class_id is None:
        return None
    school_class = db.get(SchoolClass, class_id)
    return school_class.name if school_class else None


def _sections_of(db: Session, class_ids: list[int]) -> dict[int, list[Section]]:
    out: dict[int, list[Section]] = {}
    if not class_ids:
        return out
    for section in db.query(Section).filter(Section.class_id.in_(class_ids)).order_by(Section.name.asc()):
        out.setdefault(section.class_id, []).append(section)
    return out


def _occupancy(db: Session, section_ids: list[int]) -> dict[int, int]:
    """Active students currently placed in each section."""
    if not section_ids:
        return {}
    rows = (
        db.query(Student.section_id, func.count(Student.id))
        .filter(Student.section_id.in_(section_ids), Student.enrollment_status == "active")
        .group_by(Student.section_id)
        .all()
    )
    return {section_id: int(count) for section_id, count in rows}


def _section_options(db: Session, class_ids: list[int]) -> dict[int, list[dict]]:
    sections_by_class = _sections_of(db, class_ids)
    occupancy = _occupancy(db, [s.id for secs in sections_by_class.values() for s in secs])
    return {
        class_id: [
            {
                "id": s.id,
                "name": s.name,
                "capacity": s.capacity,
                "occupied": occupancy.get(s.id, 0),
                "is_full": s.capacity is not None and occupancy.get(s.id, 0) >= s.capacity,
            }
            for s in sections
        ]
        for class_id, sections in sections_by_class.items()
    }


def _progressions(
    db: Session, school_id: int, from_class_ids: list[int], to_year_id: int
) -> dict[int, ClassProgression]:
    if not from_class_ids:
        return {}
    rows = (
        db.query(ClassProgression)
        .filter(
            ClassProgression.school_id == school_id,
            ClassProgression.from_class_id.in_(from_class_ids),
            ClassProgression.to_academic_year_id == to_year_id,
        )
        .all()
    )
    return {row.from_class_id: row for row in rows}


def _level(value: str | None) -> int | None:
    """First number in a class name/code: 'Class 6' -> 6, 'CLS09' -> 9."""
    if not value:
        return None
    match = re.search(r"\d+", value)
    return int(match.group(0)) if match else None


def _suggest_targets(sources: list[SchoolClass], targets: list[SchoolClass]) -> dict[int, int | None]:
    """Best-effort destination class for every source class.

    - Numbered classes go to the next level ('Class 5' -> 'Class 6'); when the
      next level does not exist in the destination year the class is left with
      no destination (a graduating class).
    - Un-numbered classes (Nursery, Prep, KG) are aligned by position, which is
      how a copied academic year lines up.
    """
    suggestions: dict[int, int | None] = {}
    for index, source in enumerate(sources):
        level = _level(source.name) or _level(source.code)
        if level is not None:
            suggestions[source.id] = next(
                (
                    t.id
                    for t in targets
                    if _level(t.name) == level + 1 or _level(t.code) == level + 1
                ),
                None,
            )
        else:
            suggestions[source.id] = targets[index + 1].id if index + 1 < len(targets) else None
    return suggestions


# -------------------------------------------------------------------- mapping
def get_mapping(db: Session, school_id: int, from_year_id: int, to_year_id: int) -> dict:
    from_year = _year(db, school_id, from_year_id)
    to_year = _year(db, school_id, to_year_id)
    if from_year.id == to_year.id:
        raise ValueError("Source and destination academic years must differ")

    sources = (
        db.query(SchoolClass)
        .filter(SchoolClass.school_id == school_id, SchoolClass.academic_year_id == from_year.id)
        .order_by(SchoolClass.name.asc())
        .all()
    )
    targets = (
        db.query(SchoolClass)
        .filter(SchoolClass.school_id == school_id, SchoolClass.academic_year_id == to_year.id)
        .order_by(SchoolClass.name.asc())
        .all()
    )
    progressions = _progressions(db, school_id, [c.id for c in sources], to_year.id)
    section_options = _section_options(db, [c.id for c in sources] + [c.id for c in targets])

    counts: dict[int, int] = {}
    if sources:
        rows = (
            db.query(SchoolClass.id, func.count(Student.id))
            .outerjoin(Student, Student.class_id == SchoolClass.id)
            .filter(
                SchoolClass.id.in_([c.id for c in sources]),
                (Student.enrollment_status == "active") | (Student.id.is_(None)),
            )
            .group_by(SchoolClass.id)
            .all()
        )
        counts = {class_id: int(count) for class_id, count in rows}

    target_by_id = {c.id: c for c in targets}
    suggestions = _suggest_targets(sources, targets)
    rows_payload = []
    for source in sources:
        progression = progressions.get(source.id)
        suggested = suggestions.get(source.id)
        to_class_id = progression.to_class_id if progression else None
        rows_payload.append(
            {
                "from_class_id": source.id,
                "from_class_name": source.name,
                "from_class_code": source.code,
                "student_count": counts.get(source.id, 0),
                "sections": section_options.get(source.id, []),
                "to_class_id": to_class_id,
                "suggested_to_class_id": suggested,
                "to_class_name": target_by_id[to_class_id].name if to_class_id in target_by_id else None,
                # An explicit "no next class" marks this as the graduating class.
                "is_graduating": progression is not None and progression.to_class_id is None,
            }
        )

    return {
        "from_academic_year": from_year,
        "to_academic_year": to_year,
        "rows": rows_payload,
        "destination_classes": [
            {
                "id": c.id,
                "name": c.name,
                "code": c.code,
                "sections": section_options.get(c.id, []),
            }
            for c in targets
        ],
    }


def save_mapping(db: Session, school_id: int, payload: PromotionMappingRequest) -> dict:
    from_year = _year(db, school_id, payload.from_academic_year_id)
    to_year = _year(db, school_id, payload.to_academic_year_id)
    if from_year.id == to_year.id:
        raise ValueError("Source and destination academic years must differ")

    source_ids = [m.from_class_id for m in payload.mappings]
    if not source_ids:
        raise ValueError("No classes were selected")
    sources = {c.id: c for c in db.query(SchoolClass).filter(SchoolClass.id.in_(source_ids)).all()}
    for class_id in source_ids:
        school_class = sources.get(class_id)
        if school_class is None or school_class.school_id != school_id:
            raise ValueError("Source class not found")
        if school_class.academic_year_id != from_year.id:
            raise ValueError(f"Class '{school_class.name}' does not belong to {from_year.name}")

    for item in payload.mappings:
        if item.to_class_id is None:
            # Explicit "no next class" -> graduating class.
            existing = (
                db.query(ClassProgression)
                .filter(ClassProgression.from_class_id == item.from_class_id)
                .first()
            )
            if existing is None:
                db.add(
                    ClassProgression(
                        school_id=school_id,
                        from_academic_year_id=from_year.id,
                        to_academic_year_id=to_year.id,
                        from_class_id=item.from_class_id,
                        to_class_id=None,
                    )
                )
            else:
                existing.to_class_id = None
                existing.to_academic_year_id = to_year.id
            continue

        target = db.get(SchoolClass, item.to_class_id)
        if target is None or target.school_id != school_id:
            raise ValueError("Destination class not found")
        if target.academic_year_id != to_year.id:
            raise ValueError(f"Class '{target.name}' does not belong to {to_year.name}")

        progression = (
            db.query(ClassProgression)
            .filter(ClassProgression.from_class_id == item.from_class_id)
            .first()
        )
        if progression is None:
            db.add(
                ClassProgression(
                    school_id=school_id,
                    from_academic_year_id=from_year.id,
                    to_academic_year_id=to_year.id,
                    from_class_id=item.from_class_id,
                    to_class_id=target.id,
                )
            )
        else:
            progression.to_class_id = target.id
            progression.to_academic_year_id = to_year.id
            progression.school_id = school_id

    db.commit()
    return get_mapping(db, school_id, from_year.id, to_year.id)


# ------------------------------------------------------------------ evaluation
def _evaluate(
    db: Session, school_id: int, students: list[Student], progressions: dict[int, ClassProgression]
) -> dict[int, dict]:
    """Apply the promotion criteria to a batch of students (one query each)."""
    if not students:
        return {}

    final_by_student: dict[int, FinalResult] = {}
    class_ids = sorted({s.class_id for s in students if s.class_id is not None})
    if class_ids:
        for row in (
            db.query(FinalResult)
            .filter(FinalResult.school_id == school_id, FinalResult.class_id.in_(class_ids))
            .all()
        ):
            final_by_student[row.student_id] = row

    exam_ids = sorted({eid for row in final_by_student.values() for eid in (row.exam_ids or [])})
    subjects_by_exam: dict[int, list[ExamSubject]] = {}
    if exam_ids:
        for exam_subject in db.query(ExamSubject).filter(ExamSubject.exam_id.in_(exam_ids)).all():
            subjects_by_exam.setdefault(exam_subject.exam_id, []).append(exam_subject)

    exam_subject_ids = [es.id for group in subjects_by_exam.values() for es in group]
    marks: dict[tuple[int, int], float] = {}
    if exam_subject_ids:
        for row in (
            db.query(ExamResult)
            .filter(
                ExamResult.exam_subject_id.in_(exam_subject_ids),
                ExamResult.student_id.in_([s.id for s in students]),
            )
            .all()
        ):
            marks[(row.student_id, row.exam_subject_id)] = row.marks_obtained

    subject_names = {
        s.id: s.name
        for s in db.query(Subject)
        .filter(Subject.id.in_([es.subject_id for group in subjects_by_exam.values() for es in group]))
        .all()
    } if exam_subject_ids else {}

    def _label(names: list[str]) -> str:
        shown = ", ".join(names[:4])
        return shown if len(names) <= 4 else f"{shown} +{len(names) - 4} more"

    evaluation: dict[int, dict] = {}
    for student in students:
        final = final_by_student.get(student.id)
        progression = progressions.get(student.class_id) if student.class_id is not None else None
        target_class_id = progression.to_class_id if progression is not None else None

        base = {
            "target_class_id": target_class_id,
            "final_result_id": final.id if final else None,
            "average_percentage": final.average_percentage if final else None,
            "pass_status": final.pass_status if final else None,
            "pass_threshold": final.pass_threshold if final else None,
            "grade": final.grade if final else None,
            "position": final.position if final else None,
            "subject_fails": [],
            "missing_subjects": [],
        }

        # 1. Last class of the school: graduating.
        if progression is not None and progression.to_class_id is None:
            base.update(
                suggestion="graduated",
                decision="graduated",
                reason=f"{_name_of_class(db, student.class_id) or 'This class'} is configured as the final class",
            )
            evaluation[student.id] = base
            continue

        # 2. Mapping not configured for this class yet.
        if progression is None:
            base.update(
                suggestion="review",
                decision=None,
                reason="Destination class not configured for this class",
            )
            evaluation[student.id] = base
            continue

        # 3. No final result for this student/class.
        if final is None:
            base.update(
                suggestion="review",
                decision=None,
                reason="No final result calculated for this student",
            )
            evaluation[student.id] = base
            continue

        # 4. Subject-wise pass/fail against each subject's pass marks.
        failed: list[str] = []
        missing: list[str] = []
        for exam_id in final.exam_ids or []:
            for exam_subject in subjects_by_exam.get(exam_id, []):
                obtained = marks.get((student.id, exam_subject.id))
                label = subject_names.get(exam_subject.subject_id, exam_subject.subject_name or "Subject")
                if obtained is None:
                    missing.append(label)
                elif obtained < exam_subject.pass_marks:
                    failed.append(label)
        base["subject_fails"] = sorted(set(failed))
        base["missing_subjects"] = sorted(set(missing))

        if missing:
            base.update(
                suggestion="review",
                decision=None,
                reason=f"Marks not entered for: {_label(base['missing_subjects'])}",
            )
        elif final.pass_status == "pass" and not failed:
            base.update(
                suggestion="promoted",
                decision="promoted",
                reason=(
                    f"{final.average_percentage}% >= {final.pass_threshold}% and all "
                    f"subjects passed"
                ),
            )
        else:
            if failed:
                reason = f"Failed subject(s): {_label(base['subject_fails'])}"
                if final.pass_status != "pass":
                    reason += f" (average {final.average_percentage}% < {final.pass_threshold}%)"
            else:
                reason = f"Average {final.average_percentage}% is below {final.pass_threshold}%"
            base.update(suggestion="repeated", decision="repeated", reason=reason)

        evaluation[student.id] = base

    return evaluation


# -------------------------------------------------------------------- preview
def preview_promotion(
    db: Session,
    school_id: int,
    from_year_id: int,
    to_year_id: int,
    *,
    from_class_id: int | None = None,
    section_id: int | None = None,
) -> dict:
    from_year = _year(db, school_id, from_year_id)
    to_year = _year(db, school_id, to_year_id)
    if from_year.id == to_year.id:
        raise ValueError("Source and destination academic years must differ")

    class_query = db.query(SchoolClass).filter(
        SchoolClass.school_id == school_id, SchoolClass.academic_year_id == from_year.id
    )
    if from_class_id is not None:
        class_query = class_query.filter(SchoolClass.id == from_class_id)
    source_classes = class_query.order_by(SchoolClass.name.asc()).all()
    if from_class_id is not None and not source_classes:
        raise ValueError("Class not found")
    source_ids = [c.id for c in source_classes]
    if not source_ids:
        raise ValueError("The source academic year has no classes")

    student_query = (
        db.query(Student)
        .filter(
            Student.school_id == school_id,
            Student.enrollment_status == "active",
            Student.class_id.in_(source_ids),
        )
        .order_by(Student.roll_number.asc().nullslast(), Student.first_name.asc())
    )
    if section_id is not None:
        student_query = student_query.filter(Student.section_id == section_id)
    students = student_query.all()

    progressions = _progressions(db, school_id, source_ids, to_year.id)
    evaluation = _evaluate(db, school_id, students, progressions)

    already = {
        p.student_id: p.decision
        for p in db.query(StudentPromotion)
        .filter(
            StudentPromotion.school_id == school_id,
            StudentPromotion.to_academic_year_id == to_year.id,
            StudentPromotion.student_id.in_([s.id for s in students]) if students else StudentPromotion.id.is_(None),
        )
        .all()
    }

    mapping = get_mapping(db, school_id, from_year.id, to_year.id)
    destination_by_id = {c["id"]: c for c in mapping["destination_classes"]}
    target_class_ids = [
        row["to_class_id"] for row in mapping["rows"] if row["to_class_id"] is not None
    ]
    section_options = _section_options(db, target_class_ids)
    sections_by_id = {
        s.id: s
        for section_list in _sections_of(db, target_class_ids).values()
        for s in section_list
    }
    source_section_names = {
        s.id: s.name
        for section_list in _sections_of(db, source_ids).values()
        for s in section_list
    }
    # Same class level in the destination year = the copy with the same code.
    destination_codes = {c["code"].strip().upper(): c["id"] for c in mapping["destination_classes"]}
    same_level_by_source = {
        source.id: destination_codes.get(source.code.strip().upper()) for source in source_classes
    }

    rows_payload = []
    summary = {"total": 0, "promoted": 0, "repeated": 0, "graduated": 0, "withdrawn": 0, "review": 0}
    for student in students:
        info = evaluation.get(student.id, {})
        suggestion = info.get("suggestion", "review")
        next_class_id = info.get("target_class_id")
        # A repeated student stays in the same class level of the new year (the
        # copy of their own class); everyone else goes to the mapped next class.
        same_level_id = same_level_by_source.get(student.class_id)
        target_class_id = same_level_id if suggestion == "repeated" else next_class_id

        destination = destination_by_id.get(target_class_id) if target_class_id else None
        # Default destination section: same section name when it exists.
        to_section = None
        if destination:
            wanted = source_section_names.get(student.section_id)
            if wanted:
                to_section = next(
                    (s for s in destination["sections"] if s["name"].strip().lower() == wanted.strip().lower()),
                    None,
                )
            if to_section is None and destination["sections"]:
                to_section = destination["sections"][0] if len(destination["sections"]) == 1 else None

        decision = info.get("decision")
        existing = already.get(student.id)
        if existing is not None:
            decision = existing

        rows_payload.append(
            {
                "student_id": student.id,
                "student_no": student.student_id,
                "student_name": _student_name(student),
                "roll_number": student.roll_number,
                "from_section_id": student.section_id,
                "from_section_name": source_section_names.get(student.section_id)
                if student.section_id
                else None,
                "final_result_id": info.get("final_result_id"),
                "average_percentage": info.get("average_percentage"),
                "pass_status": info.get("pass_status"),
                "pass_threshold": info.get("pass_threshold"),
                "grade": info.get("grade"),
                "position": info.get("position"),
                "subject_fails": info.get("subject_fails", []),
                "missing_subjects": info.get("missing_subjects", []),
                "suggestion": suggestion,
                "decision": decision,
                "reason": info.get("reason", ""),
                "is_overridden": bool(decision) and suggestion in DECISIONS and decision != suggestion,
                "next_class_id": next_class_id,
                "to_class_id": target_class_id,
                "to_class_name": destination["name"] if destination else None,
                "to_section_id": to_section["id"] if to_section else None,
                "to_section_name": to_section["name"] if to_section else None,
                "already_processed": existing is not None,
                "existing_decision": existing,
            }
        )
        summary["total"] += 1
        if suggestion == "review":
            summary["review"] += 1
        elif suggestion in summary:
            summary[suggestion] += 1

    return {
        "from_academic_year": from_year,
        "to_academic_year": to_year,
        "rows": rows_payload,
        "destination_classes": mapping["destination_classes"],
        "summary": summary,
    }


# -------------------------------------------------------------------- confirm
def confirm_promotion(db: Session, school_id: int, payload: PromotionConfirmRequest, performed_by: User | None) -> dict:
    from_year = _year(db, school_id, payload.from_academic_year_id)
    to_year = _year(db, school_id, payload.to_academic_year_id)
    if from_year.id == to_year.id:
        raise ValueError("Source and destination academic years must differ")
    if not payload.items:
        raise ValueError("No students were selected for promotion")

    student_ids = [item.student_id for item in payload.items]
    duplicated = [sid for sid, count in Counter(student_ids).items() if count > 1]
    if duplicated:
        raise ValueError("The same student appears more than once in this promotion run")

    students = {
        s.id: s
        for s in db.query(Student)
        .filter(Student.id.in_(student_ids), Student.school_id == school_id)
        .all()
    }
    not_found = [str(sid) for sid in student_ids if sid not in students]
    if not_found:
        raise ValueError(f"Students not found: {', '.join(not_found)}")

    already = {
        p.student_id: p.decision
        for p in db.query(StudentPromotion)
        .filter(
            StudentPromotion.school_id == school_id,
            StudentPromotion.to_academic_year_id == to_year.id,
            StudentPromotion.student_id.in_(student_ids),
        )
        .all()
    }
    if already:
        names = ", ".join(_student_name(students[sid]) for sid in already if sid in students)
        raise ValueError(f"Already processed for {to_year.name}: {names}")

    source_ids = sorted({s.class_id for s in students.values() if s.class_id is not None})
    progressions = _progressions(db, school_id, source_ids, to_year.id)
    evaluation = _evaluate(db, school_id, list(students.values()), progressions)

    summary = {"promoted": 0, "repeated": 0, "graduated": 0, "withdrawn": 0}
    now = datetime.now(timezone.utc)

    try:
        for item in payload.items:
            if item.decision not in DECISIONS:
                raise ValueError(f"Unknown promotion decision: {item.decision}")
            student = students[item.student_id]
            if student.enrollment_status != "active":
                raise ValueError(
                    f"{_student_name(student)} is not an active student (status: {student.enrollment_status})"
                )

            from_class_id = student.class_id
            from_section_id = student.section_id
            from_roll = student.roll_number
            source_class = db.get(SchoolClass, from_class_id) if from_class_id else None
            if source_class is None or source_class.school_id != school_id or source_class.academic_year_id != from_year.id:
                raise ValueError(f"{_student_name(student)} is not enrolled in {from_year.name}")

            # Close the source placement (create it if it predates this module).
            from_enrollment = (
                db.query(StudentEnrollment)
                .filter(
                    StudentEnrollment.student_id == student.id,
                    StudentEnrollment.academic_year_id == from_year.id,
                )
                .first()
            )
            if from_enrollment is None:
                from_enrollment = StudentEnrollment(
                    school_id=school_id,
                    student_id=student.id,
                    academic_year_id=from_year.id,
                    class_id=from_class_id,
                    section_id=from_section_id,
                    roll_number=from_roll,
                    status="active",
                )
                db.add(from_enrollment)
                db.flush()
            from_enrollment.status = CLOSED_STATUS[item.decision]

            to_enrollment: StudentEnrollment | None = None
            if item.decision in ("promoted", "repeated"):
                if item.to_class_id is None or item.to_section_id is None:
                    raise ValueError(
                        f"{_student_name(student)}: destination class and section are required "
                        f"for decision '{item.decision}'"
                    )
                destination_class = db.get(SchoolClass, item.to_class_id)
                if destination_class is None or destination_class.school_id != school_id:
                    raise ValueError(f"{_student_name(student)}: destination class not found")
                if destination_class.academic_year_id != to_year.id:
                    raise ValueError(
                        f"{_student_name(student)}: destination class does not belong to {to_year.name}"
                    )
                destination_section = db.get(Section, item.to_section_id)
                if destination_section is None or destination_section.school_id != school_id:
                    raise ValueError(f"{_student_name(student)}: destination section not found")
                if destination_section.class_id != destination_class.id:
                    raise ValueError(
                        f"{_student_name(student)}: section '{destination_section.name}' does not belong to "
                        f"class '{destination_class.name}'"
                    )

                if destination_section.capacity is not None:
                    occupied = _occupancy(db, [destination_section.id]).get(destination_section.id, 0)
                    if occupied >= destination_section.capacity:
                        raise ValueError(
                            f"Section {destination_class.name}-{destination_section.name} is full "
                            f"({occupied}/{destination_section.capacity}) and cannot take "
                            f"{_student_name(student)}"
                        )

                # Keep the roll number when it is still free, otherwise give the next one.
                taken_rolls = {
                    roll
                    for (roll,) in db.query(Student.roll_number)
                    .filter(Student.section_id == destination_section.id, Student.roll_number.is_not(None))
                    .all()
                }
                if from_roll is not None and from_roll not in taken_rolls:
                    new_roll = from_roll
                else:
                    new_roll = max(taken_rolls, default=0) + 1

                student.class_id = destination_class.id
                student.section_id = destination_section.id
                student.roll_number = new_roll
                student.enrollment_status = "active"

                to_enrollment = (
                    db.query(StudentEnrollment)
                    .filter(
                        StudentEnrollment.student_id == student.id,
                        StudentEnrollment.academic_year_id == to_year.id,
                    )
                    .first()
                )
                if to_enrollment is None:
                    to_enrollment = StudentEnrollment(
                        school_id=school_id,
                        student_id=student.id,
                        academic_year_id=to_year.id,
                        class_id=destination_class.id,
                        section_id=destination_section.id,
                        roll_number=new_roll,
                        status="active",
                    )
                    db.add(to_enrollment)
                else:
                    to_enrollment.class_id = destination_class.id
                    to_enrollment.section_id = destination_section.id
                    to_enrollment.roll_number = new_roll
                    to_enrollment.status = "active"
                    to_enrollment.school_id = school_id
                db.flush()
            else:
                # Graduated / withdrawn: keep the last placement untouched and
                # take the student out of the active roster. Records stay.
                student.enrollment_status = "inactive"

            info = evaluation.get(student.id, {})
            suggested = info.get("suggestion")
            db.add(
                StudentPromotion(
                    school_id=school_id,
                    student_id=student.id,
                    from_academic_year_id=from_year.id,
                    to_academic_year_id=to_year.id,
                    from_class_id=from_class_id,
                    from_section_id=from_section_id,
                    # Destination placement, taken from the student after the move.
                    to_class_id=student.class_id if item.decision in ("promoted", "repeated") else None,
                    to_section_id=student.section_id if item.decision in ("promoted", "repeated") else None,
                    decision=item.decision,
                    suggested_decision=suggested,
                    is_overridden=bool(suggested in DECISIONS and suggested != item.decision),
                    remarks=item.remarks,
                    from_enrollment_id=from_enrollment.id,
                    to_enrollment_id=to_enrollment.id if to_enrollment else None,
                    average_percentage=info.get("average_percentage"),
                    pass_status=info.get("pass_status"),
                    promoted_by=performed_by.id if performed_by else None,
                    processed_at=now,
                )
            )
            summary[item.decision] += 1

        current_academic_year_set = False
        if payload.set_current_academic_year:
            db.query(AcademicYear).filter(
                AcademicYear.school_id == school_id,
                AcademicYear.is_current.is_(True),
                AcademicYear.id != to_year.id,
            ).update({"is_current": False}, synchronize_session=False)
            to_year.is_current = True
            current_academic_year_set = True

        db.commit()
    except Exception:
        db.rollback()
        raise

    return {
        "processed": len(payload.items),
        **summary,
        "from_academic_year_id": from_year.id,
        "to_academic_year_id": to_year.id,
        "current_academic_year_set": current_academic_year_set,
    }


# --------------------------------------------------------- next-year preparation
def setup_next_year(db: Session, school_id: int, payload: SetupNextYearRequest) -> dict:
    """Create the destination academic year by copying a year's structure.

    Copies classes, sections, class subjects, section curriculum and the fee
    free structure of the timetable-preparation kind only. Fee groups,
    structures and balances are intentionally NOT copied: they belong to the
    school's fee setup for the new year.
    """
    from_year = _year(db, school_id, payload.from_academic_year_id)
    if payload.start_date >= payload.end_date:
        raise ValueError("Start date must be before the end date")
    if from_year.start_date and payload.start_date <= from_year.end_date:
        raise ValueError(f"The new year must start after {from_year.name} ends ({from_year.end_date})")
    if db.query(AcademicYear).filter(AcademicYear.school_id == school_id, AcademicYear.name == payload.name).first():
        raise ValueError("An academic year with this name already exists")

    source_classes = (
        db.query(SchoolClass)
        .filter(SchoolClass.school_id == school_id, SchoolClass.academic_year_id == from_year.id)
        .order_by(SchoolClass.id.asc())
        .all()
    )
    if not source_classes:
        raise ValueError("The selected academic year has no classes to copy")

    new_year = AcademicYear(
        name=payload.name,
        start_date=payload.start_date,
        end_date=payload.end_date,
        is_current=False,
        school_id=school_id,
    )
    db.add(new_year)
    db.flush()

    classes_created = 0
    sections_created = 0
    mappings: list[dict] = []
    new_classes: list[SchoolClass] = []
    try:
        for source in source_classes:
            new_class = SchoolClass(
                name=source.name,
                code=source.code,
                description=source.description,
                academic_year_id=new_year.id,
                school_id=school_id,
            )
            db.add(new_class)
            db.flush()
            classes_created += 1
            new_classes.append(new_class)

            # Subject load of the class itself.
            for subject in list(source.subjects):
                db.execute(class_subjects.insert().values(class_id=new_class.id, subject_id=subject.id))

            for section in db.query(Section).filter(Section.class_id == source.id).order_by(Section.id.asc()):
                new_section = Section(
                    name=section.name,
                    capacity=section.capacity,
                    room_id=section.room_id,
                    class_id=new_class.id,
                    school_id=school_id,
                )
                db.add(new_section)
                db.flush()
                sections_created += 1
                for row in db.query(SectionSubject).filter(SectionSubject.section_id == section.id):
                    db.add(
                        SectionSubject(
                            section_id=new_section.id,
                            subject_id=row.subject_id,
                            periods_per_week=row.periods_per_week,
                            school_id=school_id,
                        )
                    )

        # Class mapping for the new year: 'Class 5' -> 'Class 6', and the top
        # class (no next level in the new year) becomes a graduating class.
        suggestions = _suggest_targets(source_classes, new_classes)
        for source in source_classes:
            to_class_id = suggestions.get(source.id)
            mappings.append({"from_class_id": source.id, "to_class_id": to_class_id})
            db.add(
                ClassProgression(
                    school_id=school_id,
                    from_academic_year_id=from_year.id,
                    to_academic_year_id=new_year.id,
                    from_class_id=source.id,
                    to_class_id=to_class_id,
                )
            )

        if payload.set_current:
            db.query(AcademicYear).filter(
                AcademicYear.school_id == school_id,
                AcademicYear.is_current.is_(True),
                AcademicYear.id != new_year.id,
            ).update({"is_current": False}, synchronize_session=False)
            new_year.is_current = True

        db.commit()
    except Exception:
        db.rollback()
        raise

    return {
        "academic_year": new_year,
        "classes_created": classes_created,
        "sections_created": sections_created,
        "mappings": mappings,
    }


# -------------------------------------------------------------------- history
def student_history(db: Session, school_id: int, student_id: int) -> dict:
    student = db.get(Student, student_id)
    if student is None or student.school_id != school_id:
        raise ValueError("Student not found")

    enrollments = (
        db.query(StudentEnrollment)
        .filter(StudentEnrollment.student_id == student.id, StudentEnrollment.school_id == school_id)
        .order_by(StudentEnrollment.id.asc())
        .all()
    )
    promotions = (
        db.query(StudentPromotion)
        .filter(StudentPromotion.student_id == student.id, StudentPromotion.school_id == school_id)
        .order_by(StudentPromotion.id.asc())
        .all()
    )
    return {
        "student_id": student.id,
        "student_no": student.student_id,
        "student_name": _student_name(student),
        "enrollments": [_enrollment_payload(row) for row in enrollments],
        "promotions": [_promotion_payload(db, row) for row in promotions],
    }


def list_promotions(
    db: Session,
    school_id: int,
    *,
    from_year_id: int | None = None,
    to_year_id: int | None = None,
    student_id: int | None = None,
    limit: int = 100,
) -> list[dict]:
    query = db.query(StudentPromotion).filter(StudentPromotion.school_id == school_id)
    if from_year_id is not None:
        query = query.filter(StudentPromotion.from_academic_year_id == from_year_id)
    if to_year_id is not None:
        query = query.filter(StudentPromotion.to_academic_year_id == to_year_id)
    if student_id is not None:
        query = query.filter(StudentPromotion.student_id == student_id)
    rows = query.order_by(StudentPromotion.processed_at.desc().nullslast(), StudentPromotion.id.desc()).limit(limit).all()
    return [_promotion_payload(db, row) for row in rows]


def _enrollment_payload(row: StudentEnrollment) -> dict:
    return {
        "id": row.id,
        "academic_year_id": row.academic_year_id,
        "academic_year": row.academic_year_name,
        "class_id": row.class_id,
        "class_name": row.class_name,
        "section_id": row.section_id,
        "section_name": row.section_name,
        "roll_number": row.roll_number,
        "status": row.status,
    }


def _promotion_payload(db: Session, row: StudentPromotion) -> dict:
    def _year_name(year_id: int) -> str | None:
        year = db.get(AcademicYear, year_id)
        return year.name if year else None

    def _name(class_id: int | None, section_id: int | None) -> tuple[str | None, str | None]:
        class_name = _name_of_class(db, class_id)
        section_name = None
        if section_id is not None:
            section = db.get(Section, section_id)
            section_name = section.name if section else None
        return class_name, section_name

    from_class, from_section = _name(row.from_class_id, row.from_section_id)
    to_class, to_section = _name(row.to_class_id, row.to_section_id)

    promoter = db.get(User, row.promoted_by) if row.promoted_by else None
    promoter_name = None
    if promoter:
        promoter_name = f"{promoter.first_name} {promoter.last_name}".strip() or promoter.username

    return {
        "id": row.id,
        "student_id": row.student_id,
        "student_no": row.student.student_id if row.student else None,
        "student_name": _student_name(row.student) if row.student else "",
        "from_academic_year": _year_name(row.from_academic_year_id),
        "to_academic_year": _year_name(row.to_academic_year_id),
        "from_class": from_class,
        "from_section": from_section,
        "to_class": to_class,
        "to_section": to_section,
        "decision": row.decision,
        "decision_label": row.decision_label,
        "suggested_decision": row.suggested_decision,
        "is_overridden": bool(row.is_overridden),
        "remarks": row.remarks,
        "average_percentage": row.average_percentage,
        "pass_status": row.pass_status,
        "promoted_by": promoter_name,
        "processed_at": row.processed_at,
    }
