"""The Platform Super Admin Portal API: tenants, billing, support, monitoring.

Every endpoint sits behind `platform_admin` - the structural superuser gate
(`is_superuser AND school_id IS NULL`) that also guards `/schools`. No
permission codenames are involved: this layer is above RBAC, so a
school-scoped admin (even a superuser attached to a school) gets a 403 and
the 290-permission baseline never moves.

Rules of the house:

- Money history is never deleted - invoices and payments have no DELETE
  (405); an invoice is settled by a payment or waived, a subscription is
  cancelled rather than removed once it has invoices.
- One subscription per school (unique), one invoice per subscription per
  month (unique) so the bulk generator is idempotent.
- `pending` invoices past their due date read as **overdue** - computed on
  read, never stored, so no cron job is needed.
- Suspending a tenant flips `schools.is_active`; login then refuses its
  users and their existing tokens die on the next request (see
  `app/api/v1/auth.py` and `app/core/deps.py`).
"""

from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.security import hash_password
from app.crud.user import create_user, get_user_by_email, get_user_by_username
from app.models.platform import (
    INVOICE_STATUSES,
    PAYMENT_METHODS,
    SUBSCRIPTION_STATUSES,
    TICKET_PRIORITIES,
    TICKET_STATUSES,
    PlatformInvoice,
    PlatformPayment,
    Subscription,
    SubscriptionPlan,
    SupportTicket,
)
from app.models.school import School
from app.models.student import Student
from app.models.user import User
from app.schemas.platform import (
    InvoiceGenerateRequest,
    InvoiceResponse,
    InvoiceUpdate,
    PaymentCreate,
    PaymentResponse,
    PlanCreate,
    PlanResponse,
    PlanUpdate,
    PlatformDashboardResponse,
    PlatformUserUpdate,
    SubscribedSchoolRow,
    SubscribedSchoolsResponse,
    SubscriptionCreate,
    SubscriptionResponse,
    SubscriptionUpdate,
    TicketCreate,
    TicketResponse,
    TicketUpdate,
)
from app.schemas.school import SchoolResponse
from app.schemas.user import UserCreate, UserResponse

router = APIRouter(prefix="/platform", tags=["Platform"])


# ------------------------------- helpers ---------------------------------- #


def platform_admin(current_user: User = Depends(get_current_user)) -> User:
    """The structural gate: platform (school-less) superusers only.

    Mirrors `_require_platform_admin` in `schools.py`. A school-scoped
    superuser is that school's own admin - full power inside his school, but
    never the price list, the ledger or another tenant's data.
    """
    if not (current_user.is_superuser and current_user.school_id is None):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the platform superadmin can manage the platform",
        )
    return current_user


def _plan_for(db: Session, plan_id: int) -> SubscriptionPlan:
    plan = db.query(SubscriptionPlan).filter(SubscriptionPlan.id == plan_id).first()
    if not plan:
        raise HTTPException(status_code=404, detail="Subscription plan not found")
    return plan


def _subscription_for(db: Session, subscription_id: int) -> Subscription:
    sub = (
        db.query(Subscription)
        .options(joinedload(Subscription.plan), joinedload(Subscription.school))
        .filter(Subscription.id == subscription_id)
        .first()
    )
    if not sub:
        raise HTTPException(status_code=404, detail="Subscription not found")
    return sub


def _invoice_for(db: Session, invoice_id: int) -> PlatformInvoice:
    invoice = (
        db.query(PlatformInvoice)
        .options(joinedload(PlatformInvoice.school))
        .filter(PlatformInvoice.id == invoice_id)
        .first()
    )
    if not invoice:
        raise HTTPException(status_code=404, detail="Invoice not found")
    return invoice


def _ticket_for(db: Session, ticket_id: int) -> SupportTicket:
    ticket = (
        db.query(SupportTicket)
        .options(joinedload(SupportTicket.school), joinedload(SupportTicket.reporter))
        .filter(SupportTicket.id == ticket_id)
        .first()
    )
    if not ticket:
        raise HTTPException(status_code=404, detail="Support ticket not found")
    return ticket


def _school_for(db: Session, school_id: int) -> School:
    school = db.query(School).filter(School.id == school_id).first()
    if not school:
        raise HTTPException(status_code=404, detail="School not found")
    return school


