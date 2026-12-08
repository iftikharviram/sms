"""Generic Excel / PDF exporters for the Accountant Portal's financial reports.

Both take the same shape: a title, an ordered list of columns, the rows and an
optional summary block, so every report is printable in both formats without
its own bespoke builder.
"""

from __future__ import annotations

from io import BytesIO
from typing import Any

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

_ACCENT = colors.HexColor("#1f4e79")
_ALT = colors.HexColor("#f4f7fb")
_GRID = colors.HexColor("#c8d3e0")


def _cell(value: Any) -> str:
    if value is None:
        return "-"
    if isinstance(value, float):
        return f"{value:,.2f}"
    if isinstance(value, bool):
        return "Yes" if value else "No"
    return str(value)


# ------------------------------- Excel ------------------------------------ #


def build_excel(title: str, columns: list[dict], rows: list[dict], summary: dict | None = None) -> bytes:
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font, PatternFill
    except ImportError as exc:  # pragma: no cover - dependency is in requirements
        raise RuntimeError("openpyxl is required for Excel export") from exc

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = title[:31] or "Report"

    header_fill = PatternFill("solid", fgColor="1F4E79")
    header_font = Font(color="FFFFFF", bold=True)

    sheet.append([title])
    sheet["A1"].font = Font(bold=True, size=14)
    sheet.append([])
    sheet.append([column["label"] for column in columns])
    for cell in sheet[sheet.max_row]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center")

    for row in rows:
        sheet.append([row.get(column["key"]) for column in columns])

    if summary:
        sheet.append([])
        sheet.append(["Summary"])
        sheet[sheet.max_row][0].font = Font(bold=True)
        for label, value in summary.items():
            sheet.append([label, value])

    for index, column in enumerate(columns, start=1):
        longest = len(str(column["label"]))
        for row in rows[:200]:
            longest = max(longest, len(_cell(row.get(column["key"]))))
        sheet.column_dimensions[sheet.cell(row=3, column=index).column_letter].width = min(max(longest + 2, 10), 45)

    buffer = BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


# -------------------------------- PDF ------------------------------------- #


def build_pdf(
    title: str, columns: list[dict], rows: list[dict], summary: dict | None = None, subtitle: str = ""
) -> bytes:
    buffer = BytesIO()
    page = landscape(A4)
    doc = SimpleDocTemplate(
        buffer,
        pagesize=page,
        leftMargin=12 * mm,
        rightMargin=12 * mm,
        topMargin=12 * mm,
        bottomMargin=12 * mm,
        title=title,
    )
    usable = page[0] - 24 * mm
    base = getSampleStyleSheet()
    title_style = ParagraphStyle("t", parent=base["Title"], fontSize=15, textColor=_ACCENT, spaceAfter=2)
    sub_style = ParagraphStyle("s", parent=base["Normal"], fontSize=9, textColor=colors.HexColor("#555555"))
    head_style = ParagraphStyle("h", parent=base["Normal"], fontSize=8.5, textColor=colors.white)
    head_right = ParagraphStyle("hr", parent=base["Normal"], fontSize=8.5, textColor=colors.white, alignment=TA_RIGHT)
    cell_style = ParagraphStyle("c", parent=base["Normal"], fontSize=8)
    cell_right = ParagraphStyle("cr", parent=base["Normal"], fontSize=8, alignment=TA_RIGHT)
    summary_style = ParagraphStyle("sm", parent=base["Normal"], fontSize=9)

    elements = [Paragraph(title, title_style)]
    if subtitle:
        elements.append(Paragraph(subtitle, sub_style))
    elements.append(Spacer(1, 4 * mm))

    if not columns:
        # Nothing to tabulate (no rows in the period): still print a usable page.
        elements.append(Paragraph("No records for this period", cell_style))
        if summary:
            elements.append(Spacer(1, 5 * mm))
            for label, value in summary.items():
                elements.append(Paragraph(f"<b>{label}:</b> {_cell(value)}", summary_style))
        doc.build(elements)
        return buffer.getvalue()

    numeric = {column["key"] for column in columns if column.get("numeric")}
    # Widths: proportional to the longest content, floored so labels fit.
    weights = []
    for column in columns:
        longest = len(str(column["label"]))
        for row in rows[:300]:
            longest = max(longest, len(_cell(row.get(column["key"]))))
        weights.append(min(max(longest, 8), 40))
    total_weight = sum(weights) or 1
    widths = [usable * (weight / total_weight) for weight in weights]

    header = [
        Paragraph(str(column["label"]), head_right if column["key"] in numeric else head_style) for column in columns
    ]
    table_rows = [header]
    for row in rows:
        table_rows.append(
            [
                Paragraph(_cell(row.get(column["key"])), cell_right if column["key"] in numeric else cell_style)
                for column in columns
            ]
        )

    if not table_rows[1:]:
        table_rows.append(
            [Paragraph("No records for this period", cell_style)] + [Paragraph("", cell_style)] * (len(columns) - 1)
        )

    table = Table(table_rows, colWidths=widths, repeatRows=1) if widths else Table(table_rows)
    style = [
        ("BACKGROUND", (0, 0), (-1, 0), _ACCENT),
        ("GRID", (0, 0), (-1, -1), 0.4, _GRID),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, _ALT]),
    ]
    table.setStyle(TableStyle(style))
    elements.append(table)

    if summary:
        elements.append(Spacer(1, 5 * mm))
        summary_rows = [
            [Paragraph(f"<b>{label}</b>", summary_style), Paragraph(_cell(value), summary_style)]
            for label, value in summary.items()
        ]
        summary_table = Table(summary_rows, colWidths=[usable * 0.7, usable * 0.3])
        summary_table.setStyle(
            TableStyle(
                [
                    ("GRID", (0, 0), (-1, -1), 0.4, _GRID),
                    ("BACKGROUND", (0, 0), (0, -1), _ALT),
                    ("ALIGN", (1, 0), (1, -1), "RIGHT"),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        elements.append(summary_table)

    doc.build(elements)
    return buffer.getvalue()
