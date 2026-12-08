import uuid
from datetime import date
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.deps import forbid_student, get_current_user, require_permission
from app.crud.academic_year import get_academic_year, get_current_academic_year
from app.crud.homework import create_homework as crud_create_homework
from app.crud.homework import delete_homework as crud_delete_homework
from app.crud.homework import get_homework, get_homeworks
from app.crud.homework import update_homework as crud_update_homework
from app.crud.homework_attachment import create_attachment, delete_attachment, get_attachment
from app.crud.homework_submission import (
    create_submission,
    get_student_submission,
    get_submission,
    get_submissions,
    update_submission,
)
from app.models.academic_year import AcademicYear
from app.models.homework import Homework
from app.models.homework_attachment import HomeworkAttachment
from app.models.homework_submission import HomeworkSubmission
from app.models.parent import Parent
from app.models.school_class import SchoolClass
from app.models.section import Section
from app.models.student import Student
from app.models.subject import Subject
from app.models.teacher import Teacher
from app.models.user import User
from app.schemas.homework import (
    ChildHomeworkResponse,
    HomeworkAssignmentResponse,
    HomeworkCreate,
    HomeworkResponse,
    HomeworkStatsResponse,
    HomeworkUpdate,
)
from app.schemas.homework_attachment import HomeworkAttachmentResponse
from app.schemas.homework_submission import (
    HomeworkSubmissionCreate,
    HomeworkSubmissionResponse,
    HomeworkSubmissionUpdate,
)
from app.services.homework import (
    get_children_for_user,
    get_family_for_user,
    get_parent_for_user,
    get_student_for_user,
    get_teacher_assigned_combos,
    get_teacher_for_user,
    is_teacher_assigned,
    notify_homework,
    to_homework_response,
)

router = APIRouter(prefix="/homeworks", tags=["Homeworks"])

ALLOWED_EXTENSIONS = {
    ".pdf",
    ".doc",
    ".docx",
    ".xls",
    ".xlsx",
    ".ppt",
    ".pptx",
    ".txt",
    ".jpg",
    ".jpeg",
    ".png",
    ".gif",
    ".webp",
}


def _resolve_actor(db: Session, user: User) -> tuple[Teacher | None, Student | None, Parent | None]:
    teacher = get_teacher_for_user(db, user.id)
    if teacher:
        return teacher, None, None
    student = get_student_for_user(db, user.id)
    if student:
        return None, student, None
    parent = get_parent_for_user(db, user.id)
    if parent:
        return None, None, parent
    return None, None, None


def _is_school_admin(db: Session, user: User) -> bool:
    """Administrative accounts only.

    Students and parents also carry ``view_homework``, and teachers carry the
    full homework CRUD set, so permissions alone cannot tell an admin apart.
    Only users with no student/teacher/parent profile may act as school admin.
    The Principal is one of them: oversight reads every assignment school-wide
    (the homework writes stay behind create/update/delete/review_homework,
    which the Principal role does not hold).
    """
    if user.is_superuser:
        return True
    if user.has_role("Principal"):
        return True
    teacher, student, parent = _resolve_actor(db, user)
    if teacher or student or parent:
        return False
    return bool(
        user.all_permissions
        & {"create_homework", "update_homework", "delete_homework", "review_homework"}
    )


def _can_view(db: Session, homework: Homework, user: User) -> bool:
    if user.is_superuser:
        return True
    if user.school_id == homework.school_id and _is_school_admin(db, user):
        return True
    teacher, student, parent = _resolve_actor(db, user)
    # Any teacher of the school can read any of its homework - you cannot
    # edit what you are not allowed to open, and editing is school-wide.
    if teacher and teacher.school_id == homework.school_id:
        return True
    if student and homework.class_id == student.class_id and homework.section_id == student.section_id:
        return True
    if parent or get_family_for_user(db, user.id):
        return any(
            homework.class_id == s.class_id and homework.section_id == s.section_id
            for s in get_children_for_user(db, user.id)
        )
    return False


def _can_manage(db: Session, homework: Homework, user: User) -> bool:
    if user.is_superuser:
        return True
    if user.school_id == homework.school_id and _is_school_admin(db, user):
        return True
    teacher, _, _ = _resolve_actor(db, user)
    return bool(teacher and homework.teacher_id == teacher.id)