def _sub_to_response(sub: Subscription) -> dict:
    return {
        "id": sub.id,
        "school_id": sub.school_id,
        "plan_id": sub.plan_id,
        "monthly_fee": sub.monthly_fee,
        "status": sub.status,
        "status_label": sub.status_label,
        "start_date": sub.start_date,
        "end_date": sub.end_date,
        "notes": sub.notes,
        "plan_name": sub.plan_name,
        "school_name": sub.school_name,
        "school_code": sub.school_code,
        "created_at": sub.created_at,
        "updated_at": sub.updated_at,
    }


def _invoice_to_response(invoice: PlatformInvoice) -> dict:
    return {
        "id": invoice.id,
        "school_id": invoice.school_id,
        "subscription_id": invoice.subscription_id,
        "period_month": invoice.period_month,
        "period_label": invoice.period_label,
        "amount": invoice.amount,
        "status": invoice.status,
        "effective_status": invoice.effective_status,
        "status_label": invoice.status_label,
        "due_date": invoice.due_date,
        "paid_at": invoice.paid_at,
        "notes": invoice.notes,
        "school_name": invoice.school_name,
        "school_code": invoice.school_code,
        "created_at": invoice.created_at,
        "updated_at": invoice.updated_at,
    }


def _payment_to_response(payment: PlatformPayment) -> dict:
    return {
        "id": payment.id,
        "invoice_id": payment.invoice_id,
        "school_id": payment.school_id,
        "amount": payment.amount,
        "method": payment.method,
        "method_label": payment.method_label,
        "reference": payment.reference,
        "paid_at": payment.paid_at,
        "notes": payment.notes,
        "recorded_by_name": payment.recorded_by_name,
        "school_name": payment.school_name,
        "created_at": payment.created_at,
    }


def _ticket_to_response(ticket: SupportTicket) -> dict:
    return {
        "id": ticket.id,
        "school_id": ticket.school_id,
        "subject": ticket.subject,
        "description": ticket.description,
        "status": ticket.status,
        "status_label": ticket.status_label,
        "priority": ticket.priority,
        "priority_label": ticket.priority_label,
        "school_name": ticket.school_name,
        "filed_by": ticket.filed_by,
        "resolved_at": ticket.resolved_at,
        "created_at": ticket.created_at,
        "updated_at": ticket.updated_at,
    }


def _month_start(day: date) -> date:
    return date(day.year, day.month, 1)


def _month_end(day: date) -> date:
    if day.month == 12:
        return date(day.year, 12, 31)
    return date(day.year, day.month + 1, 1) - timedelta(days=1)


def _like_pattern(text_query: str) -> str:
    """Wrap a user's search text in `%...%` with LIKE metacharacters escaped.

    SQLAlchemy 2.0 offers only `escape=`, so the pattern has to be escaped
    by hand: without this a search for ``100%`` matches every value starting
    with ``100`` and ``_`` matches any character at all - the LIKE-injection
    footgun the security audit flagged on the three older search boxes.
    Backslash first, so an escaped metacharacter is not itself re-escaped.
    """
    escaped = text_query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


# ------------------------------ dashboard --------------------------------- #


