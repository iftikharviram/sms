"""Admission reports (Registrar) with JSON / Excel / PDF export.

Same export contract as the financial reports: JSON returns
``{report, title, columns, rows, summary}``, Excel/PDF return the file.
Every query is tenant-scoped and filterable by session, class, section,
admission date range and status.
"""

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_permission
from app.models.academic_year import AcademicYear
from app.models.admission import AdmissionInquiry, StudentAdmission, StudentCertificate, StudentWithdrawal
from app.models.parent import Parent
from app.models.school import School
from app.models.school_class import SchoolClass
from app.models.section import Section
from app.models.student import Student
from app.models.student_document import StudentDocument
from app.models.student_promotion import StudentPromotion
from app.models.user import User
from app.services.report_export import build_excel, build_pdf

router = APIRouter(prefix="/registrar/reports", tags=["Registrar Reports"])


def _require_school(user: User) -> int:
    if user.school_id is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="School context required")
    return user.school_id


def _columns(rows: list[dict]) -> list[dict]:
    if not rows:
        return []
    return [{"key": key, "label": key.replace("_", " ").title()} for key in rows[0].keys()]


def _name(student: Student) -> str:
    return f"{student.first_name} {student.last_name}".strip()


def _age(dob: date | None) -> int | None:
    if dob is None:
        return None
    today = date.today()
    return today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))


# ------------------------------------------------------------- builders


def _new_admissions(db: Session, school_id: int, p: dict) -> tuple[str, list[dict], dict]:
    query = db.query(Student).filter(Student.school_id == school_id)
    if p["from_date"]:
        query = query.filter(Student.admission_date >= p["from_date"])
    if p["to_date"]:
        query = query.filter(Student.admission_date <= p["to_date"])
    if p["class_id"]:
        query = query.filter(Student.class_id == p["class_id"])
    if p["section_id"]:
        query = query.filter(Student.section_id == p["section_id"])
    students = query.order_by(Student.admission_date.is_(None), Student.admission_date, Student.id).all()
    rows = [
        {
            "admission_number": s.admission_number or "-",
            "student_id": s.student_id,
            "name": _name(s),
            "gender": s.gender or "-",
            "class": s.school_class.name if s.school_class else "-",
            "section": s.section.name if s.section else "-",
            "admission_date": s.admission_date.isoformat() if s.admission_date else "-",
            "status": s.enrollment_status,
        }
        for s in students
    ]
    summary = {"Total admissions": len(rows)}
    return "New Admissions", rows, summary


def _class_list(db: Session, school_id: int, p: dict) -> tuple[str, list[dict], dict]:
    query = db.query(Student).filter(Student.school_id == school_id, Student.enrollment_status == "active")
    if p["class_id"]:
        query = query.filter(Student.class_id == p["class_id"])
    if p["section_id"]:
        query = query.filter(Student.section_id == p["section_id"])
    students = query.order_by(Student.class_id.is_(None), Student.class_id, Student.roll_number, Student.id).all()
    rows = [
        {
            "class": s.school_class.name if s.school_class else "-",
            "section": s.section.name if s.section else "-",
            "roll": s.roll_number if s.roll_number is not None else "-",
            "admission_number": s.admission_number or "-",
            "name": _name(s),
            "gender": s.gender or "-",
            "date_of_birth": s.date_of_birth.isoformat() if s.date_of_birth else "-",
            "guardian": s.father_name or "-",
            "phone": s.father_phone or s.phone or "-",
            "status": s.enrollment_status,
        }
        for s in students
    ]
    summary = {"Students": len(rows)}
    return "Class-wise Student List", rows, summary


