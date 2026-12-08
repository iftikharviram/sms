"""Read-only tools the AI assistant may call.

Every tool in this module:

- only SELECTs data (no creates/updates/deletes - the agent has no other tools);
- hard-filters on the caller's ``school_id`` (multi-tenant guardrail);
- is only exposed to the model when the caller holds the mapped permission
  codename (RBAC guardrail);
- returns a bounded JSON payload (row/length caps).

Tool results are the *only* way the model sees school data.
"""

from __future__ import annotations

import json
from calendar import monthrange
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Callable

from langchain_core.tools import BaseTool, StructuredTool
from pydantic import BaseModel, Field
from sqlalchemy import Date, cast, func, or_
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.academic_year import AcademicYear
from app.models.attendance import Attendance, AttendanceDetail
from app.models.fee_invoice import FeeInvoice
from app.models.fee_payment import FeePayment
from app.models.school_class import SchoolClass
from app.models.section import Section
from app.models.student import Student
from app.models.teacher import Teacher
from app.services.finance_report import get_expense_breakdown, get_summary, get_trend, resolve_period

MAX_ROWS = settings.AI_MAX_TOOL_ROWS


# --------------------------------------------------------------------------
# context
# --------------------------------------------------------------------------
@dataclass
class ToolContext:
    db: Session
    school_id: int
    permissions: set[str] = field(default_factory=set)

    def allows(self, codename: str) -> bool:
        return codename in self.permissions

    def current_academic_year_id(self) -> int | None:
        row = (
            self.db.query(AcademicYear.id)
            .filter(AcademicYear.school_id == self.school_id, AcademicYear.is_current.is_(True))
            .first()
        )
        return row[0] if row else None


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------
def _payload(data: Any) -> str:
    return json.dumps(data, default=str, ensure_ascii=False)


def _error(message: str) -> str:
    return _payload({"error": message})


def _parse_date(value: str | None, *, default: date | None = None) -> date:
    if value:
        try:
            return datetime.strptime(value.strip(), "%Y-%m-%d").date()
        except ValueError:
            pass
    return default or date.today()


def _month_bounds(period: str) -> tuple[date, date] | None:
    """Turn 'YYYY-MM' (or a preset) into first/last day of that month."""
    today = date.today()
    try:
        if period and len(period) == 7 and period[4] == "-":
            year, month = int(period[:4]), int(period[5:7])
            return date(year, month, 1), date(year, month, monthrange(year, month)[1])
    except ValueError:
        return None

    presets = {
        "this_month": (today.year, today.month),
        "last_month": (today.year - 1, 12) if today.month == 1 else (today.year, today.month - 1),
    }
    if period in presets:
        year, month = presets[period]
        return date(year, month, 1), date(year, month, monthrange(year, month)[1])
    return None


def _class_id(ctx: ToolContext, class_name: str | None) -> int | None:
    """Resolve a fuzzy class name ('class 9', '9', 'cls09') to a class id."""
    if not class_name:
        return None
    needle = class_name.strip()
    row = (
        ctx.db.query(SchoolClass.id)
        .filter(SchoolClass.school_id == ctx.school_id)
        .filter(or_(SchoolClass.name.ilike(f"%{needle}%"), SchoolClass.code.ilike(f"%{needle}%")))
        .order_by(SchoolClass.id)
        .first()
    )
    return row[0] if row else None


def _section_label(section: Section | None, school_class: SchoolClass | None) -> str:
    cls = school_class.name if school_class else "?"
    if section is None:
        return cls
    return f"{cls} - {section.name}"


# --------------------------------------------------------------------------
# tool input schemas
# --------------------------------------------------------------------------
class _DateInput(BaseModel):
    date: str | None = Field(default=None, description="Date in YYYY-MM-DD. Defaults to today.")


class _AbsentInput(BaseModel):
    date: str | None = Field(default=None, description="Date in YYYY-MM-DD. Defaults to today.")
    class_name: str | None = Field(default=None, description="Optional class filter, e.g. 'Class 9'.")
    limit: int = Field(default=30, ge=1, le=MAX_ROWS, description="Maximum students to list.")


