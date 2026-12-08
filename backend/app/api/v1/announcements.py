from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session, joinedload

from app.core.database import get_db
from app.core.deps import require_permission
from app.models.announcement import ClassAnnouncement
from app.models.notification import Notification
from app.models.student import Student
from app.models.user import User
from app.schemas.announcement import AnnouncementCreate, AnnouncementResponse, AnnouncementUpdate

router = APIRouter(prefix="/announcements", tags=["Class Announcements"])


def _is_admin(user: User) -> bool:
    """School Admin or Principal: both read (and write) the whole board.

    The Principal holds no create/update/delete_announcement, so widening
    this only opens the school-wide READ in ``_visible_section_ids``.
    """
    return bool(user.is_superuser or user.has_role("Admin", "Principal"))


def _own_teacher(db: Session, user: User):
    from app.services.leave import get_teacher_for_user

    return get_teacher_for_user(db, user.id)


def _visible_section_ids(db: Session, user: User) -> set[int] | None:
    """Sections this login may read announcements for; None = the whole school."""
    if _is_admin(user):
        return None
    # Multi-role: a login may be, say, Teacher AND Parent - union the scopes
    # instead of picking whichever single role happened to be active.
    sections: set[int] = set()
    if user.has_role("Teacher"):
        from app.services.leave import get_teacher_section_ids

        teacher = _own_teacher(db, user)
        sections |= set(get_teacher_section_ids(db, teacher.id)) if teacher else set()
    if user.has_role("Student"):
        student = db.query(Student).filter(Student.user_id == user.id).first()
        if student:
            sections.add(student.section_id)
    if user.has_role("Parent"):
        from app.services.leave import get_children_for_user

        sections |= {c.section_id for c in get_children_for_user(db, user.id)}
    return sections


def _assert_section_writable(db: Session, user: User, section_id: int) -> None:
    allowed = _visible_section_ids(db, user)
    if allowed is None:
        return
    if section_id not in allowed:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You can only announce to a class you teach")


def _to_response(row: ClassAnnouncement) -> AnnouncementResponse:
    data = AnnouncementResponse.model_validate(row)
    data.class_name = row.school_class.name if row.school_class else None
    data.section_name = row.section.name if row.section else None
    data.subject_name = row.subject.name if row.subject else None
    data.teacher_name = f"{row.teacher.first_name} {row.teacher.last_name}" if row.teacher else None
    return data


def _notify_class(db: Session, row: ClassAnnouncement, students: list[Student]) -> None:
    """Push a bell notification to the students (and parents) of the section."""
    notified: set[int] = set()
    for student in students:
        targets: list[int] = []
        if student.user_id and row.audience in ("students", "both"):
            targets.append(student.user_id)
        if row.audience in ("parents", "both"):
            for parent in student.parents:
                if parent.user_id:
                    targets.append(parent.user_id)
        for user_id in targets:
            if user_id in notified:
                continue
            notified.add(user_id)
            db.add(
                Notification(
                    user_id=user_id,
                    title=row.title,
                    message=row.message[:400],
                )
            )


@router.get("/", response_model=list[AnnouncementResponse])
def list_announcements(
    section_id: int | None = None,
    skip: int = 0,
    limit: int = 50,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_announcement")),
):
    query = (
        db.query(ClassAnnouncement)
        .options(
            joinedload(ClassAnnouncement.school_class),
            joinedload(ClassAnnouncement.section),
            joinedload(ClassAnnouncement.subject),
            joinedload(ClassAnnouncement.teacher),
        )
        .filter(ClassAnnouncement.school_id == current_user.school_id)
    )
    allowed = _visible_section_ids(db, current_user)
    if allowed is not None:
        if section_id is not None and section_id not in allowed:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not your class")
        if not allowed:
            return []
        query = query.filter(ClassAnnouncement.section_id.in_(sorted(allowed)))
    elif section_id is not None:
        query = query.filter(ClassAnnouncement.section_id == section_id)
    rows = query.order_by(ClassAnnouncement.created_at.desc()).offset(skip).limit(limit).all()
    return [_to_response(r) for r in rows]


@router.post("/", response_model=AnnouncementResponse, status_code=status.HTTP_201_CREATED)
def create_announcement(
    data: AnnouncementCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_announcement")),
):
    from app.models.section import Section

    if data.audience not in ("students", "parents", "both"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Audience must be students, parents or both"
        )
    if not data.title.strip() or not data.message.strip():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Title and message are required")

    section = db.get(Section, data.section_id)
    if not section or section.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Section not found")
    if section.class_id != data.class_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Section does not belong to that class")
    _assert_section_writable(db, current_user, data.section_id)

    teacher = _own_teacher(db, current_user)
    row = ClassAnnouncement(
        school_id=current_user.school_id,
        class_id=data.class_id,
        section_id=data.section_id,
        subject_id=data.subject_id,
        teacher_id=teacher.id if teacher else None,
        created_by=current_user.id,
        title=data.title.strip(),
        message=data.message.strip(),
        audience=data.audience,
    )
    db.add(row)
    db.flush()

    students = (
        db.query(Student).filter(Student.section_id == data.section_id, Student.enrollment_status == "active").all()
    )
    _notify_class(db, row, students)
    db.commit()
    db.refresh(row)
    return _to_response(row)


@router.patch("/{announcement_id}", response_model=AnnouncementResponse)
def update_announcement(
    announcement_id: int,
    data: AnnouncementUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_announcement")),
):
    row = db.get(ClassAnnouncement, announcement_id)
    if not row or row.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Announcement not found")
    if not _is_admin(current_user) and row.created_by != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only the author or admin can edit it")
    payload = data.model_dump(exclude_unset=True)
    if "audience" in payload and payload["audience"] not in ("students", "parents", "both"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Audience must be students, parents or both"
        )
    for field, value in payload.items():
        setattr(row, field, value)
    db.commit()
    db.refresh(row)
    return _to_response(row)


@router.delete("/{announcement_id}", response_model=AnnouncementResponse)
def delete_announcement(
    announcement_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("delete_announcement")),
):
    row = db.get(ClassAnnouncement, announcement_id)
    if not row or row.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Announcement not found")
    if not _is_admin(current_user) and row.created_by != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only the author or admin can delete it")
    response = _to_response(row)
    db.delete(row)
    db.commit()
    return response
