"""Server-rendered mobile page shown when a printed QR code is scanned.

The page is intentionally self-contained (inline CSS, no JS, no auth) so it
opens instantly in any phone browser. It only exposes the fields a stranger
holding a printed slip is allowed to see - never the address, CNIC, phone
numbers or the family account.
"""

from __future__ import annotations

from datetime import UTC, datetime
from html import escape

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.formatting import display_date
from app.models.academic_year import AcademicYear
from app.models.attendance import Attendance, AttendanceDetail
from app.models.fee_invoice import FeeInvoice
from app.models.fee_payment import FeePayment
from app.models.qr_code import QrCode
from app.models.school import School
from app.models.student import Student

CSS = """
:root { color-scheme: light; }
* { box-sizing: border-box; }
body { margin:0; font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;
       background:#f4f6fb; color:#1f2937; -webkit-text-size-adjust:100%; }
.wrap { max-width: 520px; margin: 0 auto; padding: 16px 14px 32px; }
.card { background:#fff; border-radius:14px; box-shadow:0 1px 3px rgba(16,24,40,.10); padding:16px; margin-bottom:14px; }
.brand { text-align:center; }
.brand h1 { font-size:20px; margin:0 0 4px; }
.brand p { margin:0; color:#6b7280; font-size:12px; }
.title { font-size:13px; font-weight:700; text-transform:uppercase; letter-spacing:.06em; color:#6b7280; margin:0 0 10px; }
.row { display:flex; justify-content:space-between; gap:12px; padding:7px 0; border-bottom:1px dashed #eef0f4; font-size:14px; }
.row:last-child { border-bottom:none; }
.row .k { color:#6b7280; }
.row .v { font-weight:600; text-align:right; }
.badge { display:inline-block; padding:3px 9px; border-radius:999px; font-size:11px; font-weight:700; letter-spacing:.03em; }
.b-paid { background:#dcfce7; color:#15803d; }
.b-pending { background:#fee2e2; color:#b91c1c; }
.b-part { background:#fef3c7; color:#b45309; }
.b-verified { background:#dbeafe; color:#1d4ed8; }
.b-neutral { background:#f3f4f6; color:#374151; }
.amount { font-size:30px; font-weight:800; text-align:center; margin:4px 0 2px; }
.muted { color:#6b7280; font-size:12px; text-align:center; }
table.hist { width:100%; border-collapse:collapse; font-size:13px; }
table.hist th { text-align:left; color:#6b7280; font-weight:600; font-size:11px; text-transform:uppercase; padding:6px 0; }
table.hist td { padding:7px 0; border-top:1px solid #eef0f4; }
table.hist td.r, table.hist th.r { text-align:right; }
.att { display:flex; gap:8px; }
.att div { flex:1; text-align:center; background:#f8fafc; border-radius:10px; padding:10px 4px; }
.att b { display:block; font-size:18px; }
.att span { font-size:11px; color:#6b7280; }
.foot { text-align:center; font-size:11px; color:#9ca3af; margin-top:18px; line-height:1.7; }
.foot a { color:#2563eb; }
.warn { background:#fef2f2; border:1px solid #fecaca; color:#b91c1c; border-radius:10px; padding:12px; font-size:13px; }
"""


def _money(amount) -> str:
    return f"Rs. {float(amount or 0.0):,.2f}"


def _row(label: str, value: str) -> str:
    return f'<div class="row"><span class="k">{escape(label)}</span><span class="v">{value}</span></div>'


def _badge(status: str) -> str:
    cls = {
        "paid": "b-paid",
        "present": "b-paid",
        "partially_paid": "b-part",
        "pending": "b-pending",
        "overdue": "b-pending",
        "absent": "b-pending",
        "cancelled": "b-neutral",
    }.get(status, "b-neutral")
    return f'<span class="badge {cls}">{escape(status.replace("_", " ").upper())}</span>'


