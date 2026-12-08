from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import decode_token
from app.models.user import User

security_scheme = HTTPBearer()


def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security_scheme),
    db: Session = Depends(get_db),
) -> User:
    token = credentials.credentials
    payload = decode_token(token)
    if payload is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token")
    user_id: int | None = int(payload.get("sub")) if payload.get("sub") else None
    if user_id is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token payload")
    user = db.query(User).filter(User.id == user_id).first()
    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found or inactive")
    # Suspension kills already-issued tokens too: the platform's kill switch
    # must take effect on the next request, not just at the next login.
    # Platform (school-less) accounts are never affected.
    if user.school_id is not None and user.school is not None and not user.school.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your school is suspended — contact the platform",
        )
    return user


def forbid_student(current_user: User = Depends(get_current_user)) -> User:
    """Students are limited to their own records: profile, homework, leave,
    attendance, results, timetable and fees.

    Routers that belong to staff-only modules (dashboard, the per-user
    notification bell) mount this so a Student login gets a clean 403 instead
    of seeing records that are not theirs. Homework, leave and the school-wide
    notice board (/notices) do NOT use it - those endpoints do their own
    per-student scoping, and every role reads the notice board.
    """
    # Multi-role: the ACTIVE role picks the portal a login lands in, so a
    # Student+Teacher dual account (active role Teacher) reaches staff modules
    # while a plain student login stays scoped to its own records.
    active_role = current_user.role.name if current_user.role else ""
    if not current_user.is_superuser and active_role == "Student":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "Students can only access their own profile, homework, leave, "
                "attendance, results, timetable and fees"
            ),
        )
    return current_user


def require_any_permission(*acceptable_permissions: str):
    """OR-variant of require_permission: one of the listed permissions is enough.

    Used where a role may reach an endpoint either because it owns the module
    (admin: view_employeesalary) or because it is allowed only its own copy of
    it (teacher: view_ownsalary). Empty credential sets still fail closed.
    """

    def permission_checker(current_user: User = Depends(get_current_user)) -> User:
        if current_user.is_superuser:
            return current_user
        # Union across every assigned role (multi-role RBAC).
        user_permissions = current_user.all_permissions
        if not user_permissions.intersection(acceptable_permissions):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Missing permission: one of {', '.join(acceptable_permissions)}",
            )
        return current_user

    return permission_checker


def require_permission(*required_permissions: str):
    def permission_checker(current_user: User = Depends(get_current_user)) -> User:
        if current_user.is_superuser:
            return current_user
        # Union across every assigned role (multi-role RBAC).
        user_permissions = current_user.all_permissions
        for perm in required_permissions:
            if perm not in user_permissions:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=f"Missing permission: {perm}",
                )
        return current_user

    return permission_checker
