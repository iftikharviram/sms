from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_permission
from app.models.user import User
from app.schemas.school_account import (
    SchoolAccountCreate,
    SchoolAccountCreated,
    SchoolAccountListResponse,
    SchoolAccountResponse,
    SchoolAccountUpdate,
)
from app.services.school_accounts import (
    ENTITY_TYPES,
    create_account,
    get_entity,
    list_entities,
    to_response,
    update_account,
)

router = APIRouter(prefix="/school-accounts", tags=["School Accounts"])


def _school_id_for(current_user: User, school_id: int | None) -> int:
    """A school admin always works inside his own school; the platform
    superadmin must say which school he means."""
    if current_user.school_id is not None:
        if school_id is not None and school_id != current_user.school_id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
        return current_user.school_id
    if school_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="school_id is required for the platform superadmin",
        )
    return school_id


def _entity_or_404(db: Session, school_id: int, entity_type: str, entity_id: int):
    if entity_type not in ENTITY_TYPES:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unknown account type")
    entity = get_entity(db, school_id, entity_type, entity_id)
    if entity is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found in this school")
    return entity


@router.get("/", response_model=SchoolAccountListResponse)
def list_school_accounts(
    entity_type: str = Query("student"),
    school_id: int | None = Query(default=None),
    search: str | None = Query(default=None, max_length=100),
    account: str | None = Query(default=None, pattern="^(all|with|without)$"),
    skip: int = 0,
    limit: int = 200,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_user")),
):
    """Students / families / teachers of this school with their login state."""
    if entity_type not in ENTITY_TYPES:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unknown account type")
    school = _school_id_for(current_user, school_id)

    accounts = [to_response(db, e) for e in list_entities(db, school, entity_type)]
    if search:
        q = search.lower()
        accounts = [
            a for a in accounts if q in a.code.lower() or q in a.name.lower() or q in (a.username or "").lower()
        ]
    if account == "with":
        accounts = [a for a in accounts if a.has_account]
    elif account == "without":
        accounts = [a for a in accounts if not a.has_account]
    return SchoolAccountListResponse(entity_type=entity_type, accounts=accounts[skip : skip + limit])


@router.post("/{entity_type}/{entity_id}", response_model=SchoolAccountCreated, status_code=status.HTTP_201_CREATED)
def create_school_account(
    entity_type: str,
    entity_id: int,
    data: SchoolAccountCreate,
    school_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_user")),
):
    """Create the login. The plain password is returned ONCE (it cannot be read back)."""
    school = _school_id_for(current_user, school_id)
    entity = _entity_or_404(db, school, entity_type, entity_id)
    _, plain = create_account(db, entity, username=data.username, password=data.password)
    return SchoolAccountCreated(account=to_response(db, entity), password=plain)


@router.patch("/{entity_type}/{entity_id}", response_model=SchoolAccountResponse)
def update_school_account(
    entity_type: str,
    entity_id: int,
    data: SchoolAccountUpdate,
    school_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_user")),
):
    """Reset ID, reset password, or deactivate/activate."""
    if data.username is None and data.password is None and data.is_active is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Nothing to update")
    school = _school_id_for(current_user, school_id)
    entity = _entity_or_404(db, school, entity_type, entity_id)
    update_account(db, entity, username=data.username, password=data.password, is_active=data.is_active)
    return to_response(db, entity)
