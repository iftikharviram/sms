from datetime import date

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.attendance import Attendance, AttendanceDetail
from app.models.exam import Exam, ExamSubject
from app.models.exam_result import ExamResult
from app.models.fee_invoice import FeeInvoice
from app.models.fee_payment import FeePayment
from app.models.school_class import SchoolClass
from app.models.section import Section
from app.models.student import Student
from app.models.subject import Subject
from app.models.teacher import Teacher
from app.models.teacher_attendance import TeacherAttendance
from app.schemas.reports import (
    AttendanceReportResponse,
    AttendanceReportRow,
    ExamReportResponse,
    ExamReportRow,
    FeeReportResponse,
    FeeReportRow,
    StudentAttendanceReportItem,
    StudentReportResponse,
    TeacherReportResponse,
)


def get_attendance_report(
    db: Session,
    school_id: int,
    class_id: int | None = None,
    section_id: int | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
) -> AttendanceReportResponse:
    query = db.query(Attendance).filter(Attendance.school_id == school_id)
    if section_id is not None:
        query = query.filter(Attendance.section_id == section_id)
    elif class_id is not None:
        section_ids = db.query(Section.id).filter(
            Section.class_id == class_id, Section.school_id == school_id
        ).subquery()
        query = query.filter(Attendance.section_id.in_(section_ids))
    if from_date is not None:
        query = query.filter(Attendance.date >= from_date)
    if to_date is not None:
        query = query.filter(Attendance.date <= to_date)

    attendance_records = query.order_by(Attendance.date.asc()).all()

    daily_breakdown = []
    total_present = total_absent = total_late = total_leave = 0

    for a in attendance_records:
        present = sum(1 for d in a.details if d.status == "present")
        absent = sum(1 for d in a.details if d.status == "absent")
        late = sum(1 for d in a.details if d.status == "late")
        leave = sum(1 for d in a.details if d.status == "leave")
        day_total = present + absent + late + leave
        total_present += present
        total_absent += absent
        total_late += late
        total_leave += leave
        daily_breakdown.append(AttendanceReportRow(
            date=a.date.isoformat() if a.date else "",
            present=present,
            absent=absent,
            late=late,
            leave=leave,
            total=day_total,
        ))

    student_query = db.query(Student).filter(Student.school_id == school_id, Student.enrollment_status == "active")
    if section_id is not None:
        student_query = student_query.filter(Student.section_id == section_id)
    elif class_id is not None:
        student_query = student_query.filter(Student.class_id == class_id)
    students = student_query.all()

    student_breakdown = []
    for s in students:
        detail_query = db.query(AttendanceDetail).join(Attendance).filter(
            AttendanceDetail.student_id == s.id,
            Attendance.school_id == school_id,
        )
        if section_id is not None:
            detail_query = detail_query.filter(Attendance.section_id == section_id)
        elif class_id is not None:
            section_ids_sub = db.query(Section.id).filter(
                Section.class_id == class_id, Section.school_id == school_id
            ).subquery()
            detail_query = detail_query.filter(Attendance.section_id.in_(section_ids_sub))
        if from_date is not None:
            detail_query = detail_query.filter(Attendance.date >= from_date)
        if to_date is not None:
            detail_query = detail_query.filter(Attendance.date <= to_date)

        details = detail_query.all()
        s_total = len(details)
        s_present = sum(1 for d in details if d.status == "present")
        s_absent = sum(1 for d in details if d.status == "absent")
        s_present_total = s_present + sum(1 for d in details if d.status == "late")
        s_percentage = round(s_present_total / s_total * 100, 2) if s_total > 0 else 0.0
        student_breakdown.append(StudentAttendanceReportItem(
            student_id=s.id,
            student_name=f"{s.first_name} {s.last_name}",
            total_days=s_total,
            present=s_present,
            absent=s_absent,
            percentage=s_percentage,
        ))

    grand_total = total_present + total_absent + total_late + total_leave
    summary = AttendanceReportRow(
        date="",
        present=total_present,
        absent=total_absent,
        late=total_late,
        leave=total_leave,
        total=grand_total,
    )

    return AttendanceReportResponse(
        section_id=section_id,
        class_id=class_id,
        from_date=from_date.isoformat() if from_date else "",
        to_date=to_date.isoformat() if to_date else "",
        summary=summary,
        daily_breakdown=daily_breakdown,
        student_breakdown=student_breakdown,
    )


