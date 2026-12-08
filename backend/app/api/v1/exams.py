from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_permission
from app.crud.academic_year import get_current_academic_year
from app.crud.exam import create_exam, delete_exam, get_exam, get_exams, publish_exam, update_exam
from app.crud.exam_result import create_exam_results_bulk, get_exam_results_by_subject
from app.crud.result import get_results_by_exam
from app.crud.school_class import get_school_class
from app.models.exam import Exam, ExamSubject
from app.models.exam_result import ExamResult
from app.models.result import Result
from app.models.user import User
from app.schemas.exam import ExamCreate, ExamResponse, ExamUpdate
from app.schemas.exam_result import ExamResultResponse, ExamSubjectMarksCreate
from app.schemas.result import ExamResultSummary, MyExamResultItem, OverrideCreate, ResultResponse

router = APIRouter(prefix="/exams", tags=["Exams"])


def _resolve_my_students(db: Session, user: User) -> list:
    """The current user's own student record, or all children if the user is a parent/family."""
    from app.services.leave import get_children_for_user, get_student_for_user

    student = get_student_for_user(db, user.id)
    if student:
        return [student]
    children = get_children_for_user(db, user.id)
    if children:
        return [s for s in children if s.enrollment_status == "active"]
    return []


def _build_result_response(db: Session, r, exam, school_id: int) -> ResultResponse:
    """One Result row enriched with subject details - shared by staff + portal views."""
    student = r.student
    student_name = f"{student.first_name} {student.last_name}" if student else ""

    from app.models.section import Section

    section = db.get(Section, r.section_id) if r.section_id else None
    from app.models.award_sheet import AwardSheet, AwardSheetMark

    verified = db.query(AwardSheet).filter(AwardSheet.exam_id == exam.id, AwardSheet.status == "verified").all()
    awards = {
        (s.exam_subject_id, s.section_id): {
            m.student_id: m for m in db.query(AwardSheetMark).filter(AwardSheetMark.award_sheet_id == s.id).all()
        }
        for s in verified
    }

    subject_details = []
    for es in exam.subjects:
        sheet_marks = awards.get((es.id, r.section_id), {})
        mark_obj = sheet_marks.get(r.student_id)
        er = (
            db.query(ExamResult)
            .filter(ExamResult.exam_subject_id == es.id, ExamResult.student_id == r.student_id)
            .first()
        )
        if er or mark_obj:
            obtained = mark_obj.marks_obtained if mark_obj else er.marks_obtained
            grade_obj = None
            if mark_obj:
                from app.crud.grade import get_grade_for_percentage

                grade_obj = get_grade_for_percentage(db, obtained / es.total_marks * 100, school_id)
            subject_details.append(
                {
                    "subject_name": es.subject.name if es.subject else "",
                    "total_marks": es.total_marks,
                    "marks_obtained": obtained,
                    "grade": grade_obj.name if grade_obj else (er.grade if er else None),
                    "passed": obtained >= es.pass_marks,
                }
            )

    return ResultResponse(
        id=r.id,
        exam_id=r.exam_id,
        student_id=r.student_id,
        student_name=student_name,
        total_marks=r.total_marks,
        marks_obtained=r.marks_obtained,
        percentage=r.percentage,
        grade=r.grade,
        grade_point=r.grade_point,
        position=r.position,
        section_rank=r.section_rank,
        section_name=section.name if section else None,
        pass_status=r.pass_status,
        grace_marks=r.grace_marks,
        is_overridden=r.is_overridden,
        override_reason=r.override_reason,
        override_remarks=r.override_remarks,
        finalized_at=r.finalized_at,
        subject_results=subject_details,
        created_at=r.created_at,
        updated_at=r.updated_at,
    )


def _my_item(db: Session, r, school_id: int) -> MyExamResultItem:
    exam = r.exam
    student = r.student
    class_name = student.school_class.name if student and student.school_class else None
    section_name = student.section.name if student and student.section else None
    return MyExamResultItem(
        exam_id=exam.id,
        exam_name=exam.name,
        exam_type=exam.exam_type,
        start_date=exam.start_date,
        end_date=exam.end_date,
        student_id=r.student_id,
        student_name=f"{student.first_name} {student.last_name}" if student else "",
        student_no=student.student_id if student else "",
        roll_number=student.roll_number if student else None,
        class_name=class_name,
        section_name=section_name,
        published=bool(exam.is_published),
        result=_build_result_response(db, r, exam, school_id),
    )


