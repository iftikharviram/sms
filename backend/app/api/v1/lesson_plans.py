from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_permission
from app.crud.academic_year import get_current_academic_year
from app.models.homework import Homework
from app.models.lesson_plan import LessonPlan
from app.models.user import User
from app.schemas.lesson_plan import LessonPlanCreate, LessonPlanResponse, LessonPlanUpdate, SyllabusProgress
from app.services.homework import get_teacher_for_user, is_teacher_assigned
from app.services.lesson_homework import publish_lesson_homework, sync_lesson_homework

router = APIRouter(prefix="/lesson-plans", tags=["Lesson Plans"])


def _is_admin(user: User) -> bool:
    """School Admin or Principal: the logins that oversee EVERY lesson plan.

    Teachers fall through to ``_own_teacher`` and read their own plans only.
    Writes stay behind create/update/delete_lessonplan, which the Principal
    role does not hold - oversight here is read-only.
    """
    return bool(user.is_superuser or user.has_role("Admin", "Principal"))


def _own_teacher(db: Session, user: User):
    teacher = get_teacher_for_user(db, user.id)
    if teacher is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only teachers keep lesson plans")
    return teacher


def _validate_target(db: Session, user: User, class_id: int, section_id: int | None, subject_id: int) -> None:
    """Class/section/subject must belong to this school (and to this teacher)."""
    from app.models.school_class import SchoolClass
    from app.models.section import Section
    from app.models.subject import Subject

    school_class = db.get(SchoolClass, class_id)
    if not school_class or school_class.school_id != user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Class not found")
    if section_id is not None:
        section = db.get(Section, section_id)
        if not section or section.class_id != class_id or section.school_id != user.school_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Section not found")
    subject = db.get(Subject, subject_id)
    if not subject or subject.school_id != user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Subject not found")
    if _is_admin(user):
        return
    teacher = _own_teacher(db, user)
    if not is_teacher_assigned(db, teacher.id, class_id, section_id, subject_id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You do not teach this subject in that class")


def _homework_index(db: Session, plans: list[LessonPlan]) -> dict[int, int]:
    """plan id -> the homework it published, one query for a whole page.

    A plan fans out to one homework per section; the first (by section) is
    enough to answer "has this lesson's work gone out?" for the list view.
    """
    if not plans:
        return {}
    rows = (
        db.query(Homework.lesson_plan_id, Homework.id)
        .filter(Homework.lesson_plan_id.in_([p.id for p in plans]))
        .order_by(Homework.lesson_plan_id, Homework.section_id, Homework.id)
        .all()
    )
    index: dict[int, int] = {}
    for plan_id, homework_id in rows:
        index.setdefault(plan_id, homework_id)
    return index


def _to_response(plan: LessonPlan, homework_id: int | None = None) -> LessonPlanResponse:
    """Serialize a plan, reporting the homework it published (if any).

    `homework_id` comes from the caller: a list view prefetched them in one
    query, a single-plan view looks it up. Passing None means "none published"
    and is what the list index misses too.
    """
    data = LessonPlanResponse.model_validate(plan)
    data.teacher_name = f"{plan.teacher.first_name} {plan.teacher.last_name}" if plan.teacher else None
    data.class_name = plan.school_class.name if plan.school_class else None
    data.section_name = plan.section.name if plan.section else None
    data.subject_name = plan.subject.name if plan.subject else None
    data.homework_id = homework_id
    data.homework_published = homework_id is not None
    return data


def _published_homework_id(db: Session, plan_id: int) -> int | None:
    row = (
        db.query(Homework.id)
        .filter(Homework.lesson_plan_id == plan_id)
        .order_by(Homework.section_id, Homework.id)
        .first()
    )
    return row[0] if row else None


def _next_lesson_no(db: Session, school_id: int, academic_year_id: int, class_id: int, section_id: int | None, subject_id: int) -> int:
    """max(lesson_no) + 1 within one class/section/subject for the year.

    Two subjects in the same class number independently (both start at 1),
    which is how a teacher reads a scheme of work - and so does a section:
    a class-wide plan (section_id NULL) is its own sequence, because a
    section-specific plan must not swallow the class-wide numbering.
    """
    query = db.query(func.max(LessonPlan.lesson_no)).filter(
        LessonPlan.school_id == school_id,
        LessonPlan.academic_year_id == academic_year_id,
        LessonPlan.class_id == class_id,
        LessonPlan.subject_id == subject_id,
    )
    if section_id is None:
        query = query.filter(LessonPlan.section_id.is_(None))
    else:
        query = query.filter(LessonPlan.section_id == section_id)
    highest = query.scalar()
    return (highest or 0) + 1


def _to_response_single(db: Session, plan: LessonPlan) -> LessonPlanResponse:
    return _to_response(plan, _published_homework_id(db, plan.id))


@router.get("/", response_model=list[LessonPlanResponse])
def list_lesson_plans(
    class_id: int | None = None,
    section_id: int | None = None,
    subject_id: int | None = None,
    teacher_id: int | None = None,
    status_filter: str | None = Query(default=None, alias="status"),
    from_date: date | None = None,
    to_date: date | None = None,
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_lessonplan")),
):
    query = db.query(LessonPlan).filter(LessonPlan.school_id == current_user.school_id)
    if not _is_admin(current_user):
        # A teacher reads their own plans only.
        teacher_id = _own_teacher(db, current_user).id
        query = query.filter(LessonPlan.teacher_id == teacher_id)
    elif teacher_id is not None:
        query = query.filter(LessonPlan.teacher_id == teacher_id)
    if class_id is not None:
        query = query.filter(LessonPlan.class_id == class_id)
    if section_id is not None:
        query = query.filter(LessonPlan.section_id == section_id)
    if subject_id is not None:
        query = query.filter(LessonPlan.subject_id == subject_id)
    if status_filter:
        query = query.filter(LessonPlan.status == status_filter)
    if from_date is not None:
        query = query.filter(LessonPlan.planned_date >= from_date)
    if to_date is not None:
        query = query.filter(LessonPlan.planned_date <= to_date)
    plans = query.order_by(LessonPlan.planned_date.desc(), LessonPlan.id.desc()).offset(skip).limit(limit).all()
    index = _homework_index(db, plans)
    return [_to_response(p, index.get(p.id)) for p in plans]


@router.get("/progress", response_model=list[SyllabusProgress])
def syllabus_progress(
    teacher_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_lessonplan")),
):
    """Syllabus completion: covered topics as a percentage of planned ones."""
    query = db.query(LessonPlan).filter(LessonPlan.school_id == current_user.school_id)
    if not _is_admin(current_user):
        query = query.filter(LessonPlan.teacher_id == _own_teacher(db, current_user).id)
    elif teacher_id is not None:
        query = query.filter(LessonPlan.teacher_id == teacher_id)

    results: dict[tuple[int, int, int | None], SyllabusProgress] = {}
    for plan in query.all():
        key = (plan.subject_id, plan.class_id, plan.section_id)
        entry = results.get(key)
        if entry is None:
            entry = SyllabusProgress(
                subject_id=plan.subject_id,
                subject_name=plan.subject.name if plan.subject else "",
                class_id=plan.class_id,
                class_name=plan.school_class.name if plan.school_class else "",
                section_id=plan.section_id,
                section_name=plan.section.name if plan.section else None,
            )
            results[key] = entry
        entry.planned += 1
        if plan.status == "completed":
            entry.completed += 1
    for entry in results.values():
        entry.percentage = round(100.0 * entry.completed / entry.planned, 1) if entry.planned else 0.0
    return sorted(results.values(), key=lambda e: (e.class_name, e.subject_name, e.section_name or ""))


@router.get("/{plan_id}", response_model=LessonPlanResponse)
def read_lesson_plan(
    plan_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("view_lessonplan"))
):
    plan = db.get(LessonPlan, plan_id)
    if not plan or plan.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lesson plan not found")
    if not _is_admin(current_user) and plan.teacher_id != _own_teacher(db, current_user).id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not your lesson plan")
    return _to_response_single(db, plan)