def _page(title: str, body: str) -> str:
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)}</title>
<style>{CSS}</style>
</head>
<body><div class="wrap">{body}</div></body>
</html>"""


def _school_header(school: School) -> str:
    info = " · ".join(x for x in [school.address, school.phone] if x)
    return (
        '<div class="card brand">'
        f"<h1>{escape(school.name)}</h1>"
        f"<p>{escape(info)}</p>"
        "</div>"
    )


def _student_card(student: Student) -> str:
    class_name = student.school_class.name if student.school_class else "-"
    section_name = student.section.name if student.section else "-"
    rows = "".join([
        _row("Name", escape(f"{student.first_name} {student.last_name}")),
        _row("Student ID", escape(student.student_id)),
        _row("Class", escape(f"{class_name} — {section_name}")),
        _row("Roll No", escape(str(student.roll_number)) if student.roll_number else "-"),
    ])
    return f'<div class="card"><p class="title">Student Profile</p>{rows}</div>'


def _attendance_summary(db: Session, student: Student, academic_year: AcademicYear | None) -> str:
    if academic_year is None:
        return ""
    rows = (
        db.query(AttendanceDetail.status, func.count(AttendanceDetail.id))
        .join(Attendance, Attendance.id == AttendanceDetail.attendance_id)
        .filter(
            AttendanceDetail.student_id == student.id,
            Attendance.school_id == student.school_id,
            Attendance.academic_year_id == academic_year.id,
        )
        .group_by(AttendanceDetail.status)
        .all()
    )
    if not rows:
        return ""
    counts = {status: count for status, count in rows}
    present = counts.get("present", 0) + counts.get("late", 0)
    absent = counts.get("absent", 0)
    leave = counts.get("leave", 0) + counts.get("excused", 0)
    total = present + absent + leave
    pct = round(present * 100 / total) if total else 0
    return (
        '<div class="card"><p class="title">Attendance</p>'
        '<div class="att">'
        f"<div><b>{pct}%</b><span>Present</span></div>"
        f"<div><b>{absent}</b><span>Absent</span></div>"
        f"<div><b>{leave}</b><span>Leave</span></div>"
        f"<div><b>{total}</b><span>Days</span></div>"
        "</div></div>"
    )


def _fee_card(db: Session, student: Student, period: str) -> str:
    open_invoices = (
        db.query(FeeInvoice)
        .filter(
            FeeInvoice.school_id == student.school_id,
            FeeInvoice.student_id == student.id,
            FeeInvoice.status.in_(("pending", "partially_paid", "overdue")),
        )
        .order_by(FeeInvoice.due_date.asc())
        .all()
    )
    month_rows = [i for i in open_invoices if (i.period or "").endswith(period) or (i.due_date and i.due_date.strftime("%Y-%m") == period)]
    month_total = sum(i.amount for i in month_rows)
    month_paid = sum(i.paid_amount or 0.0 for i in month_rows)
    month_balance = round(month_total - month_paid, 2)

    outstanding = round(sum(i.amount - (i.paid_amount or 0.0) for i in open_invoices), 2)
    status = "paid" if month_total and month_balance <= 0.009 else ("pending" if not month_rows or month_paid <= 0 else "partially_paid")

    body = (
        f'<div class="amount">{escape(_money(month_balance if month_rows else 0))}</div>'
        f'<p class="muted">Balance for {escape(period)} {_badge(status)}</p>'
    )
    body += "".join([
        _row("Month fee", escape(_money(month_total))),
        _row("Paid", escape(_money(month_paid))),
        _row("All outstanding", escape(_money(outstanding))),
    ])

    if open_invoices:
        rows = "".join(
            "<tr>"
            f"<td>{escape(i.period or i.due_date.strftime('%b %Y') if i.due_date else '-')}</td>"
            f"<td>{escape(i.fee_head.name if i.fee_head else (i.fee_type.name if i.fee_type else 'Fee'))}</td>"
            f'<td class="r">{escape(_money(max(i.amount - (i.paid_amount or 0.0), 0.0)))}</td>'
            "<td>" + _badge(i.status) + "</td>"
            "</tr>"
            for i in open_invoices[:8]
        )
        body += (
            '<table class="hist"><thead><tr><th>Period</th><th>Head</th><th class="r">Balance</th><th>Status</th></tr></thead>'
            f"<tbody>{rows}</tbody></table>"
        )
    return f'<div class="card"><p class="title">Fee Information</p>{body}</div>'


def _invoice_page(db: Session, school: School, student: Student, invoice: FeeInvoice) -> str:
    payments = (
        db.query(FeePayment)
        .filter(FeePayment.invoice_id == invoice.id)
        .order_by(FeePayment.payment_date.desc())
        .all()
    )
    balance = round(invoice.amount - (invoice.paid_amount or 0.0), 2)
    rows = "".join([
        _row("Invoice", escape(invoice.invoice_number)),
        _row("Period", escape(invoice.period or "-")),
        _row("Due date", escape(display_date(invoice.due_date) or "-")),
        _row("Amount", escape(_money(invoice.amount))),
        _row("Paid", escape(_money(invoice.paid_amount))),
        _row("Balance", escape(_money(balance))),
        _row("Status", _badge(invoice.status)),
    ])
    body = _school_header(school) + _student_card(student) + f'<div class="card"><p class="title">Fee Invoice</p>{rows}</div>'
    if payments:
        pay_rows = "".join(
            "<tr>"
            f"<td>{escape(display_date(p.payment_date))}</td>"
            f"<td>{escape(p.payment_method.title())}</td>"
            f"<td>{escape(p.receipt_number or '-')}</td>"
            f'<td class="r">{escape(_money(p.amount_paid))}</td>'
            "</tr>"
            for p in payments[:10]
        )
        body += (
            '<div class="card"><p class="title">Payments</p>'
            '<table class="hist"><thead><tr><th>Date</th><th>Method</th><th>Receipt</th><th class="r">Amount</th></tr></thead>'
            f"<tbody>{pay_rows}</tbody></table></div>"
        )
    return _page(f"Invoice {invoice.invoice_number} — {school.name}", body)


def _receipt_page(db: Session, school: School, student: Student, payment: FeePayment, invoice: FeeInvoice | None) -> str:
    rows = [
        _row("Receipt No", escape(payment.receipt_number or "-")),
        _row("Amount", escape(_money(payment.amount_paid))),
        _row("Date", escape(display_date(payment.payment_date) or "-")),
        _row("Method", escape(payment.payment_method.title())),
    ]
    if invoice:
        rows.append(_row("Invoice", escape(invoice.invoice_number)))
        rows.append(_row("Period", escape(invoice.period or "-")))
    if payment.transaction_id:
        rows.append(_row("Transaction", escape(payment.transaction_id)))
    rows.append(_row("Verification", '<span class="badge b-verified">VERIFIED</span>'))
    body = (
        _school_header(school)
        + _student_card(student)
        + f'<div class="card"><p class="title">Payment Receipt</p>{"".join(rows)}</div>'
    )
    return _page(f"Receipt {payment.receipt_number or ''} — {school.name}", body)


def _student_page(db: Session, school: School, student: Student, academic_year: AcademicYear | None) -> str:
    period = datetime.now(UTC).strftime("%Y-%m")
    body = _school_header(school) + _student_card(student)
    body += _fee_card(db, student, period)
    body += _attendance_summary(db, student, academic_year)
    return _page(f"{student.first_name} {student.last_name} — {school.name}", body)


def render_qr_page(db: Session, qr: QrCode) -> str:
    """Render the scanned page for a verified, usable QR row."""
    school = db.get(School, qr.school_id)
    student = db.get(Student, qr.student_id)
    if not school or not student:
        return _page("Not found", '<div class="card"><p class="warn">Record not found.</p></div>')

    if qr.qr_type == "invoice":
        invoice = db.get(FeeInvoice, qr.subject_id)
        if not invoice or invoice.school_id != school.id:
            return _page("Not found", '<div class="card"><p class="warn">Invoice not found.</p></div>')
        return _invoice_page(db, school, student, invoice)

    if qr.qr_type == "receipt":
        payment = db.get(FeePayment, qr.subject_id)
        if not payment or payment.school_id != school.id:
            return _page("Not found", '<div class="card"><p class="warn">Receipt not found.</p></div>')
        invoice = db.get(FeeInvoice, payment.invoice_id) if payment.invoice_id else None
        return _receipt_page(db, school, student, payment, invoice)

    academic_year = (
        db.query(AcademicYear)
        .filter(AcademicYear.school_id == school.id, AcademicYear.is_current.is_(True))
        .first()
    )
    return _student_page(db, school, student, academic_year)


def render_error_page(message: str, school_name: str | None = None) -> str:
    title = school_name or "QR Code"
    body = (
        _school_header(School(name=title)) if school_name
        else '<div class="card brand"><h1>QR Code</h1></div>'
    )
    body += f'<div class="card"><p class="warn">{escape(message)}</p></div>'
    return _page(title, body)