def _section_strength(db: Session, school_id: int, p: dict) -> tuple[str, list[dict], dict]:
    class_query = db.query(SchoolClass).filter(SchoolClass.school_id == school_id)
    if p["class_id"]:
        class_query = class_query.filter(SchoolClass.id == p["class_id"])
    classes = class_query.order_by(SchoolClass.id).all()
    counts = dict(
        db.query(Student.section_id, func.count(Student.id))
        .filter(
            Student.school_id == school_id,
            Student.enrollment_status == "active",
            Student.section_id.isnot(None),
        )
        .group_by(Student.section_id)
        .all()
    )
    rows = []
    for cls in classes:
        for section in sorted(cls.sections, key=lambda s: s.id):
            if p["section_id"] and section.id != p["section_id"]:
                continue
            occupied = int(counts.get(section.id, 0))
            rows.append(
                {
                    "class": cls.name,
                    "section": section.name,
                    "capacity": section.capacity if section.capacity is not None else "unlimited",
                    "students": occupied,
                    "free": max(section.capacity - occupied, 0) if section.capacity is not None else "-",
                    "occupancy": f"{round(100 * occupied / section.capacity)}%" if section.capacity else "-",
                }
            )
    summary = {"Sections": len(rows), "Students seated": sum(r["students"] for r in rows)}
    return "Section-wise Strength", rows, summary


def _gender(db: Session, school_id: int, p: dict) -> tuple[str, list[dict], dict]:
    query = (
        db.query(Student.gender, func.count(Student.id))
        .filter(Student.school_id == school_id, Student.enrollment_status == "active")
    )
    if p["class_id"]:
        query = query.filter(Student.class_id == p["class_id"])
    if p["section_id"]:
        query = query.filter(Student.section_id == p["section_id"])
    counts = dict(query.group_by(Student.gender).all())
    total = sum(int(v) for v in counts.values())
    rows = [
        {
            "gender": (gender or "Not specified").title(),
            "students": int(count),
            "share": f"{round(100 * int(count) / total)}%" if total else "0%",
        }
        for gender, count in sorted(counts.items(), key=lambda item: str(item[0]))
    ]
    summary = {"Total students": total}
    return "Gender-wise Distribution", rows, summary


def _age_report(db: Session, school_id: int, p: dict) -> tuple[str, list[dict], dict]:
    query = db.query(Student).filter(Student.school_id == school_id, Student.enrollment_status == "active")
    if p["class_id"]:
        query = query.filter(Student.class_id == p["class_id"])
    buckets = {"0-5": 0, "6-10": 0, "11-14": 0, "15-18": 0, "18+": 0, "unknown": 0}
    for student in query.all():
        years = _age(student.date_of_birth)
        if years is None:
            buckets["unknown"] += 1
        elif years <= 5:
            buckets["0-5"] += 1
        elif years <= 10:
            buckets["6-10"] += 1
        elif years <= 14:
            buckets["11-14"] += 1
        elif years <= 18:
            buckets["15-18"] += 1
        else:
            buckets["18+"] += 1
    total = sum(buckets.values())
    rows = [
        {"age_group": group, "students": count, "share": f"{round(100 * count / total)}%" if total else "0%"}
        for group, count in buckets.items()
        if count or group != "unknown"
    ]
    return "Age-wise Distribution", rows, {"Total students": total}


def _pending_applications(db: Session, school_id: int, p: dict) -> tuple[str, list[dict], dict]:
    query = db.query(StudentAdmission).filter(
        StudentAdmission.school_id == school_id,
        StudentAdmission.status.in_(("draft", "submitted", "under_review")),
    )
    if p["class_id"]:
        query = query.filter(StudentAdmission.class_id == p["class_id"])
    if p["status"]:
        query = query.filter(StudentAdmission.status == p["status"])
    rows = [
        {
            "application": a.id,
            "name": a.full_name,
            "guardian": a.father_name or a.guardian_name or "-",
            "phone": a.father_phone or a.guardian_phone or "-",
            "class": a.school_class.name if a.school_class else "-",
            "status": a.status,
            "submitted": a.submitted_at.date().isoformat() if a.submitted_at else "-",
            "updated": a.updated_at.date().isoformat() if a.updated_at else "-",
        }
        for a in query.order_by(StudentAdmission.updated_at).all()
    ]
    summary = {
        "Draft": sum(1 for r in rows if r["status"] == "draft"),
        "Submitted": sum(1 for r in rows if r["status"] == "submitted"),
        "Under review": sum(1 for r in rows if r["status"] == "under_review"),
    }
    return "Pending Applications", rows, summary