@router.post("/", response_model=LessonPlanResponse, status_code=status.HTTP_201_CREATED)
def create_lesson_plan(
    data: LessonPlanCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_lessonplan")),
):
    if data.status not in ("planned", "completed"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Status must be 'planned' or 'completed'")
    _validate_target(db, current_user, data.class_id, data.section_id, data.subject_id)

    teacher_id = data.teacher_id
    if _is_admin(current_user):
        if teacher_id is None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="teacher_id is required")
        from app.crud.teacher import get_teacher

        teacher = get_teacher(db, teacher_id)
        if not teacher or teacher.school_id != current_user.school_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Teacher not found")
    else:
        teacher = _own_teacher(db, current_user)
        if teacher_id is not None and teacher_id != teacher.id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You can only plan your own lessons")
        teacher_id = teacher.id

    academic_year_id = data.academic_year_id
    if academic_year_id is None:
        year = get_current_academic_year(db, current_user.school_id)
        if not year:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No current academic year")
        academic_year_id = year.id

    # "Lesson 3" is scoped to this class/section/subject for this year. A
    # blank number means "the next one" - the teacher plans the year in one
    # sitting and should not have to count rows first.
    lesson_no = data.lesson_no
    if lesson_no is None:
        lesson_no = _next_lesson_no(db, current_user.school_id, academic_year_id, data.class_id, data.section_id, data.subject_id)

    plan = LessonPlan(
        school_id=current_user.school_id,
        academic_year_id=academic_year_id,
        teacher_id=teacher_id,
        class_id=data.class_id,
        section_id=data.section_id,
        subject_id=data.subject_id,
        chapter=data.chapter.strip(),
        topic=(data.topic or "").strip() or None,
        learning_objectives=data.learning_objectives,
        planned_date=data.planned_date,
        status=data.status,
        completed_date=data.completed_date,
        notes=data.notes,
        lesson_no=lesson_no,
        planned_homework=(data.planned_homework or "").strip() or None,
    )
    db.add(plan)
    db.commit()
    db.refresh(plan)
    # Created straight as "completed" (a plan written up after the fact) has
    # to publish on the spot, exactly as a later tick would.
    if plan.status == "completed":
        publish_lesson_homework(db, plan)
        db.refresh(plan)
    return _to_response_single(db, plan)


