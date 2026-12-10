"""Per-examination roll number allocation.

Roll numbers are issued **per examination** rather than being a permanent
property of the student. The permanent identity lives on
``students.roll_number`` (section order, used by attendance and award sheets)
and ``students.admission_number``; the number printed on an exam slip belongs
to that exam alone.

Why per exam: a monthly test and the annual exam can each number from 001, so
admitting or withdrawing a student mid-year never renumbers a paper that has
already been printed. The stability rule is absolute - once a roll exists for
an exam it is only ever changed when the controller explicitly asks for a
fresh allocation (``preserve=False``). New students are handed the next free
number, never a re-shuffle of existing ones.

Every row also snapshots the student's examination identity (name, father,
class, section) at registration time, so a slip reprinted after a promotion
still shows the class the student actually sat the exam in.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.models.exam import Exam
from app.models.exam_roll import ExamRollNumber
from app.models.school_class import SchoolClass
from app.models.section import Section
from app.models.student import Student

PREFIX_MODES = ("class_code", "custom", "none")

# A padded sequence that keeps growing will always find a free slot (zfill
# never truncates), but a bound turns a pathological config into an error
# rather than a loop.
MAX_SEQUENCE = 1_000_000


class RollError(ValueError):
    """The requested allocation cannot be carried out."""


@dataclass
class RollSettings:
    """How roll numbers are formed for one examination."""

    prefix_mode: str = "class_code"
    prefix: str = ""
    class_prefix_len: int = 2
    start: int = 1
    padding: int = 3
    preserve: bool = True
    student_ids: list[int] = field(default_factory=list)


def class_prefix(school_class: SchoolClass | None, settings: RollSettings) -> str:
    """``06`` for a class coded ``CLS06`` / named ``Class 6``.

    Digits are taken from the class code when it has any (``CLS06`` -> ``06``),
    otherwise from the name (``Class 6`` -> ``6``), then zero-padded to the
    configured width. Falls back to the raw class id so a class with neither
    still produces a usable, unique prefix.
    """
    if settings.prefix_mode == "none":
        return ""
    if settings.prefix_mode == "custom":
        return settings.prefix
    source = ""
    if school_class is not None:
        digits = re.findall(r"\d+", school_class.code or "")
        if not digits:
            digits = re.findall(r"\d+", school_class.name or "")
        source = digits[-1] if digits else str(school_class.id)
    return source.zfill(max(1, settings.class_prefix_len))


def eligible_students(db: Session, exam: Exam) -> list[Student]:
    """Active students sitting this exam, in a stable, sensible order.

    Sections first (the way a hall is usually laid out), then the student's
    own section roll so the exam sequence mirrors the class register, then
    name for students who share a roll.
    """
    query = db.query(Student).filter(
        Student.school_id == exam.school_id,
        Student.class_id == exam.class_id,
        Student.enrollment_status == "active",
    )
    if exam.section_ids:
        query = query.filter(Student.section_id.in_(exam.section_ids))
    students = query.all()

    def key(student: Student):
        section = student.section.name if student.section else ""
        # None sorts last: students without a section roll still get a number.
        roll = student.roll_number if student.roll_number is not None else 10**9
        return (section, roll, student.last_name or "", student.first_name or "")

    return sorted(students, key=key)


def _next_roll(prefix: str, seq: int, padding: int, used: set[str]) -> tuple[str, int]:
    """The first free ``<prefix><zero-padded seq>``, and the sequence after it."""
    while seq <= MAX_SEQUENCE:
        candidate = f"{prefix}{seq:0{padding}d}"
        if candidate not in used:
            return candidate, seq + 1
        seq += 1
    raise RollError(f"Ran out of roll numbers for prefix '{prefix}' - raise the padding or the start")


def assign_roll_numbers(
    db: Session,
    exam: Exam,
    settings: RollSettings,
    assigned_by: int | None = None,
) -> dict:
    """Issue (or re-issue) roll numbers for every eligible student.

    With ``preserve`` (the default) an already-issued roll is left untouched -
    a printed slip must not be invalidated because someone was admitted after
    it went out. Without it every row for the exam is dropped first, so the
    controller gets a clean re-allocation.

    Returns counts plus the full resulting set, so the caller can render the
    table without a second query.
    """
    if settings.prefix_mode not in PREFIX_MODES:
        raise RollError(f"Unknown prefix mode '{settings.prefix_mode}'")

    existing_rows = db.query(ExamRollNumber).filter(ExamRollNumber.exam_id == exam.id).all()
    existing = {row.student_id: row for row in existing_rows}

    students = eligible_students(db, exam)
    if settings.student_ids:
        wanted = set(settings.student_ids)
        students = [s for s in students if s.id in wanted]

    if not students:
        raise RollError("No active students found for this exam's class")

    classes = {c.id: c for c in db.query(SchoolClass).all()}
    sections = {s.id: s for s in db.query(Section).all()}

    if not settings.preserve:
        for row in existing_rows:
            db.delete(row)
        db.flush()
        existing = {}

    # Rolls already spoken for in this exam - never hand the same one out twice.
    used = {row.roll_number for row in existing_rows} if settings.preserve else set()
    # One counter per prefix, so class-wise numbering restarts per class.
    sequences: dict[str, int] = {}
    preserved = 0
    assigned = 0
    kept_rows: list[ExamRollNumber] = []

    for student in students:
        school_class = classes.get(student.class_id)
        prefix = class_prefix(school_class, settings)
        row = existing.get(student.id)

        if row is not None:
            # Stability: an issued roll is never moved by a regeneration.
            preserved += 1
        else:
            seq = sequences.get(prefix, settings.start)
            roll, seq = _next_roll(prefix, seq, settings.padding, used)
            sequences[prefix] = seq
            used.add(roll)
            row = ExamRollNumber(
                school_id=exam.school_id,
                exam_id=exam.id,
                student_id=student.id,
                roll_number=roll,
                assigned_by=assigned_by,
                assigned_at=datetime.now(UTC),
            )
            db.add(row)
            assigned += 1

        # Refresh the snapshot on every run: contact details and section names
        # should read as they are today, while the roll number stays put.
        section = sections.get(student.section_id)
        row.student_name = f"{student.first_name} {student.last_name}".strip()
        row.father_name = student.father_name
        row.admission_number = student.admission_number
        row.student_no = student.student_id
        row.class_id = student.class_id
        row.section_id = student.section_id
        row.class_name = school_class.name if school_class else None
        row.section_name = section.name if section else None
        row.photo = student.photo
        if row.assigned_at is None:
            row.assigned_at = datetime.now(UTC)
            row.assigned_by = assigned_by
        kept_rows.append(row)

    db.flush()

    eligible_ids = {s.id for s in students}
    # Rows whose student left the eligible set stay put only when their number
    # is being preserved: with ``preserve`` off every old row was deleted above,
    # so echoing one back here would show the controller a roll number that no
    # longer exists.
    leftovers = [r for r in existing_rows if settings.preserve and r.student_id not in eligible_ids]
    rows = kept_rows + leftovers
    rows.sort(key=lambda r: (r.section_name or "", r.roll_number))

    return {
        "exam_id": exam.id,
        "assigned": assigned,
        "preserved": preserved,
        "skipped": len(existing_rows) - preserved,
        "rows": rows,
    }
