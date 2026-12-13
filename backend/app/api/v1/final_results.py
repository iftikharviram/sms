"""Multi-exam final result API.

A school admin ticks any number of earlier published exams of a class; the
service averages those exams for every active student, ranks class-wise and
section-wise, and decides pass/fail from the average against a threshold.
"""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_permission
from app.models.user import User
from app.schemas.final_result import (
    ByPaperResponse,
    FinalResultCalculateRequest,
    FinalResultExamOption,
    FinalResultResponse,
)
from app.services.final_result import (
    available_exams,
    by_paper_averages,
    calculate_final_result,
    clear_final_results,
    list_final_results,
)

router = APIRouter(prefix="/final-results", tags=["Final Results"])


def _require_school(user: User) -> int:
    if user.school_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Your account is not linked to a school",
        )
    return user.school_id


@router.get("/exams", response_model=list[FinalResultExamOption])
def list_exam_options(
    class_id: int = Query(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_finalresult")),
):
    school_id = _require_school(current_user)
    try:
        return available_exams(db, school_id, class_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))


@router.get("/by-paper", response_model=ByPaperResponse)
def by_paper(
    class_id: int = Query(...),
    exam_ids: str = Query(..., description="Comma-separated exam ids to average each paper over"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_finalresult")),
):
    """Read-only per-paper averages across the ticked exams - nothing is stored."""
    school_id = _require_school(current_user)
    try:
        ids = [int(part) for part in exam_ids.split(",") if part.strip()]
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="exam_ids must be comma-separated exam numbers",
        )
    try:
        return by_paper_averages(db, school_id, class_id, ids)
    except ValueError as exc:
        if str(exc) == "Class not found":
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.get("/", response_model=FinalResultResponse)
def list_final(
    class_id: int = Query(...),
    section_id: int | None = Query(None),
    pass_status: str | None = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_finalresult")),
):
    school_id = _require_school(current_user)
    try:
        return list_final_results(db, school_id, class_id, section_id=section_id, pass_status=pass_status)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))


@router.post("/calculate", response_model=FinalResultResponse)
def calculate(
    payload: FinalResultCalculateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("manage_finalresult")),
):
    school_id = _require_school(current_user)
    try:
        return calculate_final_result(
            db,
            school_id,
            payload.class_id,
            payload.exam_ids,
            pass_threshold=payload.pass_threshold,
        )
    except ValueError as exc:
        if str(exc) == "Class not found":
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.delete("/")
def clear(
    class_id: int = Query(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("manage_finalresult")),
):
    school_id = _require_school(current_user)
    try:
        deleted = clear_final_results(db, school_id, class_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    return {"cleared": deleted}
