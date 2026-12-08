"""Publishing the homework promised by a lesson plan.

A teacher plans the year lesson by lesson - "Lesson 3, Questions 1-5" - and
ticks each lesson as it is actually covered. The tick is the trigger: the
homework written against that lesson is handed to every section of the class
at that moment, so it lands on each student's To-Do list without anyone
retyping it.

Two properties matter more than the rest:

* **Idempotent.** Ticking twice, or two requests racing, must not give a
  student two copies. `homeworks.lesson_plan_id` is the natural key and the
  partial unique index on `(lesson_plan_id, section_id)` enforces it in the
  database rather than in a SELECT-then-INSERT we could get wrong.
* **Withdrawable.** Unticking means the lesson was *not* covered, so its
  homework should not sit on student portals. It is only removed while
  nobody has submitted - once a student has done the work it stays, because
  deleting it would destroy their submission.
"""

from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.crud.homework import delete_homework, get_homeworks
from app.models.homework import Homework
from app.models.lesson_plan import LessonPlan
from app.models.section import Section
from app.services.homework import notify_homework

# Days a student gets between the lesson being covered and the work being due.
# The teacher can change it afterwards on the homework itself - this is only
# the value a freshly published piece of work starts with.
HOMEWORK_DUE_DAYS = 7


def _target_sections(db: Session, plan: LessonPlan) -> list[Section]:
    """The sections this plan's homework reaches.

    A plan pinned to one section publishes there alone. A class-wide plan
    (`section_id` NULL) reaches every section, because homeworks.section_id
    is NOT NULL - one row per section is how a class-wide assignment is
    represented.
    """
    query = db.query(Section).filter(Section.class_id == plan.class_id)
    if plan.section_id is not None:
        query = query.filter(Section.id == plan.section_id)
    return query.order_by(Section.id).all()


def _title(plan: LessonPlan) -> str:
    prefix = f"Lesson {plan.lesson_no}: " if plan.lesson_no is not None else ""
    return f"{prefix}{plan.planned_homework}".strip()[:200]


def _description(plan: LessonPlan) -> str:
    text = plan.chapter
    if plan.topic:
        text = f"{text} - {plan.topic}"
    return text[:2000]


def publish_lesson_homework(db: Session, plan: LessonPlan) -> list[Homework]:
    """Hand this plan's homework to the class. No-op without planned_homework.

    Returns the homework rows now live for the plan (existing ones included),
    so the caller can report exactly what students received.
    """
    if not (plan.planned_homework or "").strip():
        return []

    existing = {
        hw.section_id: hw
        for hw in get_homeworks(db, lesson_plan_id=plan.id)
    }
    sections = _target_sections(db, plan)
    due = date.today() + timedelta(days=HOMEWORK_DUE_DAYS)
    published: list[Homework] = []

    for section in sections:
        homework = existing.get(section.id)
        if homework is None:
            homework = Homework(
                title=_title(plan),
                description=_description(plan),
                assigned_date=date.today(),
                due_date=due,
                status="active",
                academic_year_id=plan.academic_year_id,
                school_id=plan.school_id,
                teacher_id=plan.teacher_id,
                class_id=plan.class_id,
                section_id=section.id,
                subject_id=plan.subject_id,
                lesson_plan_id=plan.id,
            )
            db.add(homework)
            db.flush()
        else:
            # Re-ticking after an edit: keep the student's copy in step with
            # the plan, and bring back anything an earlier untick withdrew.
            homework.title = _title(plan)
            homework.description = _description(plan)
            homework.status = "active"
        published.append(homework)

    db.commit()
    for homework in published:
        db.refresh(homework)
        notify_homework(db, homework)
    return published


def withdraw_lesson_homework(db: Session, plan: LessonPlan) -> int:
    """Un-publish a plan's homework after it was unticked.

    Returns how many rows were removed. Homework a student has already
    submitted is left untouched - the work exists either way, and taking it
    away would orphan their submission.
    """
    removed = 0
    for homework in get_homeworks(db, lesson_plan_id=plan.id):
        if homework.submissions:
            continue
        # delete_homework commits; each row goes on its own so one failure
        # cannot roll back the rest of the withdrawal.
        delete_homework(db, homework)
        removed += 1
    return removed


def sync_lesson_homework(db: Session, plan: LessonPlan, before: dict) -> None:
    """Keep published homework aligned with an edit to its plan.

    `before` is the plan's (planned_homework, status) prior to the change.
    Editing the text of a lesson whose homework is already out updates it in
    place rather than leaving students with the old wording; editing it while
    the lesson is still planned does nothing, because nothing was published.
    """
    if plan.status != "completed":
        if before.get("status") == "completed":
            withdraw_lesson_homework(db, plan)
        return
    if before.get("planned_homework") != plan.planned_homework or before.get("status") != "completed":
        publish_lesson_homework(db, plan)
        return
    # Completed already and the text is unchanged: still make sure a row
    # exists, so a homework deleted by hand comes back on the next save.
    if not get_homeworks(db, lesson_plan_id=plan.id):
        publish_lesson_homework(db, plan)


__all__ = [
    "HOMEWORK_DUE_DAYS",
    "publish_lesson_homework",
    "withdraw_lesson_homework",
    "sync_lesson_homework",
]
