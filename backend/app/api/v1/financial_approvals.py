"""Financial approvals queue: the accountant submits, the principal decides."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_permission
from app.models.financial import FinancialApproval
from app.models.user import User
from app.schemas.financial import FinancialApprovalDecision, FinancialApprovalResponse
from app.services.approvals import ApprovalError, decide

router = APIRouter(prefix="/financial-approvals", tags=["Financial Approvals"])


def _to_response(row: FinancialApproval) -> FinancialApprovalResponse:
    response = FinancialApprovalResponse.model_validate(row)
    if row.requester:
        response.requested_by_name = f"{row.requester.first_name} {row.requester.last_name}".strip()
    if row.decider:
        response.decided_by_name = f"{row.decider.first_name} {row.decider.last_name}".strip()
    return response


def _load(db: Session, approval_id: int, school_id: int) -> FinancialApproval:
    row = db.get(FinancialApproval, approval_id)
    if not row or row.school_id != school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Approval request not found")
    return row


@router.get("/", response_model=list[FinancialApprovalResponse])
def list_approvals(
    status_filter: str | None = Query(default=None, alias="status", pattern="^(pending|approved|rejected)$"),
    subject_type: str | None = None,
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_financialapproval")),
):
    query = db.query(FinancialApproval).filter(FinancialApproval.school_id == current_user.school_id)
    if status_filter:
        query = query.filter(FinancialApproval.status == status_filter)
    if subject_type:
        query = query.filter(FinancialApproval.subject_type == subject_type)
    rows = query.order_by(FinancialApproval.id.desc()).offset(skip).limit(limit).all()
    return [_to_response(row) for row in rows]


@router.get("/pending-count")
def pending_count(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_financialapproval")),
):
    count = (
        db.query(FinancialApproval)
        .filter(FinancialApproval.school_id == current_user.school_id, FinancialApproval.status == "pending")
        .count()
    )
    return {"pending": count}


@router.post("/{approval_id}/approve", response_model=FinancialApprovalResponse)
def approve_request(
    approval_id: int,
    data: FinancialApprovalDecision | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("approve_financialapproval")),
):
    row = _load(db, approval_id, current_user.school_id)
    try:
        row = decide(db, row, current_user, "approved", note=data.note if data else None)
    except ApprovalError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    db.commit()
    db.refresh(row)
    return _to_response(row)


@router.post("/{approval_id}/reject", response_model=FinancialApprovalResponse)
def reject_request(
    approval_id: int,
    data: FinancialApprovalDecision | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("approve_financialapproval")),
):
    row = _load(db, approval_id, current_user.school_id)
    try:
        row = decide(db, row, current_user, "rejected", note=data.note if data else None)
    except ApprovalError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    db.commit()
    db.refresh(row)
    return _to_response(row)