@router.get("/dashboard", response_model=PlatformDashboardResponse)
def platform_dashboard(
    db: Session = Depends(get_db),
    _: User = Depends(platform_admin),
):
    """The whole business on one screen: tenants, MRR, overdue money,
    open tickets, platform users and a per-school stats table."""
    today = date.today()
    month_start = _month_start(today)

    schools = db.query(School).order_by(School.id).all()
    subs = {s.school_id: s for s in db.query(Subscription).options(joinedload(Subscription.plan)).all()}

    # MRR: every subscription that still intends to pay.
    mrr = float(
        db.query(func.coalesce(func.sum(Subscription.monthly_fee), 0.0))
        .filter(Subscription.status.in_(("trial", "active", "past_due")))
        .scalar()
        or 0.0
    )

    overdue_rows = (
        db.query(PlatformInvoice).filter(PlatformInvoice.status == "pending", PlatformInvoice.due_date < today).all()
    )
    unpaid_rows = db.query(PlatformInvoice).filter(PlatformInvoice.status == "pending").all()

    paid_this_month = float(
        db.query(func.coalesce(func.sum(PlatformPayment.amount), 0.0))
        .filter(PlatformPayment.paid_at >= month_start)
        .scalar()
        or 0.0
    )

    # Per-school aggregates in bulk queries (no N+1).
    students_by_school = dict(db.query(Student.school_id, func.count(Student.id)).group_by(Student.school_id).all())
    users_by_school = dict(
        db.query(User.school_id, func.count(User.id)).filter(User.school_id.isnot(None)).group_by(User.school_id).all()
    )
    open_tickets_by_school = dict(
        db.query(SupportTicket.school_id, func.count(SupportTicket.id))
        .filter(SupportTicket.status.in_(("open", "in_progress")))
        .group_by(SupportTicket.school_id)
        .all()
    )
    # Latest invoice per school (effective status computed in Python).
    last_invoice_status: dict[int, str] = {}
    for inv in db.query(PlatformInvoice).order_by(PlatformInvoice.period_month.desc(), PlatformInvoice.id.desc()).all():
        last_invoice_status.setdefault(inv.school_id, inv.effective_status)

    school_rows = []
    for school in schools:
        sub = subs.get(school.id)
        school_rows.append(
            {
                "id": school.id,
                "name": school.name,
                "code": school.code,
                "is_active": school.is_active,
                "students": int(students_by_school.get(school.id, 0)),
                "users": int(users_by_school.get(school.id, 0)),
                "plan_name": sub.plan_name if sub else None,
                "subscription_status": sub.status if sub else None,
                "monthly_fee": sub.monthly_fee if sub else None,
                "open_tickets": int(open_tickets_by_school.get(school.id, 0)),
                "last_invoice_status": last_invoice_status.get(school.id),
            }
        )

    return {
        "tenants_total": len(schools),
        "tenants_active": sum(1 for s in schools if s.is_active),
        "tenants_suspended": sum(1 for s in schools if not s.is_active),
        "mrr": mrr,
        "overdue_count": len(overdue_rows),
        "overdue_amount": round(sum(i.amount for i in overdue_rows), 2),
        "unpaid_count": len(unpaid_rows),
        "unpaid_amount": round(sum(i.amount for i in unpaid_rows), 2),
        "paid_this_month": round(paid_this_month, 2),
        "open_tickets": db.query(func.count(SupportTicket.id))
        .filter(SupportTicket.status.in_(("open", "in_progress")))
        .scalar(),
        "platform_users": db.query(func.count(User.id)).filter(User.school_id.is_(None)).scalar(),
        "plans_active": db.query(func.count(SubscriptionPlan.id)).filter(SubscriptionPlan.is_active.is_(True)).scalar(),
        "schools": school_rows,
    }


# --------------------------- subscribed schools --------------------------- #


@router.get("/schools", response_model=SubscribedSchoolsResponse)
def list_subscribed_schools(
    # Named `sub_status` (not `status`) because this module imports fastapi's
    # `status` for its code constants - same reason `list_subscriptions` does.
    sub_status: str | None = Query(
        default=None,
        alias="status",
        description="subscribed, or a subscription status (trial/active/past_due/cancelled)",
    ),
    q: str | None = Query(default=None, description="match against school name or code"),
    db: Session = Depends(get_db),
    _: User = Depends(platform_admin),
):
    """Every school with its active students and its date of subscription.

    Built from `schools` rather than `subscriptions`, so a tenant that has
    never been signed up to a plan still appears - with a null `start_date`.
    Hiding those would make the roster read as "everything is billed" when
    the opposite is the thing worth noticing. Four bulk queries, never one
    per school.
    """
    if sub_status and sub_status != "subscribed" and sub_status not in SUBSCRIPTION_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"status must be 'subscribed' or one of {', '.join(SUBSCRIPTION_STATUSES)}",
        )

    query = db.query(School)
    if q and q.strip():
        needle = _like_pattern(q.strip())
        query = query.filter(School.name.ilike(needle, escape="\\") | School.code.ilike(needle, escape="\\"))
    schools = query.order_by(School.name).all()
    if not schools:
        return SubscribedSchoolsResponse(schools=[], total_schools=0, subscribed=0, active_students=0, mrr=0.0)

    school_ids = [s.id for s in schools]
    subs = {
        s.school_id: s
        for s in db.query(Subscription)
        .options(joinedload(Subscription.plan))
        .filter(Subscription.school_id.in_(school_ids))
        .all()
    }
    active_counts = dict(
        db.query(Student.school_id, func.count(Student.id))
        .filter(Student.school_id.in_(school_ids), Student.enrollment_status == "active")
        .group_by(Student.school_id)
        .all()
    )
    total_counts = dict(
        db.query(Student.school_id, func.count(Student.id))
        .filter(Student.school_id.in_(school_ids))
        .group_by(Student.school_id)
        .all()
    )

    rows: list[SubscribedSchoolRow] = []
    for school in schools:
        sub = subs.get(school.id)
        rows.append(
            SubscribedSchoolRow(
                school_id=school.id,
                name=school.name,
                code=school.code,
                is_active=school.is_active,
                plan_name=sub.plan_name if sub else None,
                subscription_status=sub.status if sub else None,
                subscription_status_label=sub.status_label if sub else None,
                start_date=sub.start_date if sub else None,
                end_date=sub.end_date if sub else None,
                monthly_fee=sub.monthly_fee if sub else None,
                active_students=int(active_counts.get(school.id, 0)),
                total_students=int(total_counts.get(school.id, 0)),
            )
        )

    # Filtered after the rows exist, so every summary number below describes
    # exactly what is on screen rather than the unfiltered platform.
    if sub_status == "subscribed":
        rows = [r for r in rows if r.subscription_status is not None]
    elif sub_status:
        rows = [r for r in rows if r.subscription_status == sub_status]

    return SubscribedSchoolsResponse(
        schools=rows,
        total_schools=len(schools),
        subscribed=sum(1 for r in rows if r.subscription_status is not None),
        active_students=sum(r.active_students for r in rows),
        mrr=round(
            sum(r.monthly_fee or 0.0 for r in rows if r.subscription_status in ("trial", "active", "past_due")),
            2,
        ),
    )


