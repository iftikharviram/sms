from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_permission
from app.crud.teacher_subject_assignment import (
    assignment_exists,
    create_assignment,
    delete_assignment,
    get_assignment,
    get_assignments,
    update_assignment,
)
from app.models.user import User
from app.schemas.teacher_subject_assignment import (
    TeacherSubjectAssignmentCreate,
    TeacherSubjectAssignmentResponse,
    TeacherSubjectAssignmentUpdate,
)

router = APIRouter(prefix="/teacher-subjects", tags=["Teacher Subjects"])


def _to_response(assignment) -> TeacherSubjectAssignmentResponse:
    resp = TeacherSubjectAssignmentResponse.model_validate(assignment)
    resp.teacher_name = (
        f"{assignment.teacher.first_name} {assignment.teacher.last_name}" if assignment.teacher else None
    )
    resp.subject_name = assignment.subject.name if assignment.subject else None
    resp.class_name = assignment.school_class.name if assignment.school_class else None
    resp.section_name = assignment.section.name if assignment.section else None
    resp.preferred_room_name = assignment.preferred_room.room_name if assignment.preferred_room else None
    return resp


@router.get("/", response_model=list[TeacherSubjectAssignmentResponse])
def list_teacher_subjects(
    teacher_id: int | None = Query(default=None),
    subject_id: int | None = Query(default=None),
    class_id: int | None = Query(default=None),
    section_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_teachersubject")),
):
    assignments = get_assignments(
        db,
        school_id=current_user.school_id,
        teacher_id=teacher_id,
        subject_id=subject_id,
        class_id=class_id,
        section_id=section_id,
    )
    return [_to_response(a) for a in assignments]


@router.post("/", response_model=TeacherSubjectAssignmentResponse, status_code=status.HTTP_201_CREATED)
def create_new_assignment(
    data: TeacherSubjectAssignmentCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_teachersubject")),
):
    if assignment_exists(
        db,
        school_id=current_user.school_id,
        teacher_id=data.teacher_id,
        subject_id=data.subject_id,
        class_id=data.class_id,
        section_id=data.section_id,
    ):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Assignment already exists")
    assignment = create_assignment(db, data, school_id=current_user.school_id)
    return _to_response(get_assignment(db, assignment.id))


@router.patch("/{assignment_id}", response_model=TeacherSubjectAssignmentResponse)
def update_existing_assignment(
    assignment_id: int,
    data: TeacherSubjectAssignmentUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_teachersubject")),
):
    assignment = get_assignment(db, assignment_id)
    if not assignment or assignment.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assignment not found")
    return _to_response(update_assignment(db, assignment, data))


@router.delete("/{assignment_id}", response_model=TeacherSubjectAssignmentResponse)
def delete_existing_assignment(
    assignment_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("delete_teachersubject")),
):
    assignment = get_assignment(db, assignment_id)
    if not assignment or assignment.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assignment not found")
    delete_assignment(db, assignment)
    return _to_response(assignment)
