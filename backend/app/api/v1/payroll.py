"""Monthly payroll: sheet -> approval -> payment -> payslip.

The accountant prepares and pays; the principal approves. Salary STRUCTURES
(base salary, policy) stay with authorized admin users - nothing here edits
them, it only reads what `calculate` produced.
"""

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_permission
from app.crud.employee import get_employee_salaries
from app.models.employee import EmployeeSalary
from app.models.payroll import PayrollRun, SalaryPayment
from app.models.school import School
from app.models.user import User
from app.schemas.payroll import (
    PayrollRunCreate,
    PayrollRunDetail,
    PayrollRunResponse,
    PayrollSheetRow,
    PayslipResponse,
    SalaryPaymentCreate,
    SalaryPaymentResponse,
    SalaryPaymentReverse,
)
from app.services.approvals import create_approval
from app.services.ledger import audit, post_salary_payment, reverse_source
from app.services.payslip_pdf import build_payslip_pdf

router = APIRouter(prefix="/payroll", tags=["Payroll"])

PAY_METHODS = ("cash", "bank", "cheque", "online", "other")


# ------------------------------- helpers ---------------------------------- #


def _user_name(user: User | None) -> str | None:
    if not user:
        return None
    return f"{user.first_name} {user.last_name}".strip()


def _run_response(db: Session, run: PayrollRun) -> PayrollRunResponse:
    response = PayrollRunResponse.model_validate(run)
    response.prepared_by_name = _user_name(run.preparer)
    response.approved_by_name = _user_name(run.approver)
    response.employee_count = (
        db.query(EmployeeSalary)
        .filter(
            EmployeeSalary.school_id == run.school_id,
            EmployeeSalary.month == run.month,
            EmployeeSalary.year == run.year,
        )
        .count()
    )
    return response


def _load_run(db: Session, run_id: int, school_id: int) -> PayrollRun:
    run = db.get(PayrollRun, run_id)
    if not run or run.school_id != school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Payroll run not found")
    return run


def _sheet_rows(db: Session, run: PayrollRun) -> list[PayrollSheetRow]:
    salaries = get_employee_salaries(db, school_id=run.school_id, month=run.month, year=run.year, limit=1000)
    payments: dict[int, SalaryPayment] = {}
    for payment in (
        db.query(SalaryPayment)
        .filter(
            SalaryPayment.school_id == run.school_id,
            SalaryPayment.payroll_run_id == run.id,
            SalaryPayment.status == "paid",
        )
        .all()
    ):
        if payment.salary_id is not None:
            payments[payment.salary_id] = payment

    rows: list[PayrollSheetRow] = []
    for salary in salaries:
        payment = payments.get(salary.id)
        rows.append(
            PayrollSheetRow(
                salary_id=salary.id,
                teacher_id=salary.teacher_id,
                teacher_name=_user_name_user(salary.teacher),
                base_salary=salary.base_salary,
                allowances=salary.allowances or [],
                total_allowances=salary.total_allowances,
                gross_salary=salary.gross_salary,
                deductions=salary.deductions or [],
                total_deductions=salary.total_deductions,
                attendance_deduction=salary.attendance_deduction,
                net_salary=salary.net_salary,
                is_finalized=salary.is_finalized,
                paid_amount=payment.amount if payment else 0.0,
                payment_id=payment.id if payment else None,
                payment_date=payment.payment_date if payment else None,
                payment_method=payment.payment_method if payment else None,
                payment_status=payment.status if payment else None,
            )
        )
    return rows


def _user_name_user(teacher) -> str | None:
    if not teacher:
        return None
    return f"{teacher.first_name} {teacher.last_name}".strip()


def _recalculate_totals(db: Session, run: PayrollRun) -> None:
    salaries = get_employee_salaries(db, school_id=run.school_id, month=run.month, year=run.year, limit=1000)
    run.total_gross = round(sum(s.gross_salary for s in salaries), 2)
    run.total_deductions = round(sum(s.total_deductions + s.attendance_deduction for s in salaries), 2)
    run.total_net = round(sum(s.net_salary for s in salaries), 2)
    paid = (
        db.query(SalaryPayment)
        .filter(
            SalaryPayment.school_id == run.school_id,
            SalaryPayment.payroll_run_id == run.id,
            SalaryPayment.status == "paid",
        )
        .all()
    )
    run.total_paid = round(sum(p.amount for p in paid), 2)


