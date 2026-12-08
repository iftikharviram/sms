from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, require_permission
from app.crud.grade import create_grade, delete_grade, get_grade, get_grades, update_grade
from app.models.user import User
from app.schemas.grade import GradeCreate, GradeResponse, GradeUpdate

router = APIRouter(prefix="/grades", tags=["Grades"])


@router.get("/", response_model=list[GradeResponse])
def list_grades(db: Session = Depends(get_db), current_user: User = Depends(require_permission("view_grade"))):
    return get_grades(db, school_id=current_user.school_id)


@router.get("/{grade_id}", response_model=GradeResponse)
def read_grade(
    grade_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("view_grade"))
):
    grade = get_grade(db, grade_id)
    if not grade or grade.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Grade not found")
    return grade


@router.post("/", response_model=GradeResponse, status_code=status.HTTP_201_CREATED)
def create_new_grade(
    data: GradeCreate, db: Session = Depends(get_db), current_user: User = Depends(require_permission("create_grade"))
):
    return create_grade(db, data, school_id=current_user.school_id)


@router.patch("/{grade_id}", response_model=GradeResponse)
def update_existing_grade(
    grade_id: int,
    data: GradeUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_grade")),
):
    grade = get_grade(db, grade_id)
    if not grade or grade.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Grade not found")
    return update_grade(db, grade, data)


@router.delete("/{grade_id}", response_model=GradeResponse)
def delete_existing_grade(
    grade_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("delete_grade"))
):
    grade = get_grade(db, grade_id)
    if not grade or grade.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Grade not found")
    delete_grade(db, grade)
    return grade
