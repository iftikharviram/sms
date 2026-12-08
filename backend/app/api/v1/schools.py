import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.deps import get_current_user, require_permission
from app.core.security import hash_password
from app.crud.school import (
    create_school,
    create_school_admin,
    delete_school,
    get_school,
    get_school_admin,
    get_school_by_code,
    get_schools,
    update_school,
)
from app.crud.user import get_user_by_email, get_user_by_username
from app.models.user import User
from app.schemas.school import (
    SchoolAdminCreate,
    SchoolAdminInfo,
    SchoolAdminUpdate,
    SchoolCreate,
    SchoolResponse,
    SchoolUpdate,
)
from app.schemas.user import UserResponse

router = APIRouter(prefix="/schools", tags=["Schools"])

ALLOWED_LOGO_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".webp"}
MAX_LOGO_SIZE_MB = 5


def _require_platform_admin(current_user: User) -> None:
    """The Schools module belongs to the platform (school-less) superadmin.

    A school-scoped superuser (is_superuser but attached to a school) is that
    school's own admin: full power inside his school, but he must never see or
    manage the school registry or another school's admin credentials. The same
    rule drives the sidebar, so UI and API always agree.
    """
    if not (current_user.is_superuser and current_user.school_id is None):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the platform superadmin can manage schools",
        )


def _find_school_admin(db: Session, school_id: int) -> User:
    school = get_school(db, school_id)
    if not school:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="School not found")
    admin = get_school_admin(db, school_id)
    if not admin:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="This school has no admin account")
    return admin


@router.get("/", response_model=list[SchoolResponse])
def list_schools(
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_school")),
):
    _require_platform_admin(current_user)
    return get_schools(db, skip=skip, limit=limit)


@router.get("/admins", response_model=list[SchoolAdminInfo])
def list_school_admins(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Every school-admin login, so the superadmin can reset/deactivate them."""
    _require_platform_admin(current_user)
    admins = db.query(User).filter(User.is_school_admin.is_(True), User.school_id.is_not(None)).all()
    return [
        SchoolAdminInfo(
            school_id=user.school_id,
            id=user.id,
            username=user.username,
            email=user.email,
            first_name=user.first_name,
            last_name=user.last_name,
            is_active=user.is_active,
        )
        for user in admins
    ]


@router.get("/{school_id}", response_model=SchoolResponse)
def read_school(
    school_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("view_school"))
):
    _require_platform_admin(current_user)
    school = get_school(db, school_id)
    if not school:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="School not found")
    return school


@router.post("/", response_model=SchoolResponse, status_code=status.HTTP_201_CREATED)
def create_new_school(
    data: SchoolCreate, db: Session = Depends(get_db), current_user: User = Depends(require_permission("create_school"))
):
    _require_platform_admin(current_user)
    if bool(data.admin_username) != bool(data.admin_password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="School admin ID and password must both be provided",
        )
    if data.admin_username and get_user_by_username(db, data.admin_username):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="School admin ID already taken")
    if data.admin_email and get_user_by_email(db, data.admin_email):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Email already registered")
    return create_school(db, data)


@router.patch("/{school_id}", response_model=SchoolResponse)
def update_existing_school(
    school_id: int,
    data: SchoolUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_school")),
):
    _require_platform_admin(current_user)
    school = get_school(db, school_id)
    if not school:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="School not found")
    return update_school(db, school, data)


@router.post("/{school_id}/logo", response_model=SchoolResponse)
async def upload_school_logo(
    school_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_school")),
):
    _require_platform_admin(current_user)
    school = get_school(db, school_id)
    if not school:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="School not found")

    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in ALLOWED_LOGO_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Only JPG, PNG, GIF or WebP images are allowed"
        )
    content = await file.read()
    if len(content) > MAX_LOGO_SIZE_MB * 1024 * 1024:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=f"Logo must be smaller than {MAX_LOGO_SIZE_MB}MB"
        )
    if not content:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Empty file")

    upload_dir = Path(settings.UPLOAD_DIR) / "logos"
    upload_dir.mkdir(parents=True, exist_ok=True)
    filename = f"school_{school.id}_{uuid.uuid4().hex}{suffix}"
    (upload_dir / filename).write_bytes(content)

    if school.logo_url and school.logo_url.startswith("/uploads/logos/"):
        old = Path(settings.UPLOAD_DIR) / "logos" / Path(school.logo_url).name
        if old.is_file():
            try:
                old.unlink()
            except OSError:
                pass

    school.logo_url = f"/uploads/logos/{filename}"
    db.commit()
    db.refresh(school)
    return school


@router.post("/{school_id}/admin", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def create_school_admin_account(
    school_id: int,
    data: SchoolAdminCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Give a school that was created without one an admin ID + password."""
    _require_platform_admin(current_user)
    school = get_school(db, school_id)
    if not school:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="School not found")
    if get_school_admin(db, school_id):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="This school already has an admin account")
    if get_user_by_username(db, data.username):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="School admin ID already taken")
    email = data.email or f"{data.username}@{school.code.lower()}.edu"
    if get_user_by_email(db, email):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Email already registered")
    admin = create_school_admin(
        db,
        school,
        username=data.username,
        password=data.password,
        email=data.email,
        first_name=data.first_name,
        last_name=data.last_name,
    )
    db.commit()
    db.refresh(admin)
    return admin


@router.patch("/{school_id}/admin", response_model=UserResponse)
def update_school_admin_account(
    school_id: int,
    data: SchoolAdminUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Superadmin resets a school admin's ID or password, or deactivates/activates it."""
    _require_platform_admin(current_user)
    if data.username is None and data.password is None and data.is_active is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Provide a new ID, a new password or an active status",
        )
    admin = _find_school_admin(db, school_id)
    if data.username and data.username != admin.username:
        existing = get_user_by_username(db, data.username)
        if existing and existing.id != admin.id:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="School admin ID already taken")
        admin.username = data.username
    if data.password:
        admin.password_hash = hash_password(data.password)
    if data.is_active is not None:
        admin.is_active = data.is_active
    db.commit()
    db.refresh(admin)
    return admin


@router.delete("/{school_id}", response_model=SchoolResponse)
def delete_existing_school(
    school_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("delete_school"))
):
    _require_platform_admin(current_user)
    school = get_school(db, school_id)
    if not school:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="School not found")
    # Snapshot before the delete: after commit the row is gone, and touching
    # the expired ORM object again would raise ObjectDeletedError.
    snapshot = SchoolResponse.model_validate(school)
    delete_school(db, school)
    return snapshot