# --------------------------------- runs ----------------------------------- #


@router.get("/runs", response_model=list[PayrollRunResponse])
def list_runs(
    month: int | None = Query(default=None, ge=1, le=12),
    year: int | None = None,
    status_filter: str | None = Query(default=None, alias="status", pattern="^(draft|submitted|approved|paid)$"),
    skip: int = 0,
    limit: int = 50,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_payroll")),
):
    query = db.query(PayrollRun).filter(PayrollRun.school_id == current_user.school_id)
    if month is not None:
        query = query.filter(PayrollRun.month == month)
    if year is not None:
        query = query.filter(PayrollRun.year == year)
    if status_filter:
        query = query.filter(PayrollRun.status == status_filter)
    runs = query.order_by(PayrollRun.year.desc(), PayrollRun.month.desc()).offset(skip).limit(limit).all()
    return [_run_response(db, run) for run in runs]


@router.post("/runs", response_model=PayrollRunResponse, status_code=status.HTTP_201_CREATED)
def create_run(
    data: PayrollRunCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("manage_payroll")),
):
    existing = (
        db.query(PayrollRun)
        .filter(
            PayrollRun.school_id == current_user.school_id,
            PayrollRun.month == data.month,
            PayrollRun.year == data.year,
        )
        .first()
    )
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A payroll run for this month already exists")
    salaries = get_employee_salaries(db, school_id=current_user.school_id, month=data.month, year=data.year, limit=1000)
    if not salaries:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No salary sheet for this month yet - calculate salaries first",
        )
    run = PayrollRun(
        school_id=current_user.school_id,
        month=data.month,
        year=data.year,
        status="draft",
        notes=data.notes,
        prepared_by=current_user.id,
        total_gross=round(sum(s.gross_salary for s in salaries), 2),
        total_deductions=round(sum(s.total_deductions + s.attendance_deduction for s in salaries), 2),
        total_net=round(sum(s.net_salary for s in salaries), 2),
    )
    db.add(run)
    audit(
        db,
        current_user.school_id,
        current_user.id,
        "payroll.created",
        "payroll_run",
        None,
        f"{data.year}-{data.month:02d} net {run.total_net}",
    )
    db.commit()
    db.refresh(run)
    return _run_response(db, run)


@router.get("/runs/{run_id}", response_model=PayrollRunDetail)
def read_run(
    run_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_payroll")),
):
    run = _load_run(db, run_id, current_user.school_id)
    detail = PayrollRunDetail.model_validate(_run_response(db, run))
    detail.rows = _sheet_rows(db, run)
    payments = (
        db.query(SalaryPayment)
        .filter(SalaryPayment.school_id == current_user.school_id, SalaryPayment.payroll_run_id == run.id)
        .order_by(SalaryPayment.id.desc())
        .all()
    )
    detail.payments = [_payment_response(payment) for payment in payments]
    return detail


@router.post("/runs/{run_id}/submit", response_model=PayrollRunResponse)
def submit_run(
    run_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("manage_payroll")),
):
    run = _load_run(db, run_id, current_user.school_id)
    if run.status != "draft":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Only draft runs can be submitted")
    _recalculate_totals(db, run)
    run.status = "submitted"
    school = db.get(School, current_user.school_id)
    if school is None or school.payroll_requires_approval:
        create_approval(
            db,
            school_id=current_user.school_id,
            subject_type="payroll",
            subject_id=run.id,
            title=f"Payroll {run.year}-{run.month:02d}",
            amount=run.total_net,
            threshold=None,
            requested_by=current_user.id,
        )
    audit(
        db,
        current_user.school_id,
        current_user.id,
        "payroll.submitted",
        "payroll_run",
        run.id,
        f"net {run.total_net}",
    )
    db.commit()
    db.refresh(run)
    return _run_response(db, run)


