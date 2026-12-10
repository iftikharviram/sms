"""Roll number slip (examination admit card) PDF.

The paper a student carries into the hall: school identity, who they are, the
number the invigilator calls out, the papers they will sit and when, plus the
instructions and the two signatures that make it official.

Two entry points, deliberately sharing one layout so a slip printed on its own
and the same slip torn out of a bulk run are identical:

``build_roll_slip``      one student, one page
``build_roll_slip_book`` every student in the exam, one page each

One slip occupies a whole A4 page rather than half of one. Two-up printing
would halve the paper, but a six-paper schedule plus the instructions block
genuinely does not fit in 135 mm once it is laid out legibly - and an admit
card is read by an invigilator under exam conditions, so legibility wins.

The schedule table shows the *published* date sheet. If the controller has not
published yet the table says so instead of printing an empty grid, which stops
someone handing out slips that read as though no papers are scheduled.
"""

from __future__ import annotations

from io import BytesIO
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import HRFlowable, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.core.config import settings
from app.core.formatting import display_date, display_datetime, now_pk
from app.services.date_sheet import day_name

MARGIN = 12 * mm
PAGE_W, PAGE_H = A4
USABLE_W = PAGE_W - 2 * MARGIN

PHOTO_W = 26 * mm
PHOTO_H = 33 * mm

INSTRUCTIONS = [
    "Bring this roll number slip to the examination hall - it will be checked at the door.",
    "Arrive 15 minutes before the examination begins; latecomers may not be admitted.",
    "Bring your own stationery. Borrowing and sharing material is not permitted.",
    "No mobile phones or electronic devices are allowed in the examination hall.",
    "Follow the invigilator's instructions and the school's examination rules.",
]


def _clock(value: str | None) -> str:
    """``09:00`` -> ``09:00 AM``, matching the 12-hour clock used everywhere else."""
    if not value:
        return ""
    parts = str(value).split(":")
    try:
        hour, minute = int(parts[0]), int(parts[1])
    except (ValueError, IndexError):
        return str(value)
    suffix = "AM" if hour < 12 else "PM"
    return f"{hour % 12 or 12:02d}:{minute:02d} {suffix}"


def _time_range(start: str | None, end: str | None) -> str:
    left, right = _clock(start), _clock(end)
    if left and right:
        return f"{left} - {right}"
    return left or right or "-"


def _resolve_upload(path_value: str | None) -> Path | None:
    """Turn a stored ``/uploads/...`` reference into a file on disk."""
    if not path_value:
        return None
    cleaned = str(path_value).split("?")[0]
    if cleaned.startswith("/uploads/"):
        cleaned = cleaned[len("/uploads/") :]
    candidate = Path(settings.UPLOAD_DIR) / cleaned
    return candidate if candidate.is_file() else None


def _styles() -> dict:
    return {
        "school": ParagraphStyle("s_school", fontName="Helvetica-Bold", fontSize=15, alignment=TA_CENTER, leading=17),
        "school_info": ParagraphStyle(
            "s_info",
            fontName="Helvetica",
            fontSize=8,
            alignment=TA_CENTER,
            textColor=colors.HexColor("#555555"),
            leading=10,
        ),
        "title": ParagraphStyle("s_title", fontName="Helvetica-Bold", fontSize=11, alignment=TA_CENTER, leading=13),
        "subtitle": ParagraphStyle(
            "s_subtitle",
            fontName="Helvetica",
            fontSize=9,
            alignment=TA_CENTER,
            textColor=colors.HexColor("#444444"),
            leading=11,
        ),
        "meta_label": ParagraphStyle("s_meta_l", fontName="Helvetica-Bold", fontSize=8, leading=10),
        "meta": ParagraphStyle("s_meta", fontName="Helvetica", fontSize=8, leading=10),
        "roll_label": ParagraphStyle(
            "s_roll_l", fontName="Helvetica-Bold", fontSize=8, alignment=TA_CENTER, leading=10
        ),
        "roll": ParagraphStyle("s_roll", fontName="Courier-Bold", fontSize=26, alignment=TA_CENTER, leading=30),
        "th": ParagraphStyle("s_th", fontName="Helvetica-Bold", fontSize=8, alignment=TA_CENTER, leading=10),
        "cell": ParagraphStyle("s_cell", fontName="Helvetica", fontSize=8.5, leading=11),
        "cell_c": ParagraphStyle("s_cell_c", fontName="Helvetica", fontSize=8.5, alignment=TA_CENTER, leading=11),
        "subject": ParagraphStyle("s_subject", fontName="Helvetica-Bold", fontSize=8.5, leading=11),
        "note": ParagraphStyle(
            "s_note",
            fontName="Helvetica-Oblique",
            fontSize=7,
            alignment=TA_CENTER,
            textColor=colors.HexColor("#555555"),
            leading=9,
        ),
        "instruction": ParagraphStyle("s_instr", fontName="Helvetica", fontSize=8, leading=11),
        "sig": ParagraphStyle("s_sig", fontName="Helvetica-Bold", fontSize=8.5, alignment=TA_CENTER, leading=11),
        "sig_role": ParagraphStyle(
            "s_sig_role",
            fontName="Helvetica",
            fontSize=7.5,
            alignment=TA_CENTER,
            textColor=colors.HexColor("#555555"),
            leading=9,
        ),
        "photo": ParagraphStyle(
            "s_photo",
            fontName="Helvetica",
            fontSize=7.5,
            alignment=TA_CENTER,
            textColor=colors.HexColor("#888888"),
            leading=9,
        ),
    }