# -------------------------------- plans ----------------------------------- #


@router.get("/plans", response_model=list[PlanResponse])
def list_plans(db: Session = Depends(get_db), _: User = Depends(platform_admin)):
    return db.query(SubscriptionPlan).order_by(SubscriptionPlan.monthly_fee).all()


@router.post("/plans", response_model=PlanResponse, status_code=status.HTTP_201_CREATED)
def create_plan(data: PlanCreate, db: Session = Depends(get_db), _: User = Depends(platform_admin)):
    code = data.code.strip().upper()
    if db.query(SubscriptionPlan).filter(SubscriptionPlan.code == code).first():
        raise HTTPException(status_code=400, detail="Plan code already exists")
    plan = SubscriptionPlan(
        code=code,
        name=data.name.strip(),
        description=data.description,
        monthly_fee=data.monthly_fee,
        max_students=data.max_students,
        is_active=data.is_active,
    )
    db.add(plan)
    db.commit()
    db.refresh(plan)
    return plan


@router.patch("/plans/{plan_id}", response_model=PlanResponse)
def update_plan(
    plan_id: int,
    data: PlanUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(platform_admin),
):
    plan = _plan_for(db, plan_id)
    updates = data.model_dump(exclude_unset=True)
    if "code" in updates:
        new_code = updates["code"].strip().upper()
        clash = (
            db.query(SubscriptionPlan).filter(SubscriptionPlan.code == new_code, SubscriptionPlan.id != plan_id).first()
        )
        if clash:
            raise HTTPException(status_code=400, detail="Plan code already exists")
        updates["code"] = new_code
    for field, value in updates.items():
        setattr(plan, field, value)
    db.commit()
    db.refresh(plan)
    return plan


@router.delete("/plans/{plan_id}")
def delete_plan(plan_id: int, db: Session = Depends(get_db), _: User = Depends(platform_admin)):
    plan = _plan_for(db, plan_id)
    in_use = db.query(func.count(Subscription.id)).filter(Subscription.plan_id == plan_id).scalar()
    if in_use:
        raise HTTPException(
            status_code=409,
            detail=f"Cannot delete: {in_use} subscription(s) use this plan. Change them first.",
        )
    db.delete(plan)
    db.commit()
    return {"message": "Plan deleted"}


# --------------------------- subscriptions -------------------------------- #


