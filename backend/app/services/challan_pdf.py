"""Three-copy fee challan (bank voucher) PDF.

The sheet is a single A4 page split into three identical, perforation-style
copies separated by dashed cut lines:

    1. BANK COPY      - submitted at the bank counter / 1Link teller
    2. STUDENT COPY   - retained by the parent as proof of payment
    3. OFFICE COPY    - filed by the school accounts office

Every copy carries the same 15-digit PSID, so the voucher can be read (and
paid) from any of the three pieces after the sheet is cut apart. Each copy
prints its own school header (name + address / phone / email), so the school
information stays with every detached piece - bank, student and office.

When the school has configured a bank account, each copy also prints a
"Deposit in" line with the bank name and account number, so a parent can pay
by direct transfer as well as by PSID. A school with no bank account - or one
whose account was never given a number - gets no such line at all rather than
an empty label.

The sheet is height-critical: three copies plus the two cut lines have to fit
inside a single A4 frame, and a nearly-full copy (several item rows, a
father's name, a long address) leaves only a few dozen points of slack. The
deposit line is therefore paid for out of each copy's own spacing rather than
added on top of it - a sheet that spills only its trailing "Computer
generated" line onto a second page still looks correct, so the page count is
what the tests assert instead.
"""

from __future__ import annotations

from io import BytesIO

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    HRFlowable,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.core.formatting import display_date, display_datetime, now_pk
from app.services.receipt_pdf import amount_in_words

MARGIN = 12 * mm
PAGE_W, PAGE_H = A4
USABLE_W = PAGE_W - 2 * MARGIN

COPY_LABELS = ("BANK COPY", "STUDENT COPY", "OFFICE COPY")


def _money(amount: float) -> str:
    return f"Rs. {amount:,.2f}"


def _bank_line(bank: dict) -> str:
    """`HBL · A/C No. 1234567890` - the bank name is skipped when unset.

    The account number is the part a teller actually needs, so it is always
    present; the bank name only appears when the school filled it in.
    """
    number = f"A/C No. {bank.get('account_number', '').strip()}"
    name = (bank.get("bank_name") or "").strip()
    return f"{name} · {number}" if name else number


def _styles() -> dict:
    return {
        "school": ParagraphStyle("c_school", fontName="Helvetica-Bold", fontSize=14, alignment=TA_CENTER, leading=16),
        "school_info": ParagraphStyle("c_info", fontName="Helvetica", fontSize=8, alignment=TA_CENTER,
                                      textColor=colors.HexColor("#555555"), leading=10),
        "school_copy": ParagraphStyle("c_school_copy", fontName="Helvetica-Bold", fontSize=11, alignment=TA_CENTER, leading=12.5),
        "school_copy_info": ParagraphStyle("c_school_copy_info", fontName="Helvetica", fontSize=7, alignment=TA_CENTER,
                                           textColor=colors.HexColor("#555555"), leading=8.5),
        "title": ParagraphStyle("c_title", fontName="Helvetica-Bold", fontSize=10.5, alignment=TA_CENTER, leading=13),
        "copy_label": ParagraphStyle("c_label", fontName="Helvetica-Bold", fontSize=9, alignment=TA_RIGHT,
                                     textColor=colors.HexColor("#8b0000"), leading=11),
        "psid_label": ParagraphStyle("c_psid_label", fontName="Helvetica-Bold", fontSize=7.5, alignment=TA_CENTER, leading=9),
        "psid": ParagraphStyle("c_psid", fontName="Courier-Bold", fontSize=15, alignment=TA_CENTER, leading=17),
        "bank_label": ParagraphStyle("c_bank_label", fontName="Helvetica-Bold", fontSize=7.5, alignment=TA_RIGHT,
                                     textColor=colors.HexColor("#333333"), leading=9),
        "bank_value": ParagraphStyle("c_bank_value", fontName="Helvetica-Bold", fontSize=8, leading=9.5),
        "meta": ParagraphStyle("c_meta", fontName="Helvetica", fontSize=8, leading=10),
        "meta_bold": ParagraphStyle("c_meta_bold", fontName="Helvetica-Bold", fontSize=8, leading=10),
        "cell": ParagraphStyle("c_cell", fontName="Helvetica", fontSize=7.5, leading=9),
        "total": ParagraphStyle("c_total", fontName="Helvetica-Bold", fontSize=8.5, leading=10),
        "total_right": ParagraphStyle("c_total_right", fontName="Helvetica-Bold", fontSize=8.5, leading=10, alignment=TA_RIGHT),
        "note": ParagraphStyle("c_note", fontName="Helvetica-Oblique", fontSize=6.6, alignment=TA_CENTER,
                               textColor=colors.HexColor("#555555"), leading=8),
        "cut": ParagraphStyle("c_cut", fontName="Helvetica", fontSize=7, alignment=TA_CENTER,
                              textColor=colors.HexColor("#999999"), leading=8),
    }


