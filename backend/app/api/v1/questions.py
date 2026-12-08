from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, require_permission
from app.models.question import Question, QuestionOption
from app.models.school import School
from app.models.school_class import SchoolClass
from app.models.subject import Subject
from app.models.teacher_subject_assignment import TeacherSubjectAssignment
from app.models.user import User
from app.schemas.question import (
    AvailabilityOut,
    ChapterCount,
    QuestionCreate,
    QuestionOut,
    QuestionUpdate,
)
from app.services.paper_generator import chapter_availability

router = APIRouter(prefix="/questions", tags=["Question Bank"])


def _actor_profile_ids(db: Session, user: User) -> tuple[int | None, int | None, int | None]:
    """(teacher, student, parent) profile ids behind this login - all None for
    a purely administrative account such as the School Admin or Principal."""
    from app.models.parent import Parent
    from app.models.student import Student
    from app.models.teacher import Teacher

    teacher = db.query(Teacher.id).filter(Teacher.user_id == user.id).first()
    student = db.query(Student.id).filter(Student.user_id == user.id).first()
    parent = db.query(Parent.id).filter(Parent.user_id == user.id).first()
    return (
        teacher[0] if teacher else None,
        student[0] if student else None,
        parent[0] if parent else None,
    )


def _teacher_id(db: Session, user: User) -> int | None:
    """The teacher profile behind this login, if any (audit + assignment gate)."""
    return _actor_profile_ids(db, user)[0]


def school_medium(db: Session, user: User) -> str:
    """The campus's instruction medium - the DEFAULT new content inherits.

    Every endpoint that cares about language takes ``medium=None`` to mean
    "whatever this school teaches in", so an Urdu-medium teacher never has to
    pick it while a bilingual campus can still override per request.
    """
    if user.school_id is None:
        return "english"
    medium = db.query(School.medium).filter(School.id == user.school_id).scalar()
    return medium or "english"


def _is_school_admin(db: Session, user: User) -> bool:
    """Administrative accounts only - see homeworks._is_school_admin.

    Teachers (and the Examiner, who usually has a teacher profile) hold the
    full question CRUD set, so permissions alone cannot tell an author from
    an administrator. Only a login with NO actor profile - School Admin,
    Principal, superuser - may touch a question it did not create; a student
    or parent never reaches here because they hold no question permissions.
    """
    if user.is_superuser:
        return True
    teacher, student, parent = _actor_profile_ids(db, user)
    return teacher is None and student is None and parent is None


def _may_touch(db: Session, user: User, question: Question) -> bool:
    """Edit/delete: the original author, or any administrative account.

    ``created_by_user_id`` stores a USERS id, so it is compared against the
    login's user id - not against the teacher profile id, which is a
    different id space entirely.
    """
    if question.school_id != user.school_id:
        return False
    if _is_school_admin(db, user):
        return True
    return question.created_by_user_id == user.id


def _teacher_teaches(db: Session, teacher_id: int, class_id: int, subject_id: int) -> bool:
    """Is this teacher assigned to that class+subject (any section, or the
    whole class)? Mirrors services.homework.is_teacher_assigned but without a
    section, because a bank question belongs to the class, not one section."""
    return (
        db.query(TeacherSubjectAssignment.id)
        .filter(
            TeacherSubjectAssignment.teacher_id == teacher_id,
            TeacherSubjectAssignment.subject_id == subject_id,
            or_(
                TeacherSubjectAssignment.class_id == class_id,
                TeacherSubjectAssignment.class_id.is_(None),
            ),
        )
        .first()
        is not None
    )


def _validate_target(db: Session, user: User, class_id: int, subject_id: int) -> None:
    """School-scoped target check: class and subject must be this tenant's."""
    school_class = (
        db.query(SchoolClass)
        .filter(SchoolClass.id == class_id, SchoolClass.school_id == user.school_id)
        .first()
    )
    if school_class is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unknown class")
    subject = (
        db.query(Subject)
        .filter(Subject.id == subject_id, Subject.school_id == user.school_id)
        .first()
    )
    if subject is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unknown subject")


def _assert_can_add(db: Session, user: User, class_id: int, subject_id: int) -> None:
    """Teachers add questions only for subjects they actually teach.

    Requirement: "any teacher can add questions of his subjects but the
    teacher id nor required" - the school comes from the tenant, the author
    is audit-only, and the gate is the teaching assignment.
    """
    teacher_id = _teacher_id(db, user)
    if teacher_id is None:
        return  # administrative accounts may write anywhere in their school
    if not _teacher_teaches(db, teacher_id, class_id, subject_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only add questions for classes and subjects assigned to you",
        )


def _load(db: Session, user: User, question_id: int) -> Question:
    question = (
        db.query(Question)
        .filter(Question.id == question_id, Question.school_id == user.school_id)
        .first()
    )
    if question is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Question not found")
    return question