def _incomplete_documents(db: Session, school_id: int, p: dict) -> tuple[str, list[dict], dict]:
    query = db.query(StudentDocument).filter(
        StudentDocument.school_id == school_id,
        StudentDocument.status != "verified",
    )
    if p["status"]:
        query = query.filter(StudentDocument.status == p["status"])
    documents = query.order_by(StudentDocument.id.desc()).all()
    student_ids = {d.student_id for d in documents if d.student_id}
    students = {
        s.id: s
        for s in db.query(Student).filter(Student.id.in_(student_ids or {-1})).all()
    }
    admission_ids = {d.admission_id for d in documents if d.admission_id}
    admissions = {
        a.id: a
        for a in db.query(StudentAdmission).filter(StudentAdmission.id.in_(admission_ids or {-1})).all()
    }
    rows = []
    for doc in documents:
        student = students.get(doc.student_id) if doc.student_id else None
        admission = admissions.get(doc.admission_id) if doc.admission_id else None
        rows.append(
            {
                "document": doc.document_type,
                "status": doc.status,
                "subject": _name(student) if student else (admission.full_name if admission else "-"),
                "source": "application" if admission and not student else "student",
                "submitted": doc.created_at.date().isoformat() if doc.created_at else "-",
                "file": doc.file_name or "-",
            }
        )
    summary = {
        "Pending": sum(1 for r in rows if r["status"] == "pending"),
        "Rejected": sum(1 for r in rows if r["status"] == "rejected"),
    }
    return "Incomplete / Unverified Documents", rows, summary


def _withdrawn(db: Session, school_id: int, p: dict) -> tuple[str, list[dict], dict]:
    query = db.query(StudentWithdrawal).filter(StudentWithdrawal.school_id == school_id)
    if p["status"]:
        query = query.filter(StudentWithdrawal.status == p["status"])
    if p["from_date"]:
        query = query.filter(StudentWithdrawal.leaving_date >= p["from_date"])
    if p["to_date"]:
        query = query.filter(StudentWithdrawal.leaving_date <= p["to_date"])
    withdrawals = query.order_by(StudentWithdrawal.id.desc()).all()
    student_ids = [w.student_id for w in withdrawals]
    students = {
        s.id: s
        for s in db.query(Student).filter(Student.id.in_(student_ids or [-1])).all()
    }
    cert_by_withdrawal: dict[int, str] = {}
    if withdrawals:
        for cert in (
            db.query(StudentCertificate)
            .filter(StudentCertificate.withdrawal_id.in_([w.id for w in withdrawals]))
            .all()
        ):
            if cert.withdrawal_id:
                cert_by_withdrawal[cert.withdrawal_id] = cert.certificate_number
    rows = []
    for w in withdrawals:
        student = students.get(w.student_id)
        rows.append(
            {
                "name": _name(student) if student else "-",
                "admission_number": (student.admission_number if student and student.admission_number else "-"),
                "leaving_date": w.leaving_date.isoformat() if w.leaving_date else "-",
                "reason": (w.reason or "-").replace("\n", " "),
                "dues": w.dues_status,
                "status": w.status,
                "certificate": cert_by_withdrawal.get(w.id, "-"),
            }
        )
    summary = {"Withdrawals": len(rows), "Approved": sum(1 for r in rows if r["status"] == "approved")}
    return "Withdrawn & Transferred Students", rows, summary


def _promotions(db: Session, school_id: int, p: dict) -> tuple[str, list[dict], dict]:
    query = db.query(StudentPromotion).filter(StudentPromotion.school_id == school_id)
    if p["academic_year_id"]:
        query = query.filter(StudentPromotion.to_academic_year_id == p["academic_year_id"])
    promotions = query.order_by(StudentPromotion.id.desc()).limit(1000).all()
    rows = [
        {
            "student": _name(promotion.student) if promotion.student else "-",
            "decision": promotion.decision,
            "from_class": promotion.from_class.name if promotion.from_class else "-",
            "to_class": promotion.to_class.name if promotion.to_class else "-",
            "average": round(promotion.average_percentage, 1)
            if promotion.average_percentage is not None
            else "-",
            "result": promotion.pass_status or "-",
            "on": promotion.processed_at.date().isoformat() if promotion.processed_at else "-",
        }
        for promotion in promotions
    ]
    summary = {
        "Promoted": sum(1 for r in rows if r["decision"] == "promoted"),
        "Repeated": sum(1 for r in rows if r["decision"] == "repeated"),
        "Graduated": sum(1 for r in rows if r["decision"] == "graduated"),
        "Withdrawn": sum(1 for r in rows if r["decision"] == "withdrawn"),
    }
    return "Promotion Report", rows, summary


