from datetime import date
from calendar import monthrange

from sqlalchemy.orm import Session

from app.models.employee import EmployeeLeave, EmployeeSalary, EmployeeSalaryPolicy
from app.models.teacher import Teacher
from app.models.teacher_attendance import TeacherAttendance
from app.schemas.employee import EmployeeLeaveCreate, EmployeeSalaryPolicyUpdate


# --- Policy ---

def get_salary_policy(db: Session, school_id: int) -> EmployeeSalaryPolicy | None:
    return db.query(EmployeeSalaryPolicy).filter(EmployeeSalaryPolicy.school_id == school_id).first()


def get_or_create_salary_policy(db: Session, school_id: int) -> EmployeeSalaryPolicy:
    policy = get_salary_policy(db, school_id)
    if not policy:
        policy = EmployeeSalaryPolicy(school_id=school_id)
        db.add(policy)
        db.commit()
        db.refresh(policy)
    return policy


def update_salary_policy(db: Session, policy: EmployeeSalaryPolicy, data: EmployeeSalaryPolicyUpdate) -> EmployeeSalaryPolicy:
    update_data = data.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(policy, field, value)
    db.commit()
    db.refresh(policy)
    return policy


# --- Employee Leave ---

def create_employee_leave(db: Session, data: EmployeeLeaveCreate, school_id: int, applied_by: int | None = None) -> EmployeeLeave:
    existing = db.query(EmployeeLeave).filter(
        EmployeeLeave.teacher_id == data.teacher_id,
        EmployeeLeave.from_date == data.from_date,
    ).first()
    if existing:
        raise ValueError("A leave already exists for this teacher on the given date")
    leave = EmployeeLeave(**data.model_dump(), school_id=school_id, applied_by=applied_by)
    db.add(leave)
    db.commit()
    db.refresh(leave)
    return leave


def get_employee_leave(db: Session, leave_id: int) -> EmployeeLeave | None:
    return db.query(EmployeeLeave).filter(EmployeeLeave.id == leave_id).first()


def get_employee_leaves(db: Session, school_id: int, teacher_id: int | None = None,
                        status: str | None = None, from_date: date | None = None,
                        to_date: date | None = None, skip: int = 0, limit: int = 100) -> list[EmployeeLeave]:
    query = db.query(EmployeeLeave).filter(EmployeeLeave.school_id == school_id)
    if teacher_id is not None:
        query = query.filter(EmployeeLeave.teacher_id == teacher_id)
    if status is not None:
        query = query.filter(EmployeeLeave.status == status)
    if from_date is not None:
        query = query.filter(EmployeeLeave.from_date >= from_date)
    if to_date is not None:
        query = query.filter(EmployeeLeave.to_date <= to_date)
    return query.order_by(EmployeeLeave.created_at.desc()).offset(skip).limit(limit).all()


def update_employee_leave(db: Session, leave: EmployeeLeave, status: str, reviewed_by: int | None = None,
                          review_remarks: str | None = None) -> EmployeeLeave:
    from datetime import datetime, UTC
    leave.status = status
    leave.reviewed_by = reviewed_by
    leave.reviewed_at = datetime.now(UTC)
    if review_remarks is not None:
        leave.review_remarks = review_remarks
    db.commit()
    db.refresh(leave)
    return leave


def get_approved_leave_days(db: Session, teacher_id: int, year: int, month: int) -> int:
    """Count approved leave days for a teacher in a given month."""
    last_day = monthrange(year, month)[1]
    start = date(year, month, 1)
    end = date(year, month, last_day)
    leaves = db.query(EmployeeLeave).filter(
        EmployeeLeave.teacher_id == teacher_id,
        EmployeeLeave.status == "approved",
        EmployeeLeave.from_date <= end,
        EmployeeLeave.to_date >= start,
    ).all()
    total_days = 0
    for leave in leaves:
        l_start = max(leave.from_date, start)
        l_end = min(leave.to_date, end)
        total_days += (l_end - l_start).days + 1
    return total_days


# --- Salary Calculation ---

def _resolve_allowance_amount(item: dict, base_salary: float) -> float:
    """Resolve a single allowance/deduction item to a fixed amount."""
    if item.get("type") == "percentage":
        return base_salary * (item.get("percentage", 0) or 0) / 100
    return item.get("amount", 0) or 0


def _check_increment(policy: EmployeeSalaryPolicy, teacher: Teacher, year: int, month: int) -> float:
    """Check if annual increment should be applied and return the new base salary."""
    if not policy.annual_increment_enabled or policy.annual_increment_percentage <= 0:
        return teacher.base_salary if hasattr(teacher, 'base_salary') and teacher.base_salary else 0
    inc_month = policy.increment_effective_month or 1
    inc_day = policy.increment_effective_day or 1
    if month == inc_month:
        base = teacher.base_salary if hasattr(teacher, 'base_salary') and teacher.base_salary else 0
        return base * (1 + policy.annual_increment_percentage / 100)
    return teacher.base_salary if hasattr(teacher, 'base_salary') and teacher.base_salary else 0


