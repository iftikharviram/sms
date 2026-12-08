from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, require_permission
from app.crud.teacher import (
    create_teacher,
    delete_teacher,
    get_teacher,
    get_teacher_by_employee_id,
    get_teachers,
    update_teacher,
)
from app.crud.teacher_document import (
    create_teacher_document,
    delete_teacher_document,
    get_teacher_document,
    get_teacher_documents,
    update_teacher_document,
)
from app.crud.teacher_qualification import (
    create_teacher_qualification,
    delete_teacher_qualification,
    get_teacher_qualification,
    get_teacher_qualifications,
    update_teacher_qualification,
)
from app.models.user import User
from app.schemas.teacher import (
    TeacherCreate,
    TeacherMyClassesResponse,
    TeacherResponse,
    TeacherSectionClass,
    TeacherSectionSubject,
    TeacherUpdate,
)
from app.schemas.teacher_document import TeacherDocumentCreate, TeacherDocumentResponse, TeacherDocumentUpdate
from app.schemas.teacher_qualification import (
    TeacherQualificationCreate,
    TeacherQualificationResponse,
    TeacherQualificationUpdate,
)

router = APIRouter(prefix="/teachers", tags=["Teachers"])


def _is_admin(user: User) -> bool:
    return bool(user.is_superuser or user.has_role("Admin"))


def _mask_salary(rows: list[TeacherResponse], current_user: User) -> list[TeacherResponse]:
    """A teacher may read the staff directory (names, subjects) but never a
    colleague's pay - base salary is blanked for everyone but admins and the
    teacher themselves. Their own slips live in /employee/salaries anyway."""
    if _is_admin(current_user):
        return rows
    own_id = getattr(current_user, "id", None)
    for row in rows:
        if row.user_id != own_id:
            row.base_salary = 0.0
    return rows


@router.get("/", response_model=list[TeacherResponse])
def list_teachers(
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_teacher")),
):
    rows = get_teachers(db, skip=skip, limit=limit, school_id=current_user.school_id)
    return _mask_salary([TeacherResponse.model_validate(t) for t in rows], current_user)


def _own_teacher(db: Session, current_user: User):
    """The teacher row behind this login (404 when the login has no profile)."""
    from app.models.teacher import Teacher

    teacher = db.query(Teacher).filter(Teacher.user_id == current_user.id).first()
    if not teacher or teacher.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No teacher profile linked to this login")
    return teacher


@router.get("/me", response_model=TeacherResponse)
def read_my_teacher_profile(
    db: Session = Depends(get_db), current_user: User = Depends(require_permission("view_teacher"))
):
    """The logged-in teacher's own employment record (profile page, timetable)."""
    return _own_teacher(db, current_user)