def _parent_contacts(db: Session, school_id: int, p: dict) -> tuple[str, list[dict], dict]:
    query = db.query(Parent).filter(Parent.school_id == school_id)
    if p["q"]:
        needle = f"%{p['q']}%"
        query = query.filter(
            or_(Parent.first_name.ilike(needle), Parent.last_name.ilike(needle), Parent.phone.ilike(needle))
        )
    parents = query.order_by(Parent.is_primary.desc(), Parent.id).all()
    rows = [
        {
            "guardian": f"{parent.first_name} {parent.last_name}".strip(),
            "relationship": parent.guardian_relationship or "-",
            "phone": parent.phone or "-",
            "email": parent.email or "-",
            "primary": "yes" if parent.is_primary else "no",
            "children": ", ".join(_name(s) for s in parent.students) or "-",
            "portal": "active" if parent.user_id else "-",
        }
        for parent in parents
    ]
    summary = {"Guardians": len(rows), "Portal logins": sum(1 for r in rows if r["portal"] == "active")}
    return "Parent Contact List", rows, summary


REPORTS = {
    "new-admissions": _new_admissions,
    "class-list": _class_list,
    "section-strength": _section_strength,
    "gender": _gender,
    "age": _age_report,
    "pending-applications": _pending_applications,
    "incomplete-documents": _incomplete_documents,
    "withdrawn": _withdrawn,
    "promotions": _promotions,
    "parent-contacts": _parent_contacts,
}


@router.get("/{report}")
def run_report(
    report: str,
    academic_year_id: int | None = None,
    class_id: int | None = None,
    section_id: int | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
    status: str | None = None,
    q: str | None = None,
    format: str = Query(default="json", pattern="^(json|excel|pdf)$"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_report")),
):
    if report not in REPORTS:
        raise HTTPException(status_code=404, detail=f"Unknown report: {report}")
    school_id = _require_school(current_user)
    school = db.get(School, school_id)

    # Tenant check on filters that carry ids.
    if class_id:
        cls = db.get(SchoolClass, class_id)
        if cls is None or cls.school_id != school_id:
            raise HTTPException(status_code=404, detail="Class not found")
    if section_id:
        section = db.get(Section, section_id)
        if section is None or section.school_id != school_id:
            raise HTTPException(status_code=404, detail="Section not found")
    if academic_year_id:
        year = db.get(AcademicYear, academic_year_id)
        if year is None or year.school_id != school_id:
            raise HTTPException(status_code=404, detail="Academic year not found")

    params = {
        "academic_year_id": academic_year_id,
        "class_id": class_id,
        "section_id": section_id,
        "from_date": from_date,
        "to_date": to_date,
        "status": status,
        "q": q,
    }
    title, rows, summary = REPORTS[report](db, school_id, params)
    columns = _columns(rows)
    school_name = school.name if school else "School"
    subtitle = "Registrar Portal"
    if from_date or to_date:
        subtitle += f" | {from_date or 'start'} to {to_date or 'today'}"
    filename = f"{report}-{date.today().isoformat()}"

    if format == "excel":
        content = build_excel(f"{school_name} - {title}", columns, rows, summary)
        return Response(
            content=content,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{filename}.xlsx"'},
        )
    if format == "pdf":
        content = build_pdf(f"{school_name} - {title}", columns, rows, summary, subtitle=subtitle)
        return Response(
            content=content,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{filename}.pdf"'},
        )
    return {
        "report": report,
        "title": title,
        "school": school_name,
        "subtitle": subtitle,
        "columns": columns,
        "rows": rows,
        "summary": summary,
    }
