"""AI attendance & student risk prediction.

Design contract:

- *Rules first, AI second*: risk scores/factors are computed deterministically
  from actual attendance and exam records, so every alert can show its reasons.
  Gemini only writes a grounded English narrative on top.
- *Warnings, not decisions*: output is a StudentRiskAlert for staff review;
  nothing here enrols, suspends, or penalises a student.
- *Multi-tenant*: every query hard-filters on ``school_id``.
- *Controlled notifications*: staff (school admins + the student's section
  teachers) are notified for new/escalated alerts. Parents are never notified
  automatically - only via the explicit ``notify_parents`` staff action.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

from loguru import logger
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.formatting import display_date
from app.crud.notification import create_notification
from app.models.attendance import Attendance, AttendanceDetail
from app.models.exam import Exam
from app.models.leave_application import LeaveApplication
from app.models.result import Result
from app.models.student import Student
from app.models.student_risk_alert import StudentRiskAlert
from app.models.teacher import Teacher
from app.models.teacher_subject_assignment import TeacherSubjectAssignment
from app.models.user import User

LEVEL_RANK = {"medium": 1, "high": 2}
DISCLAIMER = "This is an AI-assisted warning for human review, not a final decision about the student."

# --------------------------------------------------------------------------- #
# pure inputs
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class AttendanceRecord:
    day: date
    status: str  # present | absent | leave | late | excused


@dataclass(frozen=True)
class GradeRecord:
    exam: str
    exam_date: date | None
    percentage: float
    grade: str | None = None
    pass_status: str | None = None


@dataclass
class Assessment:
    score: float
    level: str | None
    factors: list[dict] = field(default_factory=list)
    window_from: date | None = None
    window_to: date | None = None
    attendance_percentage: float | None = None
    grade_history: list[GradeRecord] = field(default_factory=list)


# --------------------------------------------------------------------------- #
# pure helpers
# --------------------------------------------------------------------------- #
def attendance_percentage(records: list[AttendanceRecord]) -> float | None:
    """(present + late) / (marked - leave - excused), matching the SMS report formula."""
    counted = [r for r in records if r.status not in ("leave", "excused")]
    if not counted:
        return None
    present = sum(1 for r in counted if r.status in ("present", "late"))
    return round(present * 100.0 / len(counted), 1)


def _consecutive_absence_run(records: list[AttendanceRecord], max_gap_days: int = 3) -> tuple[int, list[date]]:
    """Longest run of absent days (weekend-sized gaps allowed)."""
    by_day: dict[date, str] = {}
    for r in records:
        by_day[r.day] = r.status
    best_run: list[date] = []
    run: list[date] = []
    previous: date | None = None
    for day in sorted(by_day):
        status = by_day[day]
        if status == "absent":
            if previous is not None and (day - previous).days <= max_gap_days:
                run.append(day)
            else:
                run = [day]
            if len(run) > len(best_run):
                best_run = list(run)
            previous = day
        else:
            run = []
            previous = None
    return len(best_run), best_run


def _factor(code: str, label: str, detail: str, score: float, evidence: list[dict]) -> dict:
    return {"code": code, "label": label, "detail": detail, "score": round(score, 1), "evidence": evidence}


def _absence_evidence(days: list[date]) -> list[dict]:
    return [
        {
            "type": "absence",
            "label": f"Absent on {display_date(d)}",
            "occurred_on": d.isoformat(),
            "detail": None,
            "value": None,
        }
        for d in days[:10]
    ]


def _late_evidence(days: list[date]) -> list[dict]:
    return [
        {
            "type": "late",
            "label": f"Late arrival on {display_date(d)}",
            "occurred_on": d.isoformat(),
            "detail": None,
            "value": None,
        }
        for d in days[:10]
    ]


def classify(score: float) -> str | None:
    if score >= settings.RISK_HIGH_SCORE:
        return "high"
    if score >= settings.RISK_MEDIUM_SCORE:
        return "medium"
    return None


def score_student(
    records: list[AttendanceRecord],
    grades: list[GradeRecord],
    *,
    as_of: date | None = None,
    window_days: int | None = None,
) -> Assessment:
    """Deterministically score one student from actual attendance + grade records.

    ``records`` should already exclude absences covered by approved leave
    (the DB gatherer rewrites those to "leave").
    """
    as_of = as_of or date.today()
    window_days = window_days or settings.RISK_WINDOW_DAYS
    recent_from = as_of - timedelta(days=window_days - 1)
    prev_from = recent_from - timedelta(days=window_days)

    recent = [r for r in records if recent_from <= r.day <= as_of]
    previous = [r for r in records if prev_from <= r.day < recent_from]
    recent_pct = attendance_percentage(recent)
    prev_pct = attendance_percentage(previous)

    factors: list[dict] = []
    score = 0.0

    # 1) attendance decline (recent window vs previous window)
    if recent_pct is not None and prev_pct is not None:
        drop = round(prev_pct - recent_pct, 1)
        if drop >= settings.RISK_ATTENDANCE_DROP_POINTS:
            points = 25.0
            score += points
            factors.append(
                _factor(
                    "attendance_decline",
                    "Attendance is declining",
                    f"Attendance fell from {prev_pct}% to {recent_pct}% "
                    f"(down {drop} points) over the last {window_days} days.",
                    points,
                    [
                        {
                            "type": "attendance",
                            "label": f"{prev_pct}% in the previous {window_days} days",
                            "value": prev_pct,
                            "detail": f"Window {prev_from} to {recent_from - timedelta(days=1)}",
                        },
                        {
                            "type": "attendance",
                            "label": f"{recent_pct}% in the last {window_days} days",
                            "value": recent_pct,
                            "detail": f"Window {recent_from} to {as_of}",
                        },
                    ],
                )
            )

    # 2) repeated unexcused absences
    absence_days = sorted(r.day for r in recent if r.status == "absent")
    if len(absence_days) >= settings.RISK_ABSENCE_THRESHOLD:
        points = 25.0 if len(absence_days) < 2 * settings.RISK_ABSENCE_THRESHOLD else 30.0
        score += points
        factors.append(
            _factor(
                "repeated_absences",
                "Repeated absences",
                f"{len(absence_days)} unexcused absence(s) in the last {window_days} days.",
                points,
                _absence_evidence(absence_days),
            )
        )

    # 3) consecutive absences
    run_len, run_days = _consecutive_absence_run(recent)
    if run_len >= settings.RISK_CONSECUTIVE_ABSENCE_THRESHOLD:
        points = 15.0
        score += points
        factors.append(
            _factor(
                "consecutive_absences",
                "Consecutive absences",
                f"{run_len} absent days in a row ({display_date(run_days[0])} - "
                f"{display_date(run_days[-1])}).",
                points,
                _absence_evidence(run_days),
            )
        )

    # 4) repeated late arrivals
    late_days = sorted(r.day for r in recent if r.status == "late")
    if len(late_days) >= settings.RISK_LATE_THRESHOLD:
        points = 15.0
        score += points
        factors.append(
            _factor(
                "repeated_lates",
                "Repeated late arrivals",
                f"{len(late_days)} late arrival(s) in the last {window_days} days.",
                points,
                _late_evidence(late_days),
            )
        )

    # 5) overall low attendance in the window
    if recent_pct is not None and recent_pct < settings.RISK_LOW_ATTENDANCE_PERCENT:
        points = 20.0
        score += points
        factors.append(
            _factor(
                "low_attendance",
                "Low overall attendance",
                f"Attendance is {recent_pct}% over the last {window_days} days "
                f"(below the {settings.RISK_LOW_ATTENDANCE_PERCENT}% guideline).",
                points,
                [
                    {
                        "type": "attendance",
                        "label": f"{recent_pct}% attendance",
                        "value": recent_pct,
                        "detail": f"Window {recent_from} to {as_of}",
                    }
                ],
            )
        )

    # 6/7) grades: decline between the two most recent exams, and failure
    ordered = list(grades)
    if len(ordered) >= 2:
        latest, prior = ordered[-1], ordered[-2]
        drop = round(prior.percentage - latest.percentage, 1)
        if drop >= settings.RISK_GRADE_DROP_POINTS:
            points = 25.0
            score += points
            factors.append(
                _factor(
                    "grade_decline",
                    "Grades are falling",
                    f"Overall marks dropped from {prior.percentage}% ({prior.exam}) "
                    f"to {latest.percentage}% ({latest.exam}).",
                    points,
                    [
                        {
                            "type": "exam",
                            "label": f"{prior.exam}: {prior.percentage}%",
                            "value": prior.percentage,
                            "occurred_on": prior.exam_date.isoformat() if prior.exam_date else None,
                            "detail": prior.grade,
                        },
                        {
                            "type": "exam",
                            "label": f"{latest.exam}: {latest.percentage}%",
                            "value": latest.percentage,
                            "occurred_on": latest.exam_date.isoformat() if latest.exam_date else None,
                            "detail": latest.grade,
                        },
                    ],
                )
            )
    if ordered and ordered[-1].pass_status == "fail":
        latest = ordered[-1]
        points = 20.0
        score += points
        factors.append(
            _factor(
                "failing_grade",
                "Failing the latest exam",
                f"{latest.exam}: {latest.percentage}% - marked fail.",
                points,
                [
                    {
                        "type": "exam",
                        "label": f"{latest.exam}: {latest.percentage}% (fail)",
                        "value": latest.percentage,
                        "occurred_on": latest.exam_date.isoformat() if latest.exam_date else None,
                        "detail": latest.grade,
                    }
                ],
            )
        )

    score = round(min(score, 100.0), 1)
    return Assessment(
        score=score,
        level=classify(score),
        factors=factors,
        window_from=recent_from,
        window_to=as_of,
        attendance_percentage=recent_pct,
        grade_history=ordered[-10:],
    )


# --------------------------------------------------------------------------- #
# DB gather (tenant-scoped)
# --------------------------------------------------------------------------- #
def _load_attendance(db: Session, school_id: int, start: date, end: date) -> dict[int, list[AttendanceRecord]]:
    rows = (
        db.query(AttendanceDetail.student_id, Attendance.date, AttendanceDetail.status)
        .join(Attendance, Attendance.id == AttendanceDetail.attendance_id)
        .filter(Attendance.school_id == school_id, Attendance.date >= start, Attendance.date <= end)
        .all()
    )
    by_student: dict[int, list[AttendanceRecord]] = {}
    for student_id, day, status in rows:
        by_student.setdefault(student_id, []).append(AttendanceRecord(day=day, status=status or "present"))
    return by_student


def _apply_approved_leaves(
    db: Session,
    school_id: int,
    by_student: dict[int, list[AttendanceRecord]],
    start: date,
    end: date,
) -> None:
    """Rewrite unexcused absences covered by an approved leave to "leave"."""
    leaves = (
        db.query(LeaveApplication)
        .filter(
            LeaveApplication.school_id == school_id,
            LeaveApplication.status == "approved",
            LeaveApplication.from_date <= end,
            LeaveApplication.to_date >= start,
        )
        .all()
    )
    for leave in leaves:
        records = by_student.get(leave.student_id)
        if not records:
            continue
        for index, record in enumerate(records):
            if leave.from_date <= record.day <= leave.to_date and record.status == "absent":
                records[index] = AttendanceRecord(day=record.day, status="leave")


def _load_grades(db: Session, school_id: int) -> dict[int, list[GradeRecord]]:
    rows = (
        db.query(Result.student_id, Exam.name, Exam.start_date, Result.percentage, Result.grade, Result.pass_status)
        .join(Exam, Exam.id == Result.exam_id)
        .filter(Exam.school_id == school_id)
        .order_by(Exam.start_date.asc(), Exam.id.asc())
        .all()
    )
    by_student: dict[int, list[GradeRecord]] = {}
    for student_id, exam_name, exam_date, percentage, grade, pass_status in rows:
        by_student.setdefault(student_id, []).append(
            GradeRecord(
                exam=exam_name,
                exam_date=exam_date,
                percentage=float(percentage or 0),
                grade=grade,
                pass_status=pass_status,
            )
        )
    return by_student


def gather_assessments(
    db: Session,
    school_id: int,
    *,
    as_of: date | None = None,
    window_days: int | None = None,
) -> list[tuple[Student, Assessment]]:
    """Score every active student of ONE school. Never crosses tenants."""
    as_of = as_of or date.today()
    window_days = window_days or settings.RISK_WINDOW_DAYS
    start = as_of - timedelta(days=window_days * 2)

    attendance = _load_attendance(db, school_id, start, as_of)
    _apply_approved_leaves(db, school_id, attendance, start, as_of)
    grades = _load_grades(db, school_id)

    students = (
        db.query(Student)
        .filter(Student.school_id == school_id, Student.enrollment_status == "active")
        .all()
    )
    results: list[tuple[Student, Assessment]] = []
    for student in students:
        records = attendance.get(student.id, [])
        grade_records = grades.get(student.id, [])
        if not records and not grade_records:
            continue
        results.append(
            (student, score_student(records, grade_records, as_of=as_of, window_days=window_days))
        )
    return results


# --------------------------------------------------------------------------- #
# alerts + controlled notifications
# --------------------------------------------------------------------------- #
def _staff_recipient_ids(db: Session, school_id: int, section_id: int | None) -> set[int]:
    """School admins (all) + teachers assigned to the alert's section."""
    recipients: set[int] = set()
    for user in db.query(User).filter(User.school_id == school_id, User.is_active.is_(True)).all():
        if user.has_role("Admin"):
            recipients.add(user.id)
    if section_id is not None:
        teacher_ids = {
            row[0]
            for row in db.query(TeacherSubjectAssignment.teacher_id)
            .filter(TeacherSubjectAssignment.section_id == section_id)
            .distinct()
            .all()
        }
        if teacher_ids:
            for teacher in db.query(Teacher).filter(Teacher.id.in_(teacher_ids)).all():
                if teacher.user_id:
                    recipients.add(teacher.user_id)
    return recipients


