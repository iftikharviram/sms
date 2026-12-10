from app.models.academic_year import AcademicYear
from app.models.admission import (
    AdmissionInquiry,
    AdmissionNumberSequence,
    StudentAdmission,
    StudentCertificate,
    StudentChange,
    StudentTransfer,
    StudentWithdrawal,
)
from app.models.announcement import ClassAnnouncement
from app.models.audit import AuditLog
from app.models.attendance import Attendance, AttendanceDetail
from app.models.attendance_policy import AttendancePolicy
from app.models.board_fee_schedule import BoardFeeSchedule
from app.models.class_progression import ClassProgression
from app.models.employee import EmployeeLeave, EmployeeSalary, EmployeeSalaryPolicy
from app.models.exam import Exam, ExamSubject
from app.models.exam_result import ExamResult
from app.models.exam_roll import ExamDateSheetRule, ExamRollNumber, SchoolHoliday
from app.models.exam_schedule import ExamSchedule
from app.models.expense import Expense
from app.models.expense_category import ExpenseCategory
from app.models.family import ConcessionPolicy, Family, FamilyFeeProfile, FamilyWallet, FamilyWalletTransaction
from app.models.fee_challan import FeeChallan, FeeChallanInvoice
from app.models.fee_concession import FeeConcession
from app.models.fee_group import FeeGroup, fee_group_classes
from app.models.fee_head import FeeHead
from app.models.fee_billing_run import FeeBillingRun
from app.models.fee_invoice import FeeInvoice
from app.models.fee_payment import FeePayment
from app.models.fee_structure import FeeStructure
from app.models.fee_type import FeeType
from app.models.final_result import FinalResult
from app.models.financial import (
    FeeFollowup,
    FinancialAccount,
    FinancialApproval,
    FinancialAuditLog,
    FinancialTransaction,
    FinancialTransfer,
)
from app.models.fixed_timetable_slot import FixedTimetableSlot
from app.models.grade import Grade
from app.models.homework import Homework
from app.models.homework_attachment import HomeworkAttachment
from app.models.homework_submission import HomeworkSubmission
from app.models.income import IncomeCategory, IncomeTransaction
from app.models.inventory import InventoryItem, InventorySale, InventorySaleItem
from app.models.leave_application import LeaveApplication
from app.models.lesson_plan import LessonPlan
from app.models.library import Book, BookCategory, BookFine, BookIssue
from app.models.notification import Notification
from app.models.parent import Parent
from app.models.paper import Paper, PaperQuestion
from app.models.payroll import PayrollRun, SalaryPayment
from app.models.question import Question, QuestionOption
from app.models.period import Period
from app.models.permission import Permission
from app.models.platform import PlatformInvoice, PlatformPayment, Subscription, SubscriptionPlan, SupportTicket
from app.models.qr_code import QrCode
from app.models.reception import Appointment, ParentInquiry, PhoneCall, VisitorLog
from app.models.result import Result
from app.models.role import Role
from app.models.room import Room
from app.models.room_availability import RoomAvailability
from app.models.school import School
from app.models.school_class import SchoolClass
from app.models.school_day import SchoolDay
from app.models.section import Section
from app.models.section_availability import SectionAvailability
from app.models.section_subject import SectionSubject
from app.models.student import Student
from app.models.student_document import StudentDocument
from app.models.student_enrollment import StudentEnrollment
from app.models.student_fee_assignment import StudentFeeAssignment
from app.models.student_penalty import StudentPenalty
from app.models.student_promotion import PromotionRequest, StudentPromotion
from app.models.student_risk_alert import StudentRiskAlert
from app.models.subject import Subject
from app.models.teacher import Teacher
from app.models.teacher_attendance import TeacherAttendance
from app.models.teacher_availability import TeacherAvailability
from app.models.teacher_document import TeacherDocument
from app.models.teacher_qualification import TeacherQualification
from app.models.teacher_subject_assignment import TeacherSubjectAssignment
from app.models.timetable_constraint import TimetableConstraint
from app.models.timetable_entry import TimetableEntry
from app.models.timetable_version import TimetableVersion
from app.models.transport import (
    StudentTransportAssignment,
    TransportAttendance,
    TransportDriver,
    TransportMaintenance,
    TransportRoute,
    TransportStop,
    TransportVehicle,
)
from app.models.user import User

__all__ = [
    "AcademicYear",
    "AdmissionInquiry",
    "AdmissionNumberSequence",
    "AuditLog",
    "Attendance",
    "AttendanceDetail",
    "AttendancePolicy",
    "BoardFeeSchedule",
    "ConcessionPolicy",
    "EmployeeLeave",
    "EmployeeSalary",
    "EmployeeSalaryPolicy",
    "Exam",
    "ExamDateSheetRule",
    "ExamResult",
    "ExamRollNumber",
    "ExamSubject",
    "Expense",
    "ExpenseCategory",
    "Family",
    "FamilyFeeProfile",
    "FamilyWallet",
    "FamilyWalletTransaction",
    "FeeChallan",
    "FeeChallanInvoice",
    "FeeConcession",
    "FeeGroup",
    "FinalResult",
    "QrCode",
    "FeeHead",
    "FeeBillingRun",
    "FeeInvoice",
    "FeePayment",
    "FeeStructure",
    "FeeType",
    "Grade",
    "Parent",
    # Platform (SaaS) portal
    "PlatformInvoice",
    "PlatformPayment",
    "Subscription",
    "SubscriptionPlan",
    "SupportTicket",
    "Period",
    "Paper",
    "PaperQuestion",
    "Permission",
    "Question",
    "QuestionOption",
    "Result",
    "Role",
    "Room",
    "RoomAvailability",
    "SectionAvailability",
    "School",
    "SchoolClass",
    "SchoolDay",
    "SchoolHoliday",
    "Section",
    "SectionSubject",
    "Student",
    "StudentAdmission",
    "StudentCertificate",
    "StudentChange",
    "StudentDocument",
    "StudentEnrollment",
    "StudentFeeAssignment",
    "StudentPenalty",
    "StudentPromotion",
    "StudentRiskAlert",
    "StudentTransfer",
    "StudentWithdrawal",
    "PromotionRequest",
    "Subject",
    "Teacher",
    "ClassProgression",
    "TeacherAttendance",
    "TeacherDocument",
    "TeacherQualification",
    "TeacherSubjectAssignment",
    "TimetableEntry",
    "TimetableConstraint",
    "TimetableVersion",
    "FixedTimetableSlot",
    "StudentTransportAssignment",
    "TransportRoute",
    "TransportStop",
    "TransportVehicle",
    "TeacherAvailability",
    "User",
    "fee_group_classes",
    "InventoryItem",
    "InventorySale",
    "InventorySaleItem",
    "Homework",
    "HomeworkAttachment",
    "HomeworkSubmission",
    "LeaveApplication",
    "Notification",
    "FeeFollowup",
    "FinancialAccount",
    "FinancialApproval",
    "FinancialAuditLog",
    "FinancialTransaction",
    "FinancialTransfer",
    "IncomeCategory",
    "IncomeTransaction",
    "PayrollRun",
    "SalaryPayment",
    # Front desk (Receptionist Portal)
    "VisitorLog",
    "PhoneCall",
    "Appointment",
    "ParentInquiry",
    # Transport Manager Portal
    "TransportDriver",
    "TransportMaintenance",
    "TransportAttendance",
    # Librarian Portal
    "Book",
    "BookCategory",
    "BookIssue",
    "BookFine",
]
