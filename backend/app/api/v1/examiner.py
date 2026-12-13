"""Examination Controller portal: monitoring, sign-off and report cards.

This router is deliberately mostly READ + ONE WRITE: it watches the
award-sheet pipeline (who has entered marks, what is still unverified),
compiles nothing itself (that is `POST /exams/{id}/calculate`, shared with
the Admin), signs results off (`approve_result`) and prints report cards.
Money, users and settings are not reachable from here.
"""

from __future__ import annotations

from datetime import UTC, date, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_permission
from app.models.award_sheet import AwardSheet
from app.models.exam import Exam
from app.models.exam_schedule import ExamSchedule
from app.models.grade import Grade
from app.models.result import Result
from app.models.school import School
from app.models.student import Student
from app.models.user import User
from app.schemas.exam_schedule import ExamApproveResponse
from app.services.report_export import build_excel, build_pdf

router = APIRouter(prefix="/examiner", tags=["Examination Controller"])


def _require_school(user: User) -> int:
    if user.school_id is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="School context required")
    return user.school_id


def _can(user: User, codename: str) -> bool:
    if user.is_superuser:
        return True
    return user.has_permission(codename)


def _exam(db: Session, exam_id: int, school_id: int) -> Exam:
    exam = db.get(Exam, exam_id)
    if not exam or exam.school_id != school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Exam not found")
    return exam


def _sheet_counts(db: Session, school_id: int, exam_id: int | None = None) -> dict[str, int]:
    query = db.query(AwardSheet.status, func.count(AwardSheet.id)).filter(AwardSheet.school_id == school_id)
    if exam_id:
        query = query.filter(AwardSheet.exam_id == exam_id)
    return {row[0]: row[1] for row in query.group_by(AwardSheet.status).all()}


def _corrections(db: Session, school_id: int, exam_id: int | None = None) -> int:
    query = db.query(func.count(AwardSheet.id)).filter(
        AwardSheet.school_id == school_id,
        AwardSheet.status == "submitted",
        AwardSheet.correction_req_at.isnot(None),
    )
    if exam_id:
        query = query.filter(AwardSheet.exam_id == exam_id)
    return int(query.scalar() or 0)


def _results_by_exam(db: Session, school_id: int) -> dict[int, int]:
    rows = (
        db.query(Result.exam_id, func.count(Result.id))
        .filter(Result.school_id == school_id)
        .group_by(Result.exam_id)
        .all()
    )
    return {row[0]: row[1] for row in rows}


def _stage(exam: Exam, sheets: dict[str, int], sheet_total: int, results: int, corrections: int) -> str:
    """Where this exam sits in the marks -> results pipeline."""
    if exam.is_published:
        return "published"
    if results and exam.approved_at:
        return "approved"
    if results:
        return "awaiting-approval"
    if sheet_total == 0:
        return "no-sheets"
    verified = sheets.get("verified", 0)
    if verified == sheet_total:
        return "ready-to-calculate"
    if sheets.get("submitted", 0) or corrections:
        return "awaiting-verification"
    return "marks-entry"


def _sheet_subject(sheet: AwardSheet) -> str | None:
    es = sheet.exam_subject
    return es.subject.name if es and es.subject else None


