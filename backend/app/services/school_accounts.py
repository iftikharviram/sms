"""Login accounts (ID + password) managed by a school's own admin.

Every person in a school can get a login derived from their code:

    STD-2026-001  ->  std2026001     (student, from the admission number)
    FAM-1-1001    ->  fam11001       (family - one login for ALL the children)
    TCH001        ->  tch001         (teacher / employee)

The family account is the important one: parents log in with the *family*
ID and password instead of per-child parent accounts, so one login opens the
records of every child in that family.
"""

from __future__ import annotations

import re
import secrets

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models.family import Family
from app.models.parent import Parent, student_parent
from app.models.student import Student
from app.models.teacher import Teacher
from app.models.user import User
from app.schemas.school_account import SchoolAccountResponse

ENTITY_TYPES = ("student", "family", "teacher")

_NON_ALNUM = re.compile(r"[^A-Za-z0-9]+")


def derive_username(code: str) -> str:
    """`STD-2026-001` -> `std2026001`. Matches the login rules (>=3 chars,
    letters/digits/dot/underscore/dash only)."""
    base = _NON_ALNUM.sub("", code or "").lower()
    if not base:
        base = "user"
    if len(base) < 3:
        base = (base + "000000")[:3]
    return base[:100]


def suggest_username(db: Session, code: str, exclude_user_id: int | None = None) -> str:
    """The derived ID, made unique across ALL schools (login is global)."""
    base = derive_username(code)
    if _username_free(db, base, exclude_user_id):
        return base
    for n in range(2, 1000):
        candidate = f"{base}{n}"
        if _username_free(db, candidate, exclude_user_id):
            return candidate
    return f"{base}{secrets.token_hex(3)}"


def _username_free(db: Session, username: str, exclude_user_id: int | None) -> bool:
    query = db.query(User.id).filter(User.username == username)
    if exclude_user_id is not None:
        query = query.filter(User.id != exclude_user_id)
    return not query.first()


def generate_password(length: int = 10) -> str:
    """Readable one-time password: unambiguous characters, always mixed case + digit."""
    alphabet = "abcdefghijkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    while True:
        pw = "".join(secrets.choice(alphabet) for _ in range(length))
        if any(c.islower() for c in pw) and any(c.isupper() for c in pw) and any(c.isdigit() for c in pw):
            return pw


def default_email(username: str, school_code: str | None) -> str:
    """Valid placeholder email (UserResponse requires a real EmailStr)."""
    domain = re.sub(r"[^a-z0-9]+", "", (school_code or "school").lower()) or "school"
    return f"{username}@{domain}.edu"


# --- entity lookup -----------------------------------------------------------


class Entity:
    """One person/family that can own a login."""

    def __init__(self, entity_type: str, row, code: str, name: str, user: User | None, school_id: int):
        self.entity_type = entity_type
        self.row = row
        self.code = code
        self.name = name
        self.user = user
        self.school_id = school_id

    @property
    def entity_id(self) -> int:
        return self.row.id

    @property
    def children_count(self) -> int:
        if self.entity_type == "family":
            family: Family = self.row
            ids = {s.id for s in family.students}
            for g in family.guardians:
                ids |= {s.id for s in g.students}
            return len(ids)
        return 0


def get_entity(db: Session, school_id: int, entity_type: str, entity_id: int) -> Entity | None:
    if entity_type == "student":
        row = db.query(Student).filter(Student.id == entity_id, Student.school_id == school_id).first()
        if not row:
            return None
        return Entity(
            entity_type, row, row.student_id, f"{row.first_name} {row.last_name}".strip(), row.user, school_id
        )
    if entity_type == "family":
        row = db.query(Family).filter(Family.id == entity_id, Family.school_id == school_id).first()
        if not row:
            return None
        return Entity(entity_type, row, row.family_code, row.family_name, row.user, school_id)
    if entity_type == "teacher":
        row = db.query(Teacher).filter(Teacher.id == entity_id, Teacher.school_id == school_id).first()
        if not row:
            return None
        return Entity(
            entity_type, row, row.employee_id, f"{row.first_name} {row.last_name}".strip(), row.user, school_id
        )
    return None


def list_entities(db: Session, school_id: int, entity_type: str) -> list[Entity]:
    if entity_type == "student":
        rows = db.query(Student).filter(Student.school_id == school_id).order_by(Student.student_id).all()
        return [
            Entity(entity_type, r, r.student_id, f"{r.first_name} {r.last_name}".strip(), r.user, school_id)
            for r in rows
        ]
    if entity_type == "family":
        rows = db.query(Family).filter(Family.school_id == school_id).order_by(Family.id).all()
        return [Entity(entity_type, r, r.family_code, r.family_name, r.user, school_id) for r in rows]
    if entity_type == "teacher":
        rows = db.query(Teacher).filter(Teacher.school_id == school_id).order_by(Teacher.employee_id).all()
        return [
            Entity(entity_type, r, r.employee_id, f"{r.first_name} {r.last_name}".strip(), r.user, school_id)
            for r in rows
        ]
    raise ValueError(f"Unknown entity type: {entity_type}")


