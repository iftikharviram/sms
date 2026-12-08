from datetime import date

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, require_any_permission, require_permission
from app.crud.employee import (
    calculate_salary,
    create_employee_leave,
    finalize_salary,
    get_employee_leave,
    get_employee_leaves,
    get_employee_salaries,
    get_employee_salary,
    get_or_create_salary_policy,
    update_employee_leave,
    update_salary_policy,
)
from app.crud.teacher import (
    create_teacher,
    delete_teacher,
    get_teacher,
    get_teacher_by_employee_id,
    get_teachers,
    update_teacher,
)
from app.models.user import User
from app.schemas.employee import (
    EmployeeLeaveCreate,
    EmployeeLeaveResponse,
    EmployeeLeaveUpdate,
    EmployeeSalaryCalculateRequest,
    EmployeeSalaryPolicyResponse,
    EmployeeSalaryPolicyUpdate,
    EmployeeSalaryResponse,
)
from app.schemas.teacher import TeacherCreate, TeacherResponse, TeacherUpdate

router = APIRouter(prefix="/employee", tags=["Employee Management"])


def _own_teacher_id(db: Session, user: User) -> int | None:
    """The teacher row this login belongs to (None when it is not a teacher)."""
    from app.services.leave import get_teacher_for_user

    teacher = get_teacher_for_user(db, user.id)
    return teacher.id if teacher else None


def _is_admin(user: User) -> bool:
    return bool(user.is_superuser or user.has_role("Admin"))


def _is_admin_or_principal(user: User) -> bool:
    """The two logins that manage the staff: School Admin and Principal.

    Staff leave is filed by teachers for themselves and decided from the top -
    the principal reviews the queue, the School Admin overrides everything.
    Teachers still hit the ``_is_admin`` gates below, so their own leave stays
    self-service only.
    """
    return _is_admin(user) or user.has_role("Principal")


def _has(user: User, codename: str) -> bool:
    return user.has_permission(codename)


def _may_prepare_payroll(user: User) -> bool:
    """Admins and the Accountant Portal's payroll preparers may build a sheet."""
    return _is_admin(user) or user.is_superuser or _has(user, "manage_payroll")


# These three reads MUST be declared before /{employee_id}, otherwise the
# single-segment path parameter swallows them (a teacher would get 403 and an
# admin a 422 "input should be a valid integer" for "salaries").
@router.get("/policy", response_model=EmployeeSalaryPolicyResponse)
def get_policy(db: Session = Depends(get_db), current_user: User = Depends(require_permission("view_employeesalary"))):
    if not current_user.school_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No school assigned")
    policy = get_or_create_salary_policy(db, current_user.school_id)
    return policy


@router.get("/leaves", response_model=list[EmployeeLeaveResponse])
def list_leaves(
    teacher_id: int | None = None,
    leave_status: str | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_leaveapplication")),
):
    if not current_user.school_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No school assigned")
    if not _is_admin_or_principal(current_user):
        # A teacher only ever reads (and files) THEIR OWN staff leave.
        own = _own_teacher_id(db, current_user)
        if own is None:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only teachers can view staff leave")
        teacher_id = own
    leaves = get_employee_leaves(
        db,
        school_id=current_user.school_id,
        teacher_id=teacher_id,
        status=leave_status,
        from_date=from_date,
        to_date=to_date,
        skip=skip,
        limit=limit,
    )
    result = []
    for leave in leaves:
        resp = EmployeeLeaveResponse.model_validate(leave)
        if leave.teacher:
            resp.teacher_name = f"{leave.teacher.first_name} {leave.teacher.last_name}"
        result.append(resp)
    return result


@router.get("/salaries", response_model=list[EmployeeSalaryResponse])
def list_salaries(
    month: int | None = None,
    year: int | None = None,
    teacher_id: int | None = None,
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_any_permission("view_employeesalary", "view_ownsalary")),
):
    if not current_user.school_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No school assigned")
    if not _is_admin(current_user) and not _has(current_user, "view_payroll"):
        # Salary is confidential: a teacher only ever reads their own payslips.
        own = _own_teacher_id(db, current_user)
        if own is None:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No salary record for this login")
        teacher_id = own
    salaries = get_employee_salaries(
        db,
        school_id=current_user.school_id,
        month=month,
        year=year,
        teacher_id=teacher_id,
        skip=skip,
        limit=limit,
    )
    result = []
    for sal in salaries:
        resp = EmployeeSalaryResponse.model_validate(sal)
        if sal.teacher:
            resp.teacher_name = f"{sal.teacher.first_name} {sal.teacher.last_name}"
        result.append(resp)
    return result


# --- Employee CRUD (manages teacher records) ---


@router.get("/list", response_model=list[TeacherResponse])
def list_employees(
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_employee")),
):
    return get_teachers(db, skip=skip, limit=limit, school_id=current_user.school_id)


@router.get("/{employee_id}", response_model=TeacherResponse)
def get_employee(
    employee_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("view_employee"))
):
    teacher = get_teacher(db, employee_id)
    if not teacher or teacher.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found")
    return teacher


@router.post("/", response_model=TeacherResponse, status_code=status.HTTP_201_CREATED)
def create_new_employee(
    data: TeacherCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_employee")),
):
    if get_teacher_by_employee_id(db, data.employee_id, school_id=current_user.school_id):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Employee ID already exists")
    if data.user_id is not None:
        linked_user = db.query(User).filter(User.id == data.user_id).first()
        if not linked_user:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Linked user does not exist")
        if linked_user.school_id != current_user.school_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="Linked user belongs to a different school"
            )
        if db.query(User).filter(User.id == data.user_id).first():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="User is already linked to another employee"
            )
    return create_teacher(db, data, school_id=current_user.school_id)