class _SectionAttendanceInput(BaseModel):
    date: str | None = Field(default=None, description="Date in YYYY-MM-DD. Defaults to today.")


class _PeriodInput(BaseModel):
    period: str | None = Field(
        default=None,
        description="Billing month as YYYY-MM, or 'this_month' / 'last_month'. Defaults to the current month.",
    )


class _ClassPeriodInput(BaseModel):
    period: str | None = Field(default=None, description="Billing month as YYYY-MM, or 'this_month' / 'last_month'.")
    class_name: str | None = Field(default=None, description="Optional class filter, e.g. 'Class 9'.")
    limit: int = Field(default=MAX_ROWS, ge=1, le=MAX_ROWS)


class _FinanceInput(BaseModel):
    period: str | None = Field(
        default="last_month",
        description="this_month / last_month / this_year / last_year / custom",
    )
    from_date: str | None = Field(default=None, description="Start date YYYY-MM-DD (period=custom).")
    to_date: str | None = Field(default=None, description="End date YYYY-MM-DD (period=custom).")


class _TrendInput(BaseModel):
    from_date: str | None = Field(default=None, description="Start date YYYY-MM-DD. Defaults to 12 months ago.")
    to_date: str | None = Field(default=None, description="End date YYYY-MM-DD. Defaults to today.")


class _ClassInput(BaseModel):
    class_name: str | None = Field(default=None, description="Optional class filter, e.g. 'Class 9'.")


class _NoInput(BaseModel):
    """This tool takes no arguments."""


# --------------------------------------------------------------------------
# tool implementations
# --------------------------------------------------------------------------
def _school_overview(ctx: ToolContext) -> str:
    db, school_id = ctx.db, ctx.school_id
    academic_year = (
        db.query(AcademicYear).filter(AcademicYear.school_id == school_id, AcademicYear.is_current.is_(True)).first()
    )
    total_students = (
        db.query(func.count(Student.id))
        .filter(Student.school_id == school_id, Student.enrollment_status == "active")
        .scalar()
        or 0
    )
    total_teachers = (
        db.query(func.count(Teacher.id))
        .filter(Teacher.school_id == school_id, Teacher.employment_status == "active")
        .scalar()
        or 0
    )
    total_classes = db.query(func.count(SchoolClass.id)).filter(SchoolClass.school_id == school_id).scalar() or 0
    today = date.today()
    today_stats = (
        db.query(AttendanceDetail.status, func.count(AttendanceDetail.id))
        .join(Attendance, Attendance.id == AttendanceDetail.attendance_id)
        .filter(Attendance.school_id == school_id, Attendance.date == today)
        .group_by(AttendanceDetail.status)
        .all()
    )
    counts = {status: cnt for status, cnt in today_stats}
    outstanding = (
        db.query(func.coalesce(func.sum(FeeInvoice.amount - FeeInvoice.paid_amount), 0))
        .filter(FeeInvoice.school_id == school_id, FeeInvoice.status.in_(["pending", "partially_paid"]))
        .scalar()
        or 0
    )
    month_start = today.replace(day=1)
    month_collection = (
        db.query(func.coalesce(func.sum(FeePayment.amount_paid), 0))
        .filter(
            FeePayment.school_id == school_id, FeePayment.payment_date >= month_start, FeePayment.payment_date <= today
        )
        .scalar()
        or 0
    )
    return _payload(
        {
            "date": today.isoformat(),
            "academic_year": academic_year.name if academic_year else None,
            "active_students": total_students,
            "active_teachers": total_teachers,
            "classes": total_classes,
            "today_attendance": {
                "present": counts.get("present", 0),
                "absent": counts.get("absent", 0),
                "late": counts.get("late", 0),
                "leave": counts.get("leave", 0),
            },
            "outstanding_fees": round(float(outstanding), 2),
            "collected_this_month": round(float(month_collection), 2),
        }
    )


