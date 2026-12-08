"""Award-sheet workflow: teacher marks entry, Excel template/import, result engine.

The award sheet is the heart of the examination module. All marks originate here
and flow into the Result engine which computes totals, percentage, grade,
pass/fail, positions, and supports principal overrides.
"""
import io
from datetime import UTC, datetime

from sqlalchemy.orm import Session, joinedload

from app.crud.grade import get_grade_for_percentage
from app.models.award_sheet import AwardSheet, AwardSheetMark, ResultOverride
from app.models.exam import Exam, ExamSubject
from app.models.result import Result
from app.models.student import Student
from app.models.teacher_subject_assignment import TeacherSubjectAssignment


# ---------------------------------------------------------------------------
# Sheet generation
# ---------------------------------------------------------------------------


def generate_award_sheets(db: Session, exam: Exam, teacher_id: int | None = None) -> tuple[int, int]:
    from app.models.section import Section

    query = db.query(Section).filter(Section.class_id == exam.class_id, Section.school_id == exam.school_id)
    if exam.section_ids:
        query = query.filter(Section.id.in_(exam.section_ids))
    sections = query.all()
    created = 0
    skipped = 0
    for section in sections:
        for exam_subject in exam.subjects:
            exists = (
                db.query(AwardSheet)
                .filter(
                    AwardSheet.exam_id == exam.id,
                    AwardSheet.exam_subject_id == exam_subject.id,
                    AwardSheet.section_id == section.id,
                )
                .first()
            )
            if exists:
                skipped += 1
                continue
            if teacher_id:
                assigned_teacher = teacher_id
            else:
                assigned_teacher = _find_teacher_for(db, exam.school_id, exam_subject.subject_id, section.id)
            db.add(
                AwardSheet(
                    exam_id=exam.id,
                    exam_subject_id=exam_subject.id,
                    class_id=exam.class_id,
                    section_id=section.id,
                    teacher_id=assigned_teacher,
                    school_id=exam.school_id,
                    status="draft",
                )
            )
            created += 1
    db.commit()
    return created, skipped


def _find_teacher_for(db: Session, school_id: int, subject_id: int, section_id: int) -> int | None:
    row = (
        db.query(TeacherSubjectAssignment)
        .filter(
            TeacherSubjectAssignment.school_id == school_id,
            TeacherSubjectAssignment.subject_id == subject_id,
            TeacherSubjectAssignment.section_id == section_id,
        )
        .first()
    )
    if not row:
        row = (
            db.query(TeacherSubjectAssignment)
            .filter(
                TeacherSubjectAssignment.school_id == school_id,
                TeacherSubjectAssignment.subject_id == subject_id,
                TeacherSubjectAssignment.section_id.is_(None),
            )
            .first()
        )
    return row.teacher_id if row else None


# ---------------------------------------------------------------------------
# Marks entry
# ---------------------------------------------------------------------------


def get_sheet_with_details(db: Session, sheet_id: int) -> AwardSheet | None:
    return (
        db.query(AwardSheet)
        .options(
            joinedload(AwardSheet.marks),
            joinedload(AwardSheet.exam_subject),
            joinedload(AwardSheet.section),
        )
        .filter(AwardSheet.id == sheet_id)
        .first()
    )


def get_section_students(db: Session, section_id: int) -> list[Student]:
    return (
        db.query(Student)
        .filter(Student.section_id == section_id, Student.enrollment_status == "active")
        .order_by(
            Student.roll_number.asc().nulls_last(),
            Student.student_id.asc(),
            Student.first_name.asc(),
        )
        .all()
    )


def save_sheet_marks(db: Session, sheet: AwardSheet, marks: list[dict]) -> AwardSheet:
    if sheet.status not in ("draft", "correcting"):
        raise ValueError(f"Sheet is {sheet.status}; only draft sheets can be edited")
    max_marks = sheet.exam_subject.total_marks
    for entry in marks:
        obtained = float(entry.get("marks_obtained", 0))
        if entry["student_id"] and not marks_cover(obtained, max_marks):
            raise ValueError(f"Invalid marks {obtained}; must be 0-{max_marks}")

    existing = {d.student_id: d for d in sheet.marks}
    incoming = {m["student_id"]: m for m in marks}
    for student in get_section_students(db, sheet.section_id):
        entry = incoming.get(student.id)
        if entry is None:
            continue
        detail = existing.get(student.id)
        if detail is None:
            db.add(
                AwardSheetMark(
                    award_sheet_id=sheet.id,
                    student_id=student.id,
                    marks_obtained=float(entry["marks_obtained"]),
                    remarks=(entry.get("remarks") or None),
                )
            )
        else:
            detail.marks_obtained = float(entry["marks_obtained"])
            detail.remarks = entry.get("remarks") or None
    db.commit()
    db.refresh(sheet)
    return sheet