@router.get("/subscriptions", response_model=list[SubscriptionResponse])
def list_subscriptions(
    sub_status: str | None = Query(default=None, alias="status"),
    school_id: int | None = None,
    db: Session = Depends(get_db),
    _: User = Depends(platform_admin),
):
    query = db.query(Subscription).options(joinedload(Subscription.plan), joinedload(Subscription.school))
    if sub_status:
        if sub_status not in SUBSCRIPTION_STATUSES:
            raise HTTPException(
                status_code=400,
                detail=f"status must be one of {', '.join(SUBSCRIPTION_STATUSES)}",
            )
        query = query.filter(Subscription.status == sub_status)
    if school_id is not None:
        query = query.filter(Subscription.school_id == school_id)
    return [_sub_to_response(s) for s in query.order_by(Subscription.id).all()]


@router.post("/subscriptions", response_model=SubscriptionResponse, status_code=status.HTTP_201_CREATED)
def create_subscription(
    data: SubscriptionCreate,
    db: Session = Depends(get_db),
    _: User = Depends(platform_admin),
):
    school = _school_for(db, data.school_id)
    plan = _plan_for(db, data.plan_id)
    if not plan.is_active:
        raise HTTPException(status_code=400, detail="This plan is no longer active")
    if data.status not in SUBSCRIPTION_STATUSES:
        raise HTTPException(
            status_code=400,
            detail=f"status must be one of {', '.join(SUBSCRIPTION_STATUSES)}",
        )
    if db.query(Subscription).filter(Subscription.school_id == school.id).first():
        raise HTTPException(status_code=409, detail="This school already has a subscription")
    sub = Subscription(
        school_id=school.id,
        plan_id=plan.id,
        # Default to the current price list; an explicit fee is honoured.
        monthly_fee=data.monthly_fee if data.monthly_fee is not None else plan.monthly_fee,
        status=data.status,
        start_date=data.start_date or date.today(),
        end_date=data.end_date,
        notes=data.notes,
    )
    db.add(sub)
    db.commit()
    return _sub_to_response(_subscription_for(db, sub.id))


@router.patch("/subscriptions/{subscription_id}", response_model=SubscriptionResponse)
def update_subscription(
    subscription_id: int,
    data: SubscriptionUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(platform_admin),
):
    sub = _subscription_for(db, subscription_id)
    updates = data.model_dump(exclude_unset=True)
    if "status" in updates and updates["status"] not in SUBSCRIPTION_STATUSES:
        raise HTTPException(
            status_code=400,
            detail=f"status must be one of {', '.join(SUBSCRIPTION_STATUSES)}",
        )
    if "plan_id" in updates:
        plan = _plan_for(db, updates["plan_id"])
        if not plan.is_active:
            raise HTTPException(status_code=400, detail="This plan is no longer active")
        # Moving plans re-prices the subscription unless a fee was sent too.
        if "monthly_fee" not in updates:
            updates["monthly_fee"] = plan.monthly_fee
    if updates.get("status") == "cancelled" and "end_date" not in updates and sub.end_date is None:
        # Cancelling stamps the day it stopped, unless one was sent.
        updates["end_date"] = date.today()
    for field, value in updates.items():
        setattr(sub, field, value)
    db.commit()
    return _sub_to_response(_subscription_for(db, subscription_id))


@router.delete("/subscriptions/{subscription_id}")
def delete_subscription(subscription_id: int, db: Session = Depends(get_db), _: User = Depends(platform_admin)):
    sub = _subscription_for(db, subscription_id)
    invoiced = db.query(func.count(PlatformInvoice.id)).filter(PlatformInvoice.subscription_id == sub.id).scalar()
    if invoiced:
        raise HTTPException(
            status_code=409,
            detail="Cannot delete: this subscription has invoice history. Cancel it instead.",
        )
    db.delete(sub)
    db.commit()
    return {"message": "Subscription deleted"}


# ------------------------------ invoices ---------------------------------- #


@router.get("/invoices", response_model=list[InvoiceResponse])
def list_invoices(
    inv_status: str | None = Query(default=None, alias="status"),
    school_id: int | None = None,
    month: date | None = None,
    db: Session = Depends(get_db),
    _: User = Depends(platform_admin),
):
    query = db.query(PlatformInvoice).options(joinedload(PlatformInvoice.school))
    if inv_status:
        if inv_status not in INVOICE_STATUSES:
            raise HTTPException(
                status_code=400,
                detail=f"status must be one of {', '.join(INVOICE_STATUSES)}",
            )
        if inv_status == "pending":
            # Effective status: pending and not yet due.
            query = query.filter(PlatformInvoice.status == "pending", PlatformInvoice.due_date >= date.today())
        elif inv_status == "overdue":
            query = query.filter(PlatformInvoice.status == "pending", PlatformInvoice.due_date < date.today())
        else:
            query = query.filter(PlatformInvoice.status == inv_status)
    if school_id is not None:
        query = query.filter(PlatformInvoice.school_id == school_id)
    if month is not None:
        query = query.filter(PlatformInvoice.period_month == _month_start(month))
    rows = query.order_by(PlatformInvoice.period_month.desc(), PlatformInvoice.id.desc()).all()
    return [_invoice_to_response(i) for i in rows]