@router.get("/", response_model=list[QuestionOut])
def list_questions(
    class_id: int | None = Query(default=None),
    subject_id: int | None = Query(default=None),
    chapter: str | None = Query(default=None),
    question_type: str | None = Query(default=None),
    difficulty: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    medium: str | None = Query(default=None, description="english | urdu; omitted = the school's medium"),
    search: str | None = Query(default=None, min_length=1),
    skip: int = 0,
    limit: int = 200,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_question")),
):
    query = db.query(Question).filter(Question.school_id == current_user.school_id)
    # The bank page always filters by the toggle's position; omitting the
    # parameter falls back to the school default rather than showing a mix.
    if medium is None:
        medium = school_medium(db, current_user)
    if medium:
        query = query.filter(Question.medium == medium)
    if class_id is not None:
        query = query.filter(Question.class_id == class_id)
    if subject_id is not None:
        query = query.filter(Question.subject_id == subject_id)
    if chapter:
        query = query.filter(Question.chapter == chapter)
    if question_type:
        query = query.filter(Question.question_type == question_type)
    if difficulty:
        query = query.filter(Question.difficulty == difficulty)
    if status_filter:
        query = query.filter(Question.status == status_filter)
    if search:
        needle = f"%{search.strip()}%"
        query = query.filter(or_(Question.question_text.ilike(needle), Question.chapter.ilike(needle)))
    questions = query.order_by(Question.chapter, Question.question_type, Question.id).offset(skip).limit(limit).all()
    return [QuestionOut.model_validate(q) for q in questions]


@router.get("/availability", response_model=AvailabilityOut)
def availability(
    class_id: int = Query(...),
    subject_id: int = Query(...),
    medium: str | None = Query(default=None, description="english | urdu; omitted = the school's medium"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_question")),
):
    """Per-chapter ACTIVE counts - what a paper could actually draw from.

    Counted per medium: the panel for an Urdu paper shows the Urdu bank only,
    so the teacher never sees a count the Generate button cannot honour.
    """
    _validate_target(db, current_user, class_id, subject_id)
    if medium is None:
        medium = school_medium(db, current_user)
    counts = chapter_availability(db, current_user.school_id, class_id, subject_id, medium)
    chapters = [
        ChapterCount(
            chapter=chapter,
            mcq=per.get("mcq", 0),
            short=per.get("short", 0),
            long=per.get("long", 0),
        )
        for chapter, per in sorted(counts.items())
    ]
    return AvailabilityOut(
        class_id=class_id,
        subject_id=subject_id,
        medium=medium,
        chapters=chapters,
        total_mcq=sum(c.mcq for c in chapters),
        total_short=sum(c.short for c in chapters),
        total_long=sum(c.long for c in chapters),
    )


@router.get("/{question_id}", response_model=QuestionOut)
def read_question(
    question_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_question")),
):
    return QuestionOut.model_validate(_load(db, current_user, question_id))


@router.post("/", response_model=QuestionOut, status_code=status.HTTP_201_CREATED)
def create_question(
    data: QuestionCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_question")),
):
    _validate_target(db, current_user, data.class_id, data.subject_id)
    _assert_can_add(db, current_user, data.class_id, data.subject_id)

    question = Question(
        school_id=current_user.school_id,
        class_id=data.class_id,
        subject_id=data.subject_id,
        chapter=data.chapter,
        question_type=data.question_type,
        question_text=data.question_text,
        difficulty=data.difficulty,
        marks=data.marks,
        answer_text=data.answer_text,
        status=data.status,
        # Omitted = the campus's medium, so an Urdu-medium teacher's default
        # is Urdu without the form having to ask.
        medium=data.medium or school_medium(db, current_user),
        created_by_user_id=current_user.id,
    )
    db.add(question)
    db.flush()
    for position, option in enumerate(data.options):
        db.add(
            QuestionOption(
                question_id=question.id,
                option_text=option.option_text,
                is_correct=option.is_correct,
                position=position,
            )
        )
    db.commit()
    db.refresh(question)
    return QuestionOut.model_validate(question)


@router.patch("/{question_id}", response_model=QuestionOut)
def update_question(
    question_id: int,
    data: QuestionUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_question")),
):
    question = _load(db, current_user, question_id)
    if not _may_touch(db, current_user, question):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the author or an administrator may edit this question",
        )

    payload = data.model_dump(exclude_unset=True)
    new_options = payload.pop("options", None)
    # An explicit `medium: null` means "leave it alone", never "make it NULL"
    # (the column is NOT NULL and there is no meaningful null medium).
    if payload.get("medium") is None:
        payload.pop("medium", None)

    # The EFFECTIVE type decides the option rules: an explicit type change
    # wins over the stored one, otherwise we keep the question's current type.
    effective_type = payload.get("question_type", question.question_type)

    # MCQ -> short/long without an explicit options list must drop the old
    # choices; short/long -> MCQ still needs the caller to supply them.
    if new_options is None and question.question_type == "mcq" and effective_type != "mcq":
        new_options = []

    for field, value in payload.items():
        setattr(question, field, value)

    if new_options is not None:
        if effective_type == "mcq":
            if len(new_options) < 2:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="an MCQ needs at least 2 options",
                )
            if sum(1 for option in new_options if option.is_correct) != 1:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="an MCQ needs exactly 1 correct option",
                )
        elif new_options:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="only MCQ questions may carry options",
            )
        question.options.clear()
        db.flush()
        for position, option in enumerate(new_options):
            question.options.append(
                QuestionOption(
                    option_text=option.option_text,
                    is_correct=option.is_correct,
                    position=position,
                )
            )

    db.commit()
    db.refresh(question)
    return QuestionOut.model_validate(question)


@router.delete("/{question_id}", response_model=QuestionOut)
def delete_question(
    question_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("delete_question")),
):
    question = _load(db, current_user, question_id)
    if not _may_touch(db, current_user, question):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the author or an administrator may delete this question",
        )
    snapshot = QuestionOut.model_validate(question)
    # Generated papers keep their own copies (question_id -> SET NULL), so a
    # bank deletion never rewrites or breaks a paper already handed out.
    db.delete(question)
    db.commit()
    return snapshot