def marks_cover(obtained: float, total: float) -> bool:
    return 0 <= obtained <= total


def submit_award_sheet(db: Session, sheet: AwardSheet, user_id: int) -> AwardSheet:
    section_students = get_section_students(db, sheet.section_id)
    entered = {d.student_id for d in sheet.marks}
    missing = [st.student_id for st in section_students if st.id not in entered]
    if missing:
        raise ValueError(f"{len(missing)} student(s) are missing marks")

    sheet.status = "submitted"
    sheet.submitted_by = user_id
    sheet.submitted_at = datetime.now(UTC)
    db.commit()
    return sheet


def request_sheet_correction(db: Session, sheet: AwardSheet, user_id: int, reason: str) -> AwardSheet:
    if sheet.status != "submitted":
        raise ValueError("Only submitted sheets can be opened for correction")
    sheet.correction_req_by = user_id
    sheet.correction_req_at = datetime.now(UTC)
    sheet.correction_reason = reason
    db.commit()
    return sheet


def decide_sheet_correction(db: Session, sheet: AwardSheet, accept: bool) -> AwardSheet:
    if not sheet.correction_req_by:
        raise ValueError("No correction request pending on this sheet")
    sheet.status = "submitted" if not accept else "draft"
    sheet.correction_req_by = None
    sheet.correction_req_at = None
    sheet.correction_reason = None
    sheet.verified_by = None
    sheet.verified_at = None
    db.commit()
    return sheet


def verify_award_sheet(db: Session, sheet: AwardSheet, user_id: int) -> AwardSheet:
    if sheet.status != "submitted":
        raise ValueError("Only submitted sheets can be verified")
    sheet.status = "verified"
    sheet.verified_by = user_id
    sheet.verified_at = datetime.now(UTC)
    db.commit()
    return sheet


def bulk_verify_award_sheets(db: Session, exam: Exam, user_id: int, school_id: int) -> dict:
    """Verify all submitted sheets for an exam that have no pending correction requests."""
    sheets = (
        db.query(AwardSheet)
        .filter(
            AwardSheet.exam_id == exam.id,
            AwardSheet.school_id == school_id,
            AwardSheet.status == "submitted",
            AwardSheet.correction_req_by.is_(None),
        )
        .all()
    )
    verified = 0
    skipped = 0
    for sheet in sheets:
        sheet.status = "verified"
        sheet.verified_by = user_id
        sheet.verified_at = datetime.now(UTC)
        verified += 1
    db.commit()
    return {"verified": verified, "skipped": skipped}


# ---------------------------------------------------------------------------
# Excel template + parsing
# ---------------------------------------------------------------------------


def build_excel_template(sheet: AwardSheet, students: list[Student]) -> bytes:
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError("openpyxl is required for Excel export") from exc

    wb = Workbook()
    ws = wb.active
    ws.title = "Award Sheet"
    subject = sheet.exam_subject.subject
    ws["A1"] = f"{sheet.exam.name} - {sheet.section.name} - {subject.name}"
    ws["A1"].font = Font(bold=True, size=13)
    ws["A2"] = f"Maximum Marks: {sheet.exam_subject.total_marks}   Passing: {sheet.exam_subject.pass_marks}"
    ws["A2"].font = Font(size=10, color="666666")

    header = ["Roll No", "Admission No", "Student Name", "Max Marks", "Marks Obtained"]
    for col, text in enumerate(header, start=1):
        cell = ws.cell(row=3, column=col, value=text)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="2563EB")
    ws.freeze_panes = "A4"

    for idx, st in enumerate(students, start=4):
        ws.cell(row=idx, column=1, value=st.roll_number)
        ws.cell(row=idx, column=2, value=str(st.student_id))
        ws.cell(row=idx, column=3, value=f"{st.first_name} {st.last_name}")
        ws.cell(row=idx, column=4, value=sheet.exam_subject.total_marks)

    for col, w in enumerate([12, 18, 32, 12, 16], start=1):
        ws.column_dimensions[chr(64 + col)].width = w

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf.getvalue()