@router.post("/invoices/generate")
def generate_invoices(
    data: InvoiceGenerateRequest,
    db: Session = Depends(get_db),
    _: User = Depends(platform_admin),
):
    """Bill every live subscription for one month, in one click.

    Idempotent: a (subscription, month) pair that already has an invoice is
    skipped, so re-running the generator never double-bills. The due date is
    the last day of the billed month, so back-dated months come out overdue.
    """
    period = _month_start(data.period_month)
    due = _month_end(period)
    live = db.query(Subscription).filter(Subscription.status.in_(("trial", "active", "past_due"))).all()
    created = 0
    skipped = 0
    for sub in live:
        exists = (
            db.query(PlatformInvoice.id)
            .filter(
                PlatformInvoice.subscription_id == sub.id,
                PlatformInvoice.period_month == period,
            )
            .first()
        )
        if exists:
            skipped += 1
            continue
        db.add(
            PlatformInvoice(
                school_id=sub.school_id,
                subscription_id=sub.id,
                period_month=period,
                amount=sub.monthly_fee,
                status="pending",
                due_date=due,
            )
        )
        created += 1
    db.commit()
    return {
        "period_month": period.isoformat(),
        "created": created,
        "skipped": skipped,
        "live_subscriptions": len(live),
    }


@router.patch("/invoices/{invoice_id}", response_model=InvoiceResponse)
def update_invoice(
    invoice_id: int,
    data: InvoiceUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(platform_admin),
):
    invoice = _invoice_for(db, invoice_id)
    updates = data.model_dump(exclude_unset=True)
    if "status" in updates:
        new_status = updates["status"]
        # `overdue` is computed from the due date - it can never be set.
        if new_status not in ("pending", "paid", "waived"):
            raise HTTPException(
                status_code=400,
                detail="status must be one of pending, paid, waived (overdue is computed from the due date)",
            )
        if new_status == "paid" and invoice.paid_at is None:
            updates["paid_at"] = datetime.now(timezone.utc)
        if new_status != "paid":
            updates["paid_at"] = None
    for field, value in updates.items():
        setattr(invoice, field, value)
    db.commit()
    return _invoice_to_response(_invoice_for(db, invoice_id))


# ------------------------------ payments ---------------------------------- #


@router.get("/payments", response_model=list[PaymentResponse])
def list_payments(
    school_id: int | None = None,
    method: str | None = None,
    invoice_id: int | None = None,
    db: Session = Depends(get_db),
    _: User = Depends(platform_admin),
):
    if method and method not in PAYMENT_METHODS:
        raise HTTPException(status_code=400, detail=f"method must be one of {', '.join(PAYMENT_METHODS)}")
    query = db.query(PlatformPayment).options(joinedload(PlatformPayment.school))
    if school_id is not None:
        query = query.filter(PlatformPayment.school_id == school_id)
    if method:
        query = query.filter(PlatformPayment.method == method)
    if invoice_id is not None:
        query = query.filter(PlatformPayment.invoice_id == invoice_id)
    rows = query.order_by(PlatformPayment.paid_at.desc(), PlatformPayment.id.desc()).all()
    return [_payment_to_response(p) for p in rows]