@router.get("/my-results", response_model=list[MyExamResultItem])
def my_published_exam_results(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_ownstudent")),
):
    """All published exam results visible to the logged-in student (or parent's children)."""
    students = _resolve_my_students(db, current_user)
    items = []
    seen: set[tuple[int, int]] = set()
    for s in students:
        rows = (
            db.query(Result)
            .join(Exam)
            .filter(
                Exam.school_id == current_user.school_id,
                Exam.is_published.is_(True),
                Result.student_id == s.id,
            )
            .order_by(Exam.end_date.desc())
            .all()
        )
        for r in rows:
            if (r.exam_id, r.student_id) in seen:
                continue
            seen.add((r.exam_id, r.student_id))
            items.append(_my_item(db, r, current_user.school_id))
    return items


@router.get("/{exam_id}/my-result", response_model=MyExamResultItem)
def read_my_exam_result(
    exam_id: int,
    student_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_ownstudent")),
):
    """A single result card for the logged-in student (or the parent's child)."""
    exam = get_exam(db, exam_id)
    if not exam or exam.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Exam not found")

    students = _resolve_my_students(db, current_user)
    if not students:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No students linked to this account")
    if student_id:
        students = [st for st in students if st.id == student_id]
        if not students:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Student not found")
    student = students[0]

    if not exam.is_published:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Results are not published yet")

    result = db.query(Result).filter(Result.exam_id == exam.id, Result.student_id == student.id).first()
    if not result:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No result for this student yet")

    return _my_item(db, result, current_user.school_id)


@router.get("/", response_model=list[ExamResponse])
def list_exams(
    skip: int = 0,
    limit: int = 100,
    class_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_exam")),
):
    return get_exams(db, skip=skip, limit=limit, school_id=current_user.school_id, class_id=class_id)


@router.get("/{exam_id}", response_model=ExamResponse)
def read_exam(
    exam_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("view_exam"))
):
    exam = get_exam(db, exam_id)
    if not exam or exam.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Exam not found")
    return exam


@router.post("/", response_model=ExamResponse, status_code=status.HTTP_201_CREATED)
def create_new_exam(
    data: ExamCreate, db: Session = Depends(get_db), current_user: User = Depends(require_permission("create_exam"))
):
    school_class = get_school_class(db, data.class_id)
    if not school_class or school_class.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Class not found")

    academic_year = get_current_academic_year(db, school_id=current_user.school_id)
    if not academic_year:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No current academic year set")

    # Every paper must be one of THIS school's subjects - a foreign or made-up
    # id would otherwise blow up on the foreign key at commit time.
    subject_ids = [s.subject_id for s in data.subjects]
    if subject_ids:
        from app.models.subject import Subject

        known = {
            row[0]
            for row in db.query(Subject.id)
            .filter(Subject.school_id == current_user.school_id, Subject.id.in_(subject_ids))
            .all()
        }
        unknown = [sid for sid in subject_ids if sid not in known]
        if unknown:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Unknown subjects: {unknown}")

    return create_exam(db, data, school_id=current_user.school_id, academic_year_id=academic_year.id)


@router.patch("/{exam_id}", response_model=ExamResponse)
def update_existing_exam(
    exam_id: int,
    data: ExamUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_exam")),
):
    exam = get_exam(db, exam_id)
    if not exam or exam.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Exam not found")
    return update_exam(db, exam, data)


@router.delete("/{exam_id}", response_model=ExamResponse)
def delete_existing_exam(
    exam_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("delete_exam"))
):
    exam = get_exam(db, exam_id)
    if not exam or exam.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Exam not found")
    # Serialize while the session (and related rows) are still attached: the delete
    # below detaches/expunges the exam, so lazy loads in ExamResponse would explode.
    payload = ExamResponse.model_validate(exam)
    delete_exam(db, exam)
    return payload


