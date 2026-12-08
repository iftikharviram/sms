"""Question selection for the Paper Generator.

The teacher picks a chapter range and how many MCQs / short / long answers
they want; this module draws that many questions out of the bank at random,
spread across the chosen chapters so one chapter cannot dominate the paper.

Two rules drive the design:

* **Never silently fall short.** If the bank cannot cover the request the
  caller gets an explicit, countable error ("only 7 eligible MCQs exist in
  chapters 3-5, you asked for 12") instead of a thinner paper.
* **Snapshot on generation.** What is written to ``paper_questions`` is a
  copy of the text, answer and options at draw time - later edits to the
  bank never mutate a paper that was already generated.

Plus one linguistic rule: a paper is monolingual. Every query here filters on
``medium`` (``english`` | ``urdu``), so an Urdu paper can only ever draw Urdu
questions and an English paper only English ones - a school that runs both
just keeps two banks side by side.
"""

import random
from dataclasses import dataclass

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.paper import Paper, PaperQuestion
from app.models.question import Question, QuestionOption

# Draw order on the printed paper: objective first, then short, then long.
TYPE_ORDER = ("mcq", "short", "long")
TYPE_LABEL = {"mcq": "MCQ", "short": "short-answer", "long": "long-answer"}


class InsufficientQuestions(Exception):
    """The bank cannot satisfy the requested counts for the chosen chapters."""

    def __init__(self, detail: str, missing: dict[str, tuple[int, int]]):
        super().__init__(detail)
        self.detail = detail
        # question_type -> (available, requested)
        self.missing = missing


@dataclass
class DrawnQuestion:
    question: Question
    options: list[QuestionOption]


def _active_bank(
    db: Session, school_id: int, class_id: int, subject_id: int, chapters: list[str], medium: str
) -> list[Question]:
    """Every ACTIVE question of ``medium`` in the selected chapters, oldest id first.

    The medium filter is what makes a paper monolingual: an English paper can
    never pick up an Urdu question, and vice versa.

    ``order_by`` matters: drawing from a stable ordering means the random
    sample is reproducible for a given bank state and seed.
    """
    return (
        db.query(Question)
        .filter(
            Question.school_id == school_id,
            Question.class_id == class_id,
            Question.subject_id == subject_id,
            Question.status == "active",
            Question.medium == medium,
            Question.chapter.in_(chapters),
        )
        .order_by(Question.id)
        .all()
    )


def chapter_availability(
    db: Session,
    school_id: int,
    class_id: int,
    subject_id: int,
    medium: str,
    chapters: list[str] | None = None,
) -> dict[str, dict[str, int]]:
    """{chapter: {"mcq": n, "short": n, "long": n}} over ACTIVE questions.

    Used by the config screen so the teacher sees what is drawable *before*
    pressing Generate. Counts are per medium, so an Urdu paper's panel shows
    the Urdu bank only.
    """
    query = (
        db.query(Question.chapter, Question.question_type, func.count(Question.id))
        .filter(
            Question.school_id == school_id,
            Question.class_id == class_id,
            Question.subject_id == subject_id,
            Question.status == "active",
            Question.medium == medium,
        )
        .group_by(Question.chapter, Question.question_type)
    )
    if chapters is not None:
        query = query.filter(Question.chapter.in_(chapters))

    counts: dict[str, dict[str, int]] = {}
    for chapter, qtype, total in query.all():
        counts.setdefault(chapter, {"mcq": 0, "short": 0, "long": 0})
        if qtype in counts[chapter]:
            counts[chapter][qtype] = total
    return counts


def _distribute(total: int, capacity: dict[str, int], order: list[str]) -> dict[str, int]:
    """Split ``total`` draws evenly across chapters, capped by what each holds.

    Equal apportionment first - every selected chapter is meant to be tested,
    so a chapter that happens to hold fewer questions still contributes its
    share rather than being drowned out by a chapter with a deep bank. Each
    pass hands every live chapter ``floor(remaining / live)`` plus one to the
    first ``remaining % live`` chapters, clamped to that chapter's capacity;
    anything a full chapter could not take is re-apportioned among the rest.
    """
    if total <= 0:
        return {chapter: 0 for chapter in order}
    room = {chapter: capacity.get(chapter, 0) for chapter in order}
    if sum(room.values()) < total:
        raise ValueError("cannot distribute more questions than exist")

    allocation = {chapter: 0 for chapter in order}
    live_order = [chapter for chapter in order if room[chapter] > 0]
    remaining = total
    while remaining > 0:
        if not live_order:
            raise ValueError("ran out of chapter capacity")
        live = len(live_order)
        base, extra = divmod(remaining, live)
        placed = 0
        for index, chapter in enumerate(live_order):
            wanted = base + (1 if index < extra else 0)
            give = min(wanted, room[chapter])
            allocation[chapter] += give
            room[chapter] -= give
            placed += give
        if placed == 0:
            # Unreachable while any room remains: base>=1 when remaining>=live,
            # and otherwise the first `remaining` chapters each get one.
            raise ValueError("apportionment made no progress")
        remaining -= placed
        live_order = [chapter for chapter in live_order if room[chapter] > 0]
    return allocation