def calculate_salary(db: Session, teacher_id: int, month: int, year: int, school_id: int) -> EmployeeSalary:
    """Calculate salary with full breakdown."""
    policy = get_or_create_salary_policy(db, school_id)
    teacher = db.query(Teacher).filter(Teacher.id == teacher_id).first()
    if not teacher:
        raise ValueError("Teacher not found")

    last_day = monthrange(year, month)[1]
    start_date = date(year, month, 1)
    end_date = date(year, month, last_day)

    # Attendance records
    attendance_records = db.query(TeacherAttendance).filter(
        TeacherAttendance.teacher_id == teacher_id,
        TeacherAttendance.school_id == school_id,
        TeacherAttendance.date >= start_date,
        TeacherAttendance.date <= end_date,
    ).all()

    present_days = sum(1 for a in attendance_records if a.status == "present")
    absent_days = sum(1 for a in attendance_records if a.status == "absent")
    late_days = sum(1 for a in attendance_records if a.status == "late")
    leave_days = get_approved_leave_days(db, teacher_id, year, month)

    # Base salary (with increment check)
    base_salary = _check_increment(policy, teacher, year, month)
    if base_salary == 0:
        base_salary = teacher.base_salary if hasattr(teacher, 'base_salary') and teacher.base_salary else 0

    # Calculate allowances
    policy_allowances = policy.allowances or []
    allowances = []
    total_allowances = 0.0
    for item in policy_allowances:
        amt = _resolve_allowance_amount(item, base_salary)
        if amt > 0:
            allowances.append({"name": item.get("name", "Allowance"), "amount": round(amt, 2)})
            total_allowances += amt

    gross_salary = base_salary + total_allowances

    # Calculate deductions
    policy_deductions = policy.deductions or []
    deductions = []
    total_deductions = 0.0
    for item in policy_deductions:
        amt = _resolve_allowance_amount(item, gross_salary)
        if amt > 0:
            deductions.append({"name": item.get("name", "Deduction"), "amount": round(amt, 2)})
            total_deductions += amt

    # Attendance-based deductions
    allowed_leaves = policy.allowed_leaves or 1
    lates_per_leave = policy.lates_per_leave or 3
    working_days = policy.working_days_per_month or 26
    per_day_salary = gross_salary / working_days if working_days > 0 else 0

    extra_leaves = max(0, leave_days - allowed_leaves)
    late_equivalent = late_days // lates_per_leave if lates_per_leave > 0 else 0
    attendance_deducted_days = extra_leaves + late_equivalent
    attendance_deduction = attendance_deducted_days * per_day_salary

    # Annual increment applied
    increment_applied = base_salary - (teacher.base_salary if hasattr(teacher, 'base_salary') and teacher.base_salary else 0)

    net_salary = max(0, gross_salary - total_deductions - attendance_deduction)

    # Upsert
    existing = db.query(EmployeeSalary).filter(
        EmployeeSalary.teacher_id == teacher_id,
        EmployeeSalary.month == month,
        EmployeeSalary.year == year,
    ).first()

    data = dict(
        base_salary=round(base_salary, 2),
        allowances=allowances,
        total_allowances=round(total_allowances, 2),
        gross_salary=round(gross_salary, 2),
        deductions=deductions,
        total_deductions=round(total_deductions, 2),
        total_working_days=working_days,
        present_days=present_days,
        absent_days=absent_days,
        late_days=late_days,
        leaves_taken=leave_days,
        leaves_allowed=allowed_leaves,
        attendance_deducted_days=attendance_deducted_days,
        attendance_deduction=round(attendance_deduction, 2),
        increment_applied=round(max(0, increment_applied), 2),
        net_salary=round(net_salary, 2),
        school_id=school_id,
    )

    if existing:
        for k, v in data.items():
            setattr(existing, k, v)
        db.commit()
        db.refresh(existing)
        return existing

    salary = EmployeeSalary(teacher_id=teacher_id, month=month, year=year, **data)
    db.add(salary)
    db.commit()
    db.refresh(salary)
    return salary


def get_employee_salaries(db: Session, school_id: int, month: int | None = None,
                          year: int | None = None, teacher_id: int | None = None,
                          skip: int = 0, limit: int = 100) -> list[EmployeeSalary]:
    query = db.query(EmployeeSalary).filter(EmployeeSalary.school_id == school_id)
    if month is not None:
        query = query.filter(EmployeeSalary.month == month)
    if year is not None:
        query = query.filter(EmployeeSalary.year == year)
    if teacher_id is not None:
        query = query.filter(EmployeeSalary.teacher_id == teacher_id)
    return query.order_by(EmployeeSalary.year.desc(), EmployeeSalary.month.desc()).offset(skip).limit(limit).all()


def get_employee_salary(db: Session, salary_id: int) -> EmployeeSalary | None:
    return db.query(EmployeeSalary).filter(EmployeeSalary.id == salary_id).first()


def finalize_salary(db: Session, salary: EmployeeSalary) -> EmployeeSalary:
    salary.is_finalized = True
    db.commit()
    db.refresh(salary)
    return salary
