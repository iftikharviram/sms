from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import Response
from sqlalchemy.orm import Session, joinedload

from app.core.database import get_db
from app.core.deps import require_permission
from app.models.award_sheet import AwardSheet
from app.models.exam import Exam, ExamSubject
from app.models.teacher import Teacher
from app.models.user import User
from app.schemas.award_sheet import (
    AwardSheetDetail,
    AwardSheetMarkEntry,
    AwardSheetResponse,
    BulkVerifyResult,
    GenerateResult,
    ImportPreview,
)
from app.services import award_sheet as svc

router = APIRouter(prefix="/award-sheets", tags=["Award Sheets"])

_BASE_OPTIONS = (
    joinedload(AwardSheet.exam_subject).joinedload(ExamSubject.subject),
    joinedload(AwardSheet.exam),
    joinedload(AwardSheet.school_class),
    joinedload(AwardSheet.section),
    joinedload(AwardSheet.teacher),
    joinedload(AwardSheet.marks),
    joinedload(AwardSheet.submitted_by_user),
    joinedload(AwardSheet.verified_by_user),
)


def _teacher_id_for(db: Session, user: User) -> int | None:
    teacher = db.query(Teacher).filter(Teacher.user_id == user.id).first()
    return teacher.id if teacher else None


def _oversees_all_sheets(user: User) -> bool:
    """Admin and the Examination Controller work with EVERY section's sheet.

    Teachers stay locked to their own sheets; the two oversight roles read,
    correct-decision and verify across the whole exam.
    """
    return bool(user.is_superuser or user.has_role("Admin", "Examiner"))


def _get_sheet(db: Session, sheet_id: int, user: User) -> AwardSheet:
    sheet = db.query(AwardSheet).options(*_BASE_OPTIONS).filter(AwardSheet.id == sheet_id).first()
    if not sheet or sheet.school_id != user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Award sheet not found")
    return sheet


def _authorize_teacher(db: Session, sheet: AwardSheet, user: User) -> None:
    if _oversees_all_sheets(user):
        return
    tid = _teacher_id_for(db, user)
    if tid is None or sheet.teacher_id != tid:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not your award sheet")


def _require_admin(user: User) -> None:
    """Ensure the user oversees award sheets (superuser, Admin or Examiner)."""
    if _oversees_all_sheets(user):
        return
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Only the school admin or the examination controller can perform this action",
    )


def _to_response(sheet: AwardSheet, students: list | None = None) -> dict:
    subject = sheet.exam_subject
    data = AwardSheetResponse.model_validate(sheet).model_dump()
    data["subject_total_marks"] = subject.total_marks if subject else 0
    data["subject_pass_marks"] = subject.pass_marks if subject else 0
    data["subject_name"] = subject.subject.name if subject and subject.subject else None
    data["class_name"] = sheet.school_class.name if sheet.school_class else None
    data["section_name"] = sheet.section.name if sheet.section else None
    data["teacher_name"] = f"{sheet.teacher.first_name} {sheet.teacher.last_name}" if sheet.teacher else None
    data["marks_count"] = len(sheet.marks)
    data["students_count"] = len(students) if students is not None else 0
    data["submitted_name"] = (
        f"{sheet.submitted_by_user.first_name} {sheet.submitted_by_user.last_name}" if sheet.submitted_by_user else None
    )
    data["verified_name"] = (
        f"{sheet.verified_by_user.first_name} {sheet.verified_by_user.last_name}" if sheet.verified_by_user else None
    )
    if students is not None:
        entered = {d.student_id: d for d in sheet.marks}
        data["students"] = [
            {
                "id": st.id,
                "student_no": st.student_id,
                "roll_number": st.roll_number,
                "name": f"{st.first_name} {st.last_name}",
                "marks_obtained": entered[st.id].marks_obtained if st.id in entered else None,
                "remarks": entered[st.id].remarks if st.id in entered else None,
            }
            for st in students
        ]
    return data


@router.get("/", response_model=list[AwardSheetResponse])
def list_award_sheets(
    exam_id: int | None = None,
    teacher_id: int | None = None,
    section_id: int | None = None,
    status_filter: str | None = Query(default=None, alias="status"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_awardsheet")),
):
    query = db.query(AwardSheet).options(*_BASE_OPTIONS).filter(AwardSheet.school_id == current_user.school_id)
    if exam_id:
        query = query.filter(AwardSheet.exam_id == exam_id)
    is_admin = _oversees_all_sheets(current_user)
    if is_admin:
        if teacher_id:
            query = query.filter(AwardSheet.teacher_id == teacher_id)
    else:
        # Teachers only ever list their own sheets - never the school's.
        tid = _teacher_id_for(db, current_user)
        if tid is None:
            return []
        query = query.filter(AwardSheet.teacher_id == tid)
    if section_id:
        query = query.filter(AwardSheet.section_id == section_id)
    if status_filter:
        query = query.filter(AwardSheet.status == status_filter)
    sheets = query.order_by(AwardSheet.section_id, AwardSheet.exam_subject_id).all()
    response = []
    for s in sheets:
        item = _to_response(s)
        item["students_count"] = len(svc.get_section_students(db, s.section_id))
        response.append(item)
    return response


@router.post("/generate", response_model=GenerateResult)
def generate_sheets_for_exam(
    exam_id: int = Query(...),
    teacher_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("review_awardsheet")),
):
    exam = db.get(Exam, exam_id)
    if not exam or exam.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Exam not found")
    if not exam.subjects:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Exam has no subjects configured")
    if teacher_id is None and not _oversees_all_sheets(current_user):
        tid = _teacher_id_for(db, current_user)
        if tid:
            teacher_id = tid
    created, skipped = svc.generate_award_sheets(db, exam, teacher_id=teacher_id)
    return {"created": created, "skipped": skipped}


