from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_permission
from app.models.user import User
from app.schemas.finance import PERIODS, BreakdownRow, FinanceSummary, FinanceTrend
from app.services.finance_report import (
    get_expense_breakdown,
    get_income_breakdown,
    get_summary,
    get_trend,
    resolve_period,
)

router = APIRouter(prefix="/finance", tags=["Finance"])


def _resolve(period: str, from_date: date | None, to_date: date | None):
    try:
        return resolve_period(period, from_date, to_date)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/summary", response_model=FinanceSummary)
def finance_summary(
    period: str = Query("this_month", pattern="^(" + "|".join(PERIODS) + ")$"),
    from_date: date | None = None,
    to_date: date | None = None,
    payment_method: str | None = Query(default=None, pattern="^(cash|bank|card|mobile|other)$"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_finance")),
):
    """Income (fee collections) vs expenses (manual entries + finalized salaries) for a period."""
    info = _resolve(period, from_date, to_date)
    return get_summary(
        db,
        school_id=current_user.school_id,
        period=info.period,
        from_date=info.from_date,
        to_date=info.to_date,
        payment_method=payment_method,
    )


@router.get("/trend", response_model=FinanceTrend)
def finance_trend(
    period: str = Query("this_year", pattern="^(" + "|".join(PERIODS) + ")$"),
    from_date: date | None = None,
    to_date: date | None = None,
    payment_method: str | None = Query(default=None, pattern="^(cash|bank|card|mobile|other)$"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_finance")),
):
    """Month-by-month income/expense/net for the period."""
    info = _resolve(period, from_date, to_date)
    return get_trend(
        db,
        school_id=current_user.school_id,
        from_date=info.from_date,
        to_date=info.to_date,
        payment_method=payment_method,
    )


@router.get("/income-breakdown", response_model=list[BreakdownRow])
def finance_income_breakdown(
    period: str = Query("this_month", pattern="^(" + "|".join(PERIODS) + ")$"),
    from_date: date | None = None,
    to_date: date | None = None,
    group_by: str = Query("method", pattern="^(method|fee_head)$"),
    payment_method: str | None = Query(default=None, pattern="^(cash|bank|card|mobile|other)$"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_finance")),
):
    info = _resolve(period, from_date, to_date)
    return get_income_breakdown(
        db,
        school_id=current_user.school_id,
        from_date=info.from_date,
        to_date=info.to_date,
        group_by=group_by,
        payment_method=payment_method,
    )


@router.get("/expense-breakdown", response_model=list[BreakdownRow])
def finance_expense_breakdown(
    period: str = Query("this_month", pattern="^(" + "|".join(PERIODS) + ")$"),
    from_date: date | None = None,
    to_date: date | None = None,
    payment_method: str | None = Query(default=None, pattern="^(cash|bank|card|mobile|other)$"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_finance")),
):
    info = _resolve(period, from_date, to_date)
    return get_expense_breakdown(
        db,
        school_id=current_user.school_id,
        from_date=info.from_date,
        to_date=info.to_date,
        payment_method=payment_method,
    )