def _attendance_summary(ctx: ToolContext, date: str | None) -> str:
    day = _parse_date(date)
    stats = (
        ctx.db.query(AttendanceDetail.status, func.count(AttendanceDetail.id))
        .join(Attendance, Attendance.id == AttendanceDetail.attendance_id)
        .filter(Attendance.school_id == ctx.school_id, Attendance.date == day)
        .group_by(AttendanceDetail.status)
        .all()
    )
    counts = {status: cnt for status, cnt in stats}
    marked_sections = (
        ctx.db.query(func.count(func.distinct(Attendance.section_id)))
        .filter(Attendance.school_id == ctx.school_id, Attendance.date == day)
        .scalar()
        or 0
    )
    total = sum(counts.values())
    present = counts.get("present", 0)
    return _payload(
        {
            "date": day.isoformat(),
            "marked_sections": marked_sections,
            "total_students_marked": total,
            "present": present,
            "absent": counts.get("absent", 0),
            "late": counts.get("late", 0),
            "leave": counts.get("leave", 0),
            "attendance_percentage": round(present * 100.0 / total, 1) if total else None,
            "attendance_marked": total > 0,
        }
    )


def _section_attendance(ctx: ToolContext, date: str | None) -> str:
    day = _parse_date(date)
    rows = (
        ctx.db.query(
            SchoolClass.name,
            Section.name,
            AttendanceDetail.status,
            func.count(AttendanceDetail.id),
        )
        .join(Attendance, Attendance.id == AttendanceDetail.attendance_id)
        .join(Section, Section.id == Attendance.section_id)
        .join(SchoolClass, SchoolClass.id == Section.class_id)
        .filter(Attendance.school_id == ctx.school_id, Attendance.date == day)
        .group_by(SchoolClass.name, Section.name, AttendanceDetail.status)
        .all()
    )
    per_section: dict[str, dict[str, Any]] = {}
    for class_name, section_name, status, count in rows:
        key = f"{class_name} - {section_name}"
        bucket = per_section.setdefault(
            key, {"class": class_name, "section": section_name, "present": 0, "absent": 0, "late": 0, "leave": 0}
        )
        if status in bucket:
            bucket[status] = count
    result = []
    for bucket in per_section.values():
        marked = bucket["present"] + bucket["absent"] + bucket["late"] + bucket["leave"]
        bucket["total_marked"] = marked
        bucket["attendance_percentage"] = round(bucket["present"] * 100.0 / marked, 1) if marked else None
        result.append(bucket)
    result.sort(key=lambda b: (b["attendance_percentage"] if b["attendance_percentage"] is not None else 999))
    return _payload({"date": day.isoformat(), "sections": result[:MAX_ROWS], "note": "Sorted worst attendance first."})


def _absent_students(ctx: ToolContext, date: str | None, class_name: str | None, limit: int) -> str:
    day = _parse_date(date)
    query = (
        ctx.db.query(Student.first_name, Student.last_name, Student.student_id, SchoolClass.name, Section.name)
        .join(AttendanceDetail, AttendanceDetail.student_id == Student.id)
        .join(Attendance, Attendance.id == AttendanceDetail.attendance_id)
        .outerjoin(Section, Section.id == Student.section_id)
        .outerjoin(SchoolClass, SchoolClass.id == Student.class_id)
        .filter(
            Attendance.school_id == ctx.school_id,
            Attendance.date == day,
            AttendanceDetail.status == "absent",
        )
        .order_by(SchoolClass.name, Section.name, Student.roll_number)
    )
    class_id = _class_id(ctx, class_name)
    if class_id is not None:
        query = query.filter(Student.class_id == class_id)
    rows = query.limit(min(limit, MAX_ROWS)).all()
    students = [
        {
            "name": f"{first} {last}".strip(),
            "student_id": sid,
            "class": cls or "?",
            "section": sec or "-",
        }
        for first, last, sid, cls, sec in rows
    ]
    return _payload({"date": day.isoformat(), "count": len(students), "students": students})