def to_response(db: Session, entity: Entity) -> SchoolAccountResponse:
    user = entity.user
    return SchoolAccountResponse(
        entity_type=entity.entity_type,
        entity_id=entity.entity_id,
        code=entity.code,
        name=entity.name,
        user_id=user.id if user else None,
        username=user.username if user else None,
        email=user.email if user else None,
        is_active=bool(user and user.is_active),
        has_account=user is not None,
        suggested_username=suggest_username(db, entity.code, exclude_user_id=user.id if user else None),
        children_count=entity.children_count,
        created_at=user.created_at if user else None,
    )


# --- account actions ---------------------------------------------------------


def _role_id(db: Session, name: str) -> int:
    from app.models.role import Role

    role = db.query(Role).filter(Role.name == name).first()
    if not role:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Role '{name}' is not configured")
    return role.id


def _school_code(db: Session, school_id: int) -> str | None:
    from app.models.school import School

    school = db.get(School, school_id)
    return school.code if school else None


def _assert_free_username(db: Session, username: str) -> None:
    if db.query(User.id).filter(User.username == username).first():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"ID '{username}' is already taken")


def create_account(
    db: Session,
    entity: Entity,
    username: str | None = None,
    password: str | None = None,
) -> tuple[User, str]:
    """Create the login and link it to the student/family/teacher row.

    Returns (user, plaintext_password) - the password is only available here.
    """
    if entity.user is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This person already has an account - use Reset ID / Reset password instead",
        )
    if username:
        _assert_free_username(db, username)
    else:
        username = suggest_username(db, entity.code)
    plain = password or generate_password()

    role_name = {"student": "Student", "family": "Parent", "teacher": "Teacher"}[entity.entity_type]
    role_id = _role_id(db, role_name)

    user = User(
        email=default_email(username, _school_code(db, entity.school_id)),
        username=username,
        password_hash=hash_password(plain),
        first_name=(entity.name.split(" ", 1)[0] if entity.name else username),
        last_name=(entity.name.split(" ", 1)[1] if entity.name and " " in entity.name else "Account"),
        is_active=True,
        is_superuser=False,
        role_id=role_id,
        school_id=entity.school_id,
    )
    db.add(user)
    db.flush()

    row = entity.row
    if entity.entity_type == "student":
        row.user_id = user.id
    elif entity.entity_type == "teacher":
        row.user_id = user.id
    else:
        link_family_account(db, row, user)

    db.commit()
    db.refresh(user)
    entity.user = user
    return user, plain


def link_family_account(db: Session, family: Family, user: User) -> None:
    """Attach a family login so ONE id/password opens all the children.

    - the family row carries the login
    - a guardian carries it too (parents pages resolve through a guardian)
    - every child of the family is linked to that guardian, so the children
      list, homework, attendance, leave and fee pages all show all siblings
    """
    family.user_id = user.id

    guardian = (
        db.query(Parent).filter(Parent.family_id == family.id).order_by(Parent.is_primary.desc(), Parent.id).first()
    )
    if guardian is None:
        parts = (family.family_name or "Family").strip().split(" ", 1)
        phone = family.primary_contact or "00000000000"
        guardian = Parent(
            first_name=parts[0] or "Family",
            last_name=parts[1] if len(parts) > 1 else "Guardian",
            phone=phone,
            school_id=family.school_id,
            family_id=family.id,
            is_primary=True,
        )
        db.add(guardian)
        db.flush()
    guardian.user_id = user.id

    # every child of this family, plus the guardian's already-linked children
    children = {s.id: s for s in family.students}
    for g in family.guardians:
        for s in g.students:
            children.setdefault(s.id, s)
    if not children:
        # family has no children rows yet: adopt every child linked to the guardian
        children = {s.id: s for s in guardian.students}
    linked = {row[0] for row in db.query(student_parent.c.student_id).filter(student_parent.c.parent_id == guardian.id)}
    for sid, student in children.items():
        if sid not in linked and student.family_id == family.id:
            guardian.students.append(student)


def update_account(
    db: Session,
    entity: Entity,
    username: str | None = None,
    password: str | None = None,
    is_active: bool | None = None,
) -> User:
    """Reset the ID, reset the password, and/or deactivate/activate."""
    user = entity.user
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This person has no account yet - create the ID first",
        )
    if user.is_superuser or user.is_school_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin accounts are managed from the Schools module",
        )
    if username and username != user.username:
        _assert_free_username(db, username)
        user.username = username
        user.email = default_email(username, _school_code(db, entity.school_id))
    if password:
        user.password_hash = hash_password(password)
    if is_active is not None:
        user.is_active = is_active
    db.commit()
    db.refresh(user)
    entity.user = user
    return user
