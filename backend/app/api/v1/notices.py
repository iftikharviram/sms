"""School-wide notice board.

The school admin types a notice or uploads a file with it; everyone else in
the school (teachers, students and families) reads it. Reading is open to every
role via ``view_notice``; writing requires ``create_notice`` /
``update_notice`` / ``delete_notice``, which only the Admin role holds - so a
student, teacher or family login gets a 403 the moment it tries to write.
"""

import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.deps import require_permission
from app.models.notice import Notice
from app.models.user import User
from app.schemas.notice import NoticeCreate, NoticeResponse, NoticeUpdate

router = APIRouter(prefix="/notices", tags=["Notices"])

ALLOWED_NOTICE_EXTENSIONS = {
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
MAX_NOTICE_SIZE_MB = 10


def _require_school(user: User) -> int:
    if user.school_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Your account is not linked to a school",
        )
    return user.school_id


def _can_see(user: User, school_id: int) -> bool:
    # The platform superadmin (no school) administers every school.
    if user.is_superuser and user.school_id is None:
        return True
    return user.school_id == school_id


def _get_notice(db: Session, notice_id: int, user: User) -> Notice:
    notice = db.get(Notice, notice_id)
    if not notice or not _can_see(user, notice.school_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notice not found")
    return notice


def _response(notice: Notice) -> NoticeResponse:
    response = NoticeResponse.model_validate(notice)
    if notice.creator:
        response.created_by_name = f"{notice.creator.first_name} {notice.creator.last_name}"
    return response


def _clean_title(title: str) -> str:
    cleaned = title.strip()
    if not cleaned:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Title is required")
    return cleaned


async def _validated_content(file: UploadFile) -> bytes:
    ext = Path(file.filename or "").suffix.lower()
    if ext not in ALLOWED_NOTICE_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid file type. Allowed: {', '.join(sorted(ALLOWED_NOTICE_EXTENSIONS))}",
        )
    content = await file.read()
    if not content:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Empty file")
    if len(content) > MAX_NOTICE_SIZE_MB * 1024 * 1024:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Notice file must be smaller than {MAX_NOTICE_SIZE_MB}MB",
        )
    return content


def _store(notice_id: int, filename: str, content: bytes, content_type: str | None) -> tuple[str, str, str | None]:
    upload_dir = Path(settings.UPLOAD_DIR) / "notices" / str(notice_id)
    upload_dir.mkdir(parents=True, exist_ok=True)
    stored = f"{uuid.uuid4().hex}{Path(filename).suffix.lower()}"
    (upload_dir / stored).write_bytes(content)
    return f"/uploads/notices/{notice_id}/{stored}", filename, content_type


def _drop_file(notice: Notice) -> None:
    if not notice.attachment:
        return
    path = Path(settings.UPLOAD_DIR) / notice.attachment.removeprefix("/uploads/")
    if path.is_file():
        path.unlink()


@router.get("/", response_model=list[NoticeResponse])
def list_notices(
    limit: int = 200,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_notice")),
):
    query = db.query(Notice)
    if not (current_user.is_superuser and current_user.school_id is None):
        query = query.filter(Notice.school_id == _require_school(current_user))
    notices = query.order_by(Notice.created_at.desc(), Notice.id.desc()).limit(limit).all()
    return [_response(notice) for notice in notices]


@router.get("/{notice_id}", response_model=NoticeResponse)
def read_notice(
    notice_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_notice")),
):
    return _response(_get_notice(db, notice_id, current_user))


@router.post("/upload", response_model=NoticeResponse, status_code=status.HTTP_201_CREATED)
async def upload_notice(
    title: str = Form(...),
    message: str = Form(default=""),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_notice")),
):
    """School admin uploads a file-backed notice (a timetable, circular, ...)."""
    school_id = _require_school(current_user)
    title = _clean_title(title)
    content = await _validated_content(file)

    notice = Notice(school_id=school_id, title=title, message=message.strip() or None, created_by=current_user.id)
    db.add(notice)
    db.commit()
    db.refresh(notice)

    path, name, content_type = _store(notice.id, file.filename or "notice", content, file.content_type)
    notice.attachment = path
    notice.attachment_name = name
    notice.attachment_type = content_type
    db.commit()
    db.refresh(notice)
    return _response(notice)


@router.post("/{notice_id}/attachment", response_model=NoticeResponse)
async def replace_notice_attachment(
    notice_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_notice")),
):
    notice = _get_notice(db, notice_id, current_user)
    content = await _validated_content(file)
    _drop_file(notice)
    path, name, content_type = _store(notice.id, file.filename or "notice", content, file.content_type)
    notice.attachment = path
    notice.attachment_name = name
    notice.attachment_type = content_type
    db.commit()
    db.refresh(notice)
    return _response(notice)


@router.post("/", response_model=NoticeResponse, status_code=status.HTTP_201_CREATED)
def create_notice(
    data: NoticeCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_notice")),
):
    notice = Notice(
        school_id=_require_school(current_user),
        title=_clean_title(data.title),
        message=data.message.strip() if data.message else None,
        created_by=current_user.id,
    )
    db.add(notice)
    db.commit()
    db.refresh(notice)
    return _response(notice)


@router.put("/{notice_id}", response_model=NoticeResponse)
def update_notice(
    notice_id: int,
    data: NoticeUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_notice")),
):
    notice = _get_notice(db, notice_id, current_user)
    if data.title is not None:
        notice.title = _clean_title(data.title)
    if data.message is not None:
        notice.message = data.message.strip() or None
    db.commit()
    db.refresh(notice)
    return _response(notice)


@router.delete("/{notice_id}", response_model=NoticeResponse)
def delete_notice(
    notice_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("delete_notice")),
):
    notice = _get_notice(db, notice_id, current_user)
    # Read the row into a response first: after the delete the creator
    # relationship can no longer be lazy-loaded.
    response = _response(notice)
    _drop_file(notice)
    db.delete(notice)
    db.commit()
    return response
