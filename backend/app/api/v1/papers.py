from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.v1.questions import school_medium
from app.core.database import get_db
from app.core.deps import require_permission
from app.models.paper import Paper, PaperQuestion
from app.models.question import Question
from app.models.school_class import SchoolClass
from app.models.subject import Subject
from app.models.user import User
from app.schemas.question import PaperGenerateIn, PaperListOut, PaperOut, PaperPatchIn
from app.services.paper_generator import InsufficientQuestions, build_paper

router = APIRouter(prefix="/papers", tags=["Papers"])


def _validate_target(db: Session, user: User, class_id: int, subject_id: int) -> None:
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


def _load(db: Session, user: User, paper_id: int) -> Paper:
    paper = (
        db.query(Paper)
        .filter(Paper.id == paper_id, Paper.school_id == user.school_id)
        .first()
    )
    if paper is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Paper not found")
    return paper


def _assert_chapters_exist(
    db: Session, user: User, class_id: int, subject_id: int, chapters: list[str], medium: str
) -> None:
    """Every requested chapter must actually hold a question of this medium.

    Without this a typo'd chapter silently contributes zero questions and the
    paper comes out thinner than the teacher asked for - the exact failure
    mode the availability check exists to prevent. The medium is part of the
    test: a chapter that only holds English questions does not satisfy an
    Urdu paper, and saying so beats a confusing shortfall later.
    """
    known = {
        chapter
        for (chapter,) in db.query(Question.chapter)
        .filter(
            Question.school_id == user.school_id,
            Question.class_id == class_id,
            Question.subject_id == subject_id,
            Question.medium == medium,
            Question.chapter.in_(chapters),
        )
        .distinct()
        .all()
    }
    unknown = [c for c in chapters if c not in known]
    if unknown:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"No {medium} questions found for chapter(s): "
                + ", ".join(unknown)
                + ". Pick from the available chapters or add questions first."
            ),
        )


@router.get("/", response_model=list[PaperListOut])
def list_papers(
    class_id: int | None = Query(default=None),
    subject_id: int | None = Query(default=None),
    medium: str | None = Query(default=None, description="english | urdu; omitted = no filter"),
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_paper")),
):
    query = db.query(Paper).filter(Paper.school_id == current_user.school_id)
    if class_id is not None:
        query = query.filter(Paper.class_id == class_id)
    if subject_id is not None:
        query = query.filter(Paper.subject_id == subject_id)
    if medium:
        query = query.filter(Paper.medium == medium)
    papers = query.order_by(Paper.id.desc()).offset(skip).limit(limit).all()
    # PaperListOut deliberately carries no question payloads: the list screen
    # only needs the configuration, and the preview fetches the draw lazily.
    return [PaperListOut.model_validate(paper) for paper in papers]


@router.get("/{paper_id}", response_model=PaperOut)
def read_paper(
    paper_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_paper")),
):
    return PaperOut.model_validate(_load(db, current_user, paper_id))


@router.post("/generate", response_model=PaperOut, status_code=status.HTTP_201_CREATED)
def generate_paper(
    data: PaperGenerateIn,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_paper")),
):
    _validate_target(db, current_user, data.class_id, data.subject_id)
    # Omitted = whatever this campus teaches in; the paper then records it so
    # re-draws and the printed sheet stay in that language for good.
    medium = data.medium or school_medium(db, current_user)
    _assert_chapters_exist(db, current_user, data.class_id, data.subject_id, data.chapters, medium)

    try:
        paper = build_paper(
            db,
            school_id=current_user.school_id,
            class_id=data.class_id,
            subject_id=data.subject_id,
            title=data.title,
            chapters=data.chapters,
            counts={"mcq": data.mcq_count, "short": data.short_count, "long": data.long_count},
            duration_minutes=data.duration_minutes,
            generated_by_user_id=current_user.id,
            medium=medium,
        )
    except InsufficientQuestions as exc:
        # 400, not 422: the payload was well-formed, the BANK was too small.
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=exc.detail) from exc

    return PaperOut.model_validate(paper)


@router.patch("/{paper_id}", response_model=PaperOut)
def update_paper(
    paper_id: int,
    data: PaperPatchIn,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_paper")),
):
    paper = _load(db, current_user, paper_id)
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(paper, field, value)
    db.commit()
    db.refresh(paper)
    return PaperOut.model_validate(paper)


@router.delete("/{paper_id}", response_model=PaperOut)
def delete_paper(
    paper_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("delete_paper")),
):
    paper = _load(db, current_user, paper_id)
    snapshot = PaperOut.model_validate(paper)
    db.delete(paper)  # cascade removes the paper_questions snapshots
    db.commit()
    return snapshot


