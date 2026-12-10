"""School-level settings that live outside the platform-only /schools routes.

`/schools/*` is reserved for the platform superadmin, so a school admin cannot
read or write anything there. Anything a school admin must control for his own
campus (currently: what the student portal shows) hangs off this router.
"""

import logging

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, require_permission
from app.crud.school import get_school, update_school
from app.models.user import User
from app.schemas.school import SchoolUpdate

logger = logging.getLogger("fee.billing")

router = APIRouter(prefix="/school-settings", tags=["School Settings"])


class StudentPortalSettings(BaseModel):
    """What a student is allowed to see in his own portal."""

    show_fees_to_students: bool = True


def _require_school(current_user: User) -> int:
    if current_user.school_id is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not attached to a school")
    return current_user.school_id


@router.get("/student-portal", response_model=StudentPortalSettings)
def read_student_portal_settings(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Read-only for every member of the school: students need it to know
    whether their own "My Fees" tab exists."""
    school = get_school(db, _require_school(current_user))
    if not school:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="School not found")
    return StudentPortalSettings(show_fees_to_students=bool(school.show_fees_to_students))


@router.patch("/student-portal", response_model=StudentPortalSettings)
def update_student_portal_settings(
    data: StudentPortalSettings,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_school")),
):
    school = get_school(db, _require_school(current_user))
    if not school:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="School not found")
    update_school(db, school, SchoolUpdate(show_fees_to_students=data.show_fees_to_students))
    return StudentPortalSettings(show_fees_to_students=bool(school.show_fees_to_students))


class AdmissionSettings(BaseModel):
    """Whether the Registrar may approve an admission himself.

    TRUE = only a holder of `manage_admission` (Principal / School Admin)
    gives the final yes; FALSE = the Registrar's approval enrolls directly.
    """

    admission_requires_approval: bool = False


@router.get("/admissions", response_model=AdmissionSettings)
def read_admission_settings(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    school = get_school(db, _require_school(current_user))
    if not school:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="School not found")
    return AdmissionSettings(admission_requires_approval=bool(school.admission_requires_approval))


@router.patch("/admissions", response_model=AdmissionSettings)
def update_admission_settings(
    data: AdmissionSettings,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_school")),
):
    """School Admin only: hand the admission approval to the Principal."""
    school = get_school(db, _require_school(current_user))
    if not school:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="School not found")
    update_school(db, school, SchoolUpdate(admission_requires_approval=data.admission_requires_approval))
    return AdmissionSettings(admission_requires_approval=bool(school.admission_requires_approval))


class MediumSettings(BaseModel):
    """The language this campus teaches in: `english` | `urdu`.

    It is only the DEFAULT that new questions and papers inherit, so a
    bilingual campus can flip the toggle per question without this setting
    rewriting the bank.
    """

    medium: str = "english"


@router.get("/medium", response_model=MediumSettings)
def read_medium_settings(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    school = get_school(db, _require_school(current_user))
    if not school:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="School not found")
    return MediumSettings(medium=school.medium or "english")


@router.patch("/medium", response_model=MediumSettings)
def update_medium_settings(
    data: MediumSettings,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_school")),
):
    """School Admin only: make this an Urdu-medium (or English-medium) campus.

    Existing questions keep the medium they were written in - that is what
    lets a school switch its default without silently re-labelling the bank.
    """
    from app.schemas.school import MEDIUMS

    if data.medium not in MEDIUMS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"medium must be one of {MEDIUMS}",
        )
    school = get_school(db, _require_school(current_user))
    if not school:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="School not found")
    update_school(db, school, SchoolUpdate(medium=data.medium))
    logger.info(
        "instruction medium set to %s for school=%s by user=%s",
        data.medium,
        school.id,
        current_user.id,
    )
    return MediumSettings(medium=school.medium or "english")


class AutoBillingSettings(BaseModel):
    """Whether the scheduler bills this school's month unattended.

    Default FALSE: a school runs Generate Monthly by hand for a month or two,
    watches what it produces, then switches this on. Per-school so each campus
    makes its own call.
    """

    enabled: bool = False


@router.get("/auto-billing", response_model=AutoBillingSettings)
def read_auto_billing_settings(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    school = get_school(db, _require_school(current_user))
    if not school:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="School not found")
    return AutoBillingSettings(enabled=bool(school.auto_billing_enabled))


@router.patch("/auto-billing", response_model=AutoBillingSettings)
def update_auto_billing_settings(
    data: AutoBillingSettings,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_school")),
):
    school = get_school(db, _require_school(current_user))
    if not school:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="School not found")
    update_school(db, school, SchoolUpdate(auto_billing_enabled=data.enabled))
    logger.info(
        "auto billing %s for school=%s by user=%s",
        "ENABLED" if data.enabled else "disabled",
        school.id,
        current_user.id,
    )
    return AutoBillingSettings(enabled=bool(school.auto_billing_enabled))


class ExamSlipSettings(BaseModel):
    """Whether an outstanding fee balance may withhold a student's roll slip.

    Default FALSE on purpose: the examination rules say unpaid fees must never
    auto-block a slip, so a campus has to opt in before a defaulter is refused
    their own PDF. Only the student-facing download is affected - the
    controller's bulk and section print runs always work.
    """

    withhold_unpaid: bool = False


@router.get("/exam-slips", response_model=ExamSlipSettings)
def read_exam_slip_settings(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    school = get_school(db, _require_school(current_user))
    if not school:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="School not found")
    return ExamSlipSettings(withhold_unpaid=bool(school.exam_slip_withhold_unpaid))


@router.patch("/exam-slips", response_model=ExamSlipSettings)
def update_exam_slip_settings(
    data: ExamSlipSettings,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_school")),
):
    school = get_school(db, _require_school(current_user))
    if not school:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="School not found")
    update_school(db, school, SchoolUpdate(exam_slip_withhold_unpaid=data.withhold_unpaid))
    logger.info(
        "exam slip withholding %s for school=%s by user=%s",
        "ENABLED" if data.withhold_unpaid else "disabled",
        school.id,
        current_user.id,
    )
    return ExamSlipSettings(withhold_unpaid=bool(school.exam_slip_withhold_unpaid))


class BillingRunOut(BaseModel):
    """One row of the monthly billing audit trail."""

    id: int
    period: str
    trigger: str
    status: str
    invoices_created: int
    invoices_skipped: int
    challans_created: int
    challans_updated: int
    challans_skipped: int
    message: str | None = None
    ran_at: str


@router.get("/billing-runs", response_model=list[BillingRunOut])
def list_billing_runs(
    limit: int = 12,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_feeinvoice")),
):
    """Recent billing runs for this school, newest first.

    The strip on /fees reads this: it is how you confirm the scheduler fired
    on the 1st without querying the database, and how a ``blocked`` run
    explains missing invoices.
    """
    from app.models.fee_billing_run import FeeBillingRun

    school_id = _require_school(current_user)
    rows = (
        db.query(FeeBillingRun)
        .filter(FeeBillingRun.school_id == school_id)
        .order_by(FeeBillingRun.id.desc())
        .limit(max(1, min(limit, 50)))
        .all()
    )
    return [
        BillingRunOut(
            id=r.id,
            period=r.period,
            trigger=r.trigger,
            status=r.status,
            invoices_created=r.invoices_created,
            invoices_skipped=r.invoices_skipped,
            challans_created=r.challans_created,
            challans_updated=r.challans_updated,
            challans_skipped=r.challans_skipped,
            message=r.message,
            ran_at=r.ran_at.isoformat() if r.ran_at else "",
        )
        for r in rows
    ]
