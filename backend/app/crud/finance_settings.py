"""School-configurable financial approval thresholds."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.models.school import School
from app.schemas.financial import FinanceSettings, FinanceSettingsUpdate


def get_finance_settings(db: Session, school_id: int) -> FinanceSettings:
    school = db.get(School, school_id)
    if school is None:
        return FinanceSettings(
            expense_approval_threshold=0.0, concession_approval_threshold=0.0, payroll_requires_approval=True
        )
    return FinanceSettings(
        expense_approval_threshold=float(school.expense_approval_threshold or 0.0),
        concession_approval_threshold=float(school.concession_approval_threshold or 0.0),
        payroll_requires_approval=bool(school.payroll_requires_approval),
    )


def update_finance_settings(db: Session, school_id: int, data: FinanceSettingsUpdate) -> School:
    school = db.get(School, school_id)
    if school is None:
        raise ValueError("School not found")
    for field, value in data.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(school, field, value)
    db.add(school)
    db.flush()
    return school
