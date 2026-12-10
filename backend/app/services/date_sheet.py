"""Constraint-based date sheet generation.

The controller supplies the *rules* (which weekdays may hold a paper, the
daily sessions, the gap between papers, the subjects that need breathing
room, the holidays); this module works out a concrete schedule that obeys
every one of them. It is deliberately a solver, not a prompt - a generated
sheet is checked programmatically, so "two papers for one class at the same
moment" is something the system *cannot* produce rather than something it
promises not to.

The search is depth-first over the papers in order, each taking the earliest
slot that still satisfies the constraints, with backtracking when a later
paper is squeezed out. Inputs are tiny (a handful of papers over a few weeks)
so exhaustive search is instant; a node cap turns any pathological case into a
clear error instead of a hang.

Two constraints deserve their own note:

*gap*
    The minimum number of calendar days between papers held on *different*
    dates. Two papers in one day are governed by ``papers_per_day`` instead -
    a school that wants a day between papers does not also want two in one
    afternoon.

*hard subjects*
    When the controller marks subjects as difficult, two of them are never
    placed on adjacent days: the gap around such a pair is raised to
    ``hard_gap_days``. This is what produces the familiar
    Maths -> (rest) -> Physics spacing without the controller counting days.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

WEEKDAY_NAMES = [
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
]

# Generous, but bounded: a hang here would block a whole request.
NODE_CAP = 400_000


class ScheduleError(ValueError):
    """The rules cannot be satisfied inside the exam window.

    Carries a message written for the controller: what is missing and which
    of the four knobs (window, weekdays, sessions, gap) would fix it.
    """


@dataclass(frozen=True)
class Session:
    label: str
    start: str
    end: str


@dataclass
class Rules:
    exam_days: list[int]
    sessions: list[Session]
    papers_per_day: int = 1
    gap_days: int = 1
    hard_subject_ids: set[int] = field(default_factory=set)
    hard_gap_days: int = 2
    blackout_dates: set[date] = field(default_factory=set)
    skip_holidays: bool = True
    venue: str | None = None


@dataclass(frozen=True, order=True)
class Slot:
    """One paper's position: a date plus which of that day's sessions."""

    day: date
    session_index: int


def day_name(day: date) -> str:
    return WEEKDAY_NAMES[day.weekday()]


def default_rules(exam_days: list[int] | None = None) -> Rules:
    """A single 9-11 AM paper per day, on the given weekdays (Mon-Sat)."""
    return Rules(
        exam_days=list(exam_days) if exam_days else [0, 1, 2, 3, 4, 5],
        sessions=[Session("Morning", "09:00", "11:00")],
        papers_per_day=1,
        gap_days=1,
        hard_gap_days=2,
    )


def candidate_slots(rules: Rules, start: date, end: date, holidays: set[date]) -> list[Slot]:
    """Every date/session the rules permit, in chronological order."""
    slots: list[Slot] = []
    day = start
    while day <= end:
        permitted = day.weekday() in rules.exam_days
        if permitted and rules.skip_holidays and day in holidays:
            permitted = False
        if permitted and day in rules.blackout_dates:
            permitted = False
        if permitted:
            for index in range(min(len(rules.sessions), rules.papers_per_day)):
                slots.append(Slot(day=day, session_index=index))
        day += timedelta(days=1)
    return slots


def _days_needed(papers: int, papers_per_day: int, gap_days: int) -> int:
    """Lower bound on calendar days the rules require (holidays ignored)."""
    if papers <= 0:
        return 0
    if papers <= papers_per_day:
        return 1
    days = 1
    remaining = papers - papers_per_day
    step = max(1, gap_days)
    while remaining > 0:
        days += step
        remaining -= papers_per_day
    return days


def generate_date_sheet(
    paper_ids: list[int],
    rules: Rules,
    start: date,
    end: date,
    holidays: set[date] | None = None,
) -> list[tuple[int, Slot]]:
    """Place every paper, or raise :class:`ScheduleError` explaining why not.

    ``paper_ids`` is the exam's paper list in the controller's own order; the
    returned placements keep that order, so the sheet reads in the sequence
    the papers were added. A subject is treated as difficult exactly when it
    appears in ``rules.hard_subject_ids`` - one source of truth, so the rule
    the controller saved and the rule the solver obeys can never disagree.
    """
    holidays = holidays or set()
    if not paper_ids:
        raise ScheduleError("This exam has no subjects - add papers before building a date sheet")
    if end < start:
        raise ScheduleError("The exam's end date is before its start date")
    if not rules.sessions:
        raise ScheduleError("Give the exam at least one session (a start and end time)")
    if not rules.exam_days:
        raise ScheduleError("Allow at least one weekday to hold a paper")

    slots = candidate_slots(rules, start, end, holidays)
    usable_days = sorted({s.day for s in slots})
    if not slots:
        wanted = ", ".join(WEEKDAY_NAMES[d] for d in sorted(set(rules.exam_days))) or "none"
        raise ScheduleError(
            f"No permitted exam day between {start.strftime('%d/%m/%Y')} and "
            f"{end.strftime('%d/%m/%Y')} - the rules allow {wanted}, and "
            f"{len(holidays)} holiday(s) plus any closures were excluded. "
            f"Widen the window or allow more weekdays."
        )

    # A quick feasibility bound, so an impossible request is reported with the
    # number that would fix it rather than a bare "could not place".
    needed = _days_needed(len(paper_ids), rules.papers_per_day, rules.gap_days)
    if len(usable_days) < needed:
        raise ScheduleError(
            f"{len(paper_ids)} paper(s) need at least {needed} exam day(s) at "
            f"{rules.papers_per_day} per day with a {rules.gap_days}-day gap, but "
            f"{start.strftime('%d/%m/%Y')} - {end.strftime('%d/%m/%Y')} offers only "
            f"{len(usable_days)} permitted day(s) "
            f"({', '.join(day_name(d) for d in usable_days[:6])}"
            f"{'...' if len(usable_days) > 6 else ''}). "
            f"Widen the exam window, allow more weekdays, add a session, or reduce the gap."
        )

    nodes = 0
    used: dict[date, int] = {}

    def solve(index: int, from_slot: int, last: Slot | None, last_hard: bool) -> list[tuple[int, Slot]] | None:
        nonlocal nodes
        if index >= len(paper_ids):
            return []
        # Cannot fit the remaining papers into the slots that are left.
        if len(slots) - from_slot < len(paper_ids) - index:
            return None

        subject_id = paper_ids[index]
        hard = subject_id in rules.hard_subject_ids
        for position in range(from_slot, len(slots)):
            slot = slots[position]
            nodes += 1
            if nodes > NODE_CAP:
                raise ScheduleError(
                    "The scheduling search hit its budget - the rules are unusually "
                    "restrictive for this window. Relax the gap or widen the dates."
                )

            already = used.get(slot.day, 0)
            if already >= rules.papers_per_day:
                # Slots for one date are contiguous, so once a day is full the
                # search has to move on to the next date.
                continue

            if last is not None and slot.day != last.day:
                delta = (slot.day - last.day).days
                # Only two difficult papers together earn the longer pause.
                required = rules.hard_gap_days if (last_hard and hard) else rules.gap_days
                if delta < required:
                    continue

            used[slot.day] = already + 1
            rest = solve(index + 1, position + 1, slot, hard)
            if rest is not None:
                return [(subject_id, slot)] + rest
            if already:
                used[slot.day] = already
            else:
                used.pop(slot.day, None)

        return None

    placed = solve(0, 0, None, False)
    if placed is None:
        raise ScheduleError(
            f"Could not fit {len(paper_ids)} paper(s) into "
            f"{start.strftime('%d/%m/%Y')} - {end.strftime('%d/%m/%Y')} under the current "
            f"rules ({len(usable_days)} permitted day(s), {rules.papers_per_day} paper(s) per day, "
            f"{rules.gap_days}-day gap, {len(rules.hard_subject_ids)} difficult subject(s) needing "
            f"{rules.hard_gap_days} days apart). Widen the window, allow more weekdays, "
            f"add a session or reduce the gap."
        )
    return placed
