"""Salary slip PDF (ReportLab) - one A4 page per employee per month."""

from __future__ import annotations

from io import BytesIO

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.core.formatting import display_date
from app.schemas.payroll import PayslipResponse

MARGIN = 18 * mm
USABLE_W = A4[0] - 2 * MARGIN

MONTHS = [
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
]

_ACCENT = colors.HexColor("#1f4e79")
_LIGHT = colors.HexColor("#eef3f8")


def _styles() -> dict:
    base = getSampleStyleSheet()
    return {
        "title": ParagraphStyle("pt", parent=base["Title"], fontSize=16, textColor=_ACCENT, spaceAfter=2),
        "school": ParagraphStyle("ps", parent=base["Normal"], fontSize=11, alignment=TA_CENTER, textColor=colors.black),
        "meta": ParagraphStyle("pm", parent=base["Normal"], fontSize=9, textColor=colors.HexColor("#444444")),
        "label": ParagraphStyle("pl", parent=base["Normal"], fontSize=10),
        "value": ParagraphStyle("pv", parent=base["Normal"], fontSize=10, alignment=TA_RIGHT),
        "head": ParagraphStyle("ph", parent=base["Normal"], fontSize=10, textColor=colors.white),
        "head_right": ParagraphStyle(
            "phr", parent=base["Normal"], fontSize=10, textColor=colors.white, alignment=TA_RIGHT
        ),
        "total": ParagraphStyle("ptot", parent=base["Normal"], fontSize=11, alignment=TA_RIGHT),
        "note": ParagraphStyle("pn", parent=base["Normal"], fontSize=8, textColor=colors.HexColor("#666666")),
    }


def _money(amount: float) -> str:
    return f"{amount:,.2f}"


def build_payslip_pdf(data: PayslipResponse) -> bytes:
    """Render one salary slip as PDF bytes."""
    st = _styles()
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=MARGIN,
        rightMargin=MARGIN,
        topMargin=MARGIN,
        bottomMargin=MARGIN,
        title=f"Payslip {data.teacher_name or ''} {MONTHS[data.month - 1]} {data.year}",
    )

    elements = [
        Paragraph(data.school_name or "School", st["school"]),
        Paragraph("SALARY SLIP", st["title"]),
        Spacer(1, 4 * mm),
    ]

    meta = Table(
        [
            [
                Paragraph(f"<b>Employee:</b> {data.teacher_name or '-'}", st["meta"]),
                Paragraph(f"<b>Month:</b> {MONTHS[data.month - 1]} {data.year}", st["meta"]),
            ],
            [
                Paragraph(f"<b>Designation:</b> {data.designation or '-' }", st["meta"]),
                Paragraph(f"<b>Status:</b> {'Finalized' if data.is_finalized else 'Draft'}", st["meta"]),
            ],
        ],
        colWidths=[USABLE_W / 2, USABLE_W / 2],
    )
    meta.setStyle(TableStyle([("BOTTOMPADDING", (0, 0), (-1, -1), 2), ("TOPPADDING", (0, 0), (-1, -1), 2)]))
    elements.append(meta)
    elements.append(Spacer(1, 5 * mm))

    rows = [
        [Paragraph("Description", st["head"]), Paragraph("Amount (PKR)", st["head_right"])],
        [Paragraph("Basic salary", st["label"]), Paragraph(_money(data.base_salary), st["value"])],
    ]
    for allowance in data.allowances or []:
        name = allowance.get("name", "Allowance") if isinstance(allowance, dict) else str(allowance)
        amount = allowance.get("amount", 0) if isinstance(allowance, dict) else 0
        rows.append([Paragraph(f"+ {name}", st["label"]), Paragraph(_money(float(amount)), st["value"])])
    rows.append(
        [Paragraph("<b>Gross salary</b>", st["label"]), Paragraph(f"<b>{_money(data.gross_salary)}</b>", st["value"])]
    )
    for deduction in data.deductions or []:
        name = deduction.get("name", "Deduction") if isinstance(deduction, dict) else str(deduction)
        amount = deduction.get("amount", 0) if isinstance(deduction, dict) else 0
        rows.append([Paragraph(f"- {name}", st["label"]), Paragraph(_money(float(amount)), st["value"])])
    if data.attendance_deduction:
        rows.append(
            [
                Paragraph("- Attendance deduction", st["label"]),
                Paragraph(_money(data.attendance_deduction), st["value"]),
            ]
        )
    rows.append(
        [Paragraph("<b>Net salary</b>", st["total"]), Paragraph(f"<b>{_money(data.net_salary)}</b>", st["total"])]
    )

    table = Table(rows, colWidths=[USABLE_W * 0.6, USABLE_W * 0.4])
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), _ACCENT),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#c8d3e0")),
                ("ALIGN", (1, 0), (1, -1), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ("BACKGROUND", (0, len(rows) - 1), (-1, len(rows) - 1), _LIGHT),
            ]
        )
    )
    elements.append(table)
    elements.append(Spacer(1, 6 * mm))

    if data.payment_status:
        payment_line = (
            f"Paid on {display_date(data.payment_date) or '-'} "
            f"via {(data.payment_method or '').replace('_', ' ')}"
        )
        if data.payment_status == "reversed":
            payment_line += " (REVERSED)"
        elements.append(Paragraph(payment_line, st["meta"]))
    else:
        elements.append(Paragraph("Payment pending", st["meta"]))

    elements.append(Spacer(1, 8 * mm))
    elements.append(Paragraph("___________________________", st["meta"]))
    elements.append(Paragraph("Authorized signature", st["note"]))

    doc.build(elements)
    return buffer.getvalue()