@router.delete("/{paper_id}/questions/{paper_question_id}", response_model=PaperOut)
def remove_paper_question(
    paper_id: int,
    paper_question_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_paper")),
):
    """Drop one drawn question from the preview before printing."""
    paper = _load(db, current_user, paper_id)
    row = (
        db.query(PaperQuestion)
        .filter(PaperQuestion.id == paper_question_id, PaperQuestion.paper_id == paper.id)
        .first()
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Question not found on this paper")
    db.delete(row)
    db.flush()
    _renumber(db, paper)
    db.commit()
    db.refresh(paper)
    return PaperOut.model_validate(paper)


@router.post("/{paper_id}/questions/{paper_question_id}/replace", response_model=PaperOut)
def replace_paper_question(
    paper_id: int,
    paper_question_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_paper")),
):
    """Swap a drawn question for another from the SAME chapter and type.

    Keeps the paper's structure (counts, marks, chapter spread) intact while
    letting the teacher veto a question they do not want to set.
    """
    paper = _load(db, current_user, paper_id)
    row = (
        db.query(PaperQuestion)
        .filter(PaperQuestion.id == paper_question_id, PaperQuestion.paper_id == paper.id)
        .first()
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Question not found on this paper")

    used_ids = {
        q.question_id
        for q in db.query(PaperQuestion).filter(PaperQuestion.paper_id == paper.id).all()
        if q.question_id is not None
    }
    # NOTE: the question being replaced stays in `used_ids` on purpose - if it
    # were discarded the "swap" could simply hand back the same question.
    # The only id allowed back in is one that is not on the paper at all.

    candidate_query = (
        db.query(Question)
        .filter(
            Question.school_id == paper.school_id,
            Question.class_id == paper.class_id,
            Question.subject_id == paper.subject_id,
            Question.status == "active",
            # Same medium as the paper: a swap must never smuggle an English
            # question into an Urdu sheet (or the other way round).
            Question.medium == paper.medium,
            Question.chapter == row.chapter,
            Question.question_type == row.question_type,
        )
        .order_by(Question.id)
    )
    if used_ids:
        candidate_query = candidate_query.filter(Question.id.notin_(used_ids))
    candidate = candidate_query.first()
    if candidate is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"No unused {row.question_type} question left in chapter '{row.chapter}'. "
                "Remove another question or add more to the bank."
            ),
        )

    row.question_id = candidate.id
    row.question_text = candidate.question_text
    row.answer_text = candidate.answer_text
    row.difficulty = candidate.difficulty
    row.marks = candidate.marks
    row.options = [
        {"text": option.option_text, "is_correct": option.is_correct} for option in candidate.options
    ] if candidate.question_type == "mcq" else []

    paper.total_marks = sum(q.marks for q in paper.questions)
    db.commit()
    db.refresh(paper)
    return PaperOut.model_validate(paper)


@router.post("/{paper_id}/regenerate", response_model=PaperOut, status_code=status.HTTP_201_CREATED)
def regenerate_paper(
    paper_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_paper")),
):
    """Redraw the whole paper from its original configuration."""
    old = _load(db, current_user, paper_id)
    try:
        paper = build_paper(
            db,
            school_id=old.school_id,
            class_id=old.class_id,
            subject_id=old.subject_id,
            title=old.title,
            chapters=list(old.chapters),
            counts={"mcq": old.mcq_count, "short": old.short_count, "long": old.long_count},
            duration_minutes=old.duration_minutes,
            generated_by_user_id=current_user.id,
            medium=old.medium,
        )
    except InsufficientQuestions as exc:
        # Raised before any commit, so the original paper is untouched.
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=exc.detail) from exc

    # Regeneration replaces the draft rather than piling up duplicates. The new
    # paper is already committed above, so the old one can go safely.
    if old.id != paper.id:
        db.delete(old)
        db.commit()
        db.refresh(paper)
    return PaperOut.model_validate(paper)


def _renumber(db: Session, paper: Paper) -> None:
    """Keep positions 1..n contiguous after a removal."""
    rows = (
        db.query(PaperQuestion)
        .filter(PaperQuestion.paper_id == paper.id)
        .order_by(PaperQuestion.position)
        .all()
    )
    for position, row in enumerate(rows, start=1):
        row.position = position
    # Drop the cached collection so the response re-reads the new positions.
    db.expire(paper, ["questions"])