def _unpaid_fees(ctx: ToolContext, period: str | None, class_name: str | None, limit: int) -> str:
    db, school_id = ctx.db, ctx.school_id
    query = (
        db.query(FeeInvoice, Student.first_name, Student.last_name, Student.student_id, SchoolClass.name)
        .join(Student, Student.id == FeeInvoice.student_id)
        .outerjoin(SchoolClass, SchoolClass.id == Student.class_id)
        .filter(
            FeeInvoice.school_id == school_id,
            FeeInvoice.status.in_(["pending", "partially_paid"]),
            FeeInvoice.amount - FeeInvoice.paid_amount > 0,
        )
    )
    period_label = None
    bounds = _month_bounds(period or "this_month")
    if bounds:
        start, end = bounds
        period_label = f"{start.strftime('%b %Y')}"
        query = query.filter(
            or_(
                FeeInvoice.period == start.strftime("%Y-%m"),
                (FeeInvoice.due_date >= start) & (FeeInvoice.due_date <= end),
            )
        )
    class_id = _class_id(ctx, class_name)
    if class_id is not None:
        query = query.filter(Student.class_id == class_id)
    rows = query.order_by(FeeInvoice.due_date).limit(min(limit, MAX_ROWS)).all()
    invoices = []
    total_due = 0.0
    for invoice, first, last, sid, cls in rows:
        due = round(float(invoice.amount) - float(invoice.paid_amount), 2)
        total_due += due
        invoices.append(
            {
                "student": f"{first} {last}".strip(),
                "student_id": sid,
                "class": cls or "?",
                "invoice_number": invoice.invoice_number,
                "amount": round(float(invoice.amount), 2),
                "paid": round(float(invoice.paid_amount), 2),
                "due": due,
                "due_date": invoice.due_date.isoformat() if invoice.due_date else None,
                "status": invoice.status,
            }
        )
    return _payload(
        {
            "period": period_label or "all outstanding",
            "count": len(invoices),
            "total_due": round(total_due, 2),
            "invoices": invoices,
            "truncated": len(invoices) >= MAX_ROWS,
        }
    )


def _fee_summary(ctx: ToolContext, period: str | None) -> str:
    db, school_id = ctx.db, ctx.school_id
    bounds = _month_bounds(period or "this_month")
    label = "all time"
    invoiced_q = db.query(func.coalesce(func.sum(FeeInvoice.amount), 0), func.count(FeeInvoice.id)).filter(
        FeeInvoice.school_id == school_id
    )
    collected_q = db.query(func.coalesce(func.sum(FeePayment.amount_paid), 0), func.count(FeePayment.id)).filter(
        FeePayment.school_id == school_id
    )
    if bounds:
        start, end = bounds
        label = start.strftime("%b %Y")
        invoiced_q = invoiced_q.filter(
            cast(FeeInvoice.created_at, Date) >= start, cast(FeeInvoice.created_at, Date) <= end
        )
        collected_q = collected_q.filter(FeePayment.payment_date >= start, FeePayment.payment_date <= end)
    invoiced, invoice_count = invoiced_q.one()
    collected, payment_count = collected_q.one()
    outstanding = (
        db.query(func.coalesce(func.sum(FeeInvoice.amount - FeeInvoice.paid_amount), 0))
        .filter(FeeInvoice.school_id == school_id, FeeInvoice.status.in_(["pending", "partially_paid"]))
        .scalar()
        or 0
    )
    overdue_count = (
        db.query(func.count(FeeInvoice.id))
        .filter(
            FeeInvoice.school_id == school_id,
            FeeInvoice.due_date < date.today(),
            FeeInvoice.status.in_(["pending", "partially_paid"]),
        )
        .scalar()
        or 0
    )
    return _payload(
        {
            "period": label,
            "invoiced": round(float(invoiced), 2),
            "invoice_count": int(invoice_count),
            "collected": round(float(collected), 2),
            "payment_count": int(payment_count),
            "outstanding_total": round(float(outstanding), 2),
            "overdue_invoices": int(overdue_count),
        }
    )