@router.post("/payments", response_model=PaymentResponse, status_code=status.HTTP_201_CREATED)
def record_payment(
    data: PaymentCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(platform_admin),
):
    """Record money received against an invoice and settle it.

    One accepted payment flips the invoice to `paid` (partial payments are
    not a thing here: the amount may not exceed what is owed).
    """
    invoice = _invoice_for(db, data.invoice_id)
    if data.method not in PAYMENT_METHODS:
        raise HTTPException(status_code=400, detail=f"method must be one of {', '.join(PAYMENT_METHODS)}")
    if invoice.status == "waived":
        raise HTTPException(status_code=409, detail="This invoice is waived - no payment due")
    if invoice.status == "paid":
        raise HTTPException(status_code=409, detail="This invoice is already paid")
    if data.amount > invoice.amount:
        raise HTTPException(
            status_code=400,
            detail=f"Payment cannot exceed the invoice amount ({invoice.amount})",
        )
    payment = PlatformPayment(
        invoice_id=invoice.id,
        school_id=invoice.school_id,
        amount=data.amount,
        method=data.method,
        reference=data.reference,
        paid_at=data.paid_at or date.today(),
        notes=data.notes,
        recorded_by=current_user.id,
    )
    invoice.status = "paid"
    invoice.paid_at = datetime.now(timezone.utc)
    db.add(payment)
    db.commit()
    db.refresh(payment)
    return _payment_to_response(payment)


# ------------------------- school activation ------------------------------ #


@router.post("/schools/{school_id}/suspend", response_model=SchoolResponse)
def suspend_school(school_id: int, db: Session = Depends(get_db), _: User = Depends(platform_admin)):
    """The platform's kill switch: the school's users can no longer log in
    and their existing tokens stop working on the very next request."""
    school = _school_for(db, school_id)
    if not school.is_active:
        raise HTTPException(status_code=400, detail="School is already suspended")
    school.is_active = False
    db.commit()
    db.refresh(school)
    return school


@router.post("/schools/{school_id}/activate", response_model=SchoolResponse)
def activate_school(school_id: int, db: Session = Depends(get_db), _: User = Depends(platform_admin)):
    school = _school_for(db, school_id)
    if school.is_active:
        raise HTTPException(status_code=400, detail="School is already active")
    school.is_active = True
    db.commit()
    db.refresh(school)
    return school


# --------------------------- platform users ------------------------------- #


@router.get("/users", response_model=list[UserResponse])
def list_platform_users(db: Session = Depends(get_db), _: User = Depends(platform_admin)):
    """School-less accounts: the platform's own staff."""
    return db.query(User).filter(User.school_id.is_(None)).order_by(User.id).all()


