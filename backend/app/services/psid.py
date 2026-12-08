"""PSID generation for bank fee challans.

Formula (purely numeric, fixed 15 digits - Pakistani banking apps reject
alphabetic characters in bill/reference fields):

    PSID = [Campus Code 3] + [Academic/Billing Year 2] + [Month 2] + [Student 8]

    101  +  26  +  09  +  00004812   ->   101260900004812

* Campus Code   : schools.campus_code (3 digits, e.g. 101 Main Campus, 102 City Branch)
* Year          : billing period year, last two digits (26 for 2026)
* Month         : billing month, zero padded (09 for September)
* Student       : students.id (integer PK) zero padded to 8 digits

The mapping is deterministic, so re-generating the same challan always yields
the same PSID, and two different (campus, year, month, student) tuples can
never collide.
"""

from __future__ import annotations

import re

PSID_LENGTH = 15
STUDENT_BLOCK = 8
CAMPUS_BLOCK = 3
PSID_PATTERN = re.compile(r"^\d{15}$")
PERIOD_PATTERN = re.compile(r"^(\d{4})-(\d{2})$")


class PsidError(ValueError):
    """Raised when a PSID cannot be generated from the supplied inputs."""


def validate_psid(psid: str) -> bool:
    """True when the value is exactly 15 numeric digits."""
    return bool(PSID_PATTERN.match(psid or ""))


def parse_period(period: str) -> tuple[int, int]:
    """Split a 'YYYY-MM' billing period into (year, month)."""
    match = PERIOD_PATTERN.match(period or "")
    if not match:
        raise PsidError(f"Invalid billing period '{period}' - expected YYYY-MM")
    year, month = int(match.group(1)), int(match.group(2))
    if not 1 <= month <= 12:
        raise PsidError(f"Invalid month in billing period '{period}'")
    return year, month


def normalize_campus_code(campus_code: str | None, school_id: int | None = None) -> str:
    """Return a 3-digit campus code, deriving one from the school id when unset.

    Short purely-numeric codes are zero padded ("7" -> "007").
    """
    if campus_code is None or str(campus_code).strip() == "":
        if school_id is None or school_id > 999:
            raise PsidError("School campus code is not set and cannot be derived from the school id")
        return f"{school_id:03d}"
    code = str(campus_code).strip()
    if not code.isdigit():
        raise PsidError(f"Campus code must be numeric, got '{campus_code}'")
    if len(code) > CAMPUS_BLOCK:
        raise PsidError(f"Campus code must be at most {CAMPUS_BLOCK} digits, got '{campus_code}'")
    return code.zfill(CAMPUS_BLOCK)


def generate_psid(campus_code: str | None, period: str, student_pk: int, school_id: int | None = None) -> str:
    """Build the 15-digit PSID for a student's billing month.

    Raises PsidError when any block cannot be represented as fixed-width digits.
    """
    if student_pk is None or student_pk <= 0:
        raise PsidError("A valid student is required to generate a PSID")
    if student_pk > 10**STUDENT_BLOCK - 1:
        raise PsidError(f"Student id {student_pk} exceeds the {STUDENT_BLOCK}-digit PSID block")

    campus = normalize_campus_code(campus_code, school_id)
    year, month = parse_period(period)

    psid = f"{campus}{year % 100:02d}{month:02d}{student_pk:0{STUDENT_BLOCK}d}"
    if not validate_psid(psid):  # pragma: no cover - defensive
        raise PsidError(f"Generated PSID is malformed: {psid}")
    return psid


def psid_blocks(psid: str) -> dict[str, str]:
    """Split a PSID into its labelled blocks (used by tests and PDF rendering)."""
    if not validate_psid(psid):
        raise PsidError(f"Invalid PSID: {psid}")
    return {
        "campus": psid[0:3],
        "year": psid[3:5],
        "month": psid[5:7],
        "student": psid[7:15],
    }