def _top_reasons(factors: list[dict], limit: int = 2) -> str:
    labels = [str(f.get("label", "")) for f in factors[:limit] if f.get("label")]
    return "; ".join(labels) if labels else "attendance / grade signals"


def _alert_payload(alert: StudentRiskAlert) -> dict:
    student = alert.student
    name = f"{student.first_name} {student.last_name}".strip() if student else "Student"
    return {
        "name": name,
        "level": alert.risk_level,
        "score": alert.risk_score,
        "reasons": _top_reasons(alert.factors or []),
    }


def _notify_staff(db: Session, school_id: int, alert: StudentRiskAlert, now: datetime) -> int:
    payload = _alert_payload(alert)
    message = (
        f"AI risk warning ({payload['level']}, score {payload['score']:.0f}) for {payload['name']}. "
        f"Reasons: {payload['reasons']}. Please review in AI Risk Alerts. {DISCLAIMER}"
    )
    recipients = _staff_recipient_ids(db, school_id, alert.section_id)
    for user_id in recipients:
        create_notification(db, user_id, f"AI Risk Alert: {payload['name']} ({payload['level']})", message)
    alert.notified_at = now
    return len(recipients)


def _level_rank(level: str | None) -> int:
    return LEVEL_RANK.get(level or "", 0)