def _status_text(challan) -> str:
    return {
        "pending": "UNPAID",
        "partially_paid": "PARTIALLY PAID",
        "paid": "PAID",
        "cancelled": "CANCELLED",
        "expired": "EXPIRED",
    }.get(challan.status, challan.status.upper())


def _head(invoice) -> str:
    if invoice.fee_head:
        return invoice.fee_head.name
    if invoice.fee_type:
        return invoice.fee_type.name
    return "Fee"


def _copy(school, student, challan, invoices, class_name, session_name, label: str, bank: dict | None = None) -> list:
    st = _styles()
    elements: list = []

    # School identity on every copy - printed here (not once per sheet) so the
    # information survives on each piece after the sheet is cut apart.
    elements.append(Paragraph(school.name, st["school_copy"]))
    school_info = " · ".join(x for x in [school.address, school.phone, school.email] if x)
    if school_info:
        elements.append(Paragraph(school_info, st["school_copy_info"]))
    elements.append(Spacer(1, 2))

    label_row = Table(
        [[Paragraph("FEE CHALLAN / PAYMENT VOUCHER", st["title"]), Paragraph(label, st["copy_label"])]],
        colWidths=[USABLE_W - 32 * mm, 32 * mm],
    )
    label_row.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ]))
    elements.append(label_row)

    meta = Table(
        [
            [Paragraph("Challan No:", st["meta_bold"]), Paragraph(challan.challan_number, st["meta"]),
             Paragraph("Period:", st["meta_bold"]), Paragraph(challan.period, st["meta"]),
             Paragraph("Due:", st["meta_bold"]), Paragraph(display_date(challan.due_date), st["meta"]),
             Paragraph("Status:", st["meta_bold"]), Paragraph(_status_text(challan), st["meta"])],
        ],
        colWidths=[17 * mm, 40 * mm, 13 * mm, 20 * mm, 10 * mm, 26 * mm, 13 * mm, USABLE_W - 139 * mm],
    )
    meta.setStyle(TableStyle([
        ("TOPPADDING", (0, 0), (-1, -1), 0.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 0.5),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
    ]))
    elements.append(meta)

    psid_box = Table(
        [[Paragraph("PSID — pay at any branch of the partner bank or online via 1Link / 1Bill / ATM / Internet Banking",
                    st["psid_label"])],
         [Paragraph(challan.psid, st["psid"])]],
        colWidths=[USABLE_W],
    )
    psid_box.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 1, colors.black),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EEEEEE")),
        ("TOPPADDING", (0, 0), (-1, -1), 1), ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
    ]))
    elements.append(psid_box)

    # Bank account for direct deposits - only when the school actually has
    # one. Printed inside each copy, like the header, so the detached piece
    # still tells a parent where the money goes.
    if bank:
        bank_box = Table(
            [[Paragraph("Deposit in", st["bank_label"]), Paragraph(_bank_line(bank), st["bank_value"])]],
            colWidths=[26 * mm, USABLE_W - 26 * mm],
        )
        bank_box.setStyle(TableStyle([
            ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#666666")),
            ("BACKGROUND", (0, 0), (0, 0), colors.HexColor("#F4F4F4")),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 1), ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
            ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3),
        ]))
        # No gap above: the box sits flush under the PSID box, which keeps the
        # deposit details tight against the number they belong to and saves
        # the height a spacer would cost on all three copies.
        elements.append(bank_box)

    elements.append(Spacer(1, 2))

    student_rows = [
        [Paragraph("Student:", st["meta_bold"]), Paragraph(f"{student.first_name} {student.last_name}", st["meta"]),
         Paragraph("Student ID:", st["meta_bold"]), Paragraph(student.student_id, st["meta"])],
        [Paragraph("Class:", st["meta_bold"]), Paragraph(class_name or "-", st["meta"]),
         Paragraph("Session:", st["meta_bold"]), Paragraph(session_name or "-", st["meta"])],
    ]
    if student.father_name:
        student_rows.append(
            [Paragraph("Father:", st["meta_bold"]), Paragraph(student.father_name, st["meta"]),
             Paragraph("Phone:", st["meta_bold"]), Paragraph(student.phone or "-", st["meta"])]
        )
    student_table = Table(student_rows, colWidths=[19 * mm, 66 * mm, 21 * mm, USABLE_W - 106 * mm])
    student_table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 0.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 0.5),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
    ]))
    elements.append(student_table)

    # Fee items - compact, with an overflow row so the copy always fits one A4.
    visible = invoices[:3]
    rows = [["#", "Fee Head", "Period", "Payable", "Balance"]]
    for i, inv in enumerate(visible, start=1):
        rows.append([
            str(i), _head(inv), inv.period or "-",
            _money(inv.amount), _money(max(inv.amount - (inv.paid_amount or 0.0), 0.0)),
        ])
    if len(invoices) > len(visible):
        rest = invoices[len(visible):]
        rows.append(["", f"+{len(rest)} more item(s)", "", "",
                     _money(sum(max(i.amount - (i.paid_amount or 0.0), 0.0) for i in rest))])
    items = Table(rows, colWidths=[7 * mm, 76 * mm, 34 * mm, 34 * mm, USABLE_W - 151 * mm], repeatRows=1)
    items.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#AAAAAA")),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EEEEEE")),
        ("ALIGN", (3, 1), (-1, -1), "RIGHT"),
        ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 7.5),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 0.9), ("BOTTOMPADDING", (0, 0), (-1, -1), 0.9),
    ]))
    elements.append(items)

    totals = Table(
        [[Paragraph("Total Payable", st["total"]),
          Paragraph(_money(challan.amount), st["total_right"]),
          Paragraph("Paid / Balance", st["total"]),
          Paragraph(f"{_money(challan.paid_amount)} / {_money(challan.balance)}", st["total_right"])]],
        colWidths=[26 * mm, 32 * mm, 30 * mm, USABLE_W - 88 * mm],
    )
    totals.setStyle(TableStyle([
        ("LINEABOVE", (0, 0), (-1, 0), 0.8, colors.black),
        ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
    ]))
    elements.append(totals)
    elements.append(Paragraph(f"<b>In words:</b> {amount_in_words(challan.balance or challan.amount)}", st["cell"]))
    elements.append(
        Paragraph(
            "Payable at any branch of the partner bank, or online through 1Link / 1Bill / ATM / "
            "Internet Banking. Detach and keep the copy issued to you.",
            st["note"],
        )
    )
    return [KeepTogether(elements)]