def _finance_summary(ctx: ToolContext, period: str | None, from_date: str | None, to_date: str | None) -> str:
    try:
        start = datetime.strptime(from_date, "%Y-%m-%d").date() if from_date else None
        end = datetime.strptime(to_date, "%Y-%m-%d").date() if to_date else None
        info = resolve_period(period or "last_month", start, end)
    except ValueError as exc:
        return _error(str(exc))
    summary = get_summary(ctx.db, ctx.school_id, info.period, info.from_date, info.to_date)
    return _payload(summary.model_dump())


def _finance_trend(ctx: ToolContext, from_date: str | None, to_date: str | None) -> str:
    end = datetime.strptime(to_date, "%Y-%m-%d").date() if to_date else date.today()
    if from_date:
        start = datetime.strptime(from_date, "%Y-%m-%d").date()
    else:
        start = date(end.year - 1, end.month, 1)
    if start > end:
        return _error("from_date must be on or before to_date")

    trend = get_trend(ctx.db, ctx.school_id, start, end)
    return _payload(
        {
            "from_date": trend.from_date.isoformat(),
            "to_date": trend.to_date.isoformat(),
            "total_income": trend.total_income,
            "total_expense": trend.total_expense,
            "total_net": trend.total_net,
            "rows": [
                {"month": row.month, "label": row.label, "income": row.income, "expense": row.expense, "net": row.net}
                for row in trend.rows[:24]
            ],
        }
    )


def _expense_breakdown(ctx: ToolContext, period: str | None) -> str:
    bounds = _month_bounds(period or "this_month")
    if not bounds:
        return _error("Use a YYYY-MM period such as '2026-09', or 'this_month' / 'last_month'.")
    start, end = bounds
    rows = get_expense_breakdown(ctx.db, ctx.school_id, start, end)
    return _payload(
        {
            "period": start.strftime("%b %Y"),
            "rows": [{"category": r.label, "amount": r.amount, "count": r.count} for r in rows[:MAX_ROWS]],
            "total": round(sum(r.amount for r in rows), 2),
        }
    )


def _students_overview(ctx: ToolContext, class_name: str | None) -> str:
    db, school_id = ctx.db, ctx.school_id
    query = (
        db.query(SchoolClass.name, func.count(Student.id))
        .outerjoin(Student, (Student.class_id == SchoolClass.id) & (Student.school_id == school_id))
        .filter(SchoolClass.school_id == school_id)
    )
    class_id = _class_id(ctx, class_name)
    if class_id is not None:
        query = query.filter(SchoolClass.id == class_id)
    by_class = [
        {"class": name, "students": count}
        for name, count in query.group_by(SchoolClass.name).order_by(SchoolClass.name).all()
    ]
    active = (
        db.query(func.count(Student.id))
        .filter(Student.school_id == school_id, Student.enrollment_status == "active")
        .scalar()
        or 0
    )
    inactive = (
        db.query(func.count(Student.id))
        .filter(Student.school_id == school_id, Student.enrollment_status != "active")
        .scalar()
        or 0
    )
    by_gender = (
        db.query(Student.gender, func.count(Student.id))
        .filter(Student.school_id == school_id, Student.enrollment_status == "active")
        .group_by(Student.gender)
        .all()
    )
    return _payload(
        {
            "active_students": active,
            "inactive_students": inactive,
            "by_class": by_class[:MAX_ROWS],
            "by_gender": {gender or "unknown": count for gender, count in by_gender},
        }
    )


def _teachers_overview(ctx: ToolContext) -> str:
    db, school_id = ctx.db, ctx.school_id
    by_status = (
        db.query(Teacher.employment_status, func.count(Teacher.id))
        .filter(Teacher.school_id == school_id)
        .group_by(Teacher.employment_status)
        .all()
    )
    total_salary = (
        db.query(func.coalesce(func.sum(Teacher.base_salary), 0)).filter(Teacher.school_id == school_id).scalar() or 0
    )
    return _payload(
        {
            "by_status": {status or "unknown": count for status, count in by_status},
            "total_base_salary": round(float(total_salary), 2),
        }
    )