def run_scan(
    db: Session,
    school_id: int,
    *,
    actor_id: int | None = None,
    as_of: date | None = None,
) -> dict:
    """Scan one school, upsert open alerts, add AI narratives, notify staff."""
    from app.ai.risk_narrative import build_risk_summaries  # local import: AI is optional

    as_of = as_of or date.today()
    window_days = settings.RISK_WINDOW_DAYS
    window_from = as_of - timedelta(days=window_days - 1)

    assessments = gather_assessments(db, school_id, as_of=as_of, window_days=window_days)
    now = datetime.now(timezone.utc)

    created = updated = escalated = notified = 0
    flagged_alerts: list[StudentRiskAlert] = []
    need_narrative: list[StudentRiskAlert] = []

    flagged_ids: set[int] = set()
    for student, assessment in assessments:
        if assessment.level is None:
            continue
        flagged_ids.add(student.id)
        existing = (
            db.query(StudentRiskAlert)
            .filter(
                StudentRiskAlert.school_id == school_id,
                StudentRiskAlert.student_id == student.id,
                StudentRiskAlert.status == "open",
            )
            .first()
        )
        if existing is None:
            alert = StudentRiskAlert(
                school_id=school_id,
                student_id=student.id,
                section_id=student.section_id,
                risk_level=assessment.level,
                risk_score=assessment.score,
                factors=assessment.factors,
                window_from=assessment.window_from,
                window_to=assessment.window_to,
                last_scan_at=now,
            )
            db.add(alert)
            db.flush()
            created += 1
            need_narrative.append(alert)
            flagged_alerts.append(alert)
        else:
            was_level = existing.risk_level
            changed = (
                existing.risk_score != assessment.score
                or existing.factors != assessment.factors
                or existing.risk_level != assessment.level
            )
            existing.risk_level = assessment.level
            existing.risk_score = assessment.score
            existing.factors = assessment.factors
            existing.window_from = assessment.window_from
            existing.window_to = assessment.window_to
            existing.section_id = student.section_id
            existing.last_scan_at = now
            if changed:
                updated += 1
            if _level_rank(assessment.level) > _level_rank(was_level):
                escalated += 1
                need_narrative.append(existing)
            flagged_alerts.append(existing)

    # Auto-close stale open alerts whose signals disappeared in this scan.
    for alert in (
        db.query(StudentRiskAlert)
        .filter(
            StudentRiskAlert.school_id == school_id,
            StudentRiskAlert.status == "open",
        )
        .all()
    ):
        if alert.student_id not in flagged_ids:
            alert.status = "resolved"
            alert.review_note = "Auto-closed: risk signals were no longer present in the latest scan."
            alert.reviewed_by = actor_id
            alert.reviewed_at = now
            updated += 1

    db.flush()

    # Grounded English AI narrative (template first, Gemini replaces when available).
    ai_summaries = 0
    ai_used = False
    ai_budget = settings.RISK_AI_SUMMARY_LIMIT
    need_narrative.sort(key=lambda a: a.risk_score, reverse=True)
    for alert in need_narrative:
        student = alert.student
        name = f"{student.first_name} {student.last_name}".strip() if student else "the student"
        template_en, _ = build_risk_summaries(name, alert.factors, use_ai=False)
        alert.ai_summary = template_en
    for alert in need_narrative[:ai_budget]:
        if not settings.AI_ENABLED:
            continue
        student = alert.student
        name = f"{student.first_name} {student.last_name}".strip() if student else "the student"
        try:
            summary_en, used_ai = build_risk_summaries(name, alert.factors, use_ai=True)
            alert.ai_summary = summary_en
            ai_summaries += 1
            ai_used = ai_used or used_ai
        except Exception:  # noqa: BLE001 - narrative must never break a scan
            logger.exception("risk narrative failed for student %s", alert.student_id)

    # Staff notifications for newly created or newly escalated alerts only
    # (need_narrative contains exactly those). Parents are never auto-notified.
    for alert in need_narrative:
        _notify_staff(db, school_id, alert, now)
        notified += 1

    db.commit()
    for alert in flagged_alerts:
        db.refresh(alert)

    return {
        "scanned": len(assessments),
        "flagged": len(flagged_alerts),
        "created": created,
        "updated": updated,
        "escalated": escalated,
        "notified": notified,
        "ai_summaries": ai_summaries,
        "ai_used": ai_used,
        "window_from": window_from,
        "window_to": as_of,
        "alerts": flagged_alerts,
    }


