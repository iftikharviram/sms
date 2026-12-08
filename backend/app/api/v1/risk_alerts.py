"""AI attendance & student risk prediction API.

Warnings for human review - not decisions. Access model:

- ``view_riskalert`` / ``create_riskalert`` / ``update_riskalert``:
  school Admins (scan/review school-wide) and Teachers (view their sections).
- ``view_ownriskalert``: Parents - read-only view of THEIR OWN children's alerts.
- Parents are never auto-notified; only the explicit ``notify_parents`` review
  action sends them a controlled English message.

Every query is hard-filtered by the caller's ``school_id`` (one school's staff
can never see another school's alerts) and teachers are scoped to their sections.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, require_permission
from app.crud.attendance import get_student_attendance_report
from app.models.user import User
from app.schemas.student_risk_alert import (
    GradePoint,
    RiskAlertDetail,
    RiskAlertResponse,
    RiskReviewRequest,
    RiskScanRequest,
    RiskScanResponse,
    RiskSummaryResponse,
)
from app.services.leave import get_family_for_user, get_parent_for_user, get_teacher_for_user, get_teacher_section_ids
from app.services.risk_prediction import (
    alert_to_dict,
    get_alert,
    grade_history_for,
    list_alerts,
    notify_parents,
    run_scan,
    summary_counts,
)

router = APIRouter(prefix="/risk-alerts", tags=["AI Risk Alerts"])


def _require_school(user: User) -> int:
    if user.school_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Your account is not linked to a school",
        )
    return user.school_id


def _teacher_section_scope(db: Session, user: User) -> set[int] | None:
    """Sections this user may see. None means the whole school (admin/superuser)."""
    if user.is_superuser or user.has_role("Admin", "Principal"):
        # The Principal reads every alert in the school - risk oversight is
        # read-only for them (update/create_riskalert stay Admin/teacher writes).
        return None
    teacher = get_teacher_for_user(db, user.id)
    if teacher:
        return set(get_teacher_section_ids(db, teacher.id))
    return set()


def _parent_child_ids(db: Session, user: User) -> set[int] | None:
    from app.services.leave import get_children_for_user

    if get_parent_for_user(db, user.id) is None and get_family_for_user(db, user.id) is None:
        return None
    return {student.id for student in get_children_for_user(db, user.id)}


def _response(alert) -> RiskAlertResponse:
    return RiskAlertResponse.model_validate(alert_to_dict(alert))


def _detail(db: Session, school_id: int, alert) -> RiskAlertDetail:
    data = alert_to_dict(alert)
    history = grade_history_for(db, school_id, alert.student_id)
    data["grade_history"] = [
        GradePoint(
            exam=g.exam,
            exam_date=g.exam_date,
            percentage=g.percentage,
            grade=g.grade,
            pass_status=g.pass_status,
        )
        for g in history
    ]
    data["attendance_percentage"] = None
    if alert.window_from and alert.window_to:
        report = get_student_attendance_report(
            db, alert.student_id, school_id, from_date=alert.window_from, to_date=alert.window_to
        )
        if report:
            data["attendance_percentage"] = report.percentage
    return RiskAlertDetail.model_validate(data)


# --------------------------------------------------------------------------- #
# scan (Admin)
# --------------------------------------------------------------------------- #
@router.post("/scan", response_model=RiskScanResponse)
def scan_risk_alerts(
    payload: RiskScanRequest | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_riskalert")),
):
    school_id = _require_school(current_user)
    result = run_scan(db, school_id, actor_id=current_user.id)
    return RiskScanResponse(
        scanned=result["scanned"],
        flagged=result["flagged"],
        created=result["created"],
        updated=result["updated"],
        escalated=result["escalated"],
        notified=result["notified"],
        ai_summaries=result["ai_summaries"],
        ai_used=result["ai_used"],
        window_from=result["window_from"],
        window_to=result["window_to"],
        alerts=[_response(a) for a in result["alerts"]],
    )


# --------------------------------------------------------------------------- #
# list / summary (Admin + Teachers, teacher-scoped)
# --------------------------------------------------------------------------- #
@router.get("/", response_model=list[RiskAlertResponse])
def list_risk_alerts(
    risk_level: str | None = Query(None, pattern="^(medium|high)$"),
    status_filter: str | None = Query(None, alias="status", pattern="^(open|acknowledged|resolved|dismissed)$"),
    section_id: int | None = None,
    student_id: int | None = None,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_riskalert")),
):
    school_id = _require_school(current_user)
    scope = _teacher_section_scope(db, current_user)
    if scope is not None:
        if section_id is not None and section_id not in scope:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You are not assigned to this section")
        if section_id is None and not scope:
            return []
    alerts = list_alerts(
        db,
        school_id,
        risk_level=risk_level,
        status=status_filter,
        section_id=section_id,
        section_ids=scope if (scope is not None and section_id is None) else None,
        student_id=student_id,
        limit=limit,
        offset=offset,
    )
    return [_response(a) for a in alerts]


@router.get("/summary", response_model=RiskSummaryResponse)
def risk_alert_summary(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_riskalert")),
):
    school_id = _require_school(current_user)
    scope = _teacher_section_scope(db, current_user)
    counts = summary_counts(db, school_id, student_ids=None)
    if scope is not None:
        # recount scoped to the teacher's sections
        alerts = list_alerts(db, school_id, section_ids=scope, limit=500)
        counts = summary_counts(db, school_id, student_ids={a.student_id for a in alerts})
    return RiskSummaryResponse(**counts)


# --------------------------------------------------------------------------- #
# parent access (own children only, read-only)
# --------------------------------------------------------------------------- #
@router.get("/my-children", response_model=list[RiskAlertResponse])
def my_children_alerts(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_ownriskalert")),
):
    school_id = _require_school(current_user)
    child_ids = _parent_child_ids(db, current_user)
    if not child_ids:
        return []
    alerts = list_alerts(db, school_id, student_ids=child_ids, limit=200)
    return [_response(a) for a in alerts]


# --------------------------------------------------------------------------- #
# detail + review
# --------------------------------------------------------------------------- #
@router.get("/{alert_id}", response_model=RiskAlertDetail)
def read_risk_alert(
    alert_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    permissions = current_user.all_permissions
    allowed = current_user.is_superuser or bool(permissions & {"view_riskalert", "view_ownriskalert"})
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Missing permission: view_riskalert",
        )
    school_id = _require_school(current_user)
    alert = get_alert(db, alert_id, school_id)
    if alert is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Risk alert not found")
    if current_user.is_superuser or "view_riskalert" in permissions:
        scope = _teacher_section_scope(db, current_user)
        if scope is not None and alert.section_id not in scope:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You are not assigned to this section")
    else:
        child_ids = _parent_child_ids(db, current_user) or set()
        if alert.student_id not in child_ids:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You can only view your own child's alerts",
            )
    return _detail(db, school_id, alert)


@router.post("/{alert_id}/review", response_model=RiskAlertDetail)
def review_risk_alert(
    alert_id: int,
    data: RiskReviewRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_riskalert")),
):
    from datetime import datetime, timezone

    school_id = _require_school(current_user)
    alert = get_alert(db, alert_id, school_id)
    if alert is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Risk alert not found")
    scope = _teacher_section_scope(db, current_user)
    if scope is not None and alert.section_id not in scope:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You are not assigned to this section")

    alert.status = data.status
    alert.review_note = data.note
    alert.reviewed_by = current_user.id
    alert.reviewed_at = datetime.now(timezone.utc)
    if data.notify_parents:
        notify_parents(db, alert)
    db.commit()
    db.refresh(alert)
    return _detail(db, school_id, alert)