@router.post("/{exam_id}/subjects/{exam_subject_id}/marks", response_model=list[ExamResultResponse])
def enter_exam_marks(
    exam_id: int,
    exam_subject_id: int,
    data: ExamSubjectMarksCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_examresult")),
):
    exam = get_exam(db, exam_id)
    if not exam or exam.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Exam not found")

    exam_subject = (
        db.query(ExamSubject).filter(ExamSubject.id == exam_subject_id, ExamSubject.exam_id == exam_id).first()
    )
    if not exam_subject:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Exam subject not found")

    return create_exam_results_bulk(db, exam_subject_id, data.marks)


@router.get("/{exam_id}/subjects/{exam_subject_id}/marks", response_model=list[ExamResultResponse])
def list_exam_marks(
    exam_id: int,
    exam_subject_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_exam")),
):
    exam = get_exam(db, exam_id)
    if not exam or exam.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Exam not found")
    return get_exam_results_by_subject(db, exam_subject_id)


@router.post("/{exam_id}/publish", response_model=ExamResponse)
def publish_exam_results(
    exam_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("publish_exam"))
):
    """Deprecated: Use the award-sheet workflow (verify -> calculate -> finalize) instead.

    This endpoint is blocked when award sheets exist for the exam to prevent
    inconsistent data. Use POST /exams/{id}/finalize after calculating results.
    """
    exam = get_exam(db, exam_id)
    if not exam or exam.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Exam not found")
    from app.models.award_sheet import AwardSheet

    has_sheets = db.query(AwardSheet).filter(AwardSheet.exam_id == exam_id).first()
    if has_sheets:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Award sheets exist for this exam. Use the award-sheet workflow: verify sheets -> calculate -> finalize instead of direct publish.",
        )
    from app.crud.result import calculate_and_save_results

    calculate_and_save_results(db, exam_id, school_id=current_user.school_id)
    return publish_exam(db, exam)


# ---------------------------------------------------------------------------
# Award-sheet driven workflow
# ---------------------------------------------------------------------------


@router.post("/{exam_id}/calculate", response_model=dict)
def calculate_exam_results(
    exam_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("manage_result"))
):
    exam = get_exam(db, exam_id)
    if not exam or exam.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Exam not found")
    if exam.is_published:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Exam results are already final; recalculate is not allowed"
        )
    from app.services.award_sheet import calculate_results_for_exam

    try:
        result = calculate_results_for_exam(db, exam, school_id=current_user.school_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    if result["calculated"] == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=result["incomplete_sections"],
        )
    return result


@router.post("/{exam_id}/finalize", response_model=ExamResponse)
def finalize_exam_results(
    exam_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("manage_result"))
):
    exam = get_exam(db, exam_id)
    if not exam or exam.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Exam not found")
    from app.models.result import Result

    has_results = db.query(Result).filter(Result.exam_id == exam_id).first()
    if not has_results:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Calculate results before finalizing")
    from app.services.award_sheet import finalize_exam_results

    finalize_exam_results(db, exam)
    return exam


@router.post("/{exam_id}/results/{student_id}/override", response_model=dict)
def override_student_pass(
    exam_id: int,
    student_id: int,
    data: OverrideCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("manage_result")),
):
    exam = get_exam(db, exam_id)
    if not exam or exam.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Exam not found")
    from app.services.award_sheet import override_student_result

    try:
        result = override_student_result(db, exam, student_id, current_user.id, data.reason, data.remarks)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return {
        "id": result.id,
        "pass_status": result.pass_status,
        "is_overridden": result.is_overridden,
        "override_reason": result.override_reason,
    }


@router.get("/{exam_id}/results", response_model=ExamResultSummary)
def read_exam_results(
    exam_id: int,
    pass_status: str | None = None,
    section_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_exam")),
):
    exam = get_exam(db, exam_id)
    if not exam or exam.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Exam not found")

    results = get_results_by_exam(db, exam_id, school_id=current_user.school_id)
    if pass_status:
        results = [r for r in results if r.pass_status == pass_status]
    if section_id:
        results = [r for r in results if r.section_id == section_id]
    result_responses = [_build_result_response(db, r, exam, current_user.school_id) for r in results]

    return ExamResultSummary(
        exam_id=exam.id,
        exam_name=exam.name,
        total_students=len(result_responses),
        published=exam.is_published,
        results=result_responses,
    )
