"""PDF generation for fee slips and payment receipts (ReportLab)."""

from io import BytesIO

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.core.formatting import display_date, display_datetime, now_pk

MARGIN = 15 * mm

PAGE_W, PAGE_H = A4
USABLE_W = PAGE_W - 2 * MARGIN

_RECEIPT = "RECEIPT"
_SLIP = "SLIP"

_ONES = [
    "", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine",
    "Ten", "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen",
    "Seventeen", "Eighteen", "Nineteen",
]
_TENS = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"]


def _two_digits(n: int) -> str:
    if n < 20:
        return _ONES[n]
    word = _TENS[n // 10]
    if n % 10:
        word += f" {_ONES[n % 10]}"
    return word


def _three_digits(n: int) -> str:
    word = ""
    if n >= 100:
        word = f"{_ONES[n // 100]} Hundred"
        n %= 100
        if n:
            word += " "
    if n:
        word += _two_digits(n)
    return word


def amount_in_words(amount: float) -> str:
    """Convert amount to words using the lakh/crore numbering system."""
    amount = round(float(amount), 2)
    rupees = int(amount)
    paise = int(round((amount - rupees) * 100))

    if rupees == 0 and paise == 0:
        return "Zero Rupees Only"

    crore = rupees // 10000000
    rupees %= 10000000
    lakh = rupees // 100000
    rupees %= 100000
    thousand = rupees // 1000
    rupees %= 1000

    parts = []
    if crore:
        parts.append(f"{_three_digits(crore)} Crore")
    if lakh:
        parts.append(f"{_three_digits(lakh)} Lakh")
    if thousand:
        parts.append(f"{_three_digits(thousand)} Thousand")
    if rupees:
        parts.append(_three_digits(rupees))

    text = " ".join(parts) + (" Rupee" if rupees == 1 and not crore and not lakh and not thousand else " Rupees")
    if paise:
        text += f" and {_two_digits(paise)} Paise"
    return text + " Only"


def _money(amount: float) -> str:
    return f"Rs. {amount:,.2f}"


def _styles():
    return {
        "school": ParagraphStyle(
            "school", fontName="Helvetica-Bold", fontSize=17, alignment=TA_CENTER, spaceAfter=2
        ),
        "school_info": ParagraphStyle(
            "school_info", fontName="Helvetica", fontSize=9, alignment=TA_CENTER, textColor=colors.HexColor("#555555")
        ),
        "title": ParagraphStyle(
            "title", fontName="Helvetica-Bold", fontSize=14, alignment=TA_CENTER, spaceBefore=4, spaceAfter=8
        ),
        "meta": ParagraphStyle("meta", fontName="Helvetica", fontSize=9.5, leading=13),
        "meta_bold": ParagraphStyle("meta_bold", fontName="Helvetica-Bold", fontSize=9.5, leading=13),
        "note": ParagraphStyle(
            "note", fontName="Helvetica-Oblique", fontSize=8.5, alignment=TA_CENTER, textColor=colors.HexColor("#666666")
        ),
        "cell": ParagraphStyle("cell", fontName="Helvetica", fontSize=9.5, leading=12),
        "cell_bold": ParagraphStyle("cell_bold", fontName="Helvetica-Bold", fontSize=9.5, leading=12),
        "cell_center": ParagraphStyle("cell_center", fontName="Helvetica", fontSize=9.5, alignment=TA_CENTER, leading=12),
    }


def _school_header(school, title: str):
    """Return the header flowables shared by slip and receipt."""
    st = _styles()
    lines = [Paragraph(school.name, st["school"])]
    info = " · ".join(x for x in [school.address, school.phone, school.email] if x)
    if info:
        lines.append(Paragraph(info, st["school_info"]))
    lines.append(Paragraph(f"<b>{title}</b>", st["title"]))
    return lines


def _student_grid(student, class_name: str | None, session_name: str | None) -> Table:
    st = _styles()
    name = f"{student.first_name} {student.last_name}"
    rows = [
        [Paragraph("Student:", st["meta_bold"]), Paragraph(name, st["meta"]),
         Paragraph("Student ID:", st["meta_bold"]), Paragraph(student.student_id, st["meta"])],
        [Paragraph("Class:", st["meta_bold"]), Paragraph(class_name or "-", st["meta"]),
         Paragraph("Session:", st["meta_bold"]), Paragraph(session_name or "-", st["meta"])],
    ]
    if student.father_name:
        rows.append([Paragraph("Father:", st["meta_bold"]), Paragraph(student.father_name, st["meta"]),
                     Paragraph("Phone:", st["meta_bold"]), Paragraph(student.phone or "-", st["meta"])])
    table = Table(rows, colWidths=[22 * mm, 74 * mm, 22 * mm, 74 * mm])
    table.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 1.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5)]))
    return table