@router.patch("/{plan_id}", response_model=LessonPlanResponse)
def update_lesson_plan(
    plan_id: int,
    data: LessonPlanUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_lessonplan")),
):
    plan = db.get(LessonPlan, plan_id)
    if not plan or plan.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lesson plan not found")
    if not _is_admin(current_user) and plan.teacher_id != _own_teacher(db, current_user).id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not your lesson plan")

    payload = data.model_dump(exclude_unset=True)
    class_id = payload.get("class_id", plan.class_id)
    section_id = payload.get("section_id", plan.section_id)
    subject_id = payload.get("subject_id", plan.subject_id)
    # Only re-validate the target when it actually moves. Ticking a lesson as
    # covered must not re-run the assignment check: an admin may have created a
    # class-wide plan (section NULL) for a teacher whose own assignments are
    # section-specific, and that teacher still has to be able to tick it.
    target_changed = (
        class_id != plan.class_id or section_id != plan.section_id or subject_id != plan.subject_id
    )
    if target_changed:
        _validate_target(db, current_user, class_id, section_id, subject_id)
    if "status" in payload and payload["status"] not in ("planned", "completed"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Status must be 'planned' or 'completed'")
    if payload.get("status") == "completed" and "completed_date" not in payload:
        payload["completed_date"] = date.today()

    # What the plan said BEFORE the edit - the publish/withdraw decision is a
    # comparison, not a look at the new state alone. Captured before setattr.
    before = {"status": plan.status, "planned_homework": plan.planned_homework}
    if "planned_homework" in payload:
        payload["planned_homework"] = (payload["planned_homework"] or "").strip() or None

    for field, value in payload.items():
        setattr(plan, field, value)
    db.commit()
    db.refresh(plan)
    # THE trigger: ticking "completed" hands the planned homework to the class;
    # unticking takes it back (while no student has submitted it).
    sync_lesson_homework(db, plan, before)
    db.refresh(plan)
    return _to_response_single(db, plan)


@router.delete("/{plan_id}", response_model=LessonPlanResponse)
def delete_lesson_plan(
    plan_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("delete_lessonplan"))
):
    plan = db.get(LessonPlan, plan_id)
    if not plan or plan.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lesson plan not found")
    if not _is_admin(current_user) and plan.teacher_id != _own_teacher(db, current_user).id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not your lesson plan")
    response = _to_response_single(db, plan)
    # The homework rows point back at this plan with ON DELETE SET NULL, so
    # work students already have survives the plan going away - it just stops
    # being traceable to a lesson.
    db.delete(plan)
    db.commit()
    return response