def _can_edit(db: Session, homework: Homework, user: User) -> bool:
    """Any teacher of this school may edit any of its homework.

    A class's work is often revised by whoever is covering the lesson, and a
    lesson plan publishes homework under the planner's name whether or not
    they are the one in the room. Restricting edits to the original author
    left colleagues unable to fix a due date or a typo in work their own
    students are doing.

    Scoped to the school - this widens teachers within a tenant, never across
    tenants. Deliberately NOT used for deletion or for grading submissions:
    those stay with the author/admin, because taking away another teacher's
    homework (or their marks) is destructive rather than corrective.
    """
    if user.is_superuser:
        return True
    if user.school_id == homework.school_id and _is_school_admin(db, user):
        return True
    teacher, _, _ = _resolve_actor(db, user)
    return bool(teacher and teacher.school_id == homework.school_id)


def _current_year(db: Session, user: User) -> AcademicYear:
    academic_year = get_current_academic_year(db, user.school_id)
    if not academic_year:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No current academic session set")
    return academic_year


def _validate_target(db: Session, user: User, data: HomeworkCreate) -> None:
    school_class = (
        db.query(SchoolClass).filter(SchoolClass.id == data.class_id, SchoolClass.school_id == user.school_id).first()
    )
    if not school_class:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Class not found")
    section = db.query(Section).filter(Section.id == data.section_id, Section.school_id == user.school_id).first()
    if not section or section.class_id != school_class.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Section does not belong to the selected class"
        )
    subject = db.query(Subject).filter(Subject.id == data.subject_id, Subject.school_id == user.school_id).first()
    if not subject:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Subject not found")
    if subject not in school_class.subjects:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Subject is not offered in the selected class"
        )


def _to_assignment_response(db: Session, class_id: int, section_id: int, subject_id: int) -> HomeworkAssignmentResponse:
    school_class = db.get(SchoolClass, class_id)
    section = db.get(Section, section_id)
    subject = db.get(Subject, subject_id)
    return HomeworkAssignmentResponse(
        class_id=class_id,
        section_id=section_id,
        subject_id=subject_id,
        class_name=school_class.name if school_class else None,
        section_name=section.name if section else None,
        subject_name=subject.name if subject else None,
    )


@router.get("/", response_model=list[HomeworkResponse])
def list_homeworks(
    class_id: int | None = Query(default=None),
    section_id: int | None = Query(default=None),
    subject_id: int | None = Query(default=None),
    academic_year_id: int | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    from_date: date | None = Query(default=None),
    to_date: date | None = Query(default=None),
    scope: str = Query(default="mine", description="'mine' (default) or 'all' - teachers may edit any homework in their school"),
    skip: int = 0,
    limit: int = 200,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_homework")),
):
    teacher, student, parent = _resolve_actor(db, current_user)
    if student is not None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Use /homeworks/my")
    if parent is not None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Use /homeworks/my-children")
    if scope not in ("mine", "all"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="scope must be 'mine' or 'all'")
    # Default stays "mine": the homework list a teacher opens is their own
    # work. `scope=all` widens to the whole school because any teacher may now
    # edit any homework of that school and needs a way to reach it. Admins
    # (no teacher profile) already see everything, so scope is a no-op for them.
    teacher_id = teacher.id if (teacher and scope == "mine") else None
    academic_year_id = academic_year_id or _current_year(db, current_user).id
    homeworks = get_homeworks(
        db,
        school_id=current_user.school_id,
        teacher_id=teacher_id,
        class_id=class_id,
        section_id=section_id,
        subject_id=subject_id,
        academic_year_id=academic_year_id,
        status=status_filter,
        from_date=from_date,
        to_date=to_date,
        skip=skip,
        limit=limit,
    )
    return [to_homework_response(db, hw) for hw in homeworks]