def parse_excel_marks(file_bytes: bytes, sheet: AwardSheet, students: list[Student]) -> dict:
    try:
        from openpyxl import load_workbook
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError("openpyxl is required for Excel import") from exc

    wb = load_workbook(io.BytesIO(file_bytes), data_only=True)
    ws = wb.active
    max_marks = sheet.exam_subject.total_marks
    students_by_no = {st.student_id: st for st in students}
    students_by_roll = {st.roll_number: st for st in students if st.roll_number}

    rows_payload = []
    error_rows: list[dict] = []
    seen: set[int] = set()

    for row_no, row in enumerate(ws.iter_rows(min_row=4, values_only=True), start=4):
        if not row or all(v is None or str(v).strip() == "" for v in row):
            continue
        roll, admission, name, _max, obtained = (list(row) + [None] * 5)[:5]
        label = name or admission or roll

        if obtained is None or str(obtained).strip() == "":
            error_rows.append({"row_no": row_no, "student": str(label), "message": "Marks are missing"})
            continue

        student = students_by_no.get(str(admission).strip())
        if student is None and roll is not None and str(roll).strip().isdigit():
            student = students_by_roll.get(int(roll))
        if student is None:
            error_rows.append({"row_no": row_no, "student": str(label), "message": "Student not found in this section"})
            continue
        if student.id in seen:
            error_rows.append({"row_no": row_no, "student": str(label), "message": "Duplicate student row"})
            continue

        try:
            marks = float(str(obtained).strip())
        except ValueError:
            error_rows.append({"row_no": row_no, "student": str(label), "message": f"'{obtained}' is not a number"})
            continue
        if marks < 0 or marks > max_marks:
            error_rows.append({"row_no": row_no, "student": str(label), "message": f"Marks {marks} exceed maximum {max_marks}"})
            continue

        seen.add(student.id)
        rows_payload.append({"student_id": student.id, "marks_obtained": marks})

    missing = [st for st in students if st.id not in seen]
    if missing:
        error_rows.append({"row_no": None, "student": "-", "message": f"{len(missing)} student(s) in this section have no marks"})

    return {
        "sheet_id": sheet.id,
        "rows": len(students),
        "valid": len(rows_payload),
        "errors": len(error_rows),
        "missing": len(missing),
        "error_rows": error_rows,
        "rows_payload": rows_payload,
    }


# ---------------------------------------------------------------------------
# Result engine
# ---------------------------------------------------------------------------


