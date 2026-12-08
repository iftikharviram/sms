"""Student promotion / academic-year closing API.

Workflow: configure the class mapping -> preview the suggested decisions ->
adjust destinations and decisions per student -> confirm everything in one
transaction. The source placement of every student is kept as history.
"""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_permission
from app.models.user import User
from app.schemas.promotion import (
    PromotionConfirmRequest,
    PromotionConfirmResponse,
    PromotionHistoryRow,
    PromotionMappingRequest,
    PromotionMappingResponse,
    PromotionPreviewResponse,
    SetupNextYearRequest,
    SetupNextYearResponse,
    StudentHistoryResponse,
)
from app.services.promotion import (
    confirm_promotion,
    get_mapping,
    list_promotions,
    preview_promotion,
    save_mapping,
    setup_next_year,
    student_history,
)

router = APIRouter(prefix="/promotions", tags=["Student Promotions"])

_NOT_FOUND = {"Academic year not found", "Class not found", "Student not found"}


def _require_school(user: User) -> int:
    if user.school_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Your account is not linked to a school",
        )
    return user.school_id


def _as_http_error(exc: ValueError) -> HTTPException:
    code = status.HTTP_404_NOT_FOUND if str(exc) in _NOT_FOUND else status.HTTP_400_BAD_REQUEST
    return HTTPException(status_code=code, detail=str(exc))


@router.get("/mapping", response_model=PromotionMappingResponse)
def read_mapping(
    from_academic_year_id: int = Query(...),
    to_academic_year_id: int = Query(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_promotion")),
):
    school_id = _require_school(current_user)
    try:
        return get_mapping(db, school_id, from_academic_year_id, to_academic_year_id)
    except ValueError as exc:
        raise _as_http_error(exc)


@router.put("/mapping", response_model=PromotionMappingResponse)
def write_mapping(
    payload: PromotionMappingRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("manage_promotion")),
):
    school_id = _require_school(current_user)
    try:
        return save_mapping(db, school_id, payload)
    except ValueError as exc:
        raise _as_http_error(exc)


@router.get("/preview", response_model=PromotionPreviewResponse)
def read_preview(
    from_academic_year_id: int = Query(...),
    to_academic_year_id: int = Query(...),
    from_class_id: int | None = Query(None),
    section_id: int | None = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_promotion")),
):
    school_id = _require_school(current_user)
    try:
        return preview_promotion(
            db,
            school_id,
            from_academic_year_id,
            to_academic_year_id,
            from_class_id=from_class_id,
            section_id=section_id,
        )
    except ValueError as exc:
        raise _as_http_error(exc)


@router.post("/confirm", response_model=PromotionConfirmResponse)
def confirm(
    payload: PromotionConfirmRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("manage_promotion")),
):
    """Process the whole batch in one database transaction (all or nothing)."""
    school_id = _require_school(current_user)
    try:
        return confirm_promotion(db, school_id, payload, performed_by=current_user)
    except ValueError as exc:
        raise _as_http_error(exc)


@router.post("/setup-next-year", response_model=SetupNextYearResponse)
def create_next_year(
    payload: SetupNextYearRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("manage_promotion")),
):
    """Create the destination year by copying classes, sections and curriculum.

    Fee groups, fee structures and balances are never copied: they stay with
    the fee module's own setup for the new year.
    """
    school_id = _require_school(current_user)
    try:
        return setup_next_year(db, school_id, payload)
    except ValueError as exc:
        raise _as_http_error(exc)


@router.get("/history", response_model=list[PromotionHistoryRow])
def read_history(
    from_academic_year_id: int | None = Query(None),
    to_academic_year_id: int | None = Query(None),
    student_id: int | None = Query(None),
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_promotion")),
):
    school_id = _require_school(current_user)
    return list_promotions(
        db,
        school_id,
        from_year_id=from_academic_year_id,
        to_year_id=to_academic_year_id,
        student_id=student_id,
        limit=limit,
    )


@router.get("/student-history", response_model=StudentHistoryResponse)
def read_student_history(
    student_id: int = Query(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_promotion")),
):
    school_id = _require_school(current_user)
    try:
        return student_history(db, school_id, student_id)
    except ValueError as exc:
        raise _as_http_error(exc)