@router.get("/dashboard")
def dashboard(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_dashboard")),
):
    school_id = _require_school(current_user)
    today = date.today()

    exams = db.query(Exam).filter(Exam.school_id == school_id).all()
    results_by_exam = _results_by_exam(db, school_id)
    grades = int(db.query(func.count(Grade.id)).filter(Grade.school_id == school_id).scalar() or 0)

    sheets = _sheet_counts(db, school_id)
    sheet_total = sum(sheets.values())
    corrections = _corrections(db, school_id)

    schedule = {
        row[0]: row[1]
        for row in db.query(ExamSchedule.status, func.count(ExamSchedule.id))
        .filter(ExamSchedule.school_id == school_id)
        .group_by(ExamSchedule.status)
        .all()
    }

    published = [e for e in exams if e.is_published]
    calculated = [e for e in exams if results_by_exam.get(e.id)]
    awaiting_approval = [e for e in calculated if not e.approved_at and not e.is_published]
    scheduled_exam_ids = {
        row[0] for row in db.query(ExamSchedule.exam_id).filter(ExamSchedule.school_id == school_id).distinct()
    }
    exams_without_date_sheet = [e for e in exams if e.id not in scheduled_exam_ids]

    def exam_brief(e: Exam) -> dict:
        return {
            "id": e.id,
            "name": e.name,
            "exam_type": e.exam_type,
            "start_date": e.start_date,
            "end_date": e.end_date,
            "class_name": e.class_name,
            "is_published": e.is_published,
            "results": results_by_exam.get(e.id, 0),
            "approved_at": e.approved_at,
        }

    upcoming = sorted(
        [e for e in exams if not e.is_published and e.end_date >= today],
        key=lambda e: (e.start_date or today, e.id),
    )[:5]
    recent_sheets = (
        db.query(AwardSheet)
        .filter(
            AwardSheet.school_id == school_id,
            AwardSheet.status.in_(["submitted", "verified"]),
        )
        .order_by(AwardSheet.updated_at.desc())
        .limit(5)
        .all()
    )
    pending_sheets = (
        db.query(AwardSheet)
        .filter(AwardSheet.school_id == school_id, AwardSheet.status != "verified")
        .order_by(AwardSheet.updated_at.desc())
        .limit(5)
        .all()
    )

    actions = [
        ("Create an exam", "/exams", "create_exam"),
        ("Build a date sheet", "/date-sheet", "create_datesheet"),
        ("Verify award sheets", "/award-sheets", "review_awardsheet"),
        ("Compile results", "/result-compilation", "manage_result"),
        ("Approve results", "/result-approval", "approve_result"),
        ("Grading policy", "/grading-policies", "update_grade"),
        ("Print report cards", "/report-cards", "view_reportcard"),
        ("Exam reports", "/reports", "view_report"),
    ]

    return {
        "kpis": {
            "exams_total": len(exams),
            "exams_published": len(published),
            "exams_open": len(exams) - len(published),
            "exams_awaiting_approval": len(awaiting_approval),
            "sheets_total": sheet_total,
            "sheets_verified": sheets.get("verified", 0),
            "sheets_pending": sheet_total - sheets.get("verified", 0),
            "corrections_pending": corrections,
            "date_sheet_published": schedule.get("published", 0),
            "date_sheet_draft": schedule.get("draft", 0),
            "exams_without_date_sheet": len(exams_without_date_sheet),
            "grading_bands": grades,
        },
        "upcoming_exams": [exam_brief(e) for e in upcoming],
        "awaiting_approval": [exam_brief(e) for e in awaiting_approval[:5]],
        "recent_sheets": [
            {
                "id": s.id,
                "exam_id": s.exam_id,
                "exam_name": s.exam.name if s.exam else None,
                "subject_name": _sheet_subject(s),
                "section_name": s.section.name if s.section else None,
                "teacher_name": (f"{s.teacher.first_name} {s.teacher.last_name}" if s.teacher else None),
                "status": s.status,
                "submitted_at": s.submitted_at,
                "verified_at": s.verified_at,
            }
            for s in recent_sheets
        ],
        "pending_sheets": [
            {
                "id": s.id,
                "exam_name": s.exam.name if s.exam else None,
                "subject_name": _sheet_subject(s),
                "section_name": s.section.name if s.section else None,
                "status": s.status,
                "correction_reason": s.correction_reason,
            }
            for s in pending_sheets
        ],
        "quick_actions": [{"label": label, "href": href} for label, href, perm in actions if _can(current_user, perm)],
        "read_only": not _can(current_user, "manage_result"),
    }