@router.get("/{sheet_id}", response_model=AwardSheetDetail)
def read_award_sheet(
    sheet_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_awardsheet")),
):
    sheet = _get_sheet(db, sheet_id, current_user)
    _authorize_teacher(db, sheet, current_user)
    students = svc.get_section_students(db, sheet.section_id)
    return _to_response(sheet, students)


@router.post("/{sheet_id}/marks", response_model=AwardSheetDetail)
def save_sheet_marks(
    sheet_id: int,
    marks: list[AwardSheetMarkEntry],
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_awardsheet")),
):
    sheet = _get_sheet(db, sheet_id, current_user)
    _authorize_teacher(db, sheet, current_user)
    try:
        after = svc.save_sheet_marks(db, sheet, [m.model_dump() for m in marks])
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return _to_response(after, svc.get_section_students(db, sheet.section_id))


@router.post("/{sheet_id}/submit", response_model=AwardSheetDetail)
def submit_sheet(
    sheet_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_awardsheet")),
):
    sheet = _get_sheet(db, sheet_id, current_user)
    _authorize_teacher(db, sheet, current_user)
    if sheet.status not in ("draft", "correcting"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Only draft sheets can be submitted")
    try:
        after = svc.submit_award_sheet(db, sheet, current_user.id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return _to_response(after, svc.get_section_students(db, sheet.section_id))


@router.post("/{sheet_id}/correction-request", response_model=AwardSheetDetail)
def request_correction(
    sheet_id: int,
    reason: str = Query(..., min_length=3),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_awardsheet")),
):
    sheet = _get_sheet(db, sheet_id, current_user)
    _authorize_teacher(db, sheet, current_user)
    if sheet.status != "submitted":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Only submitted sheets can request corrections"
        )
    return _to_response(
        svc.request_sheet_correction(db, sheet, current_user.id, reason), svc.get_section_students(db, sheet.section_id)
    )


@router.post("/{sheet_id}/correction-decision", response_model=AwardSheetDetail)
def decide_correction(
    sheet_id: int,
    accept: bool = Query(False),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("review_awardsheet")),
):
    _require_admin(current_user)
    sheet = _get_sheet(db, sheet_id, current_user)
    try:
        after = svc.decide_sheet_correction(db, sheet, accept)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return _to_response(after, svc.get_section_students(db, sheet.section_id))


@router.post("/{sheet_id}/verify", response_model=AwardSheetDetail)
def verify_sheet(
    sheet_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("review_awardsheet")),
):
    _require_admin(current_user)
    sheet = _get_sheet(db, sheet_id, current_user)
    try:
        after = svc.verify_award_sheet(db, sheet, current_user.id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return _to_response(after, svc.get_section_students(db, sheet.section_id))


@router.post("/bulk-verify", response_model=BulkVerifyResult)
def bulk_verify_sheets(
    exam_id: int = Query(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("review_awardsheet")),
):
    """Verify all submitted sheets for an exam at once (excludes sheets with pending corrections)."""
    _require_admin(current_user)
    exam = db.get(Exam, exam_id)
    if not exam or exam.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Exam not found")
    result = svc.bulk_verify_award_sheets(db, exam, current_user.id, current_user.school_id)
    return result


@router.get("/{sheet_id}/template")
def download_template(
    sheet_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_awardsheet")),
):
    sheet = _get_sheet(db, sheet_id, current_user)
    _authorize_teacher(db, sheet, current_user)
    students = svc.get_section_students(db, sheet.section_id)
    content = svc.build_excel_template(sheet, students)
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="award-sheet-{sheet.id}.xlsx"'},
    )


@router.post("/{sheet_id}/import-preview", response_model=ImportPreview)
async def preview_import(
    sheet_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_awardsheet")),
):
    sheet = _get_sheet(db, sheet_id, current_user)
    _authorize_teacher(db, sheet, current_user)
    if sheet.status not in ("draft", "correcting"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Only draft sheets can import marks")
    content = await file.read()
    try:
        parsed = svc.parse_excel_marks(content, sheet, svc.get_section_students(db, sheet.section_id))
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return parsed


@router.post("/{sheet_id}/import-confirm", response_model=AwardSheetDetail)
def confirm_import(
    sheet_id: int,
    marks: list[AwardSheetMarkEntry],
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_awardsheet")),
):
    sheet = _get_sheet(db, sheet_id, current_user)
    _authorize_teacher(db, sheet, current_user)
    if sheet.status not in ("draft", "correcting"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Only draft sheets accept an import")
    try:
        after = svc.save_sheet_marks(db, sheet, [m.model_dump() for m in marks])
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    after.is_excel = True
    db.commit()
    return _to_response(after, svc.get_section_students(db, sheet.section_id))