@router.get("/stats", response_model=HomeworkStatsResponse)
def homework_stats(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_homework")),
):
    # School-wide counters: staff only. Students read their own work via /my.
    forbid_student(current_user)
    teacher, _, _ = _resolve_actor(db, current_user)
    academic_year = get_current_academic_year(db, current_user.school_id)
    query = db.query(Homework)
    if current_user.school_id:
        query = query.filter(Homework.school_id == current_user.school_id)
    if academic_year:
        query = query.filter(Homework.academic_year_id == academic_year.id)
    if teacher is not None:
        query = query.filter(Homework.teacher_id == teacher.id)
    homeworks = query.all()
    hw_ids = [h.id for h in homeworks]
    submissions = (
        db.query(HomeworkSubmission).filter(HomeworkSubmission.homework_id.in_(hw_ids)).all() if hw_ids else []
    )
    today = date.today()
    return HomeworkStatsResponse(
        total=len(homeworks),
        today=sum(1 for h in homeworks if h.assigned_date == today),
        pending_review=sum(1 for s in submissions if s.status in ("submitted", "late")),
        late_submissions=sum(1 for s in submissions if s.status == "late"),
        completed=sum(1 for s in submissions if s.status == "checked"),
    )


@router.get("/assigned", response_model=list[HomeworkAssignmentResponse])
def teacher_assigned(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_homework")),
):
    teacher, _, _ = _resolve_actor(db, current_user)
    if teacher:
        combos = get_teacher_assigned_combos(db, teacher.id)
        return [_to_assignment_response(db, c, s, su) for c, s, su in combos]
    if _is_school_admin(db, current_user):
        classes = db.query(SchoolClass).filter(SchoolClass.school_id == current_user.school_id).all()
        sections = db.query(Section).filter(Section.school_id == current_user.school_id).all()
        subjects = db.query(Subject).filter(Subject.school_id == current_user.school_id).all()
        result: list[HomeworkAssignmentResponse] = []
        for cls in classes:
            for sec in sections:
                if sec.class_id != cls.id:
                    continue
                for subj in subjects:
                    result.append(
                        HomeworkAssignmentResponse(
                            class_id=cls.id,
                            section_id=sec.id,
                            subject_id=subj.id,
                            class_name=cls.name,
                            section_name=sec.name,
                            subject_name=subj.name,
                        )
                    )
        return result
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN, detail="Only teachers or admins can view assigned subjects"
    )


@router.get("/my", response_model=list[HomeworkResponse])
def my_homeworks(
    from_date: date | None = Query(default=None),
    to_date: date | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_homework")),
):
    _, student, _ = _resolve_actor(db, current_user)
    if not student:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only students can view their homework")
    academic_year = get_current_academic_year(db, student.school_id)
    if not academic_year:
        return []
    homeworks = get_homeworks(
        db,
        school_id=student.school_id,
        class_id=student.class_id,
        section_id=student.section_id,
        academic_year_id=academic_year.id,
        from_date=from_date,
        to_date=to_date,
    )
    return [to_homework_response(db, hw, student=student) for hw in homeworks]


@router.get("/todo", response_model=list[HomeworkResponse])
def student_todo_list(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_homework")),
):
    """One list, every subject, nearest deadline first.

    This is the To-Do list the student portal opens on. It deliberately does
    NOT filter by subject: the point is that a student should not have to
    remember which teacher set what - the lesson plan already published the
    work against the right subject, so it simply arrives here.

    Scoped exactly like /my (own class, own section, current year), and cut
    at today because homework published by a lesson covered tomorrow has no
    business being on today's list.
    """
    _, student, _ = _resolve_actor(db, current_user)
    if not student:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only students have a To-Do list")
    academic_year = get_current_academic_year(db, student.school_id)
    if not academic_year:
        return []
    homeworks = get_homeworks(
        db,
        school_id=student.school_id,
        class_id=student.class_id,
        section_id=student.section_id,
        academic_year_id=academic_year.id,
        limit=500,
    )
    # Cut on ASSIGNED date, not due date: work published by a lesson covered
    # tomorrow is not today's business, while everything already published is
    # - even though it is due next week. get_homeworks' to_date filters
    # due_date, which would hide exactly the fresh homework this list is for.
    today = date.today()
    homeworks = [hw for hw in homeworks if hw.assigned_date <= today]
    # get_homeworks orders by due_date DESC - right for a teacher's archive,
    # backwards for a To-Do list, where the thing due tomorrow must be on top.
    homeworks.sort(key=lambda hw: (hw.due_date, hw.id))
    return [to_homework_response(db, hw, student=student) for hw in homeworks]