@router.get("/marks-monitor")
def marks_monitor(
    exam_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_awardsheet")),
):
    """Who has entered marks, what is submitted, verified or stuck in correction."""
    school_id = _require_school(current_user)

    if exam_id:
        exam = _exam(db, exam_id, school_id)
        from app.api.v1.award_sheets import _to_response
        from app.services.award_sheet import get_section_students

        sheets = (
            db.query(AwardSheet)
            .filter(AwardSheet.school_id == school_id, AwardSheet.exam_id == exam.id)
            .order_by(AwardSheet.section_id, AwardSheet.exam_subject_id)
            .all()
        )
        rows = []
        for sheet in sheets:
            students = get_section_students(db, sheet.section_id)
            item = _to_response(sheet, students)
            item["complete"] = item["marks_count"] >= item["students_count"] > 0
            rows.append(item)
        counts = _sheet_counts(db, school_id, exam.id)
        return {
            "scope": "exam",
            "exam": {
                "id": exam.id,
                "name": exam.name,
                "start_date": exam.start_date,
                "end_date": exam.end_date,
                "class_name": exam.class_name,
                "is_published": exam.is_published,
                "approved_at": exam.approved_at,
            },
            "counts": {
                "total": sum(counts.values()),
                "verified": counts.get("verified", 0),
                "submitted": counts.get("submitted", 0),
                "draft": counts.get("draft", 0),
                "corrections": _corrections(db, school_id, exam.id),
            },
            "rows": rows,
        }

    exams = db.query(Exam).filter(Exam.school_id == school_id).order_by(Exam.start_date, Exam.id).all()
    results_by_exam = _results_by_exam(db, school_id)
    rows = []
    for exam in exams:
        counts = _sheet_counts(db, school_id, exam.id)
        total = sum(counts.values())
        rows.append(
            {
                "exam_id": exam.id,
                "exam_name": exam.name,
                "exam_type": exam.exam_type,
                "start_date": exam.start_date,
                "end_date": exam.end_date,
                "class_name": exam.class_name,
                "sheets_total": total,
                "verified": counts.get("verified", 0),
                "submitted": counts.get("submitted", 0),
                "draft": counts.get("draft", 0),
                "corrections": _corrections(db, school_id, exam.id),
                "subjects": len(exam.subjects),
                "results": results_by_exam.get(exam.id, 0),
                "is_published": exam.is_published,
                "stage": _stage(
                    exam, counts, total, results_by_exam.get(exam.id, 0), _corrections(db, school_id, exam.id)
                ),
            }
        )
    return {"scope": "all", "rows": rows}


@router.get("/pipeline")
def pipeline(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_exam")),
):
    """One row per exam: sheets -> calculated -> approved -> published."""
    school_id = _require_school(current_user)
    exams = db.query(Exam).filter(Exam.school_id == school_id).order_by(Exam.start_date, Exam.id).all()
    results_by_exam = _results_by_exam(db, school_id)

    approver_names = {
        u.id: f"{u.first_name} {u.last_name}"
        for u in db.query(User).filter(User.id.in_([e.approved_by for e in exams if e.approved_by])).all()
    }
    schedule_by_exam: dict[int, dict] = {}
    for row in (
        db.query(ExamSchedule.exam_id, ExamSchedule.status, func.count(ExamSchedule.id))
        .filter(ExamSchedule.school_id == school_id)
        .group_by(ExamSchedule.exam_id, ExamSchedule.status)
        .all()
    ):
        entry = schedule_by_exam.setdefault(row[0], {"entries": 0, "published": 0, "draft": 0})
        entry["entries"] += row[2]
        entry[row[1]] = row[2]

    out = []
    for exam in exams:
        counts = _sheet_counts(db, school_id, exam.id)
        total = sum(counts.values())
        results = results_by_exam.get(exam.id, 0)
        sched = schedule_by_exam.get(exam.id, {"entries": 0, "published": 0, "draft": 0})
        out.append(
            {
                "exam_id": exam.id,
                "exam_name": exam.name,
                "exam_type": exam.exam_type,
                "start_date": exam.start_date,
                "end_date": exam.end_date,
                "class_name": exam.class_name,
                "status": exam.status,
                "is_published": exam.is_published,
                "sheets_total": total,
                "verified": counts.get("verified", 0),
                "submitted": counts.get("submitted", 0),
                "draft": counts.get("draft", 0),
                "corrections": _corrections(db, school_id, exam.id),
                "results": results,
                "approved_by": exam.approved_by,
                "approved_by_name": approver_names.get(exam.approved_by),
                "approved_at": exam.approved_at,
                "date_sheet_entries": sched["entries"],
                "date_sheet_published": sched["published"],
                "stage": _stage(exam, counts, total, results, _corrections(db, school_id, exam.id)),
            }
        )
    return out


@router.post("/exams/{exam_id}/approve", response_model=ExamApproveResponse)
def approve_results(
    exam_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("approve_result")),
):
    """The Examination Controller signs off compiled results before publication."""
    school_id = _require_school(current_user)
    exam = _exam(db, exam_id, school_id)
    if exam.is_published:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Results are already published")
    has_results = db.query(Result.id).filter(Result.exam_id == exam.id).first()
    if not has_results:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Calculate the results before approving them",
        )
    exam.approved_by = current_user.id
    exam.approved_at = datetime.now(UTC)
    db.commit()
    db.refresh(exam)
    name = f"{current_user.first_name} {current_user.last_name}".strip()
    return ExamApproveResponse(
        id=exam.id,
        approved_by=exam.approved_by,
        approved_by_name=name,
        approved_at=exam.approved_at,
        is_published=exam.is_published,
    )