def calculate_results_for_exam(db: Session, exam: Exam, school_id: int) -> dict:
    """Recompute all results of an exam from its verified award sheets.

    Sections whose award sheets are not all verified are reported and skipped.
    Existing principal overrides are preserved across recalculation.
    """
    from app.models.section import Section

    if not exam.subjects:
        raise ValueError("Exam has no subjects configured")

    sections = (
        db.query(Section)
        .filter(Section.class_id == exam.class_id, Section.school_id == school_id)
        .all()
    )

    incomplete: list[dict] = []
    section_sheets: dict[int, dict[int, AwardSheet]] = {}
    for section in sections:
        sheets = {
            s.exam_subject_id: s
            for s in db.query(AwardSheet)
            .filter(AwardSheet.exam_id == exam.id, AwardSheet.section_id == section.id)
            .all()
        }
        section_sheets[section.id] = sheets
        if len(sheets) != len(exam.subjects):
            incomplete.append(
                {
                    "section_id": section.id,
                    "section_name": section.name,
                    "message": f"{len(sheets)}/{len(exam.subjects)} award sheets available",
                }
            )
            continue
        for es in exam.subjects:
            sheet = sheets.get(es.id)
            if sheet is None or sheet.status != "verified":
                incomplete.append(
                    {
                        "section_id": section.id,
                        "section_name": section.name,
                        "subject_id": es.subject_id,
                        "message": f"Award sheet for subject #{es.subject_id} is not verified",
                    }
                )
                break
    if incomplete:
        return {"calculated": 0, "students": [], "incomplete_sections": incomplete}

    total_marks = sum(es.total_marks for es in exam.subjects)
    subject_pass = {es.id: es.pass_marks for es in exam.subjects}

    existing_results = {r.student_id: r for r in db.query(Result).filter(Result.exam_id == exam.id).all()}
    preserved_overrides = {
        ro.student_id: ro
        for ro in db.query(ResultOverride).filter(ResultOverride.exam_id == exam.id).all()
    }
    overridden = {
        sid: (
            r.override_reason,
            r.override_remarks,
            r.finalized_at,
            preserved_overrides[sid].approved_by if sid in preserved_overrides else None,
        )
        for sid, r in existing_results.items()
        if r.is_overridden
    }

    db.query(Result).filter(Result.exam_id == exam.id).delete()
    db.query(ResultOverride).filter(ResultOverride.exam_id == exam.id).delete()
    db.flush()

    all_results: list[Result] = []
    by_section: dict[int, list[Result]] = {}
    for section in sections:
        sheets = section_sheets[section.id]
        students = get_section_students(db, section.id)
        section_results: list[Result] = []
        for student in students:
            obtained = 0.0
            failed_subjects: list[str] = []
            for es in exam.subjects:
                mark = next(
                    (m.marks_obtained for m in sheets[es.id].marks if m.student_id == student.id),
                    0.0,
                )
                obtained += mark
                if mark < subject_pass[es.id]:
                    failed_subjects.append(es.subject.name if es.subject else f"subject#{es.subject_id}")
            percentage = round(obtained / total_marks * 100, 2) if total_marks else 0.0

            overall_pass = percentage >= exam.overall_pass_percentage
            pass_status = "pass" if (overall_pass and not failed_subjects) else "fail"

            grade_obj = get_grade_for_percentage(db, percentage, school_id)
            result = Result(
                exam_id=exam.id,
                student_id=student.id,
                section_id=section.id,
                total_marks=float(total_marks),
                marks_obtained=obtained,
                percentage=percentage,
                grade=grade_obj.name if grade_obj else None,
                grade_point=grade_obj.grade_point if grade_obj else None,
                pass_status=pass_status,
                school_id=school_id,
            )
            if student.id in overridden:
                reason, remarks, finalized, approved_by = overridden[student.id]
                result.pass_status = "pass"
                result.is_overridden = True
                result.override_reason = reason
                result.override_remarks = remarks
                result.finalized_at = finalized
            db.add(result)
            section_results.append(result)
            all_results.append(result)
        by_section[section.id] = section_results

    db.flush()
    for r in all_results:
        if r.is_overridden:
            reason, remarks, finalized, approved_by = overridden[r.student_id]
            db.add(
                ResultOverride(
                    result_id=r.id,
                    exam_id=exam.id,
                    student_id=r.student_id,
                    approved_by=approved_by,
                    original_status="fail",
                    new_status="pass",
                    reason=reason or "override",
                    remarks=remarks,
                    approved_at=finalized or datetime.now(UTC),
                )
            )
    db.flush()
    for section_results in by_section.values():
        section_results.sort(key=lambda r: r.percentage, reverse=True)
        previous_pct = None
        rank = 0
        for i, r in enumerate(section_results, start=1):
            if r.percentage != previous_pct:
                rank = i
                previous_pct = r.percentage
            r.section_rank = rank

    all_results.sort(key=lambda r: r.percentage, reverse=True)
    previous_pct = None
    rank = 0
    for i, r in enumerate(all_results, start=1):
        if r.percentage != previous_pct:
            rank = i
            previous_pct = r.percentage
        r.position = rank

    db.commit()
    for r in all_results:
        db.refresh(r)

    return {
        "calculated": len(all_results),
        "incomplete_sections": [],
    }


def finalize_exam_results(db: Session, exam: Exam) -> None:
    db.query(Result).filter(Result.exam_id == exam.id).update({"finalized_at": datetime.now(UTC)})
    exam.is_published = True
    exam.status = "published"
    db.commit()


def override_student_result(
    db: Session,
    exam: Exam,
    student_id: int,
    user_id: int,
    reason: str,
    remarks: str | None,
) -> Result:
    result = (
        db.query(Result)
        .filter(Result.exam_id == exam.id, Result.student_id == student_id)
        .first()
    )
    if not result:
        raise ValueError("No calculated result yet for this student")
    if result.pass_status == "pass":
        raise ValueError("Student already passed")
    if not (reason and reason.strip()):
        raise ValueError("An override reason is required")

    db.add(
        ResultOverride(
            result_id=result.id,
            exam_id=exam.id,
            student_id=student_id,
            approved_by=user_id,
            original_status=result.pass_status,
            new_status="pass",
            reason=reason.strip(),
            remarks=remarks,
            approved_at=datetime.now(UTC),
        )
    )
    result.pass_status = "pass"
    result.is_overridden = True
    result.override_reason = reason.strip()
    result.override_remarks = remarks
    db.commit()
    db.refresh(result)
    return result