def _photo_box(photo: str | None) -> Table:
    """A bordered photo frame - the student's picture, or space to affix one."""
    st = _styles()
    flowable = None
    path = _resolve_upload(photo)
    if path is not None:
        try:
            from reportlab.lib.utils import ImageReader
            from reportlab.platypus import Image

            reader = ImageReader(str(path))
            width_px, height_px = reader.getSize()
            if width_px and height_px:
                scale = min(PHOTO_W / width_px, PHOTO_H / height_px)
                flowable = Image(str(path), width=width_px * scale, height=height_px * scale)
        except Exception:  # noqa: BLE001 - a bad image must never break the slip
            flowable = None
    if flowable is None:
        flowable = Paragraph("Photo", st["photo"])

    box = Table([[flowable]], colWidths=[PHOTO_W], rowHeights=[PHOTO_H])
    box.setStyle(
        TableStyle(
            [
                ("BOX", (0, 0), (-1, -1), 0.7, colors.HexColor("#888888")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("LEFTPADDING", (0, 0), (-1, -1), 1),
                ("RIGHTPADDING", (0, 0), (-1, -1), 1),
                ("TOPPADDING", (0, 0), (-1, -1), 1),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
            ]
        )
    )
    return box


def _schedule_table(schedules: list, st: dict) -> Table:
    """Date / day / subject / time - the papers this student will sit."""
    rows = [["Date", "Day", "Subject", "Time"]]
    if schedules:
        for row in schedules:
            day = row.exam_date
            rows.append(
                [
                    Paragraph(display_date(day), st["cell_c"]),
                    Paragraph(day_name(day), st["cell_c"]),
                    Paragraph(row.subject_name or "-", st["subject"]),
                    Paragraph(_time_range(row.start_time, row.end_time), st["cell_c"]),
                ]
            )
    else:
        rows.append(
            [
                Paragraph("", st["cell_c"]),
                Paragraph("", st["cell_c"]),
                Paragraph("The date sheet for this examination has not been published yet.", st["cell"]),
                Paragraph("", st["cell_c"]),
            ]
        )

    table = Table(
        rows,
        colWidths=[24 * mm, 28 * mm, USABLE_W - 96 * mm, 44 * mm],
        repeatRows=1,
    )
    style = [
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#AAAAAA")),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EEEEEE")),
        ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 8),
        ("ALIGN", (0, 0), (-1, 0), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 2.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
    ]
    if not schedules:
        style += [("SPAN", (2, 1), (3, 1))]
    table.setStyle(TableStyle(style))
    return table


def _slip_elements(school, exam, roll, schedules, academic_year, qr_url: str | None) -> list:
    """The full flowable list for one student's slip."""
    st = _styles()
    elements: list = []

    # --- school identity -------------------------------------------------- #
    elements.append(Paragraph(school.name, st["school"]))
    info = " · ".join(x for x in [school.address, school.phone, school.email] if x)
    if info:
        elements.append(Paragraph(info, st["school_info"]))
    elements.append(Spacer(1, 2))
    elements.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor("#333333")))
    elements.append(Spacer(1, 5))

    # --- what this paper is ---------------------------------------------- #
    year = academic_year.name if academic_year is not None else ""
    elements.append(Paragraph(f"{exam.name.upper()} &mdash; ROLL NUMBER SLIP", st["title"]))
    elements.append(Paragraph(" · ".join(x for x in [year, roll.class_name, roll.section_name] if x), st["subtitle"]))
    elements.append(Spacer(1, 7))

    # --- who they are ----------------------------------------------------- #
    details = [
        [Paragraph("Student Name:", st["meta_label"]), Paragraph(roll.student_name or "-", st["meta"])],
        [Paragraph("Father's Name:", st["meta_label"]), Paragraph(roll.father_name or "-", st["meta"])],
        [
            Paragraph("Class / Section:", st["meta_label"]),
            Paragraph(f"{roll.class_name or '-'} / {roll.section_name or '-'}", st["meta"]),
        ],
        [
            Paragraph("Admission No:", st["meta_label"]),
            Paragraph(roll.admission_number or roll.student_no or "-", st["meta"]),
        ],
    ]
    detail_table = Table(details, colWidths=[30 * mm, USABLE_W - PHOTO_W - 40 * mm])
    detail_table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 1.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )

    header = Table(
        [[_photo_box(roll.photo), detail_table]],
        colWidths=[PHOTO_W + 4 * mm, USABLE_W - PHOTO_W - 4 * mm],
    )
    header.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )
    elements.append(header)
    elements.append(Spacer(1, 7))

    # --- the number itself ------------------------------------------------ #
    roll_box = Table(
        [[Paragraph("EXAMINATION ROLL NUMBER", st["roll_label"])], [Paragraph(str(roll.roll_number), st["roll"])]],
        colWidths=[USABLE_W],
    )
    roll_box.setStyle(
        TableStyle(
            [
                ("BOX", (0, 0), (-1, -1), 1.2, colors.black),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EEEEEE")),
                ("TOPPADDING", (0, 0), (-1, -1), 2),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ]
        )
    )
    elements.append(roll_box)
    elements.append(Spacer(1, 8))

    # --- when they sit ---------------------------------------------------- #
    elements.append(Paragraph("<b>Examination Schedule</b>", st["meta_label"]))
    elements.append(Spacer(1, 3))
    elements.append(_schedule_table(schedules, st))
    elements.append(Spacer(1, 8))

    # --- instructions ----------------------------------------------------- #
    # `&bull;` / U+2022 map to 0x7F in ReportLab's Helvetica encoding - an
    # unmapped glyph that prints as an empty box. The en dash encodes cleanly
    # (0x96) and reads as a list marker, so use that.
    body = "".join(f"\u2013 {line}<br/>" for line in INSTRUCTIONS)
    instruction_box = Table(
        [[Paragraph("<b>Instructions</b>", st["meta_label"])], [Paragraph(body, st["instruction"])]],
        colWidths=[USABLE_W],
    )
    instruction_box.setStyle(
        TableStyle(
            [
                ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#888888")),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#F5F5F5")),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    elements.append(instruction_box)
    elements.append(Spacer(1, 14))

    # --- verification + signatures ---------------------------------------- #
    qr_flowable = None
    if qr_url:
        try:
            from app.services.qr import qr_image_flowable

            qr_flowable = qr_image_flowable(qr_url, width_mm=22)
        except Exception:  # noqa: BLE001 - never fail a slip over a QR hiccup
            qr_flowable = None

    sig_style = ParagraphStyle("sigline", parent=st["sig"], alignment=TA_LEFT)
    left = Paragraph("____________________<br/>Examination Controller", sig_style)
    right = Paragraph("____________________<br/>Principal", sig_style)
    middle = Paragraph("Scan to verify", st["note"]) if qr_flowable else ""

    signature_cells = [[qr_flowable or "", middle, left, right]]
    signature = Table(
        signature_cells,
        colWidths=[26 * mm, USABLE_W - 26 * mm - 90 * mm, 45 * mm, 45 * mm],
    )
    signature.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "BOTTOM"),
                ("ALIGN", (0, 0), (1, 0), "CENTER"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )
    elements.append(signature)

    elements.append(Spacer(1, 6))
    elements.append(
        Paragraph(
            f"Roll number {roll.roll_number} · issued for {exam.name} only · "
            f"generated {display_datetime(now_pk())}",
            st["note"],
        )
    )
    return elements


def _build(elements: list, title: str, author: str) -> bytes:
    buffer = BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=MARGIN,
        rightMargin=MARGIN,
        topMargin=MARGIN,
        bottomMargin=MARGIN,
        title=title,
        author=author,
    )
    document.build(elements)
    return buffer.getvalue()


def build_roll_slip(school, exam, roll, schedules, academic_year, qr_url: str | None = None) -> bytes:
    """One student's slip, alone on an A4 page."""
    return _build(
        _slip_elements(school, exam, roll, schedules, academic_year, qr_url),
        title=f"Roll Number Slip {roll.roll_number}",
        author=school.name,
    )


def build_roll_slip_book(school, exam, rolls, schedules_by_student, academic_year, qr_urls=None) -> bytes:
    """Every student's slip, one per page, in roll-number order.

    ``schedules_by_student`` / ``qr_urls`` are keyed by ``roll.student_id``;
    the schedule is the same for the whole exam but is passed per student so
    the caller stays in control of filtering (a student with no published
    sheet still gets a slip, with the table saying so).
    """
    qr_urls = qr_urls or {}
    elements: list = []
    for index, roll in enumerate(rolls):
        if index:
            elements.append(PageBreak())
        elements.extend(
            _slip_elements(
                school,
                exam,
                roll,
                schedules_by_student.get(roll.student_id, []),
                academic_year,
                qr_urls.get(roll.student_id),
            )
        )
    if not elements:
        elements.append(Paragraph("No roll numbers have been issued for this examination yet.", _styles()["note"]))
    return _build(elements, title=f"Roll Number Slips - {exam.name}", author=school.name)