@router.get("/my-children", response_model=list[ChildHomeworkResponse])
def my_children_homeworks(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_homework")),
):
    from app.services.homework import get_family_for_user, get_parent_for_user

    # Parents and family logins only - a student's own work is /homeworks/my.
    if not (get_parent_for_user(db, current_user.id) or get_family_for_user(db, current_user.id)):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only parents can view children homework")

    children = get_children_for_user(db, current_user.id)
    if not children:
        # A family with no children linked yet simply sees no homework (the
        # 403 above already turned students and staff away).
        return []
    academic_year = get_current_academic_year(db, current_user.school_id or children[0].school_id)
    if not academic_year:
        return []
    responses: list[ChildHomeworkResponse] = []
    for child in children:
        if child.enrollment_status != "active":
            continue
        homeworks = get_homeworks(
            db,
            school_id=child.school_id,
            class_id=child.class_id,
            section_id=child.section_id,
            academic_year_id=academic_year.id,
        )
        responses.append(
            ChildHomeworkResponse(
                student_id=child.id,
                student_name=f"{child.first_name} {child.last_name}",
                student_no=child.student_id,
                class_name=child.school_class.name if child.school_class else None,
                section_name=child.section.name if child.section else None,
                items=[to_homework_response(db, hw) for hw in homeworks],
            )
        )
    return responses


@router.get("/calendar", response_model=list[HomeworkResponse])
def homework_calendar(
    month: str = Query(default=None, description="YYYY-MM"),
    student_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_homework")),
):
    if month:
        try:
            year, month_num = (int(p) for p in month.split("-"))
            from_date = date(year, month_num, 1)
            next_month = date(year + 1, 1, 1) if month_num == 12 else date(year, month_num + 1, 1)
            to_date = next_month
        except ValueError:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid month format, use YYYY-MM")
    else:
        today = date.today()
        from_date = date(today.year, today.month, 1)
        to_date = None

    teacher, student, parent = _resolve_actor(db, current_user)
    if teacher is not None:
        academic_year = get_current_academic_year(db, teacher.school_id)
        homeworks = get_homeworks(
            db,
            school_id=teacher.school_id,
            teacher_id=teacher.id,
            academic_year_id=academic_year.id if academic_year else None,
            from_date=from_date,
            to_date=to_date,
        )
        return [to_homework_response(db, hw) for hw in homeworks]

    if student is not None:
        academic_year = get_current_academic_year(db, student.school_id)
        homeworks = get_homeworks(
            db,
            school_id=student.school_id,
            class_id=student.class_id,
            section_id=student.section_id,
            academic_year_id=academic_year.id if academic_year else None,
            from_date=from_date,
            to_date=to_date,
        )
        return [to_homework_response(db, hw, student=student) for hw in homeworks]

    if parent is not None:
        children = get_children_for_user(db, current_user.id)
        target_student = None
        if student_id:
            target_student = next((s for s in children if s.id == student_id), None)
            if not target_student:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Student not found")
        results: list[HomeworkResponse] = []
        for child in children:
            if target_student and child.id != target_student.id:
                continue
            if child.enrollment_status != "active":
                continue
            academic_year = get_current_academic_year(db, child.school_id)
            homeworks = get_homeworks(
                db,
                school_id=child.school_id,
                class_id=child.class_id,
                section_id=child.section_id,
                academic_year_id=academic_year.id if academic_year else None,
                from_date=from_date,
                to_date=to_date,
            )
            results.extend(homeworks)
        return [to_homework_response(db, hw) for hw in results]

    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")


@router.get("/{homework_id}", response_model=HomeworkResponse)
def read_homework(
    homework_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_homework")),
):
    homework = get_homework(db, homework_id)
    if not homework or homework.school_id != current_user.school_id or not _can_view(db, homework, current_user):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Homework not found")
    _, student, _ = _resolve_actor(db, current_user)
    return to_homework_response(db, homework, student=student)


