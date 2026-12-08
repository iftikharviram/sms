from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models.user import User
from app.schemas.user import UserCreate, UserUpdate


def get_user(db: Session, user_id: int) -> User | None:
    return db.query(User).filter(User.id == user_id).first()


def get_user_by_email(db: Session, email: str, school_id: int | None = None) -> User | None:
    query = db.query(User).filter(User.email == email)
    if school_id is not None:
        query = query.filter(User.school_id == school_id)
    return query.first()


def get_user_by_username(db: Session, username: str, school_id: int | None = None) -> User | None:
    query = db.query(User).filter(User.username == username)
    if school_id is not None:
        query = query.filter(User.school_id == school_id)
    return query.first()


def get_users(db: Session, skip: int = 0, limit: int = 100, school_id: int | None = None) -> list[User]:
    query = db.query(User)
    if school_id is not None:
        query = query.filter(User.school_id == school_id)
    return query.offset(skip).limit(limit).all()


def create_user(db: Session, data: UserCreate, school_id: int | None = None) -> User:
    user = User(
        email=data.email,
        username=data.username,
        password_hash=hash_password(data.password),
        first_name=data.first_name,
        last_name=data.last_name,
        phone=data.phone,
        is_active=data.is_active,
        is_superuser=data.is_superuser,
        role_id=data.role_id,
        school_id=school_id,
    )
    db.add(user)
    db.flush()  # assigns the id; the after_insert listener records the ACTIVE role
    # Multi-role: grant every requested role in addition to the active one.
    # The active role is skipped here because the listener already inserted
    # its user_roles row (re-inserting it would clash on the primary key).
    wanted = set(data.role_ids or [])
    if data.role_id:
        wanted.discard(data.role_id)
    if wanted:
        from app.models.role import Role

        roles = db.query(Role).filter(Role.id.in_(sorted(wanted))).all()
        user.roles.extend(roles)
    if user.role_id is None and (wanted or data.role_ids):
        # No active role chosen: the lowest granted id becomes the dashboard
        # role (its user_roles row is written by the extend above).
        user.role_id = min(wanted or set(data.role_ids or []))
    db.commit()
    db.refresh(user)
    return user


def update_user(db: Session, user: User, data: UserUpdate) -> User:
    update_data = data.model_dump(exclude_unset=True)
    # `password` is a reset input, not a column: hash it onto password_hash.
    password = update_data.pop("password", None)
    new_active = update_data.get("role_id", None)
    had_active = "role_id" in update_data
    for field, value in update_data.items():
        setattr(user, field, value)
    if password:
        user.password_hash = hash_password(password)
    # The active role must always be part of the assigned-roles set: switching
    # the dashboard role also grants that role's permissions.
    if had_active and new_active:
        from app.models.role import Role

        role = db.get(Role, new_active)
        if role is not None and role not in user.roles:
            user.roles.append(role)
    db.commit()
    db.refresh(user)
    return user


def delete_user(db: Session, user: User) -> None:
    db.delete(user)
    db.commit()