def _interleave(per_chapter: dict[str, list[Question]], order: list[str]) -> list[Question]:
    """Round-robin across chapters so the paper mixes chapters, not blocks them."""
    buckets = [per_chapter.get(chapter, []) for chapter in order]
    buckets = [b for b in buckets if b]
    drawn: list[Question] = []
    index = 0
    while buckets:
        next_round = []
        for bucket in buckets:
            if index < len(bucket):
                drawn.append(bucket[index])
            if index + 1 < len(bucket):
                next_round.append(bucket)
        buckets = next_round
        index += 1
    return drawn


def draw_questions(
    db: Session,
    school_id: int,
    class_id: int,
    subject_id: int,
    chapters: list[str],
    counts: dict[str, int],
    medium: str,
) -> list[DrawnQuestion]:
    """Draw ``counts[type]`` questions per type from the selected chapters.

    Only questions written in ``medium`` are eligible, so an English paper can
    never pick up an Urdu question or the other way round.

    Raises :class:`InsufficientQuestions` when the bank cannot cover the
    request - the caller turns that into a 400 with the exact shortfall.
    """
    wanted = {t: int(counts.get(t, 0) or 0) for t in TYPE_ORDER}
    bank = _active_bank(db, school_id, class_id, subject_id, chapters, medium)

    by_type: dict[str, dict[str, list[Question]]] = {t: {} for t in TYPE_ORDER}
    availability: dict[str, dict[str, int]] = {t: {} for t in TYPE_ORDER}
    for question in bank:
        if question.question_type not in by_type:
            continue
        by_type[question.question_type].setdefault(question.chapter, []).append(question)
        availability[question.question_type][question.chapter] = (
            availability[question.question_type].get(question.chapter, 0) + 1
        )

    # Availability check FIRST: a shortfall must abort before anything is drawn.
    missing: dict[str, tuple[int, int]] = {}
    for qtype, need in wanted.items():
        if need <= 0:
            continue
        have = sum(availability[qtype].values())
        if have < need:
            missing[qtype] = (have, need)
    if missing:
        raise InsufficientQuestions(_shortfall_message(missing, chapters), missing)

    drawn: list[DrawnQuestion] = []
    for qtype in TYPE_ORDER:
        need = wanted[qtype]
        if need <= 0:
            continue
        capacity = availability[qtype]
        # Only chapters that actually hold this type take part in the split.
        live_order = [c for c in chapters if capacity.get(c, 0) > 0]
        allocation = _distribute(need, capacity, live_order)
        per_chapter: dict[str, list[Question]] = {}
        for chapter in live_order:
            n = allocation.get(chapter, 0)
            if n <= 0:
                continue
            pool = by_type[qtype][chapter]
            per_chapter[chapter] = random.sample(pool, n)
        for question in _interleave(per_chapter, live_order):
            drawn.append(
                DrawnQuestion(
                    question=question,
                    options=list(question.options) if question.question_type == "mcq" else [],
                )
            )
    return drawn


def _shortfall_message(missing: dict[str, tuple[int, int]], chapters: list[str]) -> str:
    """The one error the teacher must be able to act on: exact, per type."""
    range_label = ", ".join(chapters)
    parts = []
    for qtype in TYPE_ORDER:
        if qtype not in missing:
            continue
        have, need = missing[qtype]
        parts.append(f"only {have} eligible {TYPE_LABEL[qtype]} question(s) exist (you asked for {need})")
    return (
        f"Insufficient questions in chapter(s) {range_label}: " + "; ".join(parts) + ". "
        "Add more questions to the bank or widen the chapter range."
    )


def build_paper(
    db: Session,
    *,
    school_id: int,
    class_id: int,
    subject_id: int,
    title: str,
    chapters: list[str],
    counts: dict[str, int],
    duration_minutes: int | None,
    generated_by_user_id: int | None,
    medium: str,
) -> Paper:
    """Draw, snapshot and persist a paper in one transaction."""
    drawn = draw_questions(db, school_id, class_id, subject_id, chapters, counts, medium)

    paper = Paper(
        school_id=school_id,
        class_id=class_id,
        subject_id=subject_id,
        title=title,
        chapters=list(chapters),
        mcq_count=int(counts.get("mcq", 0) or 0),
        short_count=int(counts.get("short", 0) or 0),
        long_count=int(counts.get("long", 0) or 0),
        duration_minutes=duration_minutes,
        medium=medium,
        generated_by_user_id=generated_by_user_id,
        total_marks=0,
    )
    db.add(paper)
    db.flush()

    total_marks = 0
    for position, item in enumerate(drawn, start=1):
        question = item.question
        total_marks += question.marks
        db.add(
            PaperQuestion(
                paper_id=paper.id,
                question_id=question.id,
                position=position,
                question_type=question.question_type,
                chapter=question.chapter,
                difficulty=question.difficulty,
                marks=question.marks,
                question_text=question.question_text,
                answer_text=question.answer_text,
                options=[
                    {"text": option.option_text, "is_correct": option.is_correct}
                    for option in item.options
                ],
            )
        )
    paper.total_marks = total_marks
    db.commit()
    db.refresh(paper)
    return paper