@router.get("/my-classes", response_model=TeacherMyClassesResponse)
def read_my_classes(db: Session = Depends(get_db), current_user: User = Depends(require_permission("view_teacher"))):
    """Classes/sections/subjects actually assigned to this login, with strength."""
    from sqlalchemy import func

    from app.models.section import Section
    from app.models.student import Student
    from app.models.teacher_subject_assignment import TeacherSubjectAssignment

    teacher = _own_teacher(db, current_user)
    assignments = db.query(TeacherSubjectAssignment).filter(TeacherSubjectAssignment.teacher_id == teacher.id).all()

    # section_id -> {"class": (id, name), "section": name, "subjects": {subject_id: (name, ppw)}}
    sections: dict[int, dict] = {}
    for row in assignments:
        if row.section_id is not None:
            rows = db.query(Section).filter(Section.id == row.section_id).all()
        elif row.class_id is not None:
            rows = db.query(Section).filter(Section.class_id == row.class_id).all()
        else:
            rows = []
        subject = row.subject
        for section in rows:
            entry = sections.setdefault(
                section.id,
                {
                    "class_id": section.class_id,
                    "class_name": section.school_class.name if section.school_class else "",
                    "section_name": section.name,
                    "subjects": {},
                },
            )
            if subject is not None:
                existing = entry["subjects"].get(subject.id)
                ppw = row.periods_per_week
                if existing is None or (existing[1] is None and ppw is not None):
                    entry["subjects"][subject.id] = (subject.name, ppw)

    counts: dict[int, int] = {}
    if sections:
        for section_id, total in (
            db.query(Student.section_id, func.count(Student.id))
            .filter(Student.section_id.in_(list(sections)), Student.enrollment_status == "active")
            .group_by(Student.section_id)
            .all()
        ):
            counts[section_id] = total

    payload_sections = [
        TeacherSectionClass(
            class_id=data["class_id"],
            class_name=data["class_name"],
            section_id=section_id,
            section_name=data["section_name"],
            student_count=counts.get(section_id, 0),
            subjects=[
                TeacherSectionSubject(subject_id=sid, subject_name=name, periods_per_week=ppw)
                for sid, (name, ppw) in sorted(data["subjects"].items())
            ],
        )
        for section_id, data in sorted(
            sections.items(), key=lambda item: (item[1]["class_name"], item[1]["section_name"])
        )
    ]
    return TeacherMyClassesResponse(
        teacher_id=teacher.id,
        employee_id=teacher.employee_id,
        full_name=f"{teacher.first_name} {teacher.last_name}",
        total_sections=len(payload_sections),
        total_students=sum(s.student_count for s in payload_sections),
        sections=payload_sections,
    )


@router.get("/{teacher_id}", response_model=TeacherResponse)
def read_teacher(
    teacher_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("view_teacher"))
):
    teacher = get_teacher(db, teacher_id)
    if not teacher or teacher.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Teacher not found")
    # Same rule as the list: a non-admin never sees a colleague's pay.
    return _mask_salary([TeacherResponse.model_validate(teacher)], current_user)[0]


@router.post("/", response_model=TeacherResponse, status_code=status.HTTP_201_CREATED)
def create_new_teacher(
    data: TeacherCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_teacher")),
):
    if get_teacher_by_employee_id(db, data.employee_id, school_id=current_user.school_id):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Employee ID already exists")
    if data.user_id is not None:
        linked_user = db.query(User).filter(User.id == data.user_id).first()
        if not linked_user:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Linked user does not exist")
        if linked_user.school_id != current_user.school_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="Linked user belongs to a different school"
            )
        if db.query(Teacher).filter(Teacher.user_id == data.user_id).first():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="User is already linked to another teacher"
            )
        _ensure_teacher_role_and_permissions(db, linked_user)
    return create_teacher(db, data, school_id=current_user.school_id)


TEACHER_PERMISSIONS = {
    "dashboard": "view_dashboard",
    "reports": "view_report",
    "view_student": "view_student",
    "view_attendance": "view_attendance",
    "create_attendance": "create_attendance",
    "view_leave_application": "view_leave_application",
    "create_leave_application": "create_leave_application",
    "view_homework": "view_homework",
    "create_homework": "create_homework",
}


def _ensure_teacher_role_and_permissions(db: Session, user: User) -> None:
    from app.models.permission import Permission
    from app.models.role import Role

    role = db.query(Role).filter(Role.name == "Teacher").first()
    if not role:
        role = Role(name="Teacher", description="Default classroom teacher role")
        db.add(role)
        db.flush()
    for codename in TEACHER_PERMISSIONS.values():
        existing = db.query(Permission).filter(Permission.codename == codename).first()
        if existing is None:
            existing = Permission(name=codename.replace("_", " ").title(), codename=codename)
            db.add(existing)
            db.flush()
        if existing not in role.permissions:
            role.permissions.append(existing)
    if user.role_id != role.id:
        user.role_id = role.id
    db.commit()


@router.patch("/{teacher_id}", response_model=TeacherResponse)
def update_existing_teacher(
    teacher_id: int,
    data: TeacherUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_teacher")),
):
    teacher = get_teacher(db, teacher_id)
    if not teacher or teacher.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Teacher not found")
    return update_teacher(db, teacher, data)