def get_fee_report(
    db: Session,
    school_id: int,
    from_date: date | None = None,
    to_date: date | None = None,
    group_by: str = "month",
) -> FeeReportResponse:
    query = db.query(FeeInvoice).filter(FeeInvoice.school_id == school_id)
    if from_date is not None:
        query = query.filter(FeeInvoice.created_at >= from_date)
    if to_date is not None:
        query = query.filter(FeeInvoice.created_at <= to_date)

    invoices = query.all()
    total_amount = sum(inv.amount for inv in invoices)
    collected = sum(inv.paid_amount for inv in invoices)
    outstanding = total_amount - collected

    summary = FeeReportRow(
        label="Overall",
        total_invoices=len(invoices),
        total_amount=total_amount,
        collected=collected,
        outstanding=outstanding,
    )

    breakdown = []
    payment_query = db.query(FeePayment).filter(FeePayment.school_id == school_id)
    if from_date is not None:
        payment_query = payment_query.filter(FeePayment.payment_date >= from_date)
    if to_date is not None:
        payment_query = payment_query.filter(FeePayment.payment_date <= to_date)

    if group_by == "month":
        months = db.query(
            func.to_char(FeePayment.payment_date, "YYYY-MM").label("month"),
            func.count(FeePayment.id).label("count"),
            func.sum(FeePayment.amount_paid).label("total"),
        ).filter(
            FeePayment.school_id == school_id,
        )
        if from_date is not None:
            months = months.filter(FeePayment.payment_date >= from_date)
        if to_date is not None:
            months = months.filter(FeePayment.payment_date <= to_date)
        months = months.group_by("month").order_by("month").all()

        for m in months:
            breakdown.append(FeeReportRow(
                label=m.month,
                total_invoices=m.count,
                total_amount=float(m.total),
                collected=float(m.total),
                outstanding=0.0,
            ))
    elif group_by == "status":
        for status_val in ["paid", "pending", "partially_paid", "overdue"]:
            filtered = [inv for inv in invoices if inv.status == status_val]
            status_total = sum(inv.amount for inv in filtered)
            status_collected = sum(inv.paid_amount for inv in filtered)
            breakdown.append(FeeReportRow(
                label=status_val.replace("_", " ").title(),
                total_invoices=len(filtered),
                total_amount=status_total,
                collected=status_collected,
                outstanding=status_total - status_collected,
            ))
    elif group_by == "fee_type":
        from app.models.fee_type import FeeType
        fee_types = db.query(FeeType).filter(FeeType.school_id == school_id).all()
        for ft in fee_types:
            filtered = [inv for inv in invoices if inv.fee_type_id == ft.id]
            ft_total = sum(inv.amount for inv in filtered)
            ft_collected = sum(inv.paid_amount for inv in filtered)
            breakdown.append(FeeReportRow(
                label=ft.name,
                total_invoices=len(filtered),
                total_amount=ft_total,
                collected=ft_collected,
                outstanding=ft_total - ft_collected,
            ))

    return FeeReportResponse(
        from_date=from_date.isoformat() if from_date else "",
        to_date=to_date.isoformat() if to_date else "",
        summary=summary,
        breakdown=breakdown,
    )


