from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_permission
from app.crud.family import create_profile, delete_profile, get_profile, get_profiles, update_profile
from app.models.family import FamilyFeeProfile
from app.models.user import User
from app.schemas.family import FamilyFeeProfileCreate, FamilyFeeProfileResponse, FamilyFeeProfileUpdate

router = APIRouter(prefix="/family-fee-profiles", tags=["Family Fee Profiles"])


def _to_response(profile: FamilyFeeProfile) -> FamilyFeeProfileResponse:
    resp = FamilyFeeProfileResponse.model_validate(profile)
    if profile.family:
        resp.family_name = profile.family.family_name
        resp.family_code = profile.family.family_code
    if profile.academic_year:
        resp.academic_year_name = profile.academic_year.name
    return resp


@router.get("/", response_model=list[FamilyFeeProfileResponse])
def list_family_fee_profiles(
    family_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_family")),
):
    return [_to_response(p) for p in get_profiles(db, school_id=current_user.school_id, family_id=family_id)]


@router.get("/{profile_id}", response_model=FamilyFeeProfileResponse)
def read_family_fee_profile(
    profile_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("view_family"))
):
    profile = get_profile(db, profile_id)
    if not profile or profile.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Family fee profile not found")
    return _to_response(profile)


@router.post("/", response_model=FamilyFeeProfileResponse, status_code=status.HTTP_201_CREATED)
def create_new_family_fee_profile(
    data: FamilyFeeProfileCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_family")),
):
    from app.crud.family import get_family
    from app.models.academic_year import AcademicYear

    family = get_family(db, data.family_id)
    if not family or family.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Family not found")
    academic_year = db.query(AcademicYear).filter(AcademicYear.id == data.academic_year_id).first()
    if not academic_year or academic_year.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Academic year not found")
    return _to_response(create_profile(db, data, school_id=current_user.school_id))


@router.patch("/{profile_id}", response_model=FamilyFeeProfileResponse)
def update_existing_family_fee_profile(
    profile_id: int,
    data: FamilyFeeProfileUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_family")),
):
    profile = get_profile(db, profile_id)
    if not profile or profile.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Family fee profile not found")
    return _to_response(update_profile(db, profile, data))


@router.delete("/{profile_id}", response_model=FamilyFeeProfileResponse)
def delete_existing_family_fee_profile(
    profile_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("delete_family"))
):
    profile = get_profile(db, profile_id)
    if not profile or profile.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Family fee profile not found")
    resp = _to_response(profile)
    delete_profile(db, profile)
    return resp
