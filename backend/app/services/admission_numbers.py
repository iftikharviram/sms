"""Per-school, per-year number generation (admission numbers, certificates).

Format: ``<SCHOOL CODE>-<YEAR>-<00001>`` e.g. ``GVHS001-2026-00001``.
Uniqueness is scoped to the school (a DB constraint backs it up), so two
tenants may both hand out -00001. The counter row is bumped atomically with
``INSERT ... ON CONFLICT DO UPDATE ... RETURNING`` so concurrent approvals
never share a number.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.models.admission import AdmissionNumberSequence
from app.models.school import School


def _next(db: Session, school_id: int, year: int, kind: str) -> int:
    stmt = (
        pg_insert(AdmissionNumberSequence)
        .values(school_id=school_id, year=year, kind=kind, last_number=1)
        .on_conflict_do_update(
            index_elements=["school_id", "year", "kind"],
            set_={
                "last_number": AdmissionNumberSequence.last_number + 1,
                "updated_at": func.now(),
            },
        )
        .returning(AdmissionNumberSequence.last_number)
    )
    return int(db.execute(stmt).scalar_one())


def next_admission_number(db: Session, school_id: int, when: date | None = None) -> str:
    """``GVHS001-2026-00001`` - unique within this school for this year."""
    school = db.get(School, school_id)
    if school is None:
        raise ValueError("School not found")
    year = (when or date.today()).year
    seq = _next(db, school_id, year, "admission")
    return f"{school.code}-{year}-{seq:05d}"


def next_certificate_number(db: Session, school_id: int, when: date | None = None) -> str:
    """``GVHS001-2026-LC0001`` - leaving/transfer certificate numbering."""
    school = db.get(School, school_id)
    if school is None:
        raise ValueError("School not found")
    year = (when or date.today()).year
    seq = _next(db, school_id, year, "certificate")
    return f"{school.code}-{year}-LC{seq:04d}"


def max_sequence(db: Session, school_id: int, year: int, kind: str = "admission") -> int:
    """Current counter value (used by the startup backfill to stay ahead of
    numbers written directly into ``students`` by older releases)."""
    value = db.execute(
        select(func.max(AdmissionNumberSequence.last_number)).where(
            AdmissionNumberSequence.school_id == school_id,
            AdmissionNumberSequence.year == year,
            AdmissionNumberSequence.kind == kind,
        )
    ).scalar()
    return int(value or 0)