def get_student_report(db: Session, school_id: int) -> StudentReportResponse:
    total_active = db.query(func.count(Student.id)).filter(
        Student.school_id == school_id,
        Student.enrollment_status == "active",
    ).scalar() or 0

    total_inactive = db.query(func.count(Student.id)).filter(
        Student.school_id == school_id,
        Student.enrollment_status != "active",
    ).scalar() or 0

    by_class = []
    classes = db.query(SchoolClass).filter(SchoolClass.school_id == school_id).all()
    for c in classes:
        count = db.query(func.count(Student.id)).filter(
            Student.school_id == school_id,
            Student.class_id == c.id,
            Student.enrollment_status == "active",
        ).scalar() or 0
        if count > 0:
            by_class.append({"class": c.name, "count": count})

    by_gender = []
    for gender in ["male", "female"]:
        count = db.query(func.count(Student.id)).filter(
            Student.school_id == school_id,
            Student.gender == gender,
            Student.enrollment_status == "active",
        ).scalar() or 0
        if count > 0:
            by_gender.append({"gender": gender, "count": count})

    today = date.today()
    new_admissions = db.query(func.count(Student.id)).filter(
        Student.school_id == school_id,
        Student.admission_date >= date(today.year, today.month, 1),
    ).scalar() or 0

    return StudentReportResponse(
        total_active=total_active,
        total_inactive=total_inactive,
        by_class=by_class,
        by_gender=by_gender,
        new_admissions=new_admissions,
    )


def get_exam_report(db: Session, exam_id: int, school_id: int) -> ExamReportResponse | None:
    exam = db.query(Exam).filter(Exam.id == exam_id, Exam.school_id == school_id).first()
    if not exam:
        return None

    class_name = exam.school_class.name if exam.school_class else ""

    all_student_ids = db.query(Student.id).filter(
        Student.school_id == school_id,
        Student.class_id == exam.class_id,
    ).all()
    total_students = len(all_student_ids)

    from app.models.result import Result
    results = db.query(Result).filter(
        Result.exam_id == exam_id,
        Result.school_id == school_id,
    ).all()
    scored_student_ids = {r.student_id for r in results}

    subject_breakdown = []
    exam_subjects = db.query(ExamSubject).filter(ExamSubject.exam_id == exam_id).all()
    for es in exam_subjects:
        exam_results = db.query(ExamResult).filter(ExamResult.exam_subject_id == es.id).all()
        if not exam_results:
            continue

        marks_list = [er.marks_obtained for er in exam_results]
        avg_marks = round(sum(marks_list) / len(marks_list), 2) if marks_list else 0.0
        pass_count = sum(1 for m in marks_list if m >= es.pass_marks)
        fail_count = len(marks_list) - pass_count
        pass_percentage = round(pass_count / len(marks_list) * 100, 2) if marks_list else 0.0
        highest = max(marks_list) if marks_list else 0.0
        lowest = min(marks_list) if marks_list else 0.0

        subject_breakdown.append(ExamReportRow(
            subject_name=es.subject.name if es.subject else "",
            total_students=len(marks_list),
            average_marks=avg_marks,
            pass_count=pass_count,
            fail_count=fail_count,
            pass_percentage=pass_percentage,
            highest_marks=highest,
            lowest_marks=lowest,
        ))

    return ExamReportResponse(
        exam_name=exam.name,
        class_name=class_name,
        total_students=total_students,
        subject_breakdown=subject_breakdown,
    )


def get_teacher_report(db: Session, school_id: int) -> TeacherReportResponse:
    total_active = db.query(func.count(Teacher.id)).filter(
        Teacher.school_id == school_id,
        Teacher.employment_status == "active",
    ).scalar() or 0

    total_inactive = db.query(func.count(Teacher.id)).filter(
        Teacher.school_id == school_id,
        Teacher.employment_status != "active",
    ).scalar() or 0

    by_status = []
    for status_val in ["active", "inactive", "on_leave"]:
        count = db.query(func.count(Teacher.id)).filter(
            Teacher.school_id == school_id,
            Teacher.employment_status == status_val,
        ).scalar() or 0
        if count > 0:
            by_status.append({"status": status_val, "count": count})

    subject_distribution = []
    subjects = db.query(Subject).filter(Subject.school_id == school_id).all()
    for subj in subjects:
        count = len(subj.teachers)
        if count > 0:
            subject_distribution.append({"subject": subj.name, "teacher_count": count})

    return TeacherReportResponse(
        total_active=total_active,
        total_inactive=total_inactive,
        by_status=by_status,
        subject_distribution=subject_distribution,
    )