# --------------------------------------------------------------------------
# registry
# --------------------------------------------------------------------------
def build_tools(ctx: ToolContext) -> list[BaseTool]:
    """Create the read-only tools this user is allowed to use."""
    tools: list[BaseTool] = []

    def add(name: str, description: str, func: Callable[..., str], schema: type[BaseModel], permission: str) -> None:
        if not ctx.allows(permission):
            return
        tools.append(StructuredTool.from_function(func=func, name=name, description=description, args_schema=schema))

    add(
        "get_school_overview",
        "Headline numbers for the school: active students/teachers/classes, today's attendance and fee totals.",
        lambda: _school_overview(ctx),
        _NoInput,
        "view_dashboard",
    )
    add(
        "get_attendance_summary",
        "Attendance totals for one day (present/absent/late/leave, % marked). Defaults to today.",
        lambda date=None: _attendance_summary(ctx, date),
        _DateInput,
        "view_attendance",
    )
    add(
        "get_section_attendance",
        "Per class/section attendance for one day, sorted worst first. Use for questions like 'which classes have the lowest attendance'.",
        lambda date=None: _section_attendance(ctx, date),
        _SectionAttendanceInput,
        "view_attendance",
    )
    add(
        "get_absent_students",
        "Names of absent students for one day, optionally filtered by class.",
        lambda date=None, class_name=None, limit=30: _absent_students(ctx, date, class_name, limit),
        _AbsentInput,
        "view_attendance",
    )
    add(
        "get_unpaid_fees",
        "Outstanding (unpaid / partly paid) fee invoices, usually for one billing month.",
        lambda period=None, class_name=None, limit=MAX_ROWS: _unpaid_fees(ctx, period, class_name, limit),
        _ClassPeriodInput,
        "view_feeinvoice",
    )
    add(
        "get_fee_summary",
        "Fee invoiced, collected, outstanding and overdue counts for one billing month.",
        lambda period=None: _fee_summary(ctx, period),
        _PeriodInput,
        "view_feeinvoice",
    )
    add(
        "get_finance_summary",
        "Income (fee collections) vs expenses (manual expenses + finalized salaries) for a period.",
        lambda period="last_month", from_date=None, to_date=None: _finance_summary(ctx, period, from_date, to_date),
        _FinanceInput,
        "view_finance",
    )
    add(
        "get_finance_trend",
        "Month-by-month income/expense/net trend for charting.",
        lambda from_date=None, to_date=None: _finance_trend(ctx, from_date, to_date),
        _TrendInput,
        "view_finance",
    )
    add(
        "get_expense_breakdown",
        "Expense totals by category (including payroll) for one month.",
        lambda period=None: _expense_breakdown(ctx, period),
        _PeriodInput,
        "view_expense",
    )
    add(
        "get_students_overview",
        "Student counts by class, gender and enrollment status.",
        lambda class_name=None: _students_overview(ctx, class_name),
        _ClassInput,
        "view_student",
    )
    add(
        "get_teachers_overview",
        "Teacher counts by employment status and total base salary.",
        lambda: _teachers_overview(ctx),
        _NoInput,
        "view_teacher",
    )
    return tools


# Catalogue used by the API docs / capability endpoint: name -> permission.
TOOL_PERMISSIONS: dict[str, str] = {
    "get_school_overview": "view_dashboard",
    "get_attendance_summary": "view_attendance",
    "get_section_attendance": "view_attendance",
    "get_absent_students": "view_attendance",
    "get_unpaid_fees": "view_feeinvoice",
    "get_fee_summary": "view_feeinvoice",
    "get_finance_summary": "view_finance",
    "get_finance_trend": "view_finance",
    "get_expense_breakdown": "view_expense",
    "get_students_overview": "view_student",
    "get_teachers_overview": "view_teacher",
}