@router.post("/", response_model=HomeworkResponse, status_code=status.HTTP_201_CREATED)
def create_new_homework(
    data: HomeworkCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_homework")),
):
    teacher, student, parent = _resolve_actor(db, current_user)
    if student is not None or parent is not None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not allowed to create homework")
    if teacher is not None:
        teacher_id = teacher.id
        if data.teacher_id and data.teacher_id != teacher.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="Teachers can only create homework for themselves"
            )
        if not is_teacher_assigned(db, teacher.id, data.class_id, data.section_id, data.subject_id):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You can only create homework for classes and subjects assigned to you",
            )
    else:
        if not data.teacher_id:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="teacher_id is required")
        teacher = (
            db.query(Teacher).filter(Teacher.id == data.teacher_id, Teacher.school_id == current_user.school_id).first()
        )
        if not teacher:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Teacher not found")
        teacher_id = teacher.id

    _validate_target(db, current_user, data)
    if data.academic_year_id:
        academic_year = get_academic_year(db, data.academic_year_id)
        if not academic_year or academic_year.school_id != current_user.school_id:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Academic session not found")
    else:
        academic_year = _current_year(db, current_user)

    homework = crud_create_homework(
        db,
        data,
        school_id=current_user.school_id,
        academic_year_id=academic_year.id,
        teacher_id=teacher_id,
    )
    notify_homework(db, homework)
    return to_homework_response(db, homework)


@router.patch("/{homework_id}", response_model=HomeworkResponse)
def update_existing_homework(
    homework_id: int,
    data: HomeworkUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_homework")),
):
    homework = get_homework(db, homework_id)
    if not homework or homework.school_id != current_user.school_id or not _can_edit(db, homework, current_user):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Homework not found")
    teacher, _, _ = _resolve_actor(db, current_user)
    target_changed = data.class_id is not None or data.section_id is not None or data.subject_id is not None
    if teacher is not None and target_changed:
        final_target = (
            data.class_id if data.class_id is not None else homework.class_id,
            data.section_id if data.section_id is not None else homework.section_id,
            data.subject_id if data.subject_id is not None else homework.subject_id,
        )
        if not is_teacher_assigned(db, teacher.id, *final_target):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You can only edit homework for classes and subjects assigned to you",
            )
    if data.teacher_id is not None and data.teacher_id != homework.teacher_id and not current_user.is_superuser:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="You cannot reassign homework to another teacher"
        )
    if target_changed:
        _validate_target(
            db,
            current_user,
            HomeworkCreate.model_construct(
                class_id=data.class_id if data.class_id is not None else homework.class_id,
                section_id=data.section_id if data.section_id is not None else homework.section_id,
                subject_id=data.subject_id if data.subject_id is not None else homework.subject_id,
                title=homework.title,
                due_date=data.due_date if data.due_date is not None else homework.due_date,
            ),
        )
    homework = crud_update_homework(db, homework, data)
    return to_homework_response(db, homework)


@router.delete("/{homework_id}", response_model=HomeworkResponse)
def delete_existing_homework(
    homework_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("delete_homework")),
):
    homework = get_homework(db, homework_id)
    if not homework or homework.school_id != current_user.school_id or not _can_manage(db, homework, current_user):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Homework not found")
    response = to_homework_response(db, homework)
    crud_delete_homework(db, homework)
    return response


@router.post(
    "/{homework_id}/attachments", response_model=HomeworkAttachmentResponse, status_code=status.HTTP_201_CREATED
)
def upload_homework_attachment(
    homework_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_homework")),
):
    homework = get_homework(db, homework_id)
    if not homework or homework.school_id != current_user.school_id or not _can_edit(db, homework, current_user):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Homework not found")
    ext = Path(file.filename).suffix.lower() if file.filename else ""
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid file type. Allowed: {', '.join(sorted(ALLOWED_EXTENSIONS))}",
        )
    upload_dir = Path(settings.UPLOAD_DIR) / "homework" / str(homework.id)
    upload_dir.mkdir(parents=True, exist_ok=True)
    filename = f"{uuid.uuid4().hex}{ext}"
    filepath = upload_dir / filename
    filepath.write_bytes(file.file.read())
    file_type = file.content_type or None
    return create_attachment(
        db,
        homework_id=homework.id,
        file_name=file.filename or filename,
        file_path=f"/uploads/homework/{homework.id}/{filename}",
        file_type=file_type,
    )