def build_fee_challan(
    school,
    student,
    challan,
    invoices,
    class_name: str | None = None,
    session_name: str | None = None,
    bank: dict | None = None,
) -> bytes:
    """Render one A4 sheet containing all three copies of the challan.

    `bank` is the school's deposit details (`ledger.bank_payment_details`) or
    None; None simply omits the line, so a school with no configured account
    prints nothing there.
    """
    st = _styles()
    elements: list = []

    # The school header is printed inside each copy (see _copy) so all three
    # detached pieces carry the school information.
    for idx, label in enumerate(COPY_LABELS):
        if idx:
            # Tight cut line: the sheet is height-critical, so the separator
            # costs 1pt of breathing room on each side rather than 2.
            elements.append(Spacer(1, 1))
            elements.append(
                HRFlowable(width="100%", thickness=0.8, color=colors.HexColor("#888888"),
                           dash=(3, 3), spaceBefore=0, spaceAfter=0)
            )
            elements.append(Paragraph("✂  - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - -", st["cut"]))
            elements.append(Spacer(1, 1))
        elements.extend(_copy(school, student, challan, invoices, class_name, session_name, label, bank))

    # Tight against the last copy: the sheet is height-critical once every
    # copy carries the deposit line.
    elements.append(Spacer(1, 1))
    elements.append(
        Paragraph(
            f"Computer generated challan · PSID {challan.psid} · "
            f"Generated {display_datetime(now_pk())}",
            st["note"],
        )
    )

    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=MARGIN,
        rightMargin=MARGIN,
        topMargin=MARGIN,
        bottomMargin=MARGIN,
        title=f"Fee Challan {challan.challan_number}",
        author=school.name,
    )
    doc.build(elements)
    return buffer.getvalue()
