from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel, EmailStr, Field

# ------------------------------------------------------------------ plans --


class PlanBase(BaseModel):
    code: str = Field(min_length=2, max_length=30)
    name: str = Field(min_length=1, max_length=100)
    description: str | None = None
    monthly_fee: float = Field(ge=0)
    max_students: int | None = None
    is_active: bool = True


class PlanCreate(PlanBase):
    pass


class PlanUpdate(BaseModel):
    code: str | None = Field(default=None, min_length=2, max_length=30)
    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = None
    monthly_fee: float | None = Field(default=None, ge=0)
    max_students: int | None = None
    is_active: bool | None = None


class PlanResponse(PlanBase):
    id: int
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# --------------------------------------------------------- subscriptions --


class SubscriptionBase(BaseModel):
    school_id: int
    plan_id: int
    monthly_fee: float = Field(ge=0)
    status: str = "trial"
    start_date: date
    end_date: date | None = None
    notes: str | None = None


class SubscriptionCreate(BaseModel):
    """Create: fee and start date default to the plan's price / today."""

    school_id: int
    plan_id: int
    monthly_fee: float | None = Field(default=None, ge=0)
    status: str = "trial"
    start_date: date | None = None
    end_date: date | None = None
    notes: str | None = None


class SubscriptionUpdate(BaseModel):
    plan_id: int | None = None
    monthly_fee: float | None = Field(default=None, ge=0)
    status: str | None = None
    start_date: date | None = None
    end_date: date | None = None
    notes: str | None = None


class SubscriptionResponse(SubscriptionBase):
    id: int
    status_label: str
    plan_name: str | None = None
    school_name: str | None = None
    school_code: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# ------------------------------------------------------------- invoices --


class InvoiceResponse(BaseModel):
    id: int
    school_id: int
    subscription_id: int
    period_month: date
    period_label: str
    amount: float
    status: str
    effective_status: str
    status_label: str
    due_date: date
    paid_at: datetime | None = None
    notes: str | None = None
    school_name: str | None = None
    school_code: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class InvoiceGenerateRequest(BaseModel):
    """Bulk-generate one month's invoices for every live subscription."""

    period_month: date  # any day in the month; normalized to the 1st


class InvoiceUpdate(BaseModel):
    status: str | None = None  # pending | paid | waived
    due_date: date | None = None
    notes: str | None = None


# ------------------------------------------------------------- payments --


class PaymentCreate(BaseModel):
    invoice_id: int
    amount: float = Field(gt=0)
    method: str = "cash"
    reference: str | None = None
    paid_at: date | None = None
    notes: str | None = None


class PaymentResponse(BaseModel):
    id: int
    invoice_id: int
    school_id: int
    amount: float
    method: str
    method_label: str
    reference: str | None = None
    paid_at: date
    notes: str | None = None
    recorded_by_name: str | None = None
    school_name: str | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


# --------------------------------------------------------------- tickets --


class TicketCreate(BaseModel):
    school_id: int
    subject: str = Field(min_length=1, max_length=255)
    description: str | None = None
    priority: str = "normal"


class TicketUpdate(BaseModel):
    subject: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = None
    status: str | None = None
    priority: str | None = None


class TicketResponse(BaseModel):
    id: int
    school_id: int
    subject: str
    description: str | None = None
    status: str
    status_label: str
    priority: str
    priority_label: str
    school_name: str | None = None
    filed_by: str | None = None
    resolved_at: datetime | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# --------------------------------------------------------- platform users --


class PlatformUserUpdate(BaseModel):
    """Patch for a school-less account. Unlike the school-side `UserUpdate`
    this may also move `is_superuser` - guarded by the last-superadmin rule
    in the API, never silently ignored."""

    email: EmailStr | None = None
    first_name: str | None = None
    last_name: str | None = None
    phone: str | None = None
    is_active: bool | None = None
    is_superuser: bool | None = None
    role_id: int | None = None


# ------------------------------------------------------------ dashboard --


class SchoolStatRow(BaseModel):
    """One row of the platform dashboard's per-school table."""

    id: int
    name: str
    code: str
    is_active: bool
    students: int
    users: int
    plan_name: str | None = None
    subscription_status: str | None = None
    monthly_fee: float | None = None
    open_tickets: int = 0
    last_invoice_status: str | None = None


class PlatformDashboardResponse(BaseModel):
    tenants_total: int
    tenants_active: int
    tenants_suspended: int
    mrr: float
    overdue_count: int
    overdue_amount: float
    unpaid_count: int
    unpaid_amount: float
    paid_this_month: float
    open_tickets: int
    platform_users: int
    plans_active: int
    schools: list[SchoolStatRow]


# ------------------------------------------------- subscribed schools --


class SubscribedSchoolRow(BaseModel):
    """One school on the platform roster.

    `start_date` is the date of subscription. It is null for a tenant that
    has no subscription row yet, and such a school is still listed: a school
    nobody has signed up to a plan is exactly what an operator needs to see,
    not hide behind a filter.
    """

    school_id: int
    name: str
    code: str
    # Tenant switch - a suspended school is still on the roster, just dark.
    is_active: bool
    plan_name: str | None = None
    subscription_status: str | None = None
    subscription_status_label: str | None = None
    start_date: date | None = None
    end_date: date | None = None
    monthly_fee: float | None = None
    # `active` = enrollment_status, the same definition every student list
    # in the product uses; withdrawn/transferred/inactive do not count.
    active_students: int = 0
    total_students: int = 0


class SubscribedSchoolsResponse(BaseModel):
    """The roster plus the totals the summary cards read.

    `total_schools` counts the schools that matched the name/code search,
    *before* the status filter; `schools` is what survived that filter, and
    `subscribed` / `active_students` / `mrr` describe **those** rows so the
    cards always agree with the table underneath them.
    """

    schools: list[SubscribedSchoolRow]
    total_schools: int
    subscribed: int
    active_students: int
    mrr: float