@router.delete("/attachments/{attachment_id}", response_model=HomeworkAttachmentResponse)
def delete_homework_attachment(
    attachment_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_homework")),
):
    attachment = get_attachment(db, attachment_id)
    if not attachment:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Attachment not found")
    homework = get_homework(db, attachment.homework_id)
    if not homework or homework.school_id != current_user.school_id or not _can_edit(db, homework, current_user):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Homework not found")
    file_path = Path(settings.UPLOAD_DIR) / attachment.file_path.removeprefix("/uploads/")
    if file_path.exists():
        file_path.unlink()
    delete_attachment(db, attachment)
    return attachment


@router.get("/{homework_id}/submissions", response_model=list[HomeworkSubmissionResponse])
def list_homework_submissions(
    homework_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("review_homework")),
):
    homework = get_homework(db, homework_id)
    if not homework or homework.school_id != current_user.school_id or not _can_manage(db, homework, current_user):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Homework not found")
    submissions = get_submissions(db, homework_id)
    result: list[HomeworkSubmissionResponse] = []
    for s in submissions:
        resp = HomeworkSubmissionResponse.model_validate(s)
        resp.student_name = f"{s.student.first_name} {s.student.last_name}" if s.student else None
        result.append(resp)
    return result


@router.get("/{homework_id}/my-submission", response_model=HomeworkSubmissionResponse | None)
def my_homework_submission(
    homework_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_homework")),
):
    _, student, _ = _resolve_actor(db, current_user)
    if not student:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only students have submissions")
    homework = get_homework(db, homework_id)
    if not homework or not _can_view(db, homework, current_user):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Homework not found")
    submission = get_student_submission(db, homework_id, student.id)
    if not submission:
        return None
    return HomeworkSubmissionResponse.model_validate(submission)


@router.post("/{homework_id}/submit", response_model=HomeworkSubmissionResponse, status_code=status.HTTP_201_CREATED)
def submit_homework(
    homework_id: int,
    file: UploadFile | None = File(default=None),
    remarks: str | None = Form(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("submit_homework")),
):
    _, student, _ = _resolve_actor(db, current_user)
    if not student:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only students can submit homework")
    homework = get_homework(db, homework_id)
    if not homework or not _can_view(db, homework, current_user):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Homework not found")
    if get_student_submission(db, homework_id, student.id):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Already submitted")
    attachment_path: str | None = None
    if file is not None and file.filename:
        ext = Path(file.filename).suffix.lower()
        if ext not in ALLOWED_EXTENSIONS:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid file type. Allowed: {', '.join(sorted(ALLOWED_EXTENSIONS))}",
            )
        upload_dir = Path(settings.UPLOAD_DIR) / "submissions" / str(homework_id)
        upload_dir.mkdir(parents=True, exist_ok=True)
        filename = f"{student.id}_{uuid.uuid4().hex[:8]}{ext}"
        (upload_dir / filename).write_bytes(file.file.read())
        attachment_path = f"/uploads/submissions/{homework_id}/{filename}"
    submission = create_submission(
        db,
        homework,
        student_id=student.id,
        data=HomeworkSubmissionCreate(remarks=remarks),
        attachment=attachment_path,
    )
    response = HomeworkSubmissionResponse.model_validate(submission)
    response.student_name = f"{student.first_name} {student.last_name}"
    return response


@router.patch("/submissions/{submission_id}", response_model=HomeworkSubmissionResponse)
def review_homework_submission(
    submission_id: int,
    data: HomeworkSubmissionUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("review_homework")),
):
    submission = get_submission(db, submission_id)
    if not submission:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Submission not found")
    homework = get_homework(db, submission.homework_id)
    if not homework or homework.school_id != current_user.school_id or not _can_manage(db, homework, current_user):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Homework not found")
    submission = update_submission(db, submission, data)
    response = HomeworkSubmissionResponse.model_validate(submission)
    response.student_name = (
        f"{submission.student.first_name} {submission.student.last_name}" if submission.student else None
    )
    return response