@router.post("/users", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def create_platform_user(data: UserCreate, db: Session = Depends(get_db), _: User = Depends(platform_admin)):
    if get_user_by_username(db, data.username):
        raise HTTPException(status_code=400, detail="Username already taken")
    if get_user_by_email(db, data.email):
        raise HTTPException(status_code=400, detail="Email already registered")
    return create_user(db, data, school_id=None)


def _guard_last_superadmin(db: Session, target: User, action: str) -> None:
    """The platform must never lock itself out of its own portal."""
    if not (target.is_superuser and target.school_id is None):
        return
    others = (
        db.query(func.count(User.id))
        .filter(
            User.id != target.id,
            User.is_superuser.is_(True),
            User.school_id.is_(None),
            User.is_active.is_(True),
        )
        .scalar()
    )
    if not others:
        raise HTTPException(status_code=400, detail=f"Cannot {action}: last platform superadmin")


@router.patch("/users/{user_id}", response_model=UserResponse)
def update_platform_user(
    user_id: int,
    data: PlatformUserUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(platform_admin),
):
    user = db.query(User).filter(User.id == user_id, User.school_id.is_(None)).first()
    if not user:
        raise HTTPException(status_code=404, detail="Platform user not found")
    updates = data.model_dump(exclude_unset=True)
    if "email" in updates and updates["email"] != user.email:
        if get_user_by_email(db, updates["email"]):
            raise HTTPException(status_code=400, detail="Email already registered")
    losing_active = updates.get("is_active") is False and user.is_active
    losing_superuser = updates.get("is_superuser") is False and user.is_superuser
    if losing_active or losing_superuser:
        _guard_last_superadmin(db, user, "deactivate" if losing_active else "demote")
    for field, value in updates.items():
        setattr(user, field, value)
    db.commit()
    db.refresh(user)
    return user


@router.post("/users/{user_id}/password")
def reset_platform_user_password(
    user_id: int,
    data: dict,
    db: Session = Depends(get_db),
    _: User = Depends(platform_admin),
):
    user = db.query(User).filter(User.id == user_id, User.school_id.is_(None)).first()
    if not user:
        raise HTTPException(status_code=404, detail="Platform user not found")
    new_password = (data or {}).get("password") or ""
    if len(new_password) < 6:
        raise HTTPException(status_code=400, detail="Password must be at least 6 characters")
    user.password_hash = hash_password(new_password)
    db.commit()
    return {"message": "Password reset"}


@router.delete("/users/{user_id}")
def delete_platform_user(user_id: int, db: Session = Depends(get_db), current_user: User = Depends(platform_admin)):
    user = db.query(User).filter(User.id == user_id, User.school_id.is_(None)).first()
    if not user:
        raise HTTPException(status_code=404, detail="Platform user not found")
    if user.id == current_user.id:
        raise HTTPException(status_code=400, detail="Cannot delete yourself")
    _guard_last_superadmin(db, user, "delete")
    db.delete(user)
    db.commit()
    return {"message": "Platform user deleted"}


# --------------------------- support tickets ------------------------------ #


@router.get("/tickets", response_model=list[TicketResponse])
def list_tickets(
    ticket_status: str | None = Query(default=None, alias="status"),
    priority: str | None = None,
    school_id: int | None = None,
    db: Session = Depends(get_db),
    _: User = Depends(platform_admin),
):
    if ticket_status and ticket_status not in TICKET_STATUSES:
        raise HTTPException(status_code=400, detail=f"status must be one of {', '.join(TICKET_STATUSES)}")
    if priority and priority not in TICKET_PRIORITIES:
        raise HTTPException(status_code=400, detail=f"priority must be one of {', '.join(TICKET_PRIORITIES)}")
    query = db.query(SupportTicket).options(joinedload(SupportTicket.school), joinedload(SupportTicket.reporter))
    if ticket_status:
        query = query.filter(SupportTicket.status == ticket_status)
    if priority:
        query = query.filter(SupportTicket.priority == priority)
    if school_id is not None:
        query = query.filter(SupportTicket.school_id == school_id)
    rows = query.order_by(SupportTicket.id.desc()).all()
    return [_ticket_to_response(t) for t in rows]


@router.post("/tickets", response_model=TicketResponse, status_code=status.HTTP_201_CREATED)
def create_ticket(data: TicketCreate, db: Session = Depends(get_db), current_user: User = Depends(platform_admin)):
    school = _school_for(db, data.school_id)
    if data.priority not in TICKET_PRIORITIES:
        raise HTTPException(status_code=400, detail=f"priority must be one of {', '.join(TICKET_PRIORITIES)}")
    ticket = SupportTicket(
        school_id=school.id,
        subject=data.subject.strip(),
        description=data.description,
        status="open",
        priority=data.priority,
        created_by=current_user.id,
    )
    db.add(ticket)
    db.commit()
    return _ticket_to_response(_ticket_for(db, ticket.id))


@router.patch("/tickets/{ticket_id}", response_model=TicketResponse)
def update_ticket(
    ticket_id: int,
    data: TicketUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(platform_admin),
):
    ticket = _ticket_for(db, ticket_id)
    updates = data.model_dump(exclude_unset=True)
    if "status" in updates:
        if updates["status"] not in TICKET_STATUSES:
            raise HTTPException(status_code=400, detail=f"status must be one of {', '.join(TICKET_STATUSES)}")
        # Resolving stamps the moment; reopening clears it again.
        if updates["status"] in ("resolved", "closed"):
            if ticket.resolved_at is None:
                updates["resolved_at"] = datetime.now(timezone.utc)
        else:
            updates["resolved_at"] = None
    if "priority" in updates and updates["priority"] not in TICKET_PRIORITIES:
        raise HTTPException(status_code=400, detail=f"priority must be one of {', '.join(TICKET_PRIORITIES)}")
    if "subject" in updates:
        updates["subject"] = updates["subject"].strip()
        if not updates["subject"]:
            raise HTTPException(status_code=400, detail="Subject cannot be empty")
    for field, value in updates.items():
        setattr(ticket, field, value)
    db.commit()
    return _ticket_to_response(_ticket_for(db, ticket_id))


@router.delete("/tickets/{ticket_id}")
def delete_ticket(ticket_id: int, db: Session = Depends(get_db), _: User = Depends(platform_admin)):
    ticket = _ticket_for(db, ticket_id)
    db.delete(ticket)
    db.commit()
    return {"message": "Support ticket deleted"}