# --------------------------------------------------------------------------- #
# serialization
# --------------------------------------------------------------------------- #
def alert_to_dict(alert: StudentRiskAlert) -> dict:
    student = alert.student
    section = student.section if student else None
    school_class = student.school_class if student else None
    return {
        "id": alert.id,
        "student_id": alert.student_id,
        "student_no": student.student_id if student else None,
        "student_name": f"{student.first_name} {student.last_name}".strip() if student else "Student",
        "class_name": school_class.name if school_class else None,
        "section_name": section.name if section else None,
        "section_id": alert.section_id,
        "risk_level": alert.risk_level,
        "risk_score": alert.risk_score,
        "factors": alert.factors or [],
        "ai_summary": alert.ai_summary,
        "window_from": alert.window_from,
        "window_to": alert.window_to,
        "last_scan_at": alert.last_scan_at,
        "status": alert.status,
        "review_note": alert.review_note,
        "reviewed_by": alert.reviewed_by,
        "reviewed_at": alert.reviewed_at,
        "notified_at": alert.notified_at,
        "parents_notified_at": alert.parents_notified_at,
    }


def grade_history_for(db: Session, school_id: int, student_id: int) -> list[GradeRecord]:
    grades = _load_grades(db, school_id)
    return grades.get(student_id, [])[-10:]


