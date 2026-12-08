from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_permission
from app.crud.family import (
    apply_wallet,
    create_family,
    delete_family,
    get_families,
    get_family,
    get_family_account,
    get_family_wallet,
    pay_family,
    update_family,
)
from app.models.family import Family
from app.models.user import User
from app.schemas.family import (
    FamilyAccountResponse,
    FamilyCreate,
    FamilyPaymentCreate,
    FamilyPaymentResult,
    FamilyResponse,
    FamilyUpdate,
    FamilyWalletResponse,
    GuardianRef,
    StudentRef,
    WalletApplyCreate,
)

router = APIRouter(prefix="/families", tags=["Families"])


def _to_response(family: Family) -> FamilyResponse:
    students = [
        StudentRef(
            id=s.id,
            student_id=s.student_id,
            first_name=s.first_name,
            last_name=s.last_name,
            roll_number=s.roll_number,
            class_name=s.school_class.name if s.school_class else None,
            section_name=s.section.name if s.section else None,
            enrollment_status=s.enrollment_status,
        )
        for s in family.students
    ]
    return FamilyResponse(
        id=family.id,
        family_code=family.family_code,
        family_name=family.family_name,
        primary_contact=family.primary_contact,
        address=family.address,
        school_id=family.school_id,
        children_count=len(students),
        guardians=[GuardianRef.model_validate(g) for g in family.guardians],
        students=students,
        created_at=family.created_at,
        updated_at=family.updated_at,
    )


def _get_family_or_404(db: Session, family_id: int, school_id: int) -> Family:
    family = get_family(db, family_id)
    if not family or family.school_id != school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Family not found")
    return family


@router.get("/", response_model=list[FamilyResponse])
def list_families(
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_family")),
):
    return [_to_response(f) for f in get_families(db, school_id=current_user.school_id, skip=skip, limit=limit)]


@router.get("/{family_id}", response_model=FamilyResponse)
def read_family(
    family_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("view_family"))
):
    return _to_response(_get_family_or_404(db, family_id, current_user.school_id))


@router.post("/", response_model=FamilyResponse, status_code=status.HTTP_201_CREATED)
def create_new_family(
    data: FamilyCreate, db: Session = Depends(get_db), current_user: User = Depends(require_permission("create_family"))
):
    family = create_family(db, data, school_id=current_user.school_id)
    return _to_response(family)


@router.patch("/{family_id}", response_model=FamilyResponse)
def update_existing_family(
    family_id: int,
    data: FamilyUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_family")),
):
    family = _get_family_or_404(db, family_id, current_user.school_id)
    return _to_response(update_family(db, family, data))


@router.delete("/{family_id}", response_model=FamilyResponse)
def delete_existing_family(
    family_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("delete_family"))
):
    family = _get_family_or_404(db, family_id, current_user.school_id)
    resp = _to_response(family)
    delete_family(db, family)
    return resp


@router.get("/{family_id}/account", response_model=FamilyAccountResponse)
def family_account(
    family_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("view_feeinvoice"))
):
    _get_family_or_404(db, family_id, current_user.school_id)
    return get_family_account(db, family_id)


@router.post("/{family_id}/payments", response_model=FamilyPaymentResult, status_code=status.HTTP_201_CREATED)
def pay_family_fees(
    family_id: int,
    data: FamilyPaymentCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_feepayment")),
):
    _get_family_or_404(db, family_id, current_user.school_id)
    try:
        return pay_family(db, family_id, data, school_id=current_user.school_id, received_by=current_user.id)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(e))


@router.get("/{family_id}/wallet", response_model=FamilyWalletResponse)
def family_wallet(
    family_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("view_feeinvoice"))
):
    _get_family_or_404(db, family_id, current_user.school_id)
    return get_family_wallet(db, family_id)


@router.post("/{family_id}/wallet/apply", response_model=FamilyPaymentResult)
def family_wallet_apply(
    family_id: int,
    data: WalletApplyCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_feepayment")),
):
    _get_family_or_404(db, family_id, current_user.school_id)
    try:
        return apply_wallet(db, family_id, data, school_id=current_user.school_id, received_by=current_user.id)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(e))
