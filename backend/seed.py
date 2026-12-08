import sys
sys.path.insert(0, '.')

from datetime import date, timedelta
from app.core.database import SessionLocal, engine, Base
from app.core.security import hash_password
from app.models.school import School
from app.models.user import User
from app.models.role import Role, role_permissions
from app.models.permission import Permission
from app.models.academic_year import AcademicYear
from app.models.school_class import SchoolClass
from app.models.section import Section
from app.models.subject import Subject, class_subjects
from app.models.student import Student
from app.models.teacher import Teacher, teacher_subjects
from app.models.fee_type import FeeType
from app.models.fee_head import FeeHead
from app.models.fee_group import FeeGroup
from app.models.fee_structure import FeeStructure
from app.models.fee_concession import FeeConcession
from app.models.board_fee_schedule import BoardFeeSchedule
from app.models.fee_invoice import FeeInvoice
from app.models.fee_payment import FeePayment
from app.models.exam import Exam, ExamSubject
from app.models.exam_result import ExamResult
from app.models.attendance import Attendance, AttendanceDetail
from app.models.result import Result
from app.models.grade import Grade
from app.models.room import Room
from app.models.school_day import SchoolDay
from app.models.period import Period
from app.models.teacher_subject_assignment import TeacherSubjectAssignment
from app.models.section_subject import SectionSubject
from app.models.timetable_entry import TimetableEntry
from app.models.timetable_constraint import TimetableConstraint
from app.models.homework import Homework
from app.models.homework_attachment import HomeworkAttachment
from app.models.homework_submission import HomeworkSubmission
from app.models.notification import Notification
from app.models.parent import Parent
import random
import re