def _grid_lines(rows: list, header: bool = True) -> Table:
    st = _styles()
    styled = []
    for i, row in enumerate(rows):
        if i == 0 and header:
            styled.append([Paragraph(f"<b>{c}</b>", st["cell_center"]) for c in row])
        else:
            styled.append([Paragraph(str(c), st["cell"] if i % 2 == 0 else st["cell"]) for c in row])
    return styled


def _receipt_table(invoice) -> tuple[Table, float, float]:
    """Items table for one invoice. Returns (table, paid_total, balance)."""
    st = _styles()
    head_name = invoice.fee_head.name if invoice.fee_head else (invoice.fee_type.name if invoice.fee_type else "Fee")
    amount = float(invoice.amount)
    paid = float(invoice.paid_amount)
    balance = round(amount - paid, 2)

    data = _grid_lines([
        ["#", "Fee Head", "Period", "Amount", "Paid", "Balance"],
        [1, head_name, invoice.period or "-", _money(amount), _money(paid), _money(balance)],
    ])
    table = Table(data, colWidths=[10 * mm, 58 * mm, 30 * mm, 38 * mm, 38 * mm, 38 * mm], repeatRows=1)
    table.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#BBBBBB")),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EEEEEE")),
        ("ALIGN", (2, 1), (-1, 1), "RIGHT"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    return table, paid, balance


def _payments_table(payments) -> Table | None:
    if not payments:
        return None
    st = _styles()
    rows = _grid_lines([
        ["Date", "Method", "Transaction", "Receipt No", "Amount"],
        *[[p.payment_date, p.payment_method.replace("_", " ").title(), p.transaction_id or "-", p.receipt_number or "-", _money(p.amount_paid)] for p in payments],
    ])
    table = Table(rows, colWidths=[30 * mm, 40 * mm, 45 * mm, 40 * mm, 45 * mm])
    table.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#BBBBBB")),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EEEEEE")),
        ("ALIGN", (4, 1), (4, -1), "RIGHT"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    return table


def _signatures() -> Table:
    st = _styles()
    table = Table(
        [[Paragraph("<b>Authorized Signature</b>", st["cell_center"]), Paragraph("<b>Student / Parent Signature</b>", st["cell_center"])]],
        colWidths=[USABLE_W / 2, USABLE_W / 2],
    )
    table.setStyle(TableStyle([("TOPPADDING", (0, 0), (-1, -1), 40), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
    return table


def _footer(kind: str, page_no: int) -> list:
    st = _styles()
    lines = [Spacer(1, 8)]
    if kind == _SLIP:
        lines.append(Paragraph("Board fee will be charged according to the board schedule.", st["note"]))
    lines.append(Paragraph("This is a computer-generated document and does not require a signature to be valid.", st["note"]))
    lines.append(Paragraph(f"Page {page_no} · Generated on {display_datetime(now_pk())}", st["note"]))
    return lines


def _build(elements: list) -> bytes:
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=MARGIN,
        rightMargin=MARGIN,
        topMargin=MARGIN,
        bottomMargin=MARGIN,
        title="Fee Document",
        author="School Management System",
    )
    doc.build(elements)
    return buffer.getvalue()


def _qr_block(qr_url: str | None, caption: str, st: dict) -> list:
    """Left-aligned QR image + caption, used above the signature line."""
    if not qr_url:
        return []
    try:
        from app.services.qr import qr_image_flowable

        image = qr_image_flowable(qr_url, width_mm=26)
    except Exception:  # noqa: BLE001 - never fail a PDF because a QR lib hiccupped
        return []
    table = Table([[image, Paragraph(caption, st["note"])]], colWidths=[30 * mm, USABLE_W - 30 * mm])
    table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("ALIGN", (1, 0), (1, 0), "LEFT"),
    ]))
    return [Spacer(1, 4), table]


def build_invoice_receipt(school, student, invoice, payments, class_name: str | None, session_name: str | None, received_by_name: str | None = None, qr_url: str | None = None) -> bytes:
    """Payment receipt for a single invoice (fee head + payments + balance)."""
    st = _styles()
    elements: list = _school_header(school, _RECEIPT)

    meta = Table(
        [
            [Paragraph("Receipt No:", st["meta_bold"]), Paragraph(invoice.invoice_number, st["meta"]),
             Paragraph("Date:", st["meta_bold"]), Paragraph(display_date(invoice.due_date), st["meta"])],
        ],
        colWidths=[26 * mm, 78 * mm, 20 * mm, 66 * mm],
    )
    meta.setStyle(TableStyle([("TOPPADDING", (0, 0), (-1, -1), 1.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5)]))
    elements.append(meta)
    elements.append(Spacer(1, 6))
    elements.append(_student_grid(student, class_name, session_name))
    elements.append(Spacer(1, 8))

    items, paid, balance = _receipt_table(invoice)
    elements.append(items)
    elements.append(Spacer(1, 6))

    summary = Table(
        [
            [Paragraph("", st["cell"]), Paragraph("<b>Total Amount</b>", st["cell"]),
             Paragraph(f"<b>{_money(invoice.amount)}</b>", st["cell"])],
            [Paragraph("", st["cell"]), Paragraph("<b>Amount Paid</b>", st["cell"]),
             Paragraph(f"<b>{_money(paid)}</b>", st["cell"])],
            [Paragraph("", st["cell"]), Paragraph(f"<b>Balance Due</b>", st["cell"]),
             Paragraph(f"<b>{_money(balance)}</b>", st["cell"])],
        ],
        colWidths=[50 * mm, 90 * mm, 50 * mm],
    )
    summary.setStyle(TableStyle([
        ("ALIGN", (2, 0), (2, -1), "RIGHT"),
        ("TOPPADDING", (0, 0), (-1, -1), 2.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
        ("LINEABOVE", (0, 0), (-1, 0), 0.75, colors.black),
        ("LINEBELOW", (0, -1), (-1, -1), 0.75, colors.black),
    ]))
    elements.append(summary)
    elements.append(Spacer(1, 4))
    elements.append(Paragraph(f"<b>Amount in words:</b> {amount_in_words(paid if paid else invoice.amount)}", st["cell"]))
    elements.append(Spacer(1, 6))

    payments_table = _payments_table(payments)
    if payments_table:
        elements.append(Paragraph("<b>Payment Details</b>", st["cell_bold"]))
        elements.append(Spacer(1, 3))
        elements.append(payments_table)
        elements.append(Spacer(1, 6))

    elements.extend(_qr_block(
        qr_url,
        "Scan to view this invoice, its balance and every payment received against it.",
        st,
    ))
    elements.append(_signatures())
    elements.extend(_footer(_RECEIPT, 1))
    return _build(elements)


def build_fee_slip(school, student, rows: list, class_name: str | None, session_name: str | None, qr_url: str | None = None) -> bytes:
    """Fee slip like the printed structure: every fee head + amounts + grand total."""
    st = _styles()
    elements: list = _school_header(school, _SLIP)
    elements.append(Spacer(1, 4))
    elements.append(_student_grid(student, class_name, session_name))
    elements.append(Spacer(1, 8))

    total = round(sum(float(row["amount"]) for row in rows), 2)
    data = _grid_lines([
        ["#", "Fee Head", "Frequency", "Amount"],
        *[[i, row["fee_head_name"], row["frequency"], _money(row["amount"])] for i, row in enumerate(rows, start=1)],
        ["", "<b>Total</b>", "", f"<b>{_money(total)}</b>"],
    ])
    table = Table(data, colWidths=[10 * mm, 90 * mm, 35 * mm, 55 * mm], repeatRows=1)
    table.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -2), 0.5, colors.HexColor("#BBBBBB")),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EEEEEE")),
        ("ALIGN", (2, 1), (3, -1), "RIGHT"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LINEABOVE", (0, -1), (-1, -1), 1, colors.black),
        ("LINEBELOW", (0, -1), (-1, -1), 1, colors.black),
        ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#F5F5F5")),
    ]))
    elements.append(table)
    elements.append(Spacer(1, 4))
    elements.append(Paragraph(f"<b>Amount in words:</b> {amount_in_words(total)}", st["cell"]))
    elements.extend(_qr_block(
        qr_url,
        "Scan to view this student's profile, current fee balance and attendance.",
        st,
    ))
    elements.append(_signatures())
    elements.extend(_footer(_SLIP, 1))
    return _build(elements)