@router.post("/runs/{run_id}/approve", response_model=PayrollRunResponse)
def approve_run(
    run_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("approve_payroll")),
):
    from datetime import UTC, datetime

    from app.models.financial import FinancialApproval
    from app.services.approvals import ApprovalError, decide

    run = _load_run(db, run_id, current_user.school_id)
    approval = (
        db.query(FinancialApproval)
        .filter(
            FinancialApproval.school_id == current_user.school_id,
            FinancialApproval.subject_type == "payroll",
            FinancialApproval.subject_id == run.id,
            FinancialApproval.status == "pending",
        )
        .first()
    )
    if approval is None:
        # Runs submitted while approval is switched off have no queue entry.
        if run.status != "submitted":
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Nothing to approve")
        run.status = "approved"
        run.approved_by = current_user.id
        run.approved_at = datetime.now(UTC)
        audit(db, current_user.school_id, current_user.id, "payroll.approved", "payroll_run", run.id, None)
        db.commit()
        db.refresh(run)
        return _run_response(db, run)
    try:
        decide(db, approval, current_user, "approved", note=None)
    except ApprovalError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    db.commit()
    db.refresh(run)
    return _run_response(db, run)


@router.post("/runs/{run_id}/pay", response_model=PayrollRunDetail)
def pay_run(
    run_id: int,
    data: SalaryPaymentCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("pay_salary")),
):
    if data.payment_method not in PAY_METHODS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"payment_method must be one of {', '.join(PAY_METHODS)}",
        )
    run = _load_run(db, run_id, current_user.school_id)
    school = db.get(School, current_user.school_id)
    requires_approval = school is None or school.payroll_requires_approval
    if requires_approval and run.status not in ("approved", "paid"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This payroll run must be approved before salaries can be paid",
        )
    if not requires_approval and run.status == "draft":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Submit the payroll run before paying")

    salaries = get_employee_salaries(db, school_id=current_user.school_id, month=run.month, year=run.year, limit=1000)
    wanted = set(data.salary_ids) if data.salary_ids else {s.id for s in salaries}
    already_paid: dict[int, float] = {}
    for payment in (
        db.query(SalaryPayment)
        .filter(
            SalaryPayment.school_id == current_user.school_id,
            SalaryPayment.payroll_run_id == run.id,
            SalaryPayment.status == "paid",
        )
        .all()
    ):
        if payment.salary_id is not None:
            already_paid[payment.salary_id] = already_paid.get(payment.salary_id, 0.0) + payment.amount

    created: list[SalaryPayment] = []
    for salary in salaries:
        if salary.id not in wanted:
            continue
        due = round(salary.net_salary - already_paid.get(salary.id, 0.0), 2)
        if due <= 0:
            continue
        payment = SalaryPayment(
            school_id=current_user.school_id,
            payroll_run_id=run.id,
            salary_id=salary.id,
            teacher_id=salary.teacher_id,
            payment_date=data.payment_date,
            amount=due,
            payment_method=data.payment_method,
            reference=data.reference,
            remarks=data.remarks,
            status="paid",
            paid_by=current_user.id,
        )
        db.add(payment)
        db.flush()
        post_salary_payment(db, payment, entered_by=current_user.id)
        created.append(payment)

    if not created:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Nothing left to pay for this run")

    _recalculate_totals(db, run)
    if run.total_paid >= run.total_net - 1e-9:
        run.status = "paid"
    audit(
        db,
        current_user.school_id,
        current_user.id,
        "payroll.paid",
        "payroll_run",
        run.id,
        f"{len(created)} payment(s) totalling {sum(p.amount for p in created)}",
    )
    db.commit()
    db.refresh(run)
    return read_run(run_id, db=db, current_user=current_user)


# ------------------------------- payments --------------------------------- #


def _payment_response(payment: SalaryPayment) -> SalaryPaymentResponse:
    response = SalaryPaymentResponse.model_validate(payment)
    if payment.teacher:
        response.teacher_name = f"{payment.teacher.first_name} {payment.teacher.last_name}".strip()
    response.paid_by_name = _user_name(payment.payer)
    return response