# --- Salary Policy (declared before /{employee_id} so "policy" is never read
# as an employee id) ---


@router.patch("/policy", response_model=EmployeeSalaryPolicyResponse)
def update_policy(
    data: EmployeeSalaryPolicyUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_employeesalary")),
):
    if not current_user.school_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No school assigned")
    policy = get_or_create_salary_policy(db, current_user.school_id)
    return update_salary_policy(db, policy, data)


@router.patch("/{employee_id}", response_model=TeacherResponse)
def update_existing_employee(
    employee_id: int,
    data: TeacherUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_employee")),
):
    teacher = get_teacher(db, employee_id)
    if not teacher or teacher.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found")
    return update_teacher(db, teacher, data)


@router.delete("/{employee_id}", response_model=TeacherResponse)
def delete_existing_employee(
    employee_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_permission("delete_employee"))
):
    teacher = get_teacher(db, employee_id)
    if not teacher or teacher.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found")
    from app.models.homework import Homework
    from app.models.teacher_attendance import TeacherAttendance
    from app.models.timetable_entry import TimetableEntry

    history = {
        "timetable entries": db.query(TimetableEntry.id).filter(TimetableEntry.teacher_id == employee_id).first(),
        "homework": db.query(Homework.id).filter(Homework.teacher_id == employee_id).first(),
        "attendance": db.query(TeacherAttendance.id).filter(TeacherAttendance.teacher_id == employee_id).first(),
    }
    attached = [k for k, found in history.items() if found]
    if attached:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot delete: employee has {', '.join(attached)}. Mark the employee inactive instead.",
        )
    delete_teacher(db, teacher)
    return teacher


# --- Employee Leave ---


@router.post("/leaves", response_model=EmployeeLeaveResponse, status_code=status.HTTP_201_CREATED)
def create_leave(
    data: EmployeeLeaveCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_leaveapplication")),
):
    if not current_user.school_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No school assigned")
    if not _is_admin(current_user):
        # Staff leave may only be filed for yourself - never for a colleague.
        own = _own_teacher_id(db, current_user)
        if own is None or data.teacher_id != own:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You can only apply for your own leave")
    teacher = get_teacher(db, data.teacher_id)
    if not teacher or teacher.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Teacher not found")
    if data.from_date > data.to_date:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="From date must be before to date")
    try:
        leave = create_employee_leave(db, data, school_id=current_user.school_id, applied_by=current_user.id)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    resp = EmployeeLeaveResponse.model_validate(leave)
    if leave.teacher:
        resp.teacher_name = f"{leave.teacher.first_name} {leave.teacher.last_name}"
    return resp


@router.patch("/leaves/{leave_id}", response_model=EmployeeLeaveResponse)
def update_leave_status(
    leave_id: int,
    data: EmployeeLeaveUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("review_leaveapplication")),
):
    if not _is_admin_or_principal(current_user):
        # Approving staff leave is the principal's job (or the School Admin's),
        # never a teacher's - teachers hold the permission but fail this gate.
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Only the Principal or School Admin can review staff leave"
        )
    leave = get_employee_leave(db, leave_id)
    if not leave or leave.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Leave not found")
    if data.status not in ("approved", "rejected"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Status must be 'approved' or 'rejected'")
    leave = update_employee_leave(
        db, leave, status=data.status, reviewed_by=current_user.id, review_remarks=data.review_remarks
    )
    resp = EmployeeLeaveResponse.model_validate(leave)
    if leave.teacher:
        resp.teacher_name = f"{leave.teacher.first_name} {leave.teacher.last_name}"
    return resp


# --- Employee Salary ---


@router.post("/salaries/calculate", response_model=list[EmployeeSalaryResponse])
def calculate_salaries(
    data: EmployeeSalaryCalculateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("create_employeesalary")),
):
    if not _may_prepare_payroll(current_user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only admin can calculate salaries")
    if not current_user.school_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No school assigned")
    if data.month < 1 or data.month > 12:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid month")

    from app.crud.teacher import get_teachers

    teachers = get_teachers(db, school_id=current_user.school_id)
    teacher_ids = data.teacher_ids or [t.id for t in teachers]

    results = []
    for tid in teacher_ids:
        teacher = get_teacher(db, tid)
        if teacher and teacher.school_id == current_user.school_id:
            try:
                sal = calculate_salary(db, tid, data.month, data.year, current_user.school_id)
                resp = EmployeeSalaryResponse.model_validate(sal)
                resp.teacher_name = f"{teacher.first_name} {teacher.last_name}"
                results.append(resp)
            except Exception:
                continue
    return results


@router.post("/salaries/{salary_id}/finalize", response_model=EmployeeSalaryResponse)
def finalize_salary_endpoint(
    salary_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("update_employeesalary")),
):
    if not (_is_admin(current_user) or _has(current_user, "approve_payroll")):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only admin can finalize salaries")
    salary = get_employee_salary(db, salary_id)
    if not salary or salary.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Salary record not found")
    if salary.is_finalized:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Salary already finalized")
    salary = finalize_salary(db, salary)
    resp = EmployeeSalaryResponse.model_validate(salary)
    if salary.teacher:
        resp.teacher_name = f"{salary.teacher.first_name} {salary.teacher.last_name}"
    return resp
