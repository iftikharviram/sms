from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.rate_limit import client_ip, login_failures, login_failures_per_ip
from app.core.security import create_access_token, create_refresh_token, decode_token, hash_password, verify_password
from app.crud.user import get_user, get_user_by_username
from app.models.role import Role
from app.models.user import User
from app.schemas.auth import ChangePasswordRequest, LoginRequest, MessageResponse, RefreshTokenRequest, TokenResponse
from app.schemas.user import RoleChange, UserResponse

router = APIRouter(prefix="/auth", tags=["Authentication"])

SUSPENDED_DETAIL = "Your school is suspended — contact the platform"


def _require_school_active(user: User) -> None:
    """A suspended tenant's logins stop working, platform staff are exempt.

    `schools.is_active` is the platform's kill switch (toggled from the
    Platform portal). School-scoped accounts are refused at login AND on
    every already-issued token (see `deps.get_current_user`), so suspension
    needs no session cleanup. The platform superadmin has no school and is
    never affected.
    """
    if user.school_id is None:
        return
    school = user.school
    if school is not None and not school.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=SUSPENDED_DETAIL)


@router.post("/login", response_model=TokenResponse)
def login(data: LoginRequest, request: Request, db: Session = Depends(get_db)):
    """Username and password in, tokens out.

    Failures are counted *before* the lookup, so a guess costs a strike even
    when no such account exists, and a correct password clears the counters
    again. The check runs per account and per source address: the password
    comparison itself is far too cheap to slow an attacker down, so the only
    real defence against an online brute force is refusing to keep trying.
    """
    ip = client_ip(request)
    account_key = f"{ip}:{data.username.strip().lower()}"
    if login_failures.blocked(account_key) or login_failures_per_ip.blocked(ip):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed sign-in attempts. Wait a minute and try again.",
        )

    user = get_user_by_username(db, username=data.username)
    if not user or not verify_password(data.password, user.password_hash):
        login_failures.record(account_key)
        login_failures_per_ip.record(ip)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")

    login_failures.clear(account_key)
    login_failures_per_ip.clear(ip)
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is inactive")
    _require_school_active(user)
    access_token = create_access_token(data={"sub": str(user.id)})
    refresh_token = create_refresh_token(data={"sub": str(user.id)})
    return TokenResponse(access_token=access_token, refresh_token=refresh_token)


@router.post("/refresh", response_model=TokenResponse)
def refresh_token(data: RefreshTokenRequest, db: Session = Depends(get_db)):
    payload = decode_token(data.refresh_token)
    if payload is None or payload.get("type") != "refresh":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token")
    user_id = int(payload.get("sub"))
    user = get_user(db, user_id)
    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found or inactive")
    _require_school_active(user)
    access_token = create_access_token(data={"sub": str(user.id)})
    new_refresh_token = create_refresh_token(data={"sub": str(user.id)})
    return TokenResponse(access_token=access_token, refresh_token=new_refresh_token)


@router.post("/change-password", response_model=MessageResponse)
def change_password(
    data: ChangePasswordRequest, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    if not verify_password(data.old_password, current_user.password_hash):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Incorrect current password")
    current_user.password_hash = hash_password(data.new_password)
    db.commit()
    return MessageResponse(message="Password changed successfully")


@router.get("/me", response_model=UserResponse)
def get_me(current_user: User = Depends(get_current_user)):
    return current_user


@router.post("/switch-role", response_model=UserResponse)
def switch_active_role(data: RoleChange, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Pick which of MY assigned roles is the active one (dashboard/sidebar).

    Only roles the login already holds may be activated - this endpoint
    grants no new permissions, it just moves the dashboard selection, so any
    authenticated user may call it for themself.
    """
    role = db.get(Role, data.role_id)
    if role is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Role not found")
    if role not in current_user.roles:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not hold that role - ask an administrator to assign it",
        )
    if current_user.role_id != role.id:
        current_user.role_id = role.id
        db.commit()
        db.refresh(current_user)
    return current_user