@router.get("/payments", response_model=list[SalaryPaymentResponse])
def list_payments(
    month: int | None = Query(default=None, ge=1, le=12),
    year: int | None = None,
    teacher_id: int | None = None,
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_payroll")),
):
    query = db.query(SalaryPayment).filter(SalaryPayment.school_id == current_user.school_id)
    if month is not None or year is not None:
        query = query.join(PayrollRun, PayrollRun.id == SalaryPayment.payroll_run_id)
        if month is not None:
            query = query.filter(PayrollRun.month == month)
        if year is not None:
            query = query.filter(PayrollRun.year == year)
    if teacher_id is not None:
        query = query.filter(SalaryPayment.teacher_id == teacher_id)
    rows = query.order_by(SalaryPayment.id.desc()).offset(skip).limit(limit).all()
    return [_payment_response(row) for row in rows]


@router.post("/payments/{payment_id}/reverse", response_model=SalaryPaymentResponse)
def reverse_payment(
    payment_id: int,
    data: SalaryPaymentReverse,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("reverse_salarypayment")),
):
    payment = db.get(SalaryPayment, payment_id)
    if not payment or payment.school_id != current_user.school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Payment not found")
    if payment.status != "paid":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Payment already reversed")
    payment.status = "reversed"
    payment.reversed_at = date.today()
    payment.reversed_by = current_user.id
    payment.reversal_reason = data.reason
    reverse_source(db, payment.school_id, "salary_payment", payment.id, data.reason, actor_id=current_user.id)
    if payment.payroll_run_id:
        run = db.get(PayrollRun, payment.payroll_run_id)
        if run:
            _recalculate_totals(db, run)
            if run.status == "paid":
                run.status = "approved"
    audit(
        db,
        current_user.school_id,
        current_user.id,
        "payroll.payment_reversed",
        "salary_payment",
        payment.id,
        data.reason,
    )
    db.commit()
    db.refresh(payment)
    return _payment_response(payment)


# ------------------------------- payslips --------------------------------- #


def _build_payslip(db: Session, salary_id: int, school_id: int) -> PayslipResponse:
    salary = db.get(EmployeeSalary, salary_id)
    if not salary or salary.school_id != school_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Salary record not found")
    school = db.get(School, school_id)
    payment = (
        db.query(SalaryPayment)
        .filter(
            SalaryPayment.school_id == school_id,
            SalaryPayment.salary_id == salary_id,
            SalaryPayment.status == "paid",
        )
        .order_by(SalaryPayment.id.desc())
        .first()
    )
    return PayslipResponse(
        salary_id=salary.id,
        teacher_id=salary.teacher_id,
        teacher_name=_user_name_user(salary.teacher),
        designation=getattr(salary.teacher, "designation", None) if salary.teacher else None,
        month=salary.month,
        year=salary.year,
        school_name=school.name if school else None,
        base_salary=salary.base_salary,
        allowances=salary.allowances or [],
        total_allowances=salary.total_allowances,
        gross_salary=salary.gross_salary,
        deductions=salary.deductions or [],
        total_deductions=salary.total_deductions,
        attendance_deduction=salary.attendance_deduction,
        net_salary=salary.net_salary,
        paid_amount=payment.amount if payment else 0.0,
        payment_date=payment.payment_date if payment else None,
        payment_method=payment.payment_method if payment else None,
        payment_status=payment.status if payment else None,
        is_finalized=salary.is_finalized,
    )


@router.get("/payslips/{salary_id}", response_model=PayslipResponse)
def payslip(
    salary_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_payroll")),
):
    return _build_payslip(db, salary_id, current_user.school_id)


@router.get("/payslips/{salary_id}/pdf")
def payslip_pdf(
    salary_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_payroll")),
):
    payslip_data = _build_payslip(db, salary_id, current_user.school_id)
    content = build_payslip_pdf(payslip_data)
    return Response(
        content=content,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="payslip-{salary_id}.pdf"'},
    )
