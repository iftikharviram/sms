from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_permission
from app.crud.academic_year import get_current_academic_year
from app.crud.fee_assignment import (
    delete_fee_assignment,
    get_fee_assignment,
    get_student_fee_assignments,
    update_fee_assignment,
)
from app.crud.fee_operations import assign_fees_from_group, generate_initial_invoices
from app.crud.student import get_student
from app.models.user import User
from app.schemas.fee_operations import AssignFeesResult
from app.schemas.student_fee_assignment import (
    AssignFeesRequest,
    StudentFeeAssignmentResponse,
    StudentFeeAssignmentUpdate,
)

router = APIRouter(prefix="/fee-assignments", tags=["Student Fee Assignments"])


def _to_response(assignment) -> StudentFeeAssignmentResponse:
    resp = StudentFeeAssignmentResponse.model_validate(assignment)
    resp.fee_head_name = assignment.fee_head.name if assignment.fee_head else None
    return resp


@router.get("/", response_model=list[StudentFeeAssignmentResponse])
def list_fee_assignments(
    student_id: int | None = None,
    academic_year_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_feeassignment")),
):
    assignments = get_student_fee_assignments(
        db, student_id=student_id, school_id=current_user.school_id, academic_year_id=academic_year_id
    )
    return [_to_response(a) for a in assignments]


@router.get("/{assignment_id}", response_model=StudentFeeAssignmentResponse)
def read_fee_assignment(
    assignment_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_feeassignment")),
):
    assignment = get_fee_assignment(db, assignment_id)
    if not assignment or assignment.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Fee assignment not found")
    return _to_response(assignment)


@router.patch("/{assignment_id}", response_model=StudentFeeAssignmentResponse)
def update_existing_fee_assignment(
    assignment_id: int,
    data: StudentFeeAssignmentUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_feeassignment")),
):
    assignment = get_fee_assignment(db, assignment_id)
    if not assignment or assignment.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Fee assignment not found")
    return _to_response(update_fee_assignment(db, assignment, data))


@router.delete("/{assignment_id}", response_model=StudentFeeAssignmentResponse)
def delete_existing_fee_assignment(
    assignment_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("delete_feeassignment")),
):
    assignment = get_fee_assignment(db, assignment_id)
    if not assignment or assignment.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Fee assignment not found")
    delete_fee_assignment(db, assignment)
    return _to_response(assignment)


@router.post("/students/{student_id}/assign", response_model=AssignFeesResult)
def assign_fees_to_student(
    student_id: int,
    data: AssignFeesRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_feeassignment")),
):
    student = get_student(db, student_id)
    if not student or student.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Student not found")

    academic_year = get_current_academic_year(db, school_id=current_user.school_id)
    if not academic_year:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No current academic year set. Please provide academic_year_id.",
        )
    academic_year_id = data.academic_year_id or academic_year.id

    assignments = assign_fees_from_group(db, student, academic_year_id, current_user.school_id)
    result = AssignFeesResult(
        student_id=student.id,
        assigned=len(assignments),
        assignments=[a.id for a in assignments],
        invoices_generated=0,
    )
    if data.generate_initial:
        gen = generate_initial_invoices(db, student.id, academic_year_id, current_user.school_id)
        result.invoices_generated = gen.created
    return result