@router.delete("/{teacher_id}", response_model=TeacherResponse)
def delete_existing_teacher(
    teacher_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("delete_teacher"))
):
    teacher = get_teacher(db, teacher_id)
    if not teacher or teacher.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Teacher not found")
    from app.models.homework import Homework
    from app.models.teacher_attendance import TeacherAttendance
    from app.models.timetable_entry import TimetableEntry

    history = {
        "timetable entries": db.query(TimetableEntry.id).filter(TimetableEntry.teacher_id == teacher_id).first(),
        "homework": db.query(Homework.id).filter(Homework.teacher_id == teacher_id).first(),
        "attendance": db.query(TeacherAttendance.id).filter(TeacherAttendance.teacher_id == teacher_id).first(),
    }
    attached = [k for k, found in history.items() if found]
    if attached:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot delete: teacher has {', '.join(attached)}. Mark the teacher inactive instead.",
        )
    delete_teacher(db, teacher)
    return teacher


@router.get("/{teacher_id}/qualifications", response_model=list[TeacherQualificationResponse])
def list_teacher_qualifications(
    teacher_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("view_teacher"))
):
    teacher = get_teacher(db, teacher_id)
    if not teacher or teacher.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Teacher not found")
    return get_teacher_qualifications(db, teacher_id)


@router.post(
    "/{teacher_id}/qualifications", response_model=TeacherQualificationResponse, status_code=status.HTTP_201_CREATED
)
def create_new_teacher_qualification(
    teacher_id: int,
    data: TeacherQualificationCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_teacher")),
):
    teacher = get_teacher(db, teacher_id)
    if not teacher or teacher.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Teacher not found")
    return create_teacher_qualification(db, data, teacher_id=teacher_id)


@router.patch("/{teacher_id}/qualifications/{qualification_id}", response_model=TeacherQualificationResponse)
def update_existing_teacher_qualification(
    teacher_id: int,
    qualification_id: int,
    data: TeacherQualificationUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_teacher")),
):
    teacher = get_teacher(db, teacher_id)
    if not teacher or teacher.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Teacher not found")
    qualification = get_teacher_qualification(db, qualification_id)
    if not qualification or qualification.teacher_id != teacher_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Qualification not found")
    return update_teacher_qualification(db, qualification, data)


@router.delete("/{teacher_id}/qualifications/{qualification_id}")
def delete_existing_teacher_qualification(
    teacher_id: int,
    qualification_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_teacher")),
):
    teacher = get_teacher(db, teacher_id)
    if not teacher or teacher.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Teacher not found")
    qualification = get_teacher_qualification(db, qualification_id)
    if not qualification or qualification.teacher_id != teacher_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Qualification not found")
    delete_teacher_qualification(db, qualification)
    return {"message": "Qualification deleted"}


@router.get("/{teacher_id}/documents", response_model=list[TeacherDocumentResponse])
def list_teacher_documents(
    teacher_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("view_teacher"))
):
    teacher = get_teacher(db, teacher_id)
    if not teacher or teacher.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Teacher not found")
    return get_teacher_documents(db, teacher_id)


@router.post("/{teacher_id}/documents", response_model=TeacherDocumentResponse, status_code=status.HTTP_201_CREATED)
def create_new_teacher_document(
    teacher_id: int,
    data: TeacherDocumentCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_teacher")),
):
    teacher = get_teacher(db, teacher_id)
    if not teacher or teacher.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Teacher not found")
    return create_teacher_document(db, data, teacher_id=teacher_id)


@router.delete("/{teacher_id}/documents/{document_id}")
def delete_existing_teacher_document(
    teacher_id: int,
    document_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_teacher")),
):
    teacher = get_teacher(db, teacher_id)
    if not teacher or teacher.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Teacher not found")
    document = get_teacher_document(db, document_id)
    if not document or document.teacher_id != teacher_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
    delete_teacher_document(db, document)
    return {"message": "Document deleted"}