def list_alerts(
    db: Session,
    school_id: int,
    *,
    risk_level: str | None = None,
    status: str | None = None,
    section_id: int | None = None,
    section_ids: set[int] | None = None,
    student_id: int | None = None,
    student_ids: set[int] | None = None,
    limit: int = 100,
    offset: int = 0,
) -> list[StudentRiskAlert]:
    query = db.query(StudentRiskAlert).filter(StudentRiskAlert.school_id == school_id)
    if risk_level:
        query = query.filter(StudentRiskAlert.risk_level == risk_level)
    if status:
        query = query.filter(StudentRiskAlert.status == status)
    if section_id is not None:
        query = query.filter(StudentRiskAlert.section_id == section_id)
    if section_ids is not None:
        if not section_ids:
            return []
        query = query.filter(StudentRiskAlert.section_id.in_(section_ids))
    if student_id is not None:
        query = query.filter(StudentRiskAlert.student_id == student_id)
    if student_ids is not None:
        if not student_ids:
            return []
        query = query.filter(StudentRiskAlert.student_id.in_(student_ids))
    return (
        query.order_by(StudentRiskAlert.last_scan_at.desc().nullslast(), StudentRiskAlert.id.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )


def get_alert(db: Session, alert_id: int, school_id: int) -> StudentRiskAlert | None:
    return (
        db.query(StudentRiskAlert)
        .filter(StudentRiskAlert.id == alert_id, StudentRiskAlert.school_id == school_id)
        .first()
    )


def summary_counts(db: Session, school_id: int, student_ids: set[int] | None = None) -> dict:
    query = db.query(StudentRiskAlert).filter(StudentRiskAlert.school_id == school_id)
    if student_ids is not None:
        if not student_ids:
            rows: list[StudentRiskAlert] = []
        else:
            rows = query.filter(StudentRiskAlert.student_id.in_(student_ids)).all()
    else:
        rows = query.all()
    counts = {"high": 0, "medium": 0, "open": 0, "acknowledged": 0, "resolved": 0, "dismissed": 0, "total": len(rows)}
    last_scan = None
    for row in rows:
        if row.risk_level in ("high", "medium"):
            counts[row.risk_level] += 1
        if row.status in ("open", "acknowledged", "resolved", "dismissed"):
            counts[row.status] += 1
        if row.last_scan_at and (last_scan is None or row.last_scan_at > last_scan):
            last_scan = row.last_scan_at
    counts["last_scan_at"] = last_scan
    return counts


def notify_parents(db: Session, alert: StudentRiskAlert) -> int:
    """Explicit, staff-initiated parent notification (controlled)."""
    student = alert.student
    if student is None:
        return 0
    name = f"{student.first_name} {student.last_name}".strip()
    message = (
        f"Support alert for {name}: recent attendance or results suggest they may benefit from "
        f"extra support. Please contact the class teacher to discuss. "
        f"This is a warning to review, not a final decision about the student."
    )
    count = 0
    now = datetime.now(timezone.utc)
    for parent in student.parents:
        if parent.user_id:
            create_notification(db, parent.user_id, "School Support Alert", message)
            count += 1
    alert.parents_notified_at = now
    return count