@router.get("/report-card")
def report_card(
    exam_id: int,
    student_id: int,
    format: str = Query(default="json", pattern="^(json|pdf|excel)$"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_reportcard")),
):
    """One student's report card for one exam: on screen, as Excel or as PDF."""
    school_id = _require_school(current_user)
    exam = _exam(db, exam_id, school_id)
    student = db.get(Student, student_id)
    if not student or student.school_id != school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Student not found")
    result = db.query(Result).filter(Result.exam_id == exam.id, Result.student_id == student.id).first()
    if not result:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Results have not been calculated for this exam yet",
        )

    from app.api.v1.exams import _build_result_response

    detail = _build_result_response(db, result, exam, school_id)
    school = db.get(School, school_id)
    student_name = f"{student.first_name} {student.last_name}".strip()
    approver = db.get(User, exam.approved_by) if exam.approved_by else None

    subjects = [
        {
            "subject": row.subject_name,
            "total": row.total_marks,
            "obtained": row.marks_obtained,
            "grade": row.grade or "-",
            "result": "Pass" if row.passed else "Fail",
        }
        for row in detail.subject_results
    ]
    summary = {
        "total_marks": detail.total_marks,
        "marks_obtained": detail.marks_obtained,
        "percentage": detail.percentage,
        "grade": detail.grade,
        "grade_point": detail.grade_point,
        "position": detail.position,
        "section_rank": detail.section_rank,
        "pass_status": detail.pass_status,
        "grace_marks": detail.grace_marks,
        "is_overridden": detail.is_overridden,
        "override_remarks": detail.override_remarks,
    }
    payload = {
        "school": {
            "name": school.name if school else "",
            "code": school.code if school else "",
            "address": school.address if school else None,
            "phone": school.phone if school else None,
        },
        "exam": {
            "id": exam.id,
            "name": exam.name,
            "exam_type": exam.exam_type,
            "start_date": exam.start_date,
            "end_date": exam.end_date,
            "overall_pass_percentage": exam.overall_pass_percentage,
            "is_published": exam.is_published,
            "approved_by": f"{approver.first_name} {approver.last_name}" if approver else None,
            "approved_at": exam.approved_at,
            "graded_at": detail.finalized_at,
        },
        "student": {
            "id": student.id,
            "name": student_name,
            "admission_number": student.admission_number,
            "student_no": student.student_id,
            "roll_number": student.roll_number,
            "class_name": student.school_class.name if student.school_class else None,
            "section_name": student.section.name if student.section else None,
            "gender": student.gender,
            "date_of_birth": student.date_of_birth,
        },
        "subjects": subjects,
        "summary": summary,
    }

    if format == "json":
        return payload

    columns = [
        {"key": "subject", "label": "Subject"},
        {"key": "total", "label": "Total Marks", "numeric": True},
        {"key": "obtained", "label": "Obtained", "numeric": True},
        {"key": "grade", "label": "Grade"},
        {"key": "result", "label": "Result"},
    ]
    title = f"{payload['school']['name']} - Report Card - {student_name}"
    subtitle = (
        f"{exam.name} | {payload['student']['class_name'] or ''} "
        f"{payload['student']['section_name'] or ''} | Roll "
        f"{payload['student']['roll_number'] if payload['student']['roll_number'] is not None else '-'}"
    )
    export_summary = {
        "Student": student_name,
        "Admission No": payload["student"]["admission_number"] or payload["student"]["student_no"],
        "Class": subtitle.split(" | ")[1],
        "Exam": exam.name,
        "Total": f"{summary['marks_obtained']} / {summary['total_marks']}",
        "Percentage": f"{summary['percentage']}%",
        "Grade": summary["grade"],
        "Position": summary["position"] or "-",
        "Result": summary["pass_status"].upper(),
        "Approved by": payload["exam"]["approved_by"] or "not approved yet",
    }
    filename = f"report-card-{payload['student']['student_no']}-{exam.id}"

    if format == "excel":
        content = build_excel(title, columns, subjects, export_summary)
        return Response(
            content=content,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{filename}.xlsx"'},
        )
    content = build_pdf(title, columns, subjects, export_summary, subtitle=subtitle)
    return Response(
        content=content,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}.pdf"'},
    )
