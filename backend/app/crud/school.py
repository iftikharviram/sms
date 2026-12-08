from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models.role import Role
from app.models.school import School
from app.models.user import User
from app.schemas.school import SchoolCreate, SchoolUpdate

# SchoolCreate carries these alongside the school rows themselves; they are
# pulled out before the School model is built.
ADMIN_FIELDS = ("admin_username", "admin_password", "admin_email", "admin_first_name", "admin_last_name")


def get_school(db: Session, school_id: int) -> School | None:
    return db.query(School).filter(School.id == school_id).first()


def get_school_by_code(db: Session, code: str) -> School | None:
    return db.query(School).filter(School.code == code).first()


def get_schools(db: Session, skip: int = 0, limit: int = 100) -> list[School]:
    return db.query(School).offset(skip).limit(limit).all()


def get_school_admin(db: Session, school_id: int) -> User | None:
    """The school-admin login the superadmin created for this school."""
    return db.query(User).filter(User.school_id == school_id, User.is_school_admin.is_(True)).first()


def create_school_admin(
    db: Session,
    school: School,
    *,
    username: str,
    password: str,
    email: str | None = None,
    first_name: str | None = None,
    last_name: str | None = None,
) -> User:
    """Build the school-admin user (flushed, not committed) with the Admin role.

    The default email must be a *valid* address: `UserResponse.email` is an
    EmailStr, so a `.local` style domain would 500 every response that
    serialises this user (including /auth/me right after login).
    """
    role = db.query(Role).filter(Role.name == "Admin").first()
    user = User(
        email=email or f"{username}@{school.code.lower()}.edu",
        username=username,
        password_hash=hash_password(password),
        first_name=first_name or "School",
        last_name=last_name or "Admin",
        is_active=True,
        is_superuser=False,
        is_school_admin=True,
        role_id=role.id if role else None,
        school_id=school.id,
    )
    db.add(user)
    db.flush()
    return user


def create_school(db: Session, data: SchoolCreate) -> School:
    payload = data.model_dump()
    admin = {field: payload.pop(field) for field in ADMIN_FIELDS}
    school = School(**payload)
    db.add(school)
    db.flush()
    if admin["admin_username"] and admin["admin_password"]:
        create_school_admin(
            db,
            school,
            username=admin["admin_username"],
            password=admin["admin_password"],
            email=admin["admin_email"],
            first_name=admin["admin_first_name"],
            last_name=admin["admin_last_name"],
        )
    db.commit()
    db.refresh(school)
    return school


def update_school(db: Session, school: School, data: SchoolUpdate) -> School:
    update_data = data.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(school, field, value)
    db.commit()
    db.refresh(school)
    return school


def delete_school(db: Session, school: School) -> None:
    # This database's users.school_id FK is ON DELETE SET NULL (older schema,
    # the models say CASCADE), so the school-admin login would survive as an
    # orphaned account that can still sign in. Remove it explicitly first.
    (
        db.query(User)
        .filter(User.school_id == school.id, User.is_school_admin.is_(True))
        .delete(synchronize_session=False)
    )
    # Bulk-delete instead of db.delete(school): the ORM would otherwise try to
    # NULL out every student's NOT NULL school_id before the delete and the
    # whole thing rolls back with an IntegrityError. The database cascades
    # (students, teachers, families, ...) from here.
    db.query(School).filter(School.id == school.id).delete(synchronize_session=False)
    db.commit()
