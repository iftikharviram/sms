from datetime import date

from sqlalchemy.orm import Session

from app.models.academic_year import AcademicYear
from app.models.family import (
    ConcessionPolicy,
    Family,
    FamilyFeeProfile,
    FamilyWallet,
    FamilyWalletTransaction,
)
from app.models.fee_invoice import FeeInvoice
from app.models.fee_payment import FeePayment
from app.models.student import Student
from app.schemas.family import (
    ConcessionPolicyCreate,
    ConcessionPolicyUpdate,
    FamilyAccountChildRow,
    FamilyAccountResponse,
    FamilyCreate,
    FamilyFeeProfileCreate,
    FamilyFeeProfileUpdate,
    FamilyPaymentCreate,
    FamilyPaymentResult,
    FamilyUpdate,
    FamilyWalletResponse,
    WalletApplyCreate,
    WalletTransactionResponse,
)


# ---------------------------------------------------------------- families

def get_family(db: Session, family_id: int) -> Family | None:
    return db.query(Family).filter(Family.id == family_id).first()


def get_families(db: Session, school_id: int, skip: int = 0, limit: int = 100) -> list[Family]:
    return (
        db.query(Family)
        .filter(Family.school_id == school_id)
        .order_by(Family.id.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )


def _next_family_code(db: Session, school_id: int) -> str:
    count = db.query(Family).filter(Family.school_id == school_id).count()
    return f"FAM-{school_id}-{1000 + count + 1}"


def create_family(db: Session, data: FamilyCreate, school_id: int) -> Family:
    family = Family(**data.model_dump(), family_code=_next_family_code(db, school_id), school_id=school_id)
    db.add(family)
    db.commit()
    db.refresh(family)
    return family


def update_family(db: Session, family: Family, data: FamilyUpdate) -> Family:
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(family, field, value)
    db.commit()
    db.refresh(family)
    return family


def delete_family(db: Session, family: Family) -> None:
    db.delete(family)
    db.commit()


def _family_students(db: Session, family_id: int) -> list[Student]:
    return (
        db.query(Student)
        .filter(Student.family_id == family_id)
        .order_by(Student.admission_date.is_(None), Student.admission_date, Student.id)
        .all()
    )


def sibling_order(db: Session, family_id: int) -> list[tuple[int, int]]:
    """Return [(student_id, position)] ordered by admission date (enrollment order), then id."""
    return [(s.id, i + 1) for i, s in enumerate(_family_students(db, family_id))]


def get_family_account(db: Session, family_id: int) -> FamilyAccountResponse:
    family = get_family(db, family_id)
    if not family:
        raise ValueError("Family not found")

    students = _family_students(db, family_id)
    order = {sid: pos for sid, pos in sibling_order(db, family_id)}
    rows: list[FamilyAccountChildRow] = []
    total_invoiced = 0.0
    total_paid = 0.0
    for student in students:
        invoices = db.query(FeeInvoice).filter(FeeInvoice.student_id == student.id).all()
        invoiced = sum(float(i.amount) for i in invoices)
        paid = sum(float(p.amount_paid) for i in invoices for p in i.payments)
        due = round(invoiced - paid, 2)
        total_invoiced += invoiced
        total_paid += paid
        rows.append(
            FamilyAccountChildRow(
                student_id=student.id,
                student_name=f"{student.first_name} {student.last_name}",
                student_no=student.student_id,
                class_name=student.school_class.name if student.school_class else None,
                section_name=student.section.name if student.section else None,
                sibling_position=order.get(student.id, 0),
                total_invoiced=round(invoiced, 2),
                total_paid=round(paid, 2),
                outstanding=due,
            )
        )

    return FamilyAccountResponse(
        family_id=family.id,
        family_code=family.family_code,
        family_name=family.family_name,
        primary_contact=family.primary_contact,
        address=family.address,
        children_count=len(rows),
        total_invoiced=round(total_invoiced, 2),
        total_paid=round(total_paid, 2),
        total_outstanding=round(total_invoiced - total_paid, 2),
        children=rows,
    )


def _get_outstanding_invoices(db: Session, family_id: int) -> list[FeeInvoice]:
    student_ids = [s.id for s in _family_students(db, family_id)]
    if not student_ids:
        return []
    invoices = (
        db.query(FeeInvoice)
        .filter(FeeInvoice.student_id.in_(student_ids))
        .all()
    )
    outstanding = [i for i in invoices if float(i.amount) - float(i.paid_amount) > 0]
    outstanding.sort(key=lambda i: (i.due_date, i.id))
    return outstanding


def _make_payment(db: Session, invoice: FeeInvoice, amount: float, method: str, payment_date: date, school_id: int, received_by: int | None, transaction_id: str | None = None, reference_number: str | None = None) -> FeePayment:
    payment = FeePayment(
        amount_paid=amount,
        payment_date=payment_date,
        payment_method=method,
        transaction_id=transaction_id,
        reference_number=reference_number,
        invoice_id=invoice.id,
        received_by=received_by,
        school_id=school_id,
    )
    db.add(payment)
    invoice.paid_amount = (invoice.paid_amount or 0.0) + amount
    if invoice.paid_amount >= invoice.amount - 0.005:
        invoice.status = "paid"
    elif invoice.paid_amount > 0:
        invoice.status = "partially_paid"
    db.flush()
    return payment


def _get_or_create_wallet(db: Session, family_id: int) -> FamilyWallet:
    wallet = db.query(FamilyWallet).filter(FamilyWallet.family_id == family_id).first()
    if not wallet:
        wallet = FamilyWallet(family_id=family_id, balance=0.0)
        db.add(wallet)
        db.flush()
    return wallet


def _credit_wallet(db: Session, family_id: int, amount: float, method: str | None, notes: str | None) -> None:
    wallet = _get_or_create_wallet(db, family_id)
    wallet.balance = float(wallet.balance or 0.0) + amount
    db.add(FamilyWalletTransaction(family_id=family_id, amount=amount, transaction_type="credit", method=method, notes=notes))
    db.flush()


def _debit_wallet(db: Session, family_id: int, amount: float, method: str | None, notes: str | None) -> None:
    wallet = _get_or_create_wallet(db, family_id)
    wallet.balance = max(float(wallet.balance or 0.0) - amount, 0.0)
    db.add(FamilyWalletTransaction(family_id=family_id, amount=amount, transaction_type="debit", method=method, notes=notes))
    db.flush()


def pay_family(db: Session, family_id: int, data: FamilyPaymentCreate, school_id: int, received_by: int | None) -> FamilyPaymentResult:
    """Collect a single payment against a family and allocate it across children.

    - Explicit allocations are honoured and validated against outstanding balances.
    - Without allocations, outstanding invoices (all children) are paid oldest-first.
    - Any leftover becomes an advance credit in the family wallet.
    """
    if data.amount <= 0:
        raise ValueError("Payment amount must be greater than zero")

    invoices = _get_outstanding_invoices(db, family_id)
    by_id = {i.id: i for i in invoices}
    payment_date = data.payment_date or date.today()
    result = FamilyPaymentResult(amount_received=data.amount, amount_allocated=0.0, wallet_credit=0.0)
    created: list[FeePayment] = []
    remaining = float(data.amount)

    if data.allocations:
        for allocation in data.allocations:
            if remaining <= 0:
                break
            invoice = by_id.get(allocation.invoice_id)
            if not invoice:
                raise ValueError(f"Allocation refers to an invoice with no outstanding balance: {allocation.invoice_id}")
            max_pay = float(invoice.amount) - float(invoice.paid_amount)
            amt = max(0.0, min(float(allocation.amount), max_pay, remaining))
            if amt <= 0:
                continue
            created.append(_make_payment(db, invoice, amt, data.payment_method, payment_date, school_id, received_by, data.transaction_id, data.reference_number))
            remaining -= amt
            result.amount_allocated += amt
    else:
        for invoice in invoices:
            if remaining <= 0:
                break
            due = float(invoice.amount) - float(invoice.paid_amount)
            amt = min(due, remaining)
            created.append(_make_payment(db, invoice, amt, data.payment_method, payment_date, school_id, received_by, data.transaction_id, data.reference_number))
            remaining -= amt
            result.amount_allocated += amt

    if remaining > 0:
        _credit_wallet(db, family_id, remaining, data.payment_method, f"Excess of family payment {data.reference_number or '-'}{' / ' + str(data.transaction_id) if data.transaction_id else ''}")
        result.wallet_credit = round(remaining, 2)

    result.amount_allocated = round(result.amount_allocated, 2)
    for payment in created:
        result.payments.append(
            {
                "payment_id": payment.id,
                "invoice_id": payment.invoice_id,
                "amount": float(payment.amount_paid),
                "payment_date": payment.payment_date.isoformat(),
            }
        )
    db.commit()
    return result


def apply_wallet(db: Session, family_id: int, data: WalletApplyCreate, school_id: int, received_by: int | None) -> FamilyPaymentResult:
    """Use the family wallet credit to clear outstanding invoices."""
    wallet = _get_or_create_wallet(db, family_id)
    balance = float(wallet.balance or 0.0)
    if balance <= 0:
        raise ValueError("Family wallet balance is zero")

    invoices = _get_outstanding_invoices(db, family_id)
    if data.invoice_ids:
        selected = [i for i in invoices if i.id in set(data.invoice_ids)]
    else:
        selected = invoices

    total_due = sum(float(i.amount) - float(i.paid_amount) for i in selected)
    amount = float(data.amount) if data.amount is not None else total_due
    amount = max(0.0, min(amount, total_due, balance))
    if amount <= 0:
        raise ValueError("Nothing to apply against the family wallet")

    result = FamilyPaymentResult(amount_received=0.0, amount_allocated=0.0, wallet_credit=0.0)
    remaining = amount
    created: list[FeePayment] = []
    for invoice in selected:
        if remaining <= 0:
            break
        due = float(invoice.amount) - float(invoice.paid_amount)
        amt = min(due, remaining)
        created.append(_make_payment(db, invoice, amt, "wallet", date.today(), school_id, received_by))
        remaining -= amt
        result.amount_allocated += amt

    _debit_wallet(db, family_id, amount, "wallet", "Applied to outstanding invoices")
    result.amount_allocated = round(result.amount_allocated, 2)
    for p in created:
        result.payments.append(
            {
                "payment_id": p.id,
                "invoice_id": p.invoice_id,
                "amount": float(p.amount_paid),
                "payment_date": p.payment_date.isoformat(),
            }
        )
    db.commit()
    return result


def get_family_wallet(db: Session, family_id: int) -> FamilyWalletResponse:
    wallet = _get_or_create_wallet(db, family_id)
    db.commit()
    transactions = (
        db.query(FamilyWalletTransaction)
        .filter(FamilyWalletTransaction.family_id == family_id)
        .order_by(FamilyWalletTransaction.id.desc())
        .all()
    )
    return FamilyWalletResponse(
        family_id=family_id,
        balance=float(wallet.balance or 0.0),
        transactions=[
            WalletTransactionResponse(
                id=t.id,
                amount=float(t.amount),
                transaction_type=t.transaction_type,
                method=t.method,
                notes=t.notes,
                created_at=t.created_at,
            )
            for t in transactions
        ],
    )


# ---------------------------------------------------------------- concession policies

def get_policy(db: Session, policy_id: int) -> ConcessionPolicy | None:
    return db.query(ConcessionPolicy).filter(ConcessionPolicy.id == policy_id).first()


def get_policies(db: Session, school_id: int) -> list[ConcessionPolicy]:
    return (
        db.query(ConcessionPolicy)
        .filter(ConcessionPolicy.school_id == school_id)
        .order_by(ConcessionPolicy.min_child_position, ConcessionPolicy.id)
        .all()
    )


def create_policy(db: Session, data: ConcessionPolicyCreate, school_id: int) -> ConcessionPolicy:
    if data.concession_type not in ("percent", "fixed"):
        raise ValueError("concession_type must be 'percent' or 'fixed'")
    if data.concession_type == "percent" and not 0 <= data.value <= 100:
        raise ValueError("Percent concession must be between 0 and 100")
    if data.min_child_position < 2:
        raise ValueError("min_child_position must be at least 2 (2 = second child)")
    policy = ConcessionPolicy(**data.model_dump(), school_id=school_id)
    db.add(policy)
    db.commit()
    db.refresh(policy)
    return policy


def update_policy(db: Session, policy: ConcessionPolicy, data: ConcessionPolicyUpdate) -> ConcessionPolicy:
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(policy, field, value)
    db.commit()
    db.refresh(policy)
    return policy


def delete_policy(db: Session, policy: ConcessionPolicy) -> None:
    db.delete(policy)
    db.commit()


def active_sibling_policies(db: Session, school_id: int, position: int, academic_year_id: int) -> list[ConcessionPolicy]:
    """Policies matching a child position for a session (None session = applies to all)."""
    return (
        db.query(ConcessionPolicy)
        .filter(
            ConcessionPolicy.school_id == school_id,
            ConcessionPolicy.is_active == True,  # noqa: E712
            ConcessionPolicy.min_child_position == position,
            (ConcessionPolicy.academic_year_id == academic_year_id) | (ConcessionPolicy.academic_year_id.is_(None)),
        )
        .all()
    )


# ---------------------------------------------------------------- family fee profiles


def get_profile(db: Session, profile_id: int) -> FamilyFeeProfile | None:
    return db.query(FamilyFeeProfile).filter(FamilyFeeProfile.id == profile_id).first()


def get_profiles(db: Session, school_id: int, family_id: int | None = None) -> list[FamilyFeeProfile]:
    query = db.query(FamilyFeeProfile).filter(FamilyFeeProfile.school_id == school_id)
    if family_id is not None:
        query = query.filter(FamilyFeeProfile.family_id == family_id)
    return query.order_by(FamilyFeeProfile.id.desc()).all()


def _active_profile(db: Session, family_id: int, academic_year_id: int) -> FamilyFeeProfile | None:
    return (
        db.query(FamilyFeeProfile)
        .filter(
            FamilyFeeProfile.family_id == family_id,
            FamilyFeeProfile.academic_year_id == academic_year_id,
            FamilyFeeProfile.sibling_discount_enabled == True,  # noqa: E712
        )
        .first()
    )


def create_profile(db: Session, data: FamilyFeeProfileCreate, school_id: int) -> FamilyFeeProfile:
    profile = FamilyFeeProfile(**data.model_dump(), school_id=school_id)
    db.add(profile)
    db.commit()
    db.refresh(profile)
    return profile


def update_profile(db: Session, profile: FamilyFeeProfile, data: FamilyFeeProfileUpdate) -> FamilyFeeProfile:
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(profile, field, value)
    db.commit()
    db.refresh(profile)
    return profile


def delete_profile(db: Session, profile: FamilyFeeProfile) -> None:
    db.delete(profile)
    db.commit()


# ---------------------------------------------------------------- sibling discount engine


def sibling_discount_for_student(db: Session, assignment, base_amount: float) -> float:
    """Compute the family-level sibling concession for a student assignment, 0 when not applicable."""
    student = db.query(Student).filter(Student.id == assignment.student_id).first()
    if not student or not student.family_id:
        return 0.0

    profile = _active_profile(db, student.family_id, assignment.academic_year_id)
    if not profile:
        return 0.0

    position = None
    for sid, pos in sibling_order(db, student.family_id):
        if sid == student.id:
            position = pos
            break
    if position is None or position < 2:
        return 0.0

    discount = 0.0
    for policy in active_sibling_policies(db, student.school_id, position, assignment.academic_year_id):
        if policy.applies_to_fee_head_id not in (None, assignment.fee_head_id):
            continue
        if policy.concession_type == "percent":
            discount += base_amount * float(policy.value) / 100.0
        else:
            discount += float(policy.value)
    return discount