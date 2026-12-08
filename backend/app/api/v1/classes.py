from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, require_permission
from app.crud.school_class import (
    create_school_class,
    delete_school_class,
    get_school_class,
    get_school_class_by_code,
    get_school_classes,
    update_school_class,
)
from app.models.user import User
from app.schemas.school_class import SchoolClassCreate, SchoolClassResponse, SchoolClassUpdate

router = APIRouter(prefix="/classes", tags=["Classes"])


@router.get("/", response_model=list[SchoolClassResponse])
def list_classes(
    skip: int = 0,
    limit: int = 100,
    academic_year_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_class")),
):
    return get_school_classes(
        db, skip=skip, limit=limit, school_id=current_user.school_id, academic_year_id=academic_year_id
    )


@router.get("/{class_id}", response_model=SchoolClassResponse)
def read_class(
    class_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("view_class"))
):
    school_class = get_school_class(db, class_id)
    if not school_class or school_class.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Class not found")
    return school_class


@router.post("/", response_model=SchoolClassResponse, status_code=status.HTTP_201_CREATED)
def create_new_class(
    data: SchoolClassCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_class")),
):
    from app.crud.academic_year import get_academic_year, get_current_academic_year

    if data.academic_year_id is None:
        academic_year = get_current_academic_year(db, school_id=current_user.school_id)
        if not academic_year:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No current academic year set")
        data = data.model_copy(update={"academic_year_id": academic_year.id})
    else:
        academic_year = get_academic_year(db, data.academic_year_id)
        if not academic_year or academic_year.school_id != current_user.school_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Academic year not found")
    # The same code ("CLS06" / "Class 6") recurs every academic year, so the
    # duplicate check is scoped to one year.
    if get_school_class_by_code(db, data.code, school_id=current_user.school_id, academic_year_id=academic_year.id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Class code already exists in this academic year"
        )
    return create_school_class(db, data, school_id=current_user.school_id)


@router.patch("/{class_id}", response_model=SchoolClassResponse)
def update_existing_class(
    class_id: int,
    data: SchoolClassUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_class")),
):
    school_class = get_school_class(db, class_id)
    if not school_class or school_class.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Class not found")
    update_data = data.model_dump(exclude_unset=True)
    new_code = update_data.get("code", school_class.code)
    new_year_id = update_data.get("academic_year_id", school_class.academic_year_id)
    if new_code != school_class.code or new_year_id != school_class.academic_year_id:
        clash = get_school_class_by_code(db, new_code, school_id=current_user.school_id, academic_year_id=new_year_id)
        if clash and clash.id != school_class.id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="Class code already exists in this academic year"
            )
    return update_school_class(db, school_class, data)


@router.delete("/{class_id}", response_model=SchoolClassResponse)
def delete_existing_class(
    class_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("delete_class"))
):
    school_class = get_school_class(db, class_id)
    if not school_class or school_class.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Class not found")
    from app.models.exam import Exam
    from app.models.student import Student

    if db.query(Student.id).filter(Student.class_id == class_id).first():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Cannot delete: class still has enrolled students"
        )
    if db.query(Exam.id).filter(Exam.class_id == class_id).first():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Cannot delete: class has exams and results history"
        )
    delete_school_class(db, school_class)
    return school_class