def seed():
    from sqlalchemy import text as sa_text

    db = SessionLocal()

    # Ensure all tables (including new fee module tables) exist
    Base.metadata.create_all(bind=engine)

    # Idempotent migration for the extended fee_invoices columns
    with engine.begin() as conn:
        conn.execute(sa_text('ALTER TABLE "fee_invoices" ADD COLUMN IF NOT EXISTS fee_head_id INTEGER REFERENCES fee_heads(id) ON DELETE CASCADE'))
        conn.execute(sa_text('ALTER TABLE "fee_invoices" ADD COLUMN IF NOT EXISTS period VARCHAR(20)'))
        conn.execute(sa_text('ALTER TABLE "fee_invoices" ALTER COLUMN fee_type_id DROP NOT NULL'))
        conn.execute(sa_text('ALTER TABLE "students" ADD COLUMN IF NOT EXISTS user_id INTEGER REFERENCES users(id) ON DELETE SET NULL'))
        conn.execute(sa_text('ALTER TABLE "parents" ADD COLUMN IF NOT EXISTS user_id INTEGER REFERENCES users(id) ON DELETE SET NULL'))
        conn.execute(sa_text('ALTER TABLE "sections" ADD COLUMN IF NOT EXISTS room_id INTEGER REFERENCES rooms(id) ON DELETE SET NULL'))
        conn.execute(sa_text('ALTER TABLE "teachers" ADD COLUMN IF NOT EXISTS base_salary FLOAT DEFAULT 0'))
        conn.execute(sa_text('ALTER TABLE "teachers" ADD COLUMN IF NOT EXISTS whatsapp VARCHAR(20)'))
        conn.execute(sa_text('ALTER TABLE "teachers" ADD COLUMN IF NOT EXISTS qualification VARCHAR(255)'))
        conn.execute(sa_text('ALTER TABLE "teachers" ADD COLUMN IF NOT EXISTS experience VARCHAR(100)'))

    # TRUNCATE all tables with CASCADE to handle FKs
    for table in reversed(Base.metadata.sorted_tables):
        db.execute(sa_text(f'TRUNCATE TABLE "{table.name}" RESTART IDENTITY CASCADE'))
    db.commit()

    # 1. School
    school = School(
        name="Green Valley High School", code="GVHS001",
        address="123 Education Lane, Knowledge City", phone="+91-1234567890",
        email="info@greenvalley.edu", is_active=True,
    )
    db.add(school)
    db.flush()
    school_id = school.id

    # 2. Academic Year
    academic_year = AcademicYear(
        name="2025-2026", start_date=date(2025, 4, 1), end_date=date(2026, 3, 31),
        is_current=True, school_id=school_id,
    )
    db.add(academic_year)
    db.flush()
    ay_id = academic_year.id

    # 3. Permissions
    perms_data = [
        ("view_dashboard", "View Dashboard"), ("view_report", "View Reports"),
        ("use_ai_assistant", "Use AI Assistant"),
        ("view_riskalert", "View AI Risk Alerts"),
        ("create_riskalert", "Run AI Risk Scan"),
        ("update_riskalert", "Review AI Risk Alerts"),
        ("view_ownriskalert", "View Own Child's Risk Alerts"),
        ("view_student", "View Student"), ("create_student", "Create Student"),
        ("update_student", "Update Student"), ("delete_student", "Delete Student"),
        ("view_teacher", "View Teacher"), ("create_teacher", "Create Teacher"),
        ("update_teacher", "Update Teacher"), ("delete_teacher", "Delete Teacher"),
        ("view_class", "View Class"), ("create_class", "Create Class"),
        ("update_class", "Update Class"), ("delete_class", "Delete Class"),
        ("view_section", "View Section"), ("create_section", "Create Section"),
        ("update_section", "Update Section"), ("delete_section", "Delete Section"),
        ("view_employee", "View Employee"), ("create_employee", "Create Employee"),
        ("update_employee", "Update Employee"), ("delete_employee", "Delete Employee"),
        ("view_subject", "View Subject"), ("create_subject", "Create Subject"),
        ("update_subject", "Update Subject"), ("delete_subject", "Delete Subject"),
        ("view_attendance", "View Attendance"), ("create_attendance", "Create Attendance"),
        ("update_attendance", "Update Attendance"), ("delete_attendance", "Delete Attendance"),
        ("view_exam", "View Exam"), ("create_exam", "Create Exam"),
        ("update_exam", "Update Exam"), ("delete_exam", "Delete Exam"),
        ("create_examresult", "Create Exam Result"), ("publish_exam", "Publish Exam"),
        ("view_feeinvoice", "View Fee Invoice"), ("create_feeinvoice", "Create Fee Invoice"),
        ("update_feeinvoice", "Update Fee Invoice"), ("delete_feeinvoice", "Delete Fee Invoice"),
        ("create_feepayment", "Create Fee Payment"),
        ("view_feetype", "View Fee Type"), ("create_feetype", "Create Fee Type"),
        ("update_feetype", "Update Fee Type"), ("delete_feetype", "Delete Fee Type"),
        ("view_feepayment", "View Fee Payment"), ("update_feepayment", "Update Fee Payment"),
        ("delete_feepayment", "Delete Fee Payment"),
        ("view_feehead", "View Fee Head"), ("create_feehead", "Create Fee Head"),
        ("update_feehead", "Update Fee Head"), ("delete_feehead", "Delete Fee Head"),
        ("view_feegroup", "View Fee Group"), ("create_feegroup", "Create Fee Group"),
        ("update_feegroup", "Update Fee Group"), ("delete_feegroup", "Delete Fee Group"),
        ("view_feestructure", "View Fee Structure"), ("create_feestructure", "Create Fee Structure"),
        ("update_feestructure", "Update Fee Structure"), ("delete_feestructure", "Delete Fee Structure"),
        ("view_feeassignment", "View Fee Assignment"), ("create_feeassignment", "Create Fee Assignment"),
        ("update_feeassignment", "Update Fee Assignment"), ("delete_feeassignment", "Delete Fee Assignment"),
        ("view_feeconcession", "View Fee Concession"), ("create_feeconcession", "Create Fee Concession"),
        ("update_feeconcession", "Update Fee Concession"), ("delete_feeconcession", "Delete Fee Concession"),
        ("view_boardfee", "View Board Fee"), ("create_boardfee", "Create Board Fee"),
        ("update_boardfee", "Update Board Fee"), ("delete_boardfee", "Delete Board Fee"),
        ("generate_feeinvoice", "Generate Fee Invoices"),
        ("view_room", "View Room"), ("create_room", "Create Room"),
        ("update_room", "Update Room"), ("delete_room", "Delete Room"),
        ("view_schoolday", "View School Day"), ("create_schoolday", "Create School Day"),
        ("update_schoolday", "Update School Day"), ("delete_schoolday", "Delete School Day"),
        ("view_period", "View Period"), ("create_period", "Create Period"),
        ("update_period", "Update Period"), ("delete_period", "Delete Period"),
        ("view_teachersubject", "View Teacher Subject"), ("create_teachersubject", "Create Teacher Subject"),
        ("update_teachersubject", "Update Teacher Subject"), ("delete_teachersubject", "Delete Teacher Subject"),
        ("view_timetable", "View Timetable"), ("create_timetable", "Create Timetable"),
        ("update_timetable", "Update Timetable"), ("delete_timetable", "Delete Timetable"),
        ("generate_timetable", "Generate Timetable"),
        ("view_homework", "View Homework"), ("create_homework", "Create Homework"),
        ("update_homework", "Update Homework"), ("delete_homework", "Delete Homework"),
        ("submit_homework", "Submit Homework"), ("review_homework", "Review Homework Submissions"),
        ("view_notification", "View Notifications"),
        ("view_family", "View Family"), ("create_family", "Create Family"),
        ("update_family", "Update Family"), ("delete_family", "Delete Family"),
        ("view_concessionpolicy", "View Concession Policy"),
        ("create_concessionpolicy", "Create Concession Policy"),
        ("update_concessionpolicy", "Update Concession Policy"),
        ("delete_concessionpolicy", "Delete Concession Policy"),
        ("view_familyprofile", "View Family Fee Profile"),
        ("create_familyprofile", "Create Family Fee Profile"),
        ("update_familyprofile", "Update Family Fee Profile"),
        ("delete_familyprofile", "Delete Family Fee Profile"),
        ("view_leaveapplication", "View Leave Applications"),
        ("create_leaveapplication", "Create Leave Application"),
        ("review_leaveapplication", "Review Leave Applications"),
        ("view_penalty", "View Penalties"),
        ("create_penalty", "Create Penalty"),
        ("update_penalty", "Update Penalty"),
        ("delete_penalty", "Delete Penalty"),
        ("view_attendancepolicy", "View Attendance Policies"),
        ("create_attendancepolicy", "Create Attendance Policy"),
        ("update_attendancepolicy", "Update Attendance Policy"),
        ("delete_attendancepolicy", "Delete Attendance Policy"),
        ("view_ownstudent", "View Own Student Profile"),
        ("view_awardsheet", "View Award Sheets"),
        ("create_awardsheet", "Create Award Sheets"),
        ("review_awardsheet", "Review Award Sheets"),
        ("manage_result", "Manage Exam Results"),
        ("view_finalresult", "View Final Results"),
        ("manage_finalresult", "Manage Final Results"),
        ("view_promotion", "View Student Promotion & Academic History"),
        ("manage_promotion", "Process Student Promotion (year closing)"),
        ("view_transport", "View Transport (routes, stops, vehicles, assignments)"),
        ("create_transport", "Create Transport Records"),
        ("update_transport", "Update Transport Records"),
        ("delete_transport", "Delete Transport Records"),
        ("view_employeesalary", "View Employee Salaries"),
        ("create_employeesalary", "Create Employee Salaries"),
        ("update_employeesalary", "Update Employee Salaries"),
        ("delete_employeesalary", "Delete Employee Salaries"),
        ("view_academicyear", "View Academic Year"),
        ("create_academicyear", "Create Academic Year"),
        ("update_academicyear", "Update Academic Year"),
        ("delete_academicyear", "Delete Academic Year"),
        ("view_expense", "View Expenses"),
        ("create_expense", "Create Expenses"),
        ("update_expense", "Update Expenses"),
        ("delete_expense", "Delete Expenses"),
        ("view_expensecategory", "View Expense Categories"),
        ("create_expensecategory", "Create Expense Categories"),
        ("update_expensecategory", "Update Expense Categories"),
        ("delete_expensecategory", "Delete Expense Categories"),
        ("view_finance", "View Income & Expense Reports"),
        ("view_feechallan", "View Fee Challans"),
        ("create_feechallan", "Generate Fee Challans"),
        ("update_feechallan", "Settle / Cancel Fee Challans"),
        ("delete_feechallan", "Delete Fee Challans"),
        ("view_qrcode", "View Student QR Codes"),
        ("manage_qrcode", "Rotate / Revoke Student QR Codes"),
        ("view_school", "View Schools"), ("create_school", "Create Schools"),
        ("update_school", "Update Schools"), ("delete_school", "Delete Schools"),
        ("view_user", "View Users"), ("create_user", "Create Users"),
        ("update_user", "Update Users"), ("delete_user", "Delete Users"),
        ("view_role", "View Roles"), ("create_role", "Create Roles"),
        ("update_role", "Update Roles"), ("delete_role", "Delete Roles"),
        ("view_permission", "View Permissions"), ("create_permission", "Create Permissions"),
        ("update_permission", "Update Permissions"), ("delete_permission", "Delete Permissions"),
        ("view_grade", "View Grades"), ("create_grade", "Create Grades"),
        ("update_grade", "Update Grades"), ("delete_grade", "Delete Grades"),
        ("view_parent", "View Parents"), ("create_parent", "Create Parents"),
        ("update_parent", "Update Parents"), ("delete_parent", "Delete Parents"),
    ]
    perms = {}
    for codename, name in perms_data:
        p = Permission(name=name, codename=codename)
        db.add(p)
        perms[codename] = p
    db.flush()

    # 4. Admin Role (all permissions)
    role = Role(name="Admin", description="Full access")
    db.add(role)
    db.flush()
    for p in db.query(Permission).all():
        db.execute(role_permissions.insert().values(role_id=role.id, permission_id=p.id))

    # 4b. Teacher / Student / Parent roles
    teacher_role = Role(name="Teacher", description="Creates and manages homework")
    student_role = Role(name="Student", description="Views and submits homework")
    parent_role = Role(name="Parent", description="Views children homework")
    db.add_all([teacher_role, student_role, parent_role])
    db.flush()

    def _add_role_perms(role_obj, codenames):
        for codename in codenames:
            db.execute(role_permissions.insert().values(role_id=role_obj.id, permission_id=perms[codename].id))

    _add_role_perms(teacher_role, [
        "view_dashboard", "view_homework", "create_homework", "update_homework",
        "delete_homework", "review_homework", "view_notification", "view_teachersubject",
        "view_attendance", "create_attendance", "update_attendance",
        "view_leaveapplication", "review_leaveapplication",
        "view_penalty", "create_penalty", "update_penalty",
        "view_student", "view_teacher",
        "view_awardsheet", "create_awardsheet", "review_awardsheet",
        "view_class", "view_subject", "view_section",
        "view_exam", "create_exam", "view_academicyear", "view_qrcode",
        "view_riskalert",
    ])
    _add_role_perms(student_role, [
        "view_dashboard", "view_homework", "submit_homework", "view_notification",
        "view_attendance", "view_leaveapplication", "create_leaveapplication",
        "view_ownstudent",
    ])
    _add_role_perms(parent_role, [
        "view_dashboard", "view_homework", "view_notification",
        "view_attendance", "view_leaveapplication", "create_leaveapplication",
        "view_ownstudent", "view_ownriskalert",
    ])

    # 5. Super Admin User
    admin = User(
        email="admin@greenvalley.edu", username="admin",
        password_hash=hash_password("admin123"),
        first_name="Super", last_name="Admin", is_active=True, is_superuser=True,
        school_id=school_id, role_id=role.id,
    )
    db.add(admin)
    db.flush()
    admin_id = admin.id

    # 5b. School Admin User (not superuser, manages one school)
    school_admin = User(
        email="schooladmin@greenvalley.edu", username="schooladmin",
        password_hash=hash_password("school123"),
        first_name="School", last_name="Admin", is_active=True, is_superuser=False,
        school_id=school_id, role_id=role.id,
    )
    db.add(school_admin)
    db.flush()

    # 6. Classes
    cls_names = ["Class 6", "Class 7", "Class 8", "Class 9", "Class 10"]
    codes = ["CLS06", "CLS07", "CLS08", "CLS09", "CLS10"]
    created_classes = {}
    for i, name in enumerate(cls_names):
        c = SchoolClass(name=name, code=codes[i], academic_year_id=ay_id, school_id=school_id)
        db.add(c)
        created_classes[name] = c
    db.flush()

    # 7. Sections — each gets a default classroom for non-lab periods
    sec_map = {"Class 6": ["A","B"], "Class 7": ["A","B"], "Class 8": ["A","B","C"],
               "Class 9": ["A","B"], "Class 10": ["A","B","C"]}
    created_sections = {}
    classroom_names = ["101", "102", "103", "104", "105", "106", "107", "108"]
    for cn, secs in sec_map.items():
        for sn in secs:
            # rooms are created later — assign after room flush below
            s = Section(name=sn, capacity=40, class_id=created_classes[cn].id, school_id=school_id)
            db.add(s)
            created_sections[f"{cn}-{sn}"] = s
    db.flush()

    # 8. Subjects
    subjects_list = [
        ("Mathematics","MATH", 5, False), ("Physics","PHY", 4, True),
        ("Chemistry","CHEM", 4, True), ("Biology","BIO", 4, True),
        ("English","ENG", 4, False), ("Urdu","URD", 4, False),
        ("Computer Science","CS", 3, True), ("Islamiat","ISL", 2, False),
        ("Pakistan Studies","PS", 2, False),
    ]
    created_subjects = {}
    for name, code, weekly, lab in subjects_list:
        s = Subject(name=name, code=code, weekly_periods=weekly, requires_lab=lab, school_id=school_id)
        db.add(s)
        created_subjects[name] = s
    db.flush()

    # 9. Class-Subject mapping
    cs_map = {
        "Class 6": ["Mathematics","English","Urdu","Computer Science","Islamiat"],
        "Class 7": ["Mathematics","English","Urdu","Computer Science","Islamiat","Pakistan Studies"],
        "Class 8": ["Mathematics","English","Urdu","Physics","Chemistry","Computer Science","Islamiat","Pakistan Studies"],
        "Class 9": ["Mathematics","English","Urdu","Physics","Chemistry","Biology","Computer Science","Islamiat","Pakistan Studies"],
        "Class 10": ["Mathematics","English","Urdu","Physics","Chemistry","Biology","Computer Science","Islamiat","Pakistan Studies"],
    }
    for cn, subs in cs_map.items():
        for sn in subs:
            db.execute(class_subjects.insert().values(class_id=created_classes[cn].id, subject_id=created_subjects[sn].id))

    # 9b. Rooms — typed labs so the scheduler can require the right room (§6).
    # 8 classrooms cover non-lab demand (217 periods, peak ~10 parallel sections);
    # 4 labs cover lab demand (123 periods).
    room_data = [
        ("101", "class", 40), ("102", "class", 40), ("103", "class", 40),
        ("104", "class", 40), ("105", "class", 40), ("106", "class", 40),
        ("107", "class", 40), ("108", "class", 40),
        ("Computer Lab", "computer_lab", 25),
        ("Physics Lab", "physics_lab", 25),
        ("Chemistry Lab", "chemistry_lab", 25),
        ("Biology Lab", "bio_lab", 25),
        ("Library", "library", 60),
    ]
    created_rooms = {}
    for name, rtype, cap in room_data:
        r = Room(room_name=name, room_type=rtype, capacity=cap, is_active=True, school_id=school_id)
        db.add(r)
        created_rooms[name] = r
    db.flush()

    # 9b-i. Assign a default classroom to every section (round-robin)
    for idx, section in enumerate(created_sections.values()):
        room_name = classroom_names[idx % len(classroom_names)]
        section.room_id = created_rooms[room_name].id
    db.flush()

    # 9b-ii. Section curriculum (section_subjects): periods/week from subject defaults
    for key, section in created_sections.items():
        class_name = key.rsplit("-", 1)[0]
        for sn in cs_map[class_name]:
            subject = created_subjects[sn]
            db.add(SectionSubject(
                section_id=section.id,
                subject_id=subject.id,
                periods_per_week=subject.weekly_periods,
                school_id=school_id,
            ))
    db.flush()

    # 9c. School Days (Monday - Saturday)
    day_names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]
    created_days = {}
    for i, dn in enumerate(day_names, start=1):
        d = SchoolDay(day_name=dn, order=i, is_working=True, school_id=school_id)
        db.add(d)
        created_days[dn] = d
    db.flush()

    # 9d. Periods (08:00 - 13:00 with a break)
    from datetime import time as dt_time
    period_data = [
        ("Period 1", dt_time(8, 0), dt_time(8, 40), 1, False),
        ("Period 2", dt_time(8, 40), dt_time(9, 20), 2, False),
        ("Period 3", dt_time(9, 20), dt_time(10, 0), 3, False),
        ("Break", dt_time(10, 0), dt_time(10, 20), 4, True),
        ("Period 4", dt_time(10, 20), dt_time(11, 0), 5, False),
        ("Period 5", dt_time(11, 0), dt_time(11, 40), 6, False),
        ("Period 6", dt_time(11, 40), dt_time(12, 20), 7, False),
        ("Period 7", dt_time(12, 20), dt_time(13, 0), 8, False),
    ]
    created_periods = {}
    for name, start, end, order, is_break in period_data:
        p = Period(name=name, start_time=start, end_time=end, order=order,
                   is_break=is_break, school_id=school_id)
        db.add(p)
        created_periods[name] = p
    db.flush()

    # 9e. Default timetable constraints (flexible constraint system — HARD/SOFT/OPTIONAL)
    default_constraints = [
        ("teacher_max_periods_day", "6", "optional"),
        ("teacher_max_periods_week", "30", "optional"),
        ("teacher_max_consecutive", "3", "optional"),
        ("subject_max_per_day", "1", "soft"),
    ]
    for ctype, value, priority in default_constraints:
        db.add(TimetableConstraint(
            constraint_type=ctype, target_type="global", target_id=None,
            value=value, priority=priority, is_active=True, school_id=school_id,
        ))
    db.flush()

    # 10. Teachers — enough staff to cover the full weekly demand (340 periods)
    # within per-teacher grid capacity (6 days x 7 periods = 42 slots).
    teacher_data = [
        ("TCH001","Ahmed","Hassan","male","0300-1111111","ahmed@school.edu"),
        ("TCH002","Fatima","Akram","female","0300-2222222","fatima@school.edu"),
        ("TCH003","Muhammad","Ali","male","0300-3333333","mali@school.edu"),
        ("TCH004","Ayesha","Khan","female","0300-4444444","ayesha@school.edu"),
        ("TCH005","Usman","Raza","male","0300-5555555","usman@school.edu"),
        ("TCH006","Sana","Iqbal","female","0300-6666666","sana@school.edu"),
        ("TCH007","Bilal","Ahmed","male","0300-7777777","bilal@school.edu"),
        ("TCH008","Hina","Saeed","female","0300-8888888","hina@school.edu"),
        ("TCH009","Kamran","Aslam","male","0300-9999999","kamran@school.edu"),
        ("TCH010","Zara","Malik","female","0300-1010101","zara@school.edu"),
        ("TCH011","Imran","Yousaf","male","0300-2020202","imran@school.edu"),
        ("TCH012","Nadia","Shah","female","0300-3030303","nadia@school.edu"),
        ("TCH013","Omar","Farooq","male","0300-4040404","omar@school.edu"),
    ]
    t_subj = {
        "TCH001": ["Mathematics","Physics"], "TCH002": ["English"],
        "TCH003": ["Chemistry","Biology"], "TCH004": ["Computer Science","Mathematics"],
        "TCH005": ["Islamiat","Pakistan Studies"],
        "TCH006": ["Mathematics"], "TCH007": ["Physics"], "TCH008": ["English"],
        "TCH009": ["Urdu"], "TCH010": ["Chemistry","Biology"],
        "TCH011": ["Islamiat","Pakistan Studies"], "TCH012": ["Urdu"],
        "TCH013": ["Computer Science"],
    }
    created_teachers = {}
    for emp_id, fn, ln, g, ph, em in teacher_data:
        t = Teacher(employee_id=emp_id, first_name=fn, last_name=ln, gender=g,
                    phone=ph, email=em, joining_date=date(2024,9,1),
                    employment_status="active", school_id=school_id)
        db.add(t)
        created_teachers[emp_id] = t
    db.flush()

    for emp_id, subjs in t_subj.items():
        for sn in subjs:
            db.execute(teacher_subjects.insert().values(teacher_id=created_teachers[emp_id].id,
                                                       subject_id=created_subjects[sn].id))
    db.flush()

    # 10b. Teacher login accounts (linked via teacher.user_id)
    for idx, (emp_id, _fn, _ln, _g, _ph, em) in enumerate(teacher_data, start=1):
        t = created_teachers[emp_id]
        user = User(
            email=f"teacher{idx}@greenvalley.edu", username=f"teacher{idx}",
            password_hash=hash_password("teacher123"),
            first_name=t.first_name, last_name=t.last_name,
            is_active=True, is_superuser=False, school_id=school_id, role_id=teacher_role.id,
        )
        db.add(user)
        db.flush()
        t.user_id = user.id
    db.flush()

    # 10c. Teaching assignments: (teacher, subject, classes) — every class
    # subject must have a teacher, and per-teacher load must fit the grid
    # (42 slots/week, soft target <= 30).
    coverage = [
        ("TCH001", "Mathematics", ["Class 6", "Class 9"]),
        ("TCH001", "Physics", ["Class 9"]),
        ("TCH002", "English", ["Class 6", "Class 7", "Class 9"]),
        ("TCH003", "Chemistry", ["Class 8", "Class 9"]),
        ("TCH003", "Biology", ["Class 9"]),
        ("TCH004", "Computer Science", ["Class 6", "Class 7"]),
        ("TCH004", "Mathematics", ["Class 10"]),
        ("TCH005", "Islamiat", ["Class 6", "Class 7", "Class 8"]),
        ("TCH005", "Pakistan Studies", ["Class 7", "Class 8"]),
        ("TCH006", "Mathematics", ["Class 7", "Class 8"]),
        ("TCH007", "Physics", ["Class 8", "Class 10"]),
        ("TCH008", "English", ["Class 8", "Class 10"]),
        ("TCH009", "Urdu", ["Class 6", "Class 8", "Class 9"]),
        ("TCH010", "Chemistry", ["Class 10"]),
        ("TCH010", "Biology", ["Class 10"]),
        ("TCH011", "Islamiat", ["Class 9", "Class 10"]),
        ("TCH011", "Pakistan Studies", ["Class 9", "Class 10"]),
        ("TCH012", "Urdu", ["Class 7", "Class 10"]),
        ("TCH013", "Computer Science", ["Class 8", "Class 9", "Class 10"]),
        # backup teachers for scarce subjects — gives the generator an extra
        # (teacher, slot) dimension when the primary is fully booked
        ("TCH006", "Mathematics", ["Class 6"]),
        ("TCH001", "Mathematics", ["Class 10"]),
        ("TCH003", "Biology", ["Class 10"]),
        ("TCH009", "Urdu", ["Class 10"]),
        ("TCH002", "English", ["Class 10"]),
    ]
    comp_lab = created_rooms.get("Computer Lab")
    for emp_id, subject_name, class_names in coverage:
        teacher = created_teachers[emp_id]
        subject = created_subjects[subject_name]
        for class_name in class_names:
            school_class = created_classes[class_name]
            for sec in school_class.sections:
                db.add(TeacherSubjectAssignment(
                    teacher_id=teacher.id, subject_id=subject.id,
                    class_id=school_class.id, section_id=sec.id, school_id=school_id,
                    # lab subjects must be scheduled in a lab (§13 constraint 6)
                    required_room_type="lab" if subject.requires_lab else None,
                    # soft preference: Computer Science likes the Computer Lab (§10)
                    preferred_room_id=comp_lab.id if (subject_name == "Computer Science" and comp_lab) else None,
                ))
    db.flush()

    # 11. Students
    student_data = [
        ("Ali","Ahmed","male","Class 6","A", "Ali's Father", "Ahmed's Father"),
        ("Sara","Khan","female","Class 6","A", "Sara's Father", "Khan's Father"),
        ("Bilal","Hassan","male","Class 6","B", "Bilal's Father", "Hassan's Father"),
        ("Zainab","Ali","female","Class 6","B", "Zainab's Father", "Ali's Father"),
        ("Hamza","Raza","male","Class 7","A", "Hamza's Father", "Raza's Father"),
        ("Aiman","Malik","female","Class 7","A", "Aiman's Father", "Malik's Father"),
        ("Omar","Sheikh","male","Class 7","B", "Omar's Father", "Sheikh's Father"),
        ("Hira","Butt","female","Class 7","B", "Hira's Father", "Butt's Father"),
        ("Daniyal","Khan","male","Class 8","A", "Daniyal's Father", "Khan's Father"),
        ("Mahnoor","Ahmed","female","Class 8","A", "Mahnoor's Father", "Ahmed's Father"),
        ("Rayan","Ali","male","Class 8","B", "Rayan's Father", "Ali's Father"),
        ("Laiba","Hassan","female","Class 8","B", "Laiba's Father", "Hassan's Father"),
        ("Taha","Rashid","male","Class 8","C", "Taha's Father", "Rashid's Father"),
        ("Eman","Usman","female","Class 8","C", "Eman's Father", "Usman's Father"),
        ("Zayan","Malik","male","Class 9","A", "Zayan's Father", "Malik's Father"),
        ("Aleena","Akhtar","female","Class 9","A", "Aleena's Father", "Akhtar's Father"),
        ("Shayan","Khan","male","Class 9","B", "Shayan's Father", "Khan's Father"),
        ("Iqra","Ali","female","Class 9","B", "Iqra's Father", "Ali's Father"),
        ("Abdullah","Khalid","male","Class 10","A", "Abdullah's Father", "Khalid's Father"),
        ("Mariam","Noor","female","Class 10","A", "Mariam's Father", "Noor's Father"),
        ("Hassan","Shah","male","Class 10","B", "Hassan's Father", "Shah's Father"),
        ("Fatima","Zahra","female","Class 10","B", "Fatima's Father", "Zahra's Father"),
        ("Salman","Ahmed","male","Class 10","C", "Salman's Father", "Ahmed's Father"),
        ("Rabia","Siddiqui","female","Class 10","C", "Rabia's Father", "Siddiqui's Father"),
    ]
    _counters = {}
    _roll_counters = {}
    for fn, ln, g, cn, sn, father, mother in student_data:
        cls = created_classes[cn]
        sec = created_sections[f"{cn}-{sn}"]
        nums = re.findall(r"\d+", cls.name)
        cls_part = nums[0] if nums else cls.code
        sec_part = sec.name
        key = (cls_part, sec_part)
        _counters[key] = _counters.get(key, 0) + 1
        _roll_counters[sec.id] = _roll_counters.get(sec.id, 0) + 1
        sid = f"2025-{cls_part}{sec_part}-{1000 + _counters[key]}"
        roll = _roll_counters[sec.id]
        s = Student(student_id=sid, roll_number=roll, first_name=fn, last_name=ln, gender=g,
                    date_of_birth=date(2010,1,1), admission_date=date(2025,4,1),
                    enrollment_status="active", school_id=school_id,
                    class_id=cls.id, section_id=sec.id, phone=f"03XX-{sid[-4:]}",
                    email=f"{fn.lower()}.{ln.lower()}@student.edu",
                    father_name=father, mother_name=mother,
                    father_phone="0300-1111111", mother_phone="0300-2222222",
                    cnic=f"42101-{_counters[key]:08d}-1",
                    father_cnic=f"42101-{_counters[key]:08d}-5",
                    mother_cnic=f"42101-{_counters[key]:08d}-7")
        db.add(s)
    db.flush()

    # 11a. Student login accounts (linked via student.user_id)
    student_users = {}
    for idx, st in enumerate(db.query(Student).all(), start=1):
        user = User(
            email=f"student{idx}@greenvalley.edu", username=f"student{idx}",
            password_hash=hash_password("student123"),
            first_name=st.first_name, last_name=st.last_name,
            is_active=True, is_superuser=False, school_id=school_id, role_id=student_role.id,
        )
        db.add(user)
        db.flush()
        st.user_id = user.id
        student_users[st.id] = user
    db.flush()

    # 11b. Parent records + login accounts, linked to students via student_parent
    parent_users = {}
    for idx, st in enumerate(db.query(Student).all(), start=1):
        parent = Parent(
            first_name=st.father_name or "Guardian", last_name=st.last_name,
            phone=st.father_phone or "0300-0000000", email=None,
            address=st.address, occupation="Business", school_id=school_id,
        )
        db.add(parent)
        db.flush()
        user = User(
            email=f"parent{idx}@greenvalley.edu", username=f"parent{idx}",
            password_hash=hash_password("parent123"),
            first_name=parent.first_name, last_name=parent.last_name,
            is_active=True, is_superuser=False, school_id=school_id, role_id=parent_role.id,
        )
        db.add(user)
        db.flush()
        parent.user_id = user.id
        parent.students.append(st)
        parent_users[st.id] = user
    db.flush()

    # 11b. Fee Heads (master list from the fee slip)
    head_data = [
        ("Registration", False, False), ("Admission", False, False),
        ("Tuition Fee", True, False), ("Exam Fund", True, True),
        ("Sports Fund", True, True), ("Transport Fee", True, True),
    ]
    created_heads = {}
    for name, rec, opt in head_data:
        h = FeeHead(name=name, is_recurring=rec, is_optional=opt, school_id=school_id)
        db.add(h)
        created_heads[name] = h
    db.flush()

    # 11c. Fee Groups + Structures (exact amounts from the fee slip)
    group_defs = [
        ("VI-VII", ["Class 6", "Class 7"], [
            ("Registration", 4500, "once"), ("Admission", 20000, "once"),
            ("Tuition Fee", 8000, "monthly"), ("Exam Fund", 3500, "annual"),
            ("Sports Fund", 1000, "annual"),
        ]),
        ("VIII-X", ["Class 8", "Class 9", "Class 10"], [
            ("Registration", 5000, "once"), ("Admission", 25000, "once"),
            ("Tuition Fee", 8500, "monthly"), ("Exam Fund", 3500, "annual"),
            ("Sports Fund", 1000, "annual"),
        ]),
        ("O Level", [], [
            ("Registration", 10000, "once"), ("Admission", 20000, "once"),
            ("Tuition Fee", 20730, "monthly"), ("Exam Fund", 7000, "annual"),
            ("Sports Fund", 2000, "annual"),
        ]),
    ]
    for gname, cls_names, structures in group_defs:
        g = FeeGroup(name=gname, academic_year_id=ay_id, school_id=school_id)
        g.classes = [created_classes[cn] for cn in cls_names if cn in created_classes]
        db.add(g)
        db.flush()
        for hname, amount, freq in structures:
            db.add(FeeStructure(fee_group_id=g.id, fee_head_id=created_heads[hname].id,
                                amount=amount, frequency=freq, school_id=school_id))
    db.flush()

    # 11d. Board fee schedules (charged per board schedule)
    db.add(BoardFeeSchedule(class_id=created_classes["Class 9"].id, amount=12000,
                            effective_date=date(2026, 9, 1), school_id=school_id))
    db.add(BoardFeeSchedule(class_id=created_classes["Class 10"].id, amount=15000,
                            effective_date=date(2026, 9, 1), school_id=school_id))

    # 11e. Sample concession: 10% tuition discount + Rs 2000 sibling concession
    all_students = db.query(Student).all()
    if len(all_students) >= 2:
        db.add(FeeConcession(student_id=all_students[0].id, fee_head_id=created_heads["Tuition Fee"].id,
                             concession_type="percent", value=10, school_id=school_id))
        db.add(FeeConcession(student_id=all_students[1].id, fee_head_id=created_heads["Tuition Fee"].id,
                             concession_type="fixed", value=2000, school_id=school_id))

    # 11f. Assign the fee structure to every student + bill one-time/annual/first-month invoices
    from app.crud.fee_operations import assign_fees_from_group, generate_initial_invoices
    for st in all_students:
        assign_fees_from_group(db, st, ay_id, school_id)
        generate_initial_invoices(db, st.id, ay_id, school_id)

    # 11g. Pay the Registration invoice of the first student (demo)
    if all_students:
        st = all_students[0]
        reg_inv = db.query(FeeInvoice).filter(FeeInvoice.student_id == st.id,
                                              FeeInvoice.fee_head_id == created_heads["Registration"].id).first()
        if reg_inv:
            reg_inv.status = "paid"
            reg_inv.paid_amount = reg_inv.amount
            db.add(FeePayment(amount_paid=reg_inv.amount, payment_date=date.today(), payment_method="cash",
                              receipt_number=f"RCPT{reg_inv.id:06d}", invoice_id=reg_inv.id,
                              received_by=admin_id, school_id=school_id))

    # 12. Fee Types
    ft_data = [
        ("Tuition Fee","Monthly tuition",5000,"monthly",False,True),
        ("Admission Fee","One-time",15000,"one_time",True,False),
        ("Library Fee","Annual",2000,"annual",True,True),
        ("Sports Fee","Sports",1500,"monthly",True,True),
        ("Transport Fee","Bus",3000,"monthly",True,True),
    ]
    created_ft = {}
    for name, desc, amt, freq, opt, rec in ft_data:
        ft = FeeType(name=name, description=desc, amount=amt, frequency=freq,
                     is_optional=opt, is_recurring=rec, school_id=school_id)
        db.add(ft)
        created_ft[name] = ft
    db.flush()

    # 13. Fee Invoices
    all_students = db.query(Student).all()
    today = date.today()
    for st in all_students:
        inv = FeeInvoice(invoice_number=f"INV-{school_id}-{ay_id}-{st.id}",
                         amount=5000, paid_amount=0, due_date=today+timedelta(days=10),
                         status="pending", fine_amount=0, student_id=st.id,
                         fee_type_id=created_ft["Tuition Fee"].id,
                         academic_year_id=ay_id, school_id=school_id)
        db.add(inv)
    # Paid invoices for first 8 students
    for st in all_students[:8]:
        inv = FeeInvoice(invoice_number=f"INV-{school_id}-{ay_id}-{st.id}-paid",
                         amount=5000, paid_amount=5000, due_date=today-timedelta(days=5),
                         status="paid", fine_amount=0, student_id=st.id,
                         fee_type_id=created_ft["Tuition Fee"].id,
                         academic_year_id=ay_id, school_id=school_id)
        db.add(inv)
    db.flush()

    # 14. Fee Payments (legacy tuition invoices only, not the structured fee invoices)
    paid_invs = db.query(FeeInvoice).filter(FeeInvoice.status == "paid", FeeInvoice.fee_head_id.is_(None)).all()
    for inv in paid_invs:
        pmt = FeePayment(amount_paid=5000, payment_date=today-timedelta(days=7),
                         payment_method="cash", transaction_id=f"TXN{inv.id:06d}",
                         receipt_number=f"RCPT{inv.id:06d}", invoice_id=inv.id,
                         received_by=admin_id, school_id=school_id)
        db.add(pmt)
    db.flush()

    # 15. Exams
    exam1 = Exam(name="Mid Term 2025", exam_type="midterm",
                 start_date=today-timedelta(days=30), end_date=today-timedelta(days=25),
                 is_published=True, class_id=created_classes["Class 10"].id,
                 academic_year_id=ay_id, school_id=school_id)
    db.add(exam1)
    exam2 = Exam(name="Monthly Test - June", exam_type="monthly",
                 start_date=today-timedelta(days=10), end_date=today-timedelta(days=8),
                 is_published=False, class_id=created_classes["Class 9"].id,
                 academic_year_id=ay_id, school_id=school_id)
    db.add(exam2)
    db.flush()

    # 16. Exam Subjects
    for subj_name in ["Mathematics","English","Urdu","Physics","Chemistry","Biology"]:
        db.add(ExamSubject(exam_id=exam1.id, subject_id=created_subjects[subj_name].id, total_marks=100, pass_marks=40))
        db.add(ExamSubject(exam_id=exam2.id, subject_id=created_subjects[subj_name].id, total_marks=50, pass_marks=20))
    db.flush()

    # 17. Exam Results
    c10_students = db.query(Student).filter(Student.class_id == created_classes["Class 10"].id).all()
    for es in db.query(ExamSubject).filter(ExamSubject.exam_id == exam1.id).all():
        for st in c10_students:
            marks = random.randint(30, 100)
            db.add(ExamResult(exam_subject_id=es.id, student_id=st.id, marks_obtained=float(marks)))
    db.flush()

    # 18. Grades
    for name, min_p, max_p, gp in [("A+",90,100,4.0),("A",80,89,3.6),("B+",70,79,3.2),
                                    ("B",60,69,2.8),("C",50,59,2.4),("D",40,49,2.0),("F",0,39,0.0)]:
        db.add(Grade(name=name, min_percentage=min_p, max_percentage=max_p, grade_point=gp, school_id=school_id))
    db.flush()

    # 19. Final Results
    from app.crud.result import calculate_and_save_results
    calculate_and_save_results(db, exam1.id, school_id=school_id)

    # 20. Attendance (5 days for Class 9 & 10 sections)
    for day_off in range(5, 0, -1):
        att_date = today - timedelta(days=day_off)
        for key, sec in created_sections.items():
            if "Class 10" in key or "Class 9" in key:
                sec_students = db.query(Student).filter(Student.section_id == sec.id).all()
                if sec_students:
                    att = Attendance(date=att_date, section_id=sec.id, academic_year_id=ay_id,
                                    school_id=school_id, created_by=admin_id)
                    db.add(att)
                    db.flush()
                    for st in sec_students:
                        choices = ["present","present","present","present","absent","late","leave"]
                        db.add(AttendanceDetail(attendance_id=att.id, student_id=st.id, status=random.choice(choices)))

    # 21. Homework module sample data
    hw_seed_map = [
        ("TCH001", "Class 7", "A", "Mathematics", "Chapter 5 Exercise",
         "Solve questions 1-10 from page 85.", today, today + timedelta(days=2)),
        ("TCH001", "Class 7", "B", "Mathematics", "Algebra Basics",
         "Complete exercises 2.1 and 2.2.", today, today + timedelta(days=3)),
        ("TCH002", "Class 7", "A", "English", "Essay on My School",
         "Write a 200 word essay on your school.", today, today + timedelta(days=1)),
        ("TCH004", "Class 8", "A", "Computer Science", "Chapter 3 Worksheet",
         "Solve the worksheet from the last lecture.", today - timedelta(days=1), today - timedelta(days=1)),
        ("TCH005", "Class 10", "B", "Pakistan Studies", "History Notes",
         "Prepare short notes on the independence movement.", today, today + timedelta(days=5)),
        ("TCH003", "Class 9", "A", "Chemistry", "Periodic Table",
         "Learn the first 20 elements and their symbols.", today, today + timedelta(days=4)),
    ]
    seeded_hws = {}
    for emp_id, cn, sn, subj, title, desc, assigned, due in hw_seed_map:
        cls = created_classes[cn]
        sec = created_sections[f"{cn}-{sn}"]
        hw = Homework(
            title=title, description=desc,
            assigned_date=assigned, due_date=due, status="active",
            academic_year_id=ay_id, school_id=school_id,
            teacher_id=created_teachers[emp_id].id,
            class_id=cls.id, section_id=sec.id,
            subject_id=created_subjects[subj].id,
        )
        db.add(hw)
        db.flush()
        seeded_hws[title] = hw
        for st in db.query(Student).filter(Student.class_id == cls.id, Student.section_id == sec.id).all():
            for uid in [st.user_id] + [p.user_id for p in st.parents if p.user_id]:
                if uid:
                    db.add(Notification(user_id=uid, title="New Homework",
                                        message=f"{subj} - {title}", homework_id=hw.id))
    db.flush()

    # sample attachment file for the chemistry homework
    from pathlib import Path
    chem_hw = seeded_hws["Periodic Table"]
    attach_dir = Path("uploads") / "homework" / str(chem_hw.id)
    attach_dir.mkdir(parents=True, exist_ok=True)
    demo_file = attach_dir / "elements-worksheet.txt"
    demo_file.write_text("Periodic Table homework: List the first 20 elements and their symbols.",
                         encoding="utf-8")
    db.add(HomeworkAttachment(
        homework_id=chem_hw.id, file_name="elements-worksheet.txt",
        file_path=f"/uploads/homework/{chem_hw.id}/elements-worksheet.txt", file_type="text/plain",
    ))
    db.flush()

    # sample submissions for Chapter 5 Exercise (Class 7A)
    hw1 = seeded_hws["Chapter 5 Exercise"]
    for idx, st in enumerate(db.query(Student).filter(Student.section_id == created_sections["Class 7-A"].id).all()):
        db.add(HomeworkSubmission(
            homework_id=hw1.id, student_id=st.id,
            remarks="Submitted in class.",
            status="submitted" if idx == 0 else "late",
        ))
    db.flush()

    db.commit()
    db.close()

    print("=" * 60)
    print("DATABASE SEEDED SUCCESSFULLY!")
    print("=" * 60)
    print(f"  Admin Login: username='admin', password='admin123' (superuser - all schools)")
    print(f"  School Admin Login: username='schooladmin', password='school123' (one school only)")
    print(f"  Classes: 5 | Sections: 12 | Subjects: 9")
    print(f"  Teachers: 5 | Students: 24")
    print(f"  Teacher Login: username='teacher1', password='teacher123'")
    print(f"  Student Login: username='student1', password='student123'")
    print(f"  Parent Login: username='parent1', password='parent123'")
    print(f"  Homeworks: 6 | Submissions: 2 | Notifications seeded")
    print(f"  Fee Heads: 5 | Fee Groups: 3 | Board Fee Schedules: 2")
    print(f"  Student Fee Assignments: 120 | Initial invoices generated")
    print(f"  Exams: 2 (1 published with results, 1 draft)")
    print(f"  Attendance: 5 days for Class 9 & 10")
    print("=" * 60)


if __name__ == "__main__":
    seed()
