export interface School {
  id: number
  name: string
  code: string
  /** 3-digit numeric campus/branch code used as the PSID campus block */
  campus_code: string | null
  address: string | null
  phone: string | null
  email: string | null
  logo_url: string | null
  /** Student portal: students only see fee information when this is on. */
  show_fees_to_students: boolean
  is_active: boolean
  created_at: string
  updated_at: string
}

/** GET /school-settings/student-portal */
export interface StudentPortalSettings {
  show_fees_to_students: boolean
}

/** Whether the scheduler bills this school unattended on the 1st of the month. */
export interface AutoBillingSettings {
  enabled: boolean
}

/**
 * Whether this campus withholds a student's roll slip while fees are owed.
 * OFF by default: an unpaid fee must never stop a student sitting an exam or
 * collecting their slip unless the school has opted in.
 */
export interface ExamSlipSettings {
  withhold_unpaid: boolean
}

/** The campus's instruction medium - the default new questions/papers take. */
export interface MediumSettings {
  medium: Medium
}

/** One row of the monthly billing audit trail (fee_billing_runs). */
export interface BillingRun {
  id: number
  period: string
  trigger: "auto" | "manual" | string
  status: "success" | "blocked" | "failed" | string
  invoices_created: number
  invoices_skipped: number
  challans_created: number
  challans_updated: number
  challans_skipped: number
  message: string | null
  ran_at: string
}

/** The school-admin login the superadmin creates together with a school. */
export interface SchoolAdmin {
  school_id: number
  id: number
  username: string
  email: string
  first_name: string
  last_name: string
  is_active: boolean
}

export interface User {
  id: number
  username: string
  email: string
  first_name: string
  last_name: string
  is_active: boolean
  is_superuser: boolean
  /** School-admin logins: credentials are managed from the Schools module. */
  is_school_admin: boolean
  /** null = platform superadmin (not attached to any school) */
  school_id: number | null
  /** The ACTIVE role - picks the dashboard and sidebar after login. */
  role_id: number | null
  role: Role | null
  /** Every portal role this login holds (multi-role RBAC); permissions union across them. */
  roles: Role[]
}

/** What kind of person a school-admin-managed login belongs to. */
export type SchoolAccountType = "student" | "family" | "teacher"

/** One student / family / teacher row together with its ID + password state. */
export interface SchoolAccount {
  entity_type: SchoolAccountType
  entity_id: number
  /** Admission number (STD-2026-001), family code (FAM-1-1001) or employee ID (TCH001). */
  code: string
  name: string
  user_id: number | null
  username: string | null
  email: string | null
  is_active: boolean
  has_account: boolean
  /** Login derived from the code: STD-2026-001 -> std2026001. */
  suggested_username: string
  children_count: number
  created_at: string | null
}

export interface SchoolAccountList {
  entity_type: SchoolAccountType
  accounts: SchoolAccount[]
}

/** Creation result - `password` comes back exactly once. */
export interface SchoolAccountCreated {
  account: SchoolAccount
  password: string
}

export interface Role {
  id: number
  name: string
  permissions: Permission[]
}

/** A role as shown on ONE staff login, with its assignment audit trail. */
export interface AssignedRole extends Role {
  assigned_by: number | null
  assigned_by_name: string | null
  assigned_at: string | null
}

/** One row of the role-change audit trail. */
export interface RoleAuditEntry {
  id: number
  action: string
  actor_id: number | null
  actor_name: string | null
  school_id: number | null
  created_at: string
}

export interface Permission {
  id: number
  codename: string
  name: string
}

export interface Student {
  id: number
  student_id: string
  roll_number: number | null
  photo: string | null
  first_name: string
  last_name: string
  date_of_birth: string | null
  gender: string | null
  cnic: string | null
  admission_date: string | null
  religion: string | null
  urdu_name: string | null
  address: string | null
  phone: string | null
  email: string | null
  admission_number?: string | null
  enrollment_status: string
  father_name: string | null
  father_cnic: string | null
  father_phone: string | null
  father_whatsapp: string | null
  father_workplace: string | null
  mother_name: string | null
  mother_cnic: string | null
  mother_phone: string | null
  mother_whatsapp: string | null
  mother_workplace: string | null
  school_id: number
  class_id: number | null
  section_id: number | null
  family_id: number | null
  family?: FamilyRef | null
  created_at: string
  updated_at: string
  school_class?: SchoolClass | null
  section?: Section | null
}

export interface Teacher {
  id: number
  employee_id: string
  first_name: string
  last_name: string
  date_of_birth: string | null
  gender: string | null
  phone: string | null
  whatsapp: string | null
  email: string | null
  address: string | null
  qualification: string | null
  experience: string | null
  joining_date: string | null
  employment_status: string
  base_salary: number
  school_id: number
  user_id: number | null
  subjects: Subject[]
  created_at: string
  updated_at: string
}

export interface TeacherAttendance {
  id: number
  teacher_id: number
  date: string
  status: string
  remarks: string | null
  school_id: number
  created_at: string
  updated_at: string
}

export interface SchoolClass {
  id: number
  name: string
  code: string
  description: string | null
  academic_year_id: number
  school_id: number
  sections: Section[]
  subjects: Subject[]
  created_at: string
  updated_at: string
}

export interface Section {
  id: number
  name: string
  capacity: number | null
  class_id: number
  room_id: number | null
  room_name: string | null
  school_id: number
}

export interface SectionSubject {
  id: number
  section_id: number
  subject_id: number
  periods_per_week: number | null
  school_id: number
  section_name: string | null
  class_name: string | null
  subject_name: string | null
  subject_code: string | null
  subject_weekly_periods: number | null
  requires_lab: boolean | null
  created_at: string
  updated_at: string
}

export interface PreflightIssue {
  severity: string
  code: string
  message: string
  section_name: string | null
  class_name: string | null
  subject_name: string | null
  detail_id: number | null
}

export interface PreflightResult {
  ready: boolean
  sections: number
  slots_per_section: number
  demand: number
  capacity: number
  errors: PreflightIssue[]
  warnings: PreflightIssue[]
}

export interface SwapResult {
  ok: boolean
  conflicts: string[]
  details: string[]
  entry_a: TimetableEntry | null
  entry_b: TimetableEntry | null
}

export interface Subject {
  id: number
  name: string
  code: string
  description: string | null
  weekly_periods: number | null
  requires_lab: boolean
  school_id: number
  created_at: string
  updated_at: string
}

export interface DashboardData {
  total_students: number
  total_teachers: number
  total_classes: number
  total_subjects: number
  active_academic_year: string
  today_attendance: {
    present: number
    absent: number
    late: number
    leave: number
    total: number
  }
  fee_summary: {
    monthly_collection: number
    outstanding: number
    total_invoices: number
    paid_invoices: number
    overdue_invoices: number
  }
  exam_summary: {
    total: number
    published: number
    upcoming: number
  }
  recent_students: { id: number; title: string; subtitle: string }[]
  recent_payments: { id: number; title: string; subtitle: string }[]
}

// --- Interactive dashboard charts (recharts renders these on the client) ---

/** One calendar day of the attendance trend. */
export interface AttendanceTrendPoint {
  /** "2026-09-11" */
  date: string
  present: number
  absent: number
  late: number
  leave: number
  total: number
  /** Present share; null when nothing was marked that day (a gap, not 0%). */
  present_rate: number | null
}

export interface AttendanceTrend {
  points: AttendanceTrendPoint[]
  /** The window actually returned - it ends on the latest marked day. */
  window_start: string
  window_end: string
  /** How many days in the window had attendance marked at all. */
  marked_days: number
}

/** One month: what was billed (invoices due) vs collected (payments). */
export interface FeeMonthPoint {
  /** "2026-09" - formatted on the client, never parsed as a Date. */
  month: string
  billed: number
  collected: number
}

export interface FeeTrend {
  points: FeeMonthPoint[]
  window_start: string
  window_end: string
}

export interface EnrollmentSlice {
  label: string
  count: number
}

export interface EnrollmentBreakdown {
  by_class: EnrollmentSlice[]
  by_gender: EnrollmentSlice[]
  total_active: number
}

export interface Exam {
  id: number
  name: string
  exam_type: string
  start_date: string
  end_date: string
  description: string | null
  is_published: boolean
  class_id: number
  class_name?: string | null
  section_ids: number[] | null
  academic_year_id: number
  school_id: number
  subjects: ExamSubject[]
  created_at: string
  updated_at: string
}

export interface ExamSubject {
  id: number
  exam_id: number
  subject_id: number
  total_marks: number
  pass_marks: number
  subject_name: string
}

export interface ExamResult {
  id: number
  exam_subject_id: number
  student_id: number
  marks_obtained: number
  grade: string | null
  remarks: string | null
  created_at: string
  updated_at: string
}

export type AwardSheetStatus = "draft" | "submitted" | "verified"

export interface AwardSheet {
  id: number
  exam_id: number
  exam_subject_id: number
  class_id: number
  section_id: number
  teacher_id: number | null
  school_id: number
  status: AwardSheetStatus
  submitted_by: number | null
  submitted_at: string | null
  verified_by: number | null
  verified_at: string | null
  correction_req_by: number | null
  correction_req_at: string | null
  correction_reason: string | null
  is_excel: boolean
  created_at: string
  updated_at: string
  subject_name: string | null
  subject_total_marks: number
  subject_pass_marks: number
  class_name: string | null
  section_name: string | null
  teacher_name: string | null
  submitted_name: string | null
  verified_name: string | null
  marks_count: number
  students_count: number
}

export interface AwardSheetStudent {
  id: number
  student_no: string
  roll_number: number | null
  name: string
  marks_obtained: number | null
  remarks: string | null
}

export interface AwardSheetDetail extends AwardSheet {
  students: AwardSheetStudent[]
}

export interface ImportPreviewRow {
  student_id: number
  marks_obtained: number
}

export interface ImportPreviewResult {
  sheet_id: number
  rows: number
  valid: number
  errors: number
  missing: number
  error_rows: { row_no: number | null; student: string; message: string }[]
  rows_payload: ImportPreviewRow[]
}

export interface SubjectResultDetail {
  subject_name: string
  total_marks: number
  marks_obtained: number
  grade: string | null
  passed: boolean | null
}

export interface ResultRow {
  id: number
  exam_id: number
  student_id: number
  student_name: string
  total_marks: number
  marks_obtained: number
  percentage: number
  grade: string | null
  grade_point: number | null
  position: number | null
  section_rank: number | null
  section_name: string | null
  pass_status: string
  grace_marks: number
  is_overridden: boolean
  override_reason: string | null
  override_remarks: string | null
  finalized_at: string | null
  subject_results: SubjectResultDetail[]
  created_at: string
  updated_at: string
}

export interface ExamResultSummary {
  exam_id: number
  exam_name: string
  total_students: number
  published: boolean
  results: ResultRow[]
}

export interface MyExamResultItem {
  exam_id: number
  exam_name: string
  exam_type: string
  start_date: string
  end_date: string
  student_id: number
  student_name: string
  student_no: string
  roll_number: number | null
  class_name: string | null
  section_name: string | null
  published: boolean
  result: ResultRow | null
}

export interface FinalResultExamOption {
  exam_id: number
  name: string
  exam_type: string
  start_date: string | null
  end_date: string | null
  is_published: boolean
  results_count: number
}

export interface FinalResultBreakdownItem {
  exam_id: number
  exam_name: string
  percentage: number
  marks_obtained: number
  total_marks: number
}

export interface FinalResultRow {
  id: number
  student_id: number
  student_no: string | null
  student_name: string
  section_id: number | null
  section_name: string | null
  average_percentage: number
  exams_included: number
  grade: string | null
  grade_point: number | null
  position: number | null
  section_rank: number | null
  pass_status: string
  pass_threshold: number
  breakdown: FinalResultBreakdownItem[]
}

export interface FinalResultResponse {
  class_id: number
  class_name: string | null
  exam_ids: number[]
  pass_threshold: number
  calculated: number
  passed: number
  failed: number
  rows: FinalResultRow[]
}

export interface ByPaperMark {
  exam_id: number
  marks_obtained: number
  total_marks: number
  percentage: number
}

export interface ByPaperSubjectCell {
  subject_id: number
  subject_name: string
  marks: ByPaperMark[]
  average_marks: number
  average_percentage: number
  exams_included: number
}

export interface ByPaperRow {
  student_id: number
  student_no: string | null
  student_name: string
  section_id: number | null
  section_name: string | null
  average_percentage: number
  exams_included: number
  subjects: ByPaperSubjectCell[]
}

export interface ByPaperExamRef {
  exam_id: number
  name: string
  start_date: string | null
}

export interface ByPaperSubjectRef {
  subject_id: number
  subject_name: string
}

export interface ByPaperResponse {
  class_id: number
  class_name: string | null
  exam_ids: number[]
  exams: ByPaperExamRef[]
  subjects: ByPaperSubjectRef[]
  students: number
  rows: ByPaperRow[]
}

export interface FeeInvoice {
  id: number
  invoice_number: string
  amount: number
  base_amount: number
  discount_amount: number
  paid_amount: number
  balance: number
  due_date: string
  status: string
  fine_amount: number
  notes: string | null
  student_id: number
  fee_type_id: number
  fee_head_id?: number | null
  fee_head_name?: string | null
  student_name?: string | null
  student_no?: string | null
  fee_type_name?: string | null
  academic_year_id: number
  school_id: number
  created_at: string
  updated_at: string
}

export interface FeePayment {
  id: number
  amount_paid: number
  payment_date: string
  payment_method: string
  transaction_id: string | null
  reference_number: string | null
  receipt_number: string | null
  invoice_id: number
  received_by: number | null
  school_id: number
  created_at: string
  updated_at: string
}

export interface FeeType {
  id: number
  name: string
  description: string | null
  amount: number
  frequency: string
  is_optional: boolean
  is_recurring: boolean
  school_id: number
}

/** One invoice linked to a fee challan (3-copy bank voucher). */
export interface FeeChallanInvoiceLink {
  invoice_id: number
  invoice_number: string
  amount: number
  paid_amount: number
  balance: number
  fee_head_name: string | null
  status: string
  due_date: string | null
}

export interface FeeChallan {
  id: number
  school_id: number
  student_id: number
  academic_year_id: number
  period: string
  /** 15-digit numeric PSID: campus(3) + year(2) + month(2) + student(8) */
  psid: string
  challan_number: string
  amount: number
  paid_amount: number
  balance: number
  due_date: string
  status: string
  payment_method: string | null
  paid_at: string | null
  gateway_status: string
  gateway_ref: string | null
  gateway_checked_at: string | null
  notes: string | null
  created_by: number | null
  created_at: string
  updated_at: string
  student_name: string | null
  student_no: string | null
  class_name: string | null
  section_name: string | null
  invoice_count: number
  invoices?: FeeChallanInvoiceLink[]
}

export interface FeeChallanSummary {
  period: string
  count: number
  by_status: Record<string, number>
  total_amount: number
  collected: number
  outstanding: number
}

export interface FeeChallanBulkResult {
  created: number
  updated: number
  skipped: number
  period: string
  challans: number[]
}

export interface QrCodeInfo {
  id: number
  qr_type: string
  subject_id: number
  student_id: number
  is_active: boolean
  revoked_at: string | null
  path: string
  url: string
  note: string
}

export interface GatewayInquiryResponse {
  psid: string
  gateway_status: string
  settled: boolean
  status: string
  paid_amount: number
  balance: number
  detail: string | null
}

export interface FeeLedgerInvoice {
  id: number
  invoice_number: string
  amount: number
  paid_amount: number
  balance: number
  status: string
  period: string | null
  due_date: string | null
  fee_head_name: string | null
}

export interface FeeLedgerRow {
  fee_head_id: number
  fee_head_name: string
  frequency: string
  amount: number
  invoiced: number
  paid: number
  due: number
  invoices: FeeLedgerInvoice[]
}

export interface FeeLedger {
  student_id: number
  student_name: string
  student_no: string
  class_name: string | null
  session: string | null
  total_invoiced: number
  total_paid: number
  total_due: number
  rows: FeeLedgerRow[]
}

export interface FeeHead {
  id: number
  name: string
  description: string | null
  is_recurring: boolean
  is_optional: boolean
  school_id: number
  created_at: string
  updated_at: string
}

export interface FeeGroupClass {
  id: number
  name: string
  code: string
}

export interface FeeGroup {
  id: number
  name: string
  academic_year_id: number
  school_id: number
  academic_year_name: string | null
  classes: FeeGroupClass[]
  structure_count: number
  created_at: string
  updated_at: string
}

export interface FeeStructure {
  id: number
  fee_group_id: number
  fee_head_id: number
  amount: number
  frequency: string
  is_optional: boolean
  school_id: number
  fee_head_name: string | null
  created_at: string
  updated_at: string
}

export interface BoardFeeSchedule {
  id: number
  class_id: number
  amount: number
  effective_date: string
  is_active: boolean
  school_id: number
  class_name: string | null
  created_at: string
  updated_at: string
}

export interface FeeConcession {
  id: number
  student_id: number
  fee_head_id: number | null
  concession_type: string
  value: number
  is_active: boolean
  school_id: number
  fee_head_name: string | null
  created_at: string
  updated_at: string
}

export interface TransportStop {
  id: number
  name: string
  monthly_fee: number
  order_index: number
  route_id: number
  school_id: number
}

export interface TransportRoute {
  id: number
  name: string
  description: string | null
  monthly_fee: number
  school_id: number
  stops: TransportStop[]
  created_at: string
  updated_at: string
}

export interface TransportVehicle {
  id: number
  registration_no: string
  model: string | null
  capacity: number | null
  driver_name: string | null
  driver_phone: string | null
  school_id: number
  created_at: string
  updated_at: string
}

export interface TransportAssignment {
  id: number
  student_id: number
  student_name: string | null
  student_no: string | null
  route_id: number
  route_name: string | null
  stop_id: number | null
  stop_name: string | null
  vehicle_id: number | null
  vehicle_registration: string | null
  driver_name: string | null
  driver_phone: string | null
  fee_mode: string
  custom_fee: number | null
  monthly_fee: number
  start_date: string
  end_date: string | null
  is_active: boolean
  notes: string | null
  school_id: number
}

export interface StudentTransportInput {
  route_id: number
  stop_id?: number | null
  vehicle_id?: number | null
  fee_mode?: string
  custom_fee?: number | null
  start_date?: string | null
}

export interface TransportDriver {
  id: number
  name: string
  phone: string | null
  license_no: string | null
  license_expiry: string | null
  experience_years: number | null
  status: string
  vehicle_id: number | null
  vehicle_registration: string | null
  notes: string | null
  school_id: number
}

export interface TransportMaintenance {
  id: number
  vehicle_id: number
  vehicle_registration: string | null
  maintenance_type: string
  description: string | null
  cost: number
  service_date: string
  status: string
  next_due_date: string | null
  vendor: string | null
  notes: string | null
  recorded_by_name: string | null
  school_id: number
}

export interface TransportAttendance {
  id: number
  attendance_date: string
  student_id: number
  student_name: string | null
  student_no: string | null
  status: string
  route_id: number | null
  route_name: string | null
  vehicle_id: number | null
  vehicle_registration: string | null
  notes: string | null
  recorded_by_name: string | null
  school_id: number
}

/** One student on the day's roster, with their existing mark (if any). */
export interface TransportRosterRow {
  student_id: number
  student_name: string
  student_no: string | null
  class_name: string | null
  route_id: number | null
  route_name: string | null
  stop_name: string | null
  vehicle_id: number | null
  vehicle_registration: string | null
  attendance_id: number | null
  status: string | null
  notes: string | null
}

/** Who rides, what they pay, and whether the scheduled fee line agrees. */
export interface TransportFeeAssignmentRow {
  student_id: number
  student_name: string
  student_no: string | null
  class_name: string | null
  route_name: string | null
  stop_name: string | null
  vehicle_registration: string | null
  fee_mode: string
  custom_fee: number | null
  monthly_fee: number
  assignment_id: number
  is_active: boolean
  start_date: string
  end_date: string | null
  fee_line_amount: number | null
  fee_line_active: boolean | null
}

export interface TransportDashboard {
  kpis: {
    routes: number
    stops: number
    vehicles: number
    drivers_active: number
    assignments_active: number
    students_on_transport: number
    maintenance_open: number
    maintenance_due: number
    attendance_today: number
  }
  monthly_fee_total: number
  due_maintenance: TransportMaintenance[]
  vehicle_load: { vehicle_id: number; registration_no: string; capacity: number | null; assigned: number }[]
  recent_assignments: TransportAssignment[]
  quick_actions: { label: string; href: string }[]
}

/** A shelf the catalog files under: Fiction, Science, Reference ... */
export interface BookCategory {
  id: number
  name: string
  description: string | null
  books_count: number
  school_id: number
  created_at: string
  updated_at: string
}

/** One catalog entry and its live copy inventory. */
export interface Book {
  id: number
  title: string
  author: string | null
  isbn: string | null
  publisher: string | null
  edition: string | null
  publication_year: number | null
  category_id: number | null
  category_name: string | null
  copies_total: number
  copies_available: number
  copies_out: number
  shelf_location: string | null
  description: string | null
  school_id: number
  created_at: string
  updated_at: string
}

/** One loan: a book out to a student or a staff member (never deleted). */
export interface BookIssue {
  id: number
  book_id: number
  book_title: string | null
  book_isbn: string | null
  student_id: number | null
  student_name: string | null
  student_no: string | null
  teacher_id: number | null
  teacher_name: string | null
  borrower_name: string | null
  issue_date: string
  due_date: string
  return_date: string | null
  status: string
  days_overdue: number
  notes: string | null
  issued_by_name: string | null
  school_id: number
  created_at: string
  updated_at: string
}

/** What a late or damaged return costs: pending, paid or waived. */
export interface BookFine {
  id: number
  issue_id: number
  amount: number
  reason: string
  status: string
  book_title: string | null
  borrower_name: string | null
  recorded_by_name: string | null
  school_id: number
  created_at: string
  updated_at: string
}

export interface LibraryDashboard {
  kpis: {
    books: number
    categories: number
    copies_total: number
    copies_available: number
    issued_now: number
    overdue: number
    returned_total: number
    fines_pending: number
  }
  fines_pending_amount: number
  overdue: BookIssue[]
  recent_issues: BookIssue[]
  quick_actions: { label: string; href: string }[]
}

export interface AcademicYear {
  id: number
  name: string
  start_date: string
  end_date: string
  is_current: boolean
  school_id: number
}

export interface SchoolDay {
  id: number
  day_name: string
  order: number
  is_working: boolean
  school_id: number
}

export interface Period {
  id: number
  name: string
  start_time: string
  end_time: string
  order: number
  is_break: boolean
  school_id: number
}

export interface Room {
  id: number
  room_name: string
  code: string | null
  capacity: number | null
  room_type: string
  is_active: boolean
  school_id: number
}

export interface AttendanceDetail {
  id: number
  attendance_id: number
  student_id: number
  status: string
  remarks: string | null
  created_at: string
  updated_at: string
}

export interface Attendance {
  id: number
  date: string
  section_id: number
  academic_year_id: number
  school_id: number
  created_by: number | null
  details: AttendanceDetail[]
  created_at: string
  updated_at: string
}

export interface AttendanceMarkRow {
  student_id: number
  student_no: string
  roll_number: number | null
  student_name: string
  status: string
  remarks: string | null
  approved_leave: boolean
}

export interface AttendanceMarkSheet {
  attendance_id: number | null
  date: string
  section_id: number
  class_name: string | null
  section_name: string | null
  already_marked: boolean
  rows: AttendanceMarkRow[]
}

export interface MonthlyStat {
  status: string
  count: number
}

export interface AttendanceMonthlySummary {
  section_id: number
  year: number
  month: number
  total_school_days: number
  stats: MonthlyStat[]
  daily: { date: string; present: number; absent: number; late: number; leave: number }[]
}

export interface MyChild {
  id: number
  student_id: string
  first_name: string
  last_name: string
  roll_number: number | null
  photo: string | null
  class_id: number | null
  section_id: number | null
  enrollment_status: string
  class_name: string | null
  section_name: string | null
}

export interface LeaveApplication {
  id: number
  student_id: number
  academic_year_id: number
  class_id: number | null
  section_id: number | null
  applied_by: number | null
  applicant_type: string
  from_date: string
  to_date: string
  reason: string
  attachment: string | null
  status: string
  reviewed_by: number | null
  reviewed_at: string | null
  review_remarks: string | null
  school_id: number
  created_at: string
  updated_at: string
  student_name: string | null
  student_no: string | null
  class_name: string | null
  section_name: string | null
  applied_by_name: string | null
  reviewer_name: string | null
}

export interface StudentPenalty {
  id: number
  student_id: number
  attendance_id: number | null
  leave_application_id: number | null
  penalty_type: string
  reason: string | null
  amount: number
  status: string
  created_by: number | null
  school_id: number
  created_at: string
  updated_at: string
  student_name: string | null
  student_no: string | null
  class_name: string | null
  section_name: string | null
  creator_name: string | null
}

export interface AttendancePolicy {
  id: number
  name: string
  unauthorized_absence_fine: number
  late_fine: number
  max_absences: number
  warning_after_days: number
  is_active: boolean
  academic_year_id: number | null
  school_id: number
  academic_year_name: string | null
  created_at: string
  updated_at: string
}

export interface PenaltySettings {
  policy: {
    unauthorized_absence_fine: number
    late_fine: number
  } | null
}

export interface TimetableEntry {
  id: number
  academic_year_id: number
  class_id: number
  section_id: number
  day_id: number
  period_id: number
  subject_id: number
  teacher_id: number
  room_id: number
  version_id: number | null
  is_fixed: boolean
  school_id: number
  created_at: string
  updated_at: string
  day_name: string | null
  period_name: string | null
  period_start: string | null
  period_end: string | null
  is_break: boolean | null
  subject_name: string | null
  subject_code: string | null
  teacher_name: string | null
  room_name: string | null
  class_name: string | null
  section_name: string | null
}

export interface FixedTimetableSlot {
  id: number
  academic_year_id: number
  section_id: number
  subject_id: number
  teacher_id: number
  day_id: number
  period_id: number
  room_id: number | null
  status: "fixed" | "preferred"
  school_id: number
  created_at: string
  updated_at: string
  section_name: string | null
  class_name: string | null
  subject_name: string | null
  teacher_name: string | null
  day_name: string | null
  period_name: string | null
  room_name: string | null
}

export interface TeacherSubjectAssignment {
  id: number
  school_id: number
  teacher_id: number
  subject_id: number
  class_id: number | null
  section_id: number | null
  periods_per_week: number | null
  preferred_room_id: number | null
  required_room_type: string | null
  teacher_name: string | null
  subject_name: string | null
  class_name: string | null
  section_name: string | null
  preferred_room_name: string | null
  created_at: string
  updated_at: string
}

export interface RoomAvailability {
  id: number
  room_id: number
  day_id: number
  period_id: number
  is_available: boolean
  school_id: number
  room_name: string | null
  day_name: string | null
  period_name: string | null
}

export interface SectionAvailability {
  id: number
  section_id: number
  day_id: number
  period_id: number
  is_available: boolean
  school_id: number
  section_name: string | null
  day_name: string | null
  period_name: string | null
}

export interface TimetableIssue {
  severity: string
  code: string
  message: string
  entry_id: number | null
  day_name: string | null
  period_name: string | null
  section_name: string | null
  teacher_name: string | null
  subject_name: string | null
  room_name: string | null
}

export interface TimetableValidateResult {
  version_id: number | null
  checked: number
  conflicts: TimetableIssue[]
  warnings: TimetableIssue[]
  is_valid: boolean
}

export interface FreeRoom {
  room_id: number
  room_name: string
  room_type: string
  capacity: number | null
}

export interface FreeTeacher {
  teacher_id: number
  teacher_name: string
  available: boolean
}

export interface TimetableGenerateResult {
  section_id: number | null
  requested: number
  placed: number
  skipped: number
  unplaced_subjects: string[]
  existing_deleted: number
  version_id: number | null
}

export interface TeacherAvailability {
  id: number
  teacher_id: number
  day_id: number
  period_id: number
  is_available: boolean
  school_id: number
  teacher_name: string | null
  day_name: string | null
  period_name: string | null
}

export interface TimetableConstraint {
  id: number
  constraint_type: string
  target_type: string
  target_id: number | null
  value: string
  priority: string
  is_active: boolean
  school_id: number
}

export interface TimetableVersion {
  id: number
  version_number: number
  status: string
  label: string | null
  notes: string | null
  published_at: string | null
  academic_year_id: number
  school_id: number
  created_at: string
  entry_count: number
}

export interface AttendanceReportRow {
  date: string
  present: number
  absent: number
  late: number
  leave: number
  total: number
}

export interface StudentAttendanceReportItem {
  student_id: number
  student_name: string
  total_days: number
  present: number
  absent: number
  percentage: number
}

export interface AttendanceReport {
  section_id: number | null
  class_id: number | null
  from_date: string
  to_date: string
  summary: AttendanceReportRow
  daily_breakdown: AttendanceReportRow[]
  student_breakdown: StudentAttendanceReportItem[]
}

export interface FeeReportRow {
  label: string
  total_invoices: number
  total_amount: number
  collected: number
  outstanding: number
}

export interface FeeReport {
  from_date: string
  to_date: string
  summary: FeeReportRow
  breakdown: FeeReportRow[]
}

export interface StudentReport {
  total_active: number
  total_inactive: number
  by_class: { class: string; count: number }[]
  by_gender: { gender: string; count: number }[]
  new_admissions: number
}

export interface ExamReportRow {
  subject_name: string
  total_students: number
  average_marks: number
  pass_count: number
  fail_count: number
  pass_percentage: number
  highest_marks: number
  lowest_marks: number
}

export interface ExamReport {
  exam_name: string
  class_name: string
  total_students: number
  subject_breakdown: ExamReportRow[]
}

export interface TeacherReport {
  total_active: number
  total_inactive: number
  by_status: { status: string; count: number }[]
  subject_distribution: { subject: string; teacher_count: number }[]
}

export interface HomeworkAttachment {
  id: number
  homework_id: number
  file_name: string
  file_path: string
  file_type: string | null
  created_at: string
}

export interface HomeworkSubmission {
  id: number
  homework_id: number
  student_id: number
  submitted_at: string
  attachment: string | null
  remarks: string | null
  marks: number | null
  status: string
  created_at: string
  updated_at: string
  student_name?: string | null
}

export interface Homework {
  id: number
  academic_year_id: number
  school_id: number
  teacher_id: number
  class_id: number
  section_id: number
  subject_id: number
  title: string
  description: string | null
  assigned_date: string
  due_date: string
  status: string
  /** Set when a ticked lesson plan published this homework. */
  lesson_plan_id: number | null
  academic_year_name: string | null
  class_name: string | null
  section_name: string | null
  subject_name: string | null
  teacher_name: string | null
  attachments: HomeworkAttachment[]
  submission_count: number
  my_status: string | null
  my_submission: HomeworkSubmission | null
  created_at: string
  updated_at: string
}

export interface HomeworkAssignment {
  class_id: number
  section_id: number
  subject_id: number
  class_name: string | null
  section_name: string | null
  subject_name: string | null
}

export interface ChildHomework {
  student_id: number
  student_name: string
  student_no: string | null
  class_name: string | null
  section_name: string | null
  items: Homework[]
}

export interface HomeworkStats {
  total: number
  today: number
  pending_review: number
  late_submissions: number
  completed: number
}

export interface AppNotification {
  id: number
  user_id: number
  title: string
  message: string | null
  homework_id: number | null
  is_read: boolean
  created_at: string
}

export interface NotificationList {
  unread_count: number
  items: AppNotification[]
}

/** A school-wide notice posted by the school admin; read-only for everyone else. */
export interface Notice {
  id: number
  school_id: number
  title: string
  message: string | null
  attachment: string | null
  attachment_name: string | null
  attachment_type: string | null
  created_by: number | null
  created_by_name: string | null
  created_at: string
  updated_at: string
}

export interface FamilyRef {
  id: number
  family_code: string
  family_name: string
  primary_contact: string | null
}

export interface Guardian {
  id: number
  first_name: string
  last_name: string
  phone: string | null
  email: string | null
  cnic: string | null
  guardian_relationship: string | null
  is_primary: boolean
}

export interface FamilyStudent {
  id: number
  student_id: string
  first_name: string
  last_name: string
  roll_number: number | null
  class_name: string | null
  section_name: string | null
  enrollment_status: string
}

export interface Family {
  id: number
  family_code: string
  family_name: string
  primary_contact: string | null
  address: string | null
  school_id: number
  children_count: number
  guardians: Guardian[]
  students: FamilyStudent[]
  created_at: string
  updated_at: string
}

export interface FamilyAccountChild {
  student_id: number
  student_name: string
  student_no: string
  class_name: string | null
  section_name: string | null
  sibling_position: number
  total_invoiced: number
  total_paid: number
  outstanding: number
}

export interface FamilyAccount {
  family_id: number
  family_code: string
  family_name: string
  primary_contact: string | null
  address: string | null
  children_count: number
  total_outstanding: number
  total_invoiced: number
  total_paid: number
  children: FamilyAccountChild[]
}

export interface WalletTransaction {
  id: number
  amount: number
  transaction_type: string
  method: string | null
  notes: string | null
  created_at: string
}

export interface FamilyWallet {
  family_id: number
  balance: number
  transactions: WalletTransaction[]
}

export interface FamilyPaymentAllocation {
  invoice_id: number
  amount: number
}

export interface FamilyPaymentResult {
  amount_received: number
  amount_allocated: number
  wallet_credit: number
  payments: { payment_id: number; invoice_id: number; amount: number; payment_date: string }[]
}

export interface ConcessionPolicy {
  id: number
  name: string
  concession_type: string
  value: number
  min_child_position: number
  applies_to_fee_head_id: number | null
  academic_year_id: number | null
  is_active: boolean
  school_id: number
  fee_head_name: string | null
  academic_year_name: string | null
  created_at: string
  updated_at: string
}

export interface FamilyFeeProfile {
  id: number
  family_id: number
  family_name: string | null
  family_code: string | null
  academic_year_id: number
  academic_year_name: string | null
  sibling_discount_enabled: boolean
  effective_from: string | null
  effective_to: string | null
  school_id: number
  created_at: string
  updated_at: string
}

export interface EmployeeSalaryPolicy {
  id: number
  school_id: number
  allowed_leaves: number
  lates_per_leave: number
  working_days_per_month: number
  annual_increment_enabled: boolean
  annual_increment_percentage: number
  increment_effective_month: number
  increment_effective_day: number
  allowances: AllowanceDeductionItem[]
  deductions: AllowanceDeductionItem[]
  is_active: boolean
  created_at: string
  updated_at: string
}

export interface AllowanceDeductionItem {
  name: string
  type: "fixed" | "percentage"
  amount?: number
  percentage?: number
}

export interface EmployeeLeave {
  id: number
  teacher_id: number
  from_date: string
  to_date: string
  reason: string
  status: string
  applied_by: number | null
  reviewed_by: number | null
  reviewed_at: string | null
  review_remarks: string | null
  school_id: number
  teacher_name: string | null
  created_at: string
  updated_at: string
}

export interface SalaryAllowanceDeduction {
  name: string
  amount: number
}

export interface EmployeeSalary {
  id: number
  teacher_id: number
  month: number
  year: number
  base_salary: number
  allowances: SalaryAllowanceDeduction[]
  total_allowances: number
  gross_salary: number
  deductions: SalaryAllowanceDeduction[]
  total_deductions: number
  total_working_days: number
  present_days: number
  absent_days: number
  late_days: number
  leaves_taken: number
  leaves_allowed: number
  attendance_deducted_days: number
  attendance_deduction: number
  increment_applied: number
  net_salary: number
  is_finalized: boolean
  school_id: number
  teacher_name: string | null
  created_at: string
  updated_at: string
}

export interface ExpenseCategory {
  id: number
  school_id: number
  name: string
  color: string | null
  is_active: boolean
  is_default: boolean
  expense_count: number
  created_at: string
  updated_at: string
}

export interface Expense {
  id: number
  school_id: number
  expense_category_id: number
  expense_date: string
  description: string
  amount: number
  payment_method: string
  vendor_name: string | null
  reference: string | null
  notes: string | null
  status: "active" | "reversed"
  reversed_at: string | null
  reversed_by: number | null
  reversal_reason: string | null
  created_by: number | null
  created_at: string
  updated_at: string
  category_name: string | null
  category_color: string | null
  creator_name: string | null
  /** Accountant Portal: approval workflow + supporting receipt. */
  attachment: string | null
  approval_status: "none" | "pending" | "approved" | "rejected"
  submitted_by: number | null
  approved_by: number | null
  approved_by_name: string | null
  approved_at: string | null
  approval_note: string | null
}

export interface FinancePeriodInfo {
  period: string
  from_date: string
  to_date: string
  label: string
}

export interface FinanceIncomeMethodRow {
  payment_method: string
  amount: number
  count: number
}

export interface FinanceIncome {
  fee_collected: number
  payment_count: number
  by_method: FinanceIncomeMethodRow[]
  outstanding_fees: number
  fees_invoiced: number
  /** Cash store sales recorded automatically from the Inventory module */
  store_sales: number
  store_sale_count: number
  /** Penalty fines collected (auto-stamped when marked paid) */
  penalty_income: number
  penalty_count: number
  /** fee_collected + store_sales + penalty_income — what the overview shows */
  total_income: number
}

export interface FinanceExpenseRow {
  expense_category_id: number | null
  category: string
  color: string | null
  amount: number
  count: number
  kind: "expense" | "payroll"
}

export interface FinanceExpenses {
  operational: number
  payroll: number
  total: number
  by_category: FinanceExpenseRow[]
}

export interface FinanceSummary {
  period: FinancePeriodInfo
  income: FinanceIncome
  expenses: FinanceExpenses
  net: number
  payment_method: string | null
}

export interface FinanceTrendRow {
  month: string
  label: string
  income: number
  expense: number
  net: number
}

export interface FinanceTrend {
  from_date: string
  to_date: string
  rows: FinanceTrendRow[]
  total_income: number
  total_expense: number
  total_net: number
}

export interface FinanceBreakdownRow {
  key: string
  label: string
  amount: number
  count: number
}

// --------------------------------------------------------------------------- //
// AI attendance & student risk prediction
// --------------------------------------------------------------------------- //

export interface RiskEvidence {
  type: string
  label: string
  value: number | null
  occurred_on: string | null
  detail: string | null
}

export interface RiskFactor {
  code: string
  label: string
  detail: string
  score: number
  evidence: RiskEvidence[]
}

export interface GradePoint {
  exam: string
  exam_date: string | null
  percentage: number
  grade: string | null
  pass_status: string | null
}

export interface RiskAlert {
  id: number
  student_id: number
  student_no: string | null
  student_name: string
  class_name: string | null
  section_name: string | null
  section_id: number | null
  risk_level: "medium" | "high"
  risk_score: number
  factors: RiskFactor[]
  ai_summary: string | null
  window_from: string | null
  window_to: string | null
  last_scan_at: string | null
  status: "open" | "acknowledged" | "resolved" | "dismissed"
  review_note: string | null
  reviewed_by: number | null
  reviewed_at: string | null
  notified_at: string | null
  parents_notified_at: string | null
}

export interface RiskAlertDetail extends RiskAlert {
  grade_history: GradePoint[]
  attendance_percentage: number | null
  disclaimer: string
}

export interface RiskScanResponse {
  scanned: number
  flagged: number
  created: number
  updated: number
  escalated: number
  notified: number
  ai_summaries: number
  ai_used: boolean
  window_from: string | null
  window_to: string | null
  alerts: RiskAlert[]
}

export interface RiskSummary {
  high: number
  medium: number
  open: number
  acknowledged: number
  resolved: number
  dismissed: number
  total: number
  last_scan_at: string | null
}

// --------------------------------------------------------------------------- //
// Student promotion / academic-year closing
// --------------------------------------------------------------------------- //

export type PromotionDecision = "promoted" | "repeated" | "graduated" | "withdrawn"
export type PromotionSuggestion = "promoted" | "repeated" | "graduated" | "review"

export interface PromotionSectionOption {
  id: number
  name: string
  capacity: number | null
  occupied: number
  is_full: boolean
}

export interface PromotionClassOption {
  id: number
  name: string
  code: string
  sections: PromotionSectionOption[]
}

export interface PromotionMappingRow {
  from_class_id: number
  from_class_name: string
  from_class_code: string
  student_count: number
  sections: PromotionSectionOption[]
  to_class_id: number | null
  suggested_to_class_id: number | null
  to_class_name: string | null
  is_graduating: boolean
}

export interface PromotionMappingResponse {
  from_academic_year: AcademicYear
  to_academic_year: AcademicYear
  rows: PromotionMappingRow[]
  destination_classes: PromotionClassOption[]
}

export interface PromotionCandidate {
  student_id: number
  student_no: string | null
  student_name: string
  roll_number: number | null
  from_section_id: number | null
  from_section_name: string | null
  final_result_id: number | null
  average_percentage: number | null
  pass_status: string | null
  pass_threshold: number | null
  grade: string | null
  position: number | null
  subject_fails: string[]
  missing_subjects: string[]
  suggestion: PromotionSuggestion
  decision: PromotionDecision | null
  reason: string
  is_overridden: boolean
  to_class_id: number | null
  to_class_name: string | null
  next_class_id: number | null
  to_section_id: number | null
  to_section_name: string | null
  already_processed: boolean
  existing_decision: string | null
}

export interface PromotionPreviewResponse {
  from_academic_year: AcademicYear
  to_academic_year: AcademicYear
  rows: PromotionCandidate[]
  destination_classes: PromotionClassOption[]
  summary: Record<string, number>
}

export interface PromotionItem {
  student_id: number
  decision: PromotionDecision
  to_class_id?: number | null
  to_section_id?: number | null
  remarks?: string | null
}

export interface PromotionConfirmResponse {
  processed: number
  promoted: number
  repeated: number
  graduated: number
  withdrawn: number
  from_academic_year_id: number
  to_academic_year_id: number
  current_academic_year_set: boolean
}

export interface SetupNextYearResponse {
  academic_year: AcademicYear
  classes_created: number
  sections_created: number
  mappings: { from_class_id: number; to_class_id: number | null }[]
}

export interface PromotionHistoryRow {
  id: number
  student_id: number
  student_no: string | null
  student_name: string
  from_academic_year: string | null
  to_academic_year: string | null
  from_class: string | null
  from_section: string | null
  to_class: string | null
  to_section: string | null
  decision: string
  decision_label: string
  suggested_decision: string | null
  is_overridden: boolean
  remarks: string | null
  average_percentage: number | null
  pass_status: string | null
  promoted_by: string | null
  processed_at: string | null
}

export interface EnrollmentHistoryRow {
  id: number
  academic_year_id: number
  academic_year: string | null
  class_id: number | null
  class_name: string | null
  section_id: number | null
  section_name: string | null
  roll_number: number | null
  status: string
}

export interface StudentHistory {
  student_id: number
  student_no: string | null
  student_name: string
  enrollments: EnrollmentHistoryRow[]
  promotions: PromotionHistoryRow[]
}

// --------------------------------------------------------------------------- //
// Inventory (stock items + cash/credit sales; credit posts to the fee khata)
// --------------------------------------------------------------------------- //
export type InventoryCategory = "uniform" | "book" | "notebook" | "stationery" | "other"

export interface InventoryItem {
  id: number
  school_id: number
  name: string
  category: InventoryCategory
  unit: string
  cost_price: number
  sale_price: number
  stock_qty: number
  low_stock_threshold: number
  is_active: boolean
  notes: string | null
  low_stock?: boolean
  created_at: string
  updated_at: string
}

export interface InventorySaleLine {
  item_id: number | null
  item_name: string
  unit: string
  unit_price: number
  quantity: number
  line_total: number
}

export interface InventorySale {
  id: number
  school_id: number
  sale_number: string
  sale_date: string
  payment_type: "cash" | "credit"
  /** How a cash sale was paid: cash/bank/card/mobile/other (income filter) */
  payment_method: string
  total_amount: number
  paid_amount: number
  notes: string | null
  student_id: number | null
  invoice_id: number | null
  created_by: number | null
  items: InventorySaleLine[]
  created_at: string
  student_name?: string | null
  invoice_number?: string | null
  invoice_status?: string | null
  invoice_balance?: number | null
}

export interface InventorySummary {
  total_items: number
  active_items: number
  low_stock_count: number
  stock_value: number
  sales_this_month: number
  cash_this_month: number
  credit_this_month: number
  credit_outstanding: number
}


// --- Teacher portal ---

export interface TeacherSectionSubject {
  subject_id: number
  subject_name: string
  periods_per_week: number | null
}

export interface TeacherSectionClass {
  class_id: number
  class_name: string
  section_id: number
  section_name: string
  student_count: number
  subjects: TeacherSectionSubject[]
}

export interface MyClasses {
  teacher_id: number
  employee_id: string
  full_name: string
  total_sections: number
  total_students: number
  sections: TeacherSectionClass[]
}

export interface TeacherPeriod {
  period_name: string
  start_time: string
  end_time: string
  subject: string
  class_name: string
  section_name: string
  room: string
}

export interface UpcomingExam {
  id: number
  name: string
  exam_type: string
  start_date: string | null
  end_date: string | null
  is_published: boolean
}

export interface TeacherNoticeItem {
  id: number
  title: string
  created_at: string
}

export interface TeacherDashboard {
  full_name: string
  employee_id: string
  assigned_sections: number
  today_classes: number
  attendance_pending: number
  total_students: number
  homework_pending: number
  upcoming_exams: UpcomingExam[]
  upcoming_exams_count: number
  notices: TeacherNoticeItem[]
  notices_count: number
  today_timetable: TeacherPeriod[]
}

export interface LessonPlan {
  id: number
  school_id: number
  academic_year_id: number
  teacher_id: number
  class_id: number
  section_id: number | null
  subject_id: number
  chapter: string
  topic: string | null
  learning_objectives: string | null
  planned_date: string
  status: string
  completed_date: string | null
  notes: string | null
  lesson_no: number | null
  planned_homework: string | null
  homework_id: number | null
  homework_published: boolean
  teacher_name: string | null
  class_name: string | null
  section_name: string | null
  subject_name: string | null
  created_at: string
  updated_at: string
}

export interface SyllabusProgress {
  subject_id: number
  subject_name: string
  class_id: number
  class_name: string
  section_id: number | null
  section_name: string | null
  planned: number
  completed: number
  percentage: number
}

export interface ClassAnnouncement {
  id: number
  school_id: number
  class_id: number
  section_id: number
  subject_id: number | null
  teacher_id: number | null
  created_by: number | null
  title: string
  message: string
  audience: string
  class_name: string | null
  section_name: string | null
  subject_name: string | null
  teacher_name: string | null
  created_at: string
  updated_at: string
}

export interface StudentPerformance {
  id: number
  student_no: string
  first_name: string
  last_name: string
  roll_number: number | null
  photo: string | null
  class_id: number | null
  class_name: string | null
  section_id: number | null
  section_name: string | null
  attendance_total: number
  attendance_absent: number
  attendance_percentage: number | null
  average_percentage: number | null
  results_count: number
  homework_assigned: number
  homework_submitted: number
  penalties: number
  open_risk_alerts: number
}

// ---------------------------------------------------------------------------
// Accountant Portal
// ---------------------------------------------------------------------------

export interface AccountantDashboard {
  today_fee_collection: number
  monthly_fee_collection: number
  outstanding_fees: number
  today_expenses: number
  monthly_expenses: number
  salary_payable: number
  cash_in_hand: number
  bank_balance: number
  net_income: number
  pending_approvals: number
  period: {
    period: string
    label: string
    from_date: string
    to_date: string
    income: number
    expenses: number
    net: number
  }
  income_breakdown: { label: string; amount: number }[]
  expense_breakdown: { label: string; amount: number; kind?: string }[]
  quick_actions: { key: string; label: string; href: string; perm: string }[]
  recent_transactions: AccountantTransaction[]
}

/** The board behind `/principal/dashboard`: school-wide, read-only. */
export interface PrincipalDashboard {
  kpis: {
    students_active: number
    teachers_total: number
    classes_total: number
    subjects_total: number
    attendance_pct: number
    attendance_marked: number
    exams_total: number
    exams_published: number
    exams_awaiting_approval: number
    final_results: number
    staff_leaves_pending: number
    student_leaves_pending: number
    income_month: number
    expenses_month: number
    net_month: number
    outstanding_fees: number
    approvals_pending: number
    payroll_pending: number
  }
  attendance_today: {
    present: number
    absent: number
    late: number
    leave: number
    excused: number
    total: number
  }
  academics: {
    sections_total: number
    sections_marked_today: number
    lesson_plans_total: number
    lesson_plans_completed: number
    homework_total: number
    homework_active: number
    risk_alerts_open: number
  }
  queues: { key: string; label: string; count: number; href: string; perm: string }[]
  quick_actions: { key: string; label: string; href: string; perm: string }[]
  period: { period: string; label: string; from_date: string; to_date: string }
}

export interface IncomeCategory {
  id: number
  school_id: number
  name: string
  description: string | null
  is_default: boolean
  is_active: boolean
  transaction_count: number
  total_amount: number
  created_at: string
}

export interface IncomeTransaction {
  id: number
  school_id: number
  income_category_id: number
  income_date: string
  description: string
  amount: number
  payment_method: string
  reference: string | null
  category_name: string | null
  attachment: string | null
  received_by: number | null
  received_by_name: string | null
  financial_transaction_id: number | null
  created_at: string
}

export interface FinancialAccount {
  id: number
  school_id: number
  name: string
  account_type: string
  account_number: string | null
  bank_name: string | null
  opening_balance: number
  balance: number
  is_default: boolean
  is_active: boolean
  created_at: string
}

export interface FinancialBalances {
  cash_in_hand: number
  bank_balance: number
  total: number
  accounts: FinancialAccount[]
}

export interface AccountantTransaction {
  id: number
  school_id: number
  account_id: number
  account_name: string | null
  txn_date: string
  direction: "debit" | "credit"
  amount: number
  category: string | null
  description: string | null
  payment_method: string | null
  reference: string | null
  source_type: string | null
  source_id: number | null
  entry_group: string | null
  status: string
  reversal_reason: string | null
  reversed_at: string | null
  entered_by: number | null
  entered_by_name: string | null
  created_at: string
}

export interface CashBookRow {
  id: number
  account_id: number
  account_name: string | null
  txn_date: string
  direction: "debit" | "credit"
  amount: number
  category: string | null
  description: string | null
  payment_method: string | null
  reference: string | null
  source_type: string | null
  source_id: number | null
  entry_group: string | null
}

export interface CashBook {
  account: { id: number; name: string }
  accounts?: { id: number; name: string }[]
  from_date: string
  to_date: string
  opening_balance: number
  receipts: number
  payments: number
  closing_balance: number
  rows: CashBookRow[]
}

export interface FinancialTransfer {
  id: number
  school_id: number
  from_account_id: number
  to_account_id: number
  from_account_name?: string | null
  to_account_name?: string | null
  amount: number
  transfer_date: string
  method: string
  reference: string | null
  notes: string | null
  created_by: number | null
  created_at: string
}

export interface AuditLogRow {
  id: number
  action: string
  subject_type: string | null
  subject_id: number | null
  detail: string | null
  actor_id: number | null
  actor_name: string | null
  created_at: string
}

export interface FinancialDocument {
  id: number
  kind: "expense" | "income" | string
  title: string
  amount: number
  doc_date: string
  file_name: string
  url: string
  category: string | null
  created_by: string | null
}

export interface FinanceSettings {
  expense_approval_threshold: number
  concession_approval_threshold: number
  payroll_requires_approval: boolean
}

export interface FinancialApproval {
  id: number
  school_id: number
  subject_type: string
  subject_id: number | null
  title: string
  requested_amount: number
  threshold: number | null
  requested_by: number | null
  requested_by_name: string | null
  status: "pending" | "approved" | "rejected"
  decided_by: number | null
  decided_by_name: string | null
  decided_at: string | null
  note: string | null
  created_at: string
}

export interface PayrollRun {
  id: number
  school_id: number
  month: number
  year: number
  status: "draft" | "submitted" | "approved" | "paid"
  total_gross: number
  total_deductions: number
  total_net: number
  total_paid: number
  notes: string | null
  prepared_by: number | null
  prepared_by_name: string | null
  approved_by: number | null
  approved_by_name: string | null
  approved_at: string | null
  employee_count: number
  created_at: string
  updated_at: string
}

export interface PayrollSheetRow {
  salary_id: number
  teacher_id: number
  teacher_name: string | null
  designation?: string | null
  base_salary: number
  gross_salary: number
  total_allowances: number
  total_deductions: number
  attendance_deduction: number
  net_salary: number
  is_finalized: boolean
  paid_amount?: number
}

export interface PayrollRunDetail extends PayrollRun {
  rows: PayrollSheetRow[]
  payments: SalaryPaymentRow[]
}

export interface SalaryPaymentRow {
  id: number
  school_id: number
  payroll_run_id: number | null
  salary_id: number | null
  teacher_id: number | null
  teacher_name: string | null
  payment_date: string
  amount: number
  payment_method: string
  reference: string | null
  remarks: string | null
  status: string
  paid_by: number | null
  paid_by_name: string | null
  financial_transaction_id: number | null
  reversed_at: string | null
  reversal_reason: string | null
  created_at: string
}

export interface EmployeeSalaryRow {
  id: number
  teacher_id: number
  teacher_name: string | null
  month: number
  year: number
  base_salary: number
  gross_salary: number
  total_allowances: number
  total_deductions: number
  attendance_deduction: number
  net_salary: number
  present_days: number
  absent_days: number
  total_working_days: number
  is_finalized: boolean
}

// One open (pending / partially_paid) invoice. `period` is the billing label:
// "2026-09" for monthly heads, "year"/"once" for annual and one-off heads.
export interface DefaulterOpenInvoice {
  invoice_id: number
  invoice_number: string
  period: string | null
  due_date: string
  amount: number
  paid_amount: number
  balance: number
  status: string
  fine_amount: number
}

export interface DefaulterItem {
  student_id: number
  student_name: string
  admission_no: string | null
  class_id: number | null
  class_name: string | null
  section_id: number | null
  section_name: string | null
  outstanding: number
  current_balance: number
  previous_balance: number
  open_invoices: DefaulterOpenInvoice[]
  unpaid_months: number
  earliest_due: string | null
  last_payment_date: string | null
  last_payment_amount: number | null
  last_payment_method: string | null
  previous_payments: number
  late_payment_count: number
  is_repeated_late_payer: boolean
  last_followup_date: string | null
  last_followup_note: string | null
  commitment_amount: number | null
  commitment_date: string | null
}

export interface DefaulterList {
  count: number
  total_outstanding: number
  policy_note: string
  items: DefaulterItem[]
}

export interface DefaulterSummary {
  total_outstanding: number
  current_balance: number
  previous_balance: number
  students_with_dues: number
  repeated_late_payers: number
  policy_note: string
  by_class: { class_id: number | null; class_name: string; students: number; invoices: number; outstanding: number }[]
  by_month: { period: string; students: number; invoices: number; outstanding: number }[]
}

export interface FeeFollowup {
  id: number
  school_id: number
  student_id: number
  student_name?: string | null
  admission_no?: string | null
  followup_date: string
  contact_mode: string
  contact_name: string | null
  note: string | null
  commitment_amount: number | null
  commitment_date: string | null
  status: string
  created_by: number | null
  created_by_name: string | null
  created_at: string
}

export interface FinancialReportColumn {
  key: string
  label: string
  numeric?: boolean
}

export interface FinancialReportData {
  report: string
  title: string
  school: string
  subtitle: string
  from_date: string
  to_date: string
  columns: FinancialReportColumn[]
  rows: Record<string, string | number | null>[]
  summary: Record<string, string | number>
}

// ---------------------------------------------------------------- registrar

/** One of the dashboard's eight KPI cards (or the lists under them). */
export interface RegistrarDashboard {
  total_students: number
  new_admissions_this_month: number
  pending_inquiries: number
  applications_pending: number
  documents_pending: number
  awaiting_allocation: number
  withdrawn_students: number
  recent_students: {
    id: number
    student_id: string
    admission_number: string | null
    name: string
    class_name: string | null
    section_name: string | null
    admission_date: string | null
  }[]
  pending_applications: {
    id: number
    name: string
    status: string
    admission_number: string | null
    admission_date: string | null
    updated_at: string | null
  }[]
  recent_inquiries: {
    id: number
    student_name: string
    guardian_name: string | null
    contact_number: string | null
    status: string
    source: string | null
    inquiry_date: string | null
  }[]
  /** School-level switches the Registrar can read but not change. */
  config: { admission_requires_approval: boolean }
}

export interface AdmissionInquiry {
  id: number
  school_id: number
  student_name: string
  guardian_name: string | null
  contact_number: string | null
  interested_class_id: number | null
  interested_class_name: string | null
  previous_school: string | null
  inquiry_date: string
  source: string | null
  remarks: string | null
  status: string
  admission_id: number | null
  created_at: string
  updated_at: string
}

export interface AdmissionDocument {
  id: number
  student_id: number | null
  admission_id: number | null
  document_type: string
  document_url: string
  file_name: string | null
  status: string
  verified_by: number | null
  verified_at: string | null
  created_at: string
  updated_at: string
  student_name?: string | null
  school_id?: number
}

export interface AdmissionApplication {
  id: number
  school_id: number
  academic_year_id: number | null
  first_name: string
  last_name: string
  full_name?: string
  date_of_birth: string | null
  gender: string | null
  cnic: string | null
  blood_group: string | null
  religion: string | null
  photo: string | null
  previous_school: string | null
  previous_class: string | null
  previous_record: string | null
  previous_result: string | null
  class_teacher: string | null
  father_name: string | null
  father_phone: string | null
  mother_name: string | null
  mother_phone: string | null
  guardian_name: string | null
  guardian_relationship: string | null
  guardian_phone: string | null
  email: string | null
  address: string | null
  emergency_contact: string | null
  primary_contact_person: string | null
  authorized_pickup: string | null
  student_category: string | null
  class_id: number | null
  section_id: number | null
  admission_date: string | null
  status: string
  admission_number: string | null
  student_id: number | null
  family_id: number | null
  review_notes: string | null
  rejection_reason: string | null
  submitted_at: string | null
  approved_at: string | null
  enrolled_at: string | null
  created_at: string
  updated_at: string
  documents: AdmissionDocument[]
}

export interface SectionSeat {
  id: number
  name: string
  class_id: number
  capacity: number | null
  occupied: number
  free: number
  is_full: boolean
  class_name?: string
}

export interface AllocationOverview {
  academic_year: { id: number; name: string } | null
  classes: {
    id: number
    name: string
    code: string
    sections: {
      id: number
      name: string
      capacity: number | null
      occupied: number
      free: number
      is_full: boolean
    }[]
  }[]
  awaiting: {
    id: number
    student_id: string
    admission_number: string | null
    name: string
    class_name: string | null
    admission_date: string | null
  }[]
}

export interface StudentTransferRow {
  id: number
  school_id: number
  student_id: number
  transfer_type: string
  academic_year_id: number | null
  from_class_id: number | null
  from_section_id: number | null
  to_class_id: number | null
  to_section_id: number | null
  to_school_name: string | null
  effective_date: string | null
  reason: string | null
  status: string
  requested_by: number | null
  decided_by: number | null
  decided_at: string | null
  decision_note: string | null
  created_at: string
  updated_at: string
  student_name: string | null
  student_number: string | null
  from_class_name: string | null
  from_section_name: string | null
  to_class_name: string | null
  to_section_name: string | null
}

export interface StudentWithdrawalRow {
  id: number
  school_id: number
  student_id: number
  leaving_date: string | null
  reason: string | null
  last_class_id: number | null
  transfer_to_school: string | null
  dues_status: string
  dues_note: string | null
  property_returned: boolean
  property_note: string | null
  status: string
  requested_by: number | null
  decided_by: number | null
  decided_at: string | null
  decision_note: string | null
  created_at: string
  updated_at: string
  student_name: string | null
  student_number: string | null
  last_class_name: string | null
  outstanding_dues: number
  certificates: StudentCertificateRow[]
}

export interface StudentCertificateRow {
  id: number
  school_id: number
  withdrawal_id: number | null
  student_id: number | null
  certificate_type: string
  certificate_number: string
  issued_date: string | null
  content: Record<string, unknown>
  created_at: string
  updated_at: string
  student_name?: string | null
}

export interface StudentChangeRow {
  id: number
  student_id: number
  changed_by: number | null
  changed_by_name: string | null
  section: string
  changes: Record<string, { from?: unknown; to?: unknown }>
  note: string | null
  created_at: string
}

export interface RegistrarParent {
  id: number
  first_name: string
  last_name: string
  phone: string
  email: string | null
  address: string | null
  occupation: string | null
  cnic: string | null
  guardian_relationship: string | null
  is_primary: boolean
  family_id: number | null
  family_name: string | null
  students: {
    id: number
    student_id: string
    admission_number: string | null
    name: string
    class_name: string | null
    section_name: string | null
    enrollment_status: string
  }[]
  /** Parent-portal login state; `username` only appears when activated. */
  portal: { active: boolean; username?: string | null } | null
  created_at?: string
}

export interface PromotionRequestRow {
  id: number
  school_id: number
  from_academic_year_id: number | null
  to_academic_year_id: number | null
  payload: Record<string, unknown>
  note: string | null
  status: string
  requested_by: number | null
  decided_by: number | null
  decided_at: string | null
  decision_note: string | null
  result: Record<string, number> | null
  created_at: string
  updated_at: string
  requested_by_name: string | null
}

export interface RegistrarReportData {
  report: string
  title: string
  school: string
  subtitle: string
  columns: { key: string; label: string; numeric?: boolean }[]
  rows: Record<string, string | number | null>[]
  summary: Record<string, string | number>
}

// ---------------------------------------------------------------------------
// Examination Controller Portal
// ---------------------------------------------------------------------------

/** One subject's slot in an exam's date sheet. */
export interface ExamSchedule {
  id: number
  school_id: number
  exam_id: number
  subject_id: number
  exam_date: string
  start_time: string | null
  end_time: string | null
  venue: string | null
  notes: string | null
  status: "draft" | "published"
  subject_name: string | null
  exam_name: string | null
  class_name: string | null
  created_at: string
  updated_at: string
}

export interface ExamScheduleItemInput {
  subject_id: number
  exam_date: string
  start_time?: string | null
  end_time?: string | null
  venue?: string | null
  notes?: string | null
}

/** A whole date sheet saved in one call (upsert per subject). */
export interface ExamSchedulePayload {
  exam_id: number
  items: ExamScheduleItemInput[]
}

// ---------------------------------------------------------------------------
// Examination preparation: scheduling rules, generation, roll numbers, slips
// ---------------------------------------------------------------------------

/** One daily sitting of the exam (a session has a start and an end). */
export interface ExamSessionSlot {
  label: string
  start: string
  end: string
}

/**
 * The controller's scheduling policy for one exam. The generator obeys these
 * exactly - nothing is inferred, so what is stored here is what is enforced.
 */
export interface ExamDateSheetRules {
  id?: number | null
  exam_id: number
  school_id: number
  /** 0 = Monday .. 6 = Sunday. */
  exam_days: number[]
  sessions: ExamSessionSlot[]
  papers_per_day: number
  gap_days: number
  hard_subject_ids: number[]
  hard_gap_days: number
  blackout_dates: string[]
  skip_holidays: boolean
  venue: string | null
  created_at?: string | null
  updated_at?: string | null
}

/** One placement the generator proposes. */
export interface ScheduledPaper {
  subject_id: number
  subject_name: string | null
  exam_date: string
  day_name: string
  start_time: string | null
  end_time: string | null
  venue: string | null
  notes: string | null
}

export interface DateSheetGenerateResult {
  exam_id: number
  entries: ScheduledPaper[]
  warnings: string[]
  window_days: number
  exam_days_used: number
}

/** A problem in a saved date sheet: `error` blocks publish, `warning` advises. */
export interface ScheduleConflict {
  severity: "error" | "warning"
  subject_id: number | null
  message: string
}

/** A student's roll number in one examination, with its identity snapshot. */
export interface ExamRollNumber {
  id: number
  exam_id: number
  student_id: number
  roll_number: string
  student_name: string
  father_name: string | null
  admission_number: string | null
  student_no: string | null
  class_id: number | null
  section_id: number | null
  class_name: string | null
  section_name: string | null
  assigned_at: string | null
}

export interface RollAssignSettings {
  prefix_mode: "class_code" | "custom" | "none"
  prefix: string
  class_prefix_len: number
  start: number
  padding: number
  preserve: boolean
  student_ids: number[]
}

export interface RollAssignResult {
  exam_id: number
  assigned: number
  preserved: number
  skipped: number
  entries: ExamRollNumber[]
}

/** A named closure the date-sheet generator must not schedule into. */
export interface SchoolHoliday {
  id: number
  school_id: number
  holiday_date: string
  name: string
  reason: string | null
}

export interface ExaminerExamBrief {
  id: number
  name: string
  exam_type: string
  start_date: string
  end_date: string
  class_name: string | null
  is_published: boolean
  results: number
  approved_at: string | null
}

export interface ExaminerSheetBrief {
  id: number
  exam_id: number
  exam_name: string | null
  subject_name: string | null
  section_name: string | null
  teacher_name?: string | null
  status: string
  correction_reason?: string | null
  submitted_at?: string | null
  verified_at?: string | null
}

export interface ExaminerDashboard {
  kpis: {
    exams_total: number
    exams_published: number
    exams_open: number
    exams_awaiting_approval: number
    sheets_total: number
    sheets_verified: number
    sheets_pending: number
    corrections_pending: number
    date_sheet_published: number
    date_sheet_draft: number
    exams_without_date_sheet: number
    grading_bands: number
  }
  upcoming_exams: ExaminerExamBrief[]
  awaiting_approval: ExaminerExamBrief[]
  recent_sheets: ExaminerSheetBrief[]
  pending_sheets: ExaminerSheetBrief[]
  quick_actions: { label: string; href: string }[]
  read_only: boolean
}

/** One exam row of the marks-entry monitor (aggregate view). */
export interface MarksMonitorRow {
  exam_id: number
  exam_name: string
  exam_type: string
  start_date: string
  end_date: string
  class_name: string | null
  sheets_total: number
  verified: number
  submitted: number
  draft: number
  corrections: number
  subjects: number
  results: number
  is_published: boolean
  stage: string
}

/** One award sheet's row in the per-exam monitor. */
export interface MarksMonitorSheet extends AwardSheet {
  complete: boolean
}

export interface ExaminerPipelineRow {
  exam_id: number
  exam_name: string
  exam_type: string
  start_date: string
  end_date: string
  class_name: string | null
  status: string
  is_published: boolean
  sheets_total: number
  verified: number
  submitted: number
  draft: number
  corrections: number
  results: number
  approved_by: number | null
  approved_by_name: string | null
  approved_at: string | null
  date_sheet_entries: number
  date_sheet_published: number
  stage: string
}

export interface ExamApproveResponse {
  id: number
  approved_by: number | null
  approved_by_name: string | null
  approved_at: string | null
  is_published: boolean
}

/** The per-school grading scale (bands sorted highest first by the API list). */
export interface Grade {
  id: number
  school_id: number
  name: string
  min_percentage: number
  max_percentage: number
  grade_point: number
  created_at: string
  updated_at: string
}

/** A report card as assembled by the Examination Controller. */
export interface ReportCard {
  school: { name: string; code: string; address: string | null; phone: string | null }
  exam: {
    id: number
    name: string
    exam_type: string
    start_date: string
    end_date: string
    overall_pass_percentage: number
    is_published: boolean
    approved_by: string | null
    approved_at: string | null
    graded_at: string | null
  }
  student: {
    id: number
    name: string
    admission_number: string | null
    student_no: string
    roll_number: number | null
    class_name: string | null
    section_name: string | null
    gender: string | null
    date_of_birth: string | null
  }
  subjects: { subject: string; total: number; obtained: number; grade: string; result: string }[]
  summary: {
    total_marks: number
    marks_obtained: number
    percentage: number
    grade: string
    grade_point: number | null
    position: number | null
    section_rank: number | null
    pass_status: string
    grace_marks: number
    is_overridden: boolean
    override_remarks: string | null
  }
}

// ------------------------------------------------------------------ Reception
// The front desk's own four tables plus the compact student lookup.

/** One person who walked through the gate: in and (eventually) out. */
export interface VisitorLog {
  id: number
  school_id: number
  visitor_name: string
  phone: string | null
  purpose: string
  person_to_meet: string | null
  student_id: number | null
  checked_in_at: string
  checked_out_at: string | null
  notes: string | null
  student_name: string | null
  recorded_by_name: string | null
  created_at: string
  updated_at: string
}

/** One call taken or made at the desk. */
export interface PhoneCall {
  id: number
  school_id: number
  direction: "incoming" | "outgoing"
  caller_name: string | null
  phone: string
  topic: string | null
  duration_minutes: number | null
  called_at: string
  notes: string | null
  inquiry_id: number | null
  student_id: number | null
  student_name: string | null
  inquiry_student_name: string | null
  recorded_by_name: string | null
  created_at: string
  updated_at: string
}

/** A promise to meet: parent consultations, visits, interviews. */
export interface Appointment {
  id: number
  school_id: number
  title: string
  person_name: string
  phone: string | null
  appointment_date: string
  start_time: string | null
  end_time: string | null
  status: "scheduled" | "completed" | "cancelled" | "no_show"
  notes: string | null
  inquiry_id: number | null
  student_id: number | null
  student_name: string | null
  recorded_by_name: string | null
  created_at: string
  updated_at: string
}

/** A question from an enrolled student's family (not a pre-admission lead). */
export interface ParentInquiry {
  id: number
  school_id: number
  subject: string
  channel: "phone" | "walk_in" | "email" | "whatsapp" | "other"
  detail: string | null
  status: "open" | "follow_up" | "resolved"
  resolution: string | null
  phone: string | null
  student_id: number | null
  parent_id: number | null
  student_name: string | null
  parent_name: string | null
  recorded_by_name: string | null
  created_at: string
  updated_at: string
}

/** One compact row of the desk's student lookup. */
export interface ReceptionStudentRow {
  id: number
  student_no: string
  admission_number: string | null
  name: string
  class_name: string | null
  section_name: string | null
  roll_number: number | null
  gender: string | null
  father_name: string | null
  father_phone: string | null
  mother_name: string | null
  mother_phone: string | null
}

// ------------------------------------------------------ platform (SaaS) --

/** One row of the price list (`GET /platform/plans`). */
export interface SubscriptionPlan {
  id: number
  code: string
  name: string
  description: string | null
  monthly_fee: number
  max_students: number | null
  is_active: boolean
  created_at: string
  updated_at: string
}

/** One school's deal with the platform (`GET /platform/subscriptions`). */
export interface Subscription {
  id: number
  school_id: number
  plan_id: number
  monthly_fee: number
  status: "trial" | "active" | "past_due" | "cancelled"
  start_date: string
  end_date: string | null
  notes: string | null
  status_label: string
  plan_name: string | null
  school_name: string | null
  school_code: string | null
  created_at: string
  updated_at: string
}

/** One school on the platform roster (`GET /platform/schools`). */
export interface SubscribedSchool {
  school_id: number
  name: string
  code: string
  /** Tenant switch: a suspended school stays on the roster, just dark. */
  is_active: boolean
  plan_name: string | null
  subscription_status: "trial" | "active" | "past_due" | "cancelled" | null
  subscription_status_label: string | null
  /** Date of subscription - null when the school was never signed up. */
  start_date: string | null
  end_date: string | null
  monthly_fee: number | null
  /** `enrollment_status === "active"`: withdrawn/transferred do not count. */
  active_students: number
  total_students: number
}

/** The roster plus the totals its summary cards read. */
export interface SubscribedSchoolsResponse {
  schools: SubscribedSchool[]
  /** Schools matching the search, before the status filter. */
  total_schools: number
  /** Of the rows returned, how many actually hold a subscription. */
  subscribed: number
  active_students: number
  mrr: number
}

/** One school's bill for one month. `effective_status` adds computed `overdue`. */
export interface PlatformInvoice {
  id: number
  school_id: number
  subscription_id: number
  period_month: string
  period_label: string
  amount: number
  status: "pending" | "paid" | "waived"
  effective_status: "pending" | "paid" | "overdue" | "waived"
  status_label: string
  due_date: string
  paid_at: string | null
  notes: string | null
  school_name: string | null
  school_code: string | null
  created_at: string
  updated_at: string
}

/** Money received against an invoice. Never deleted, only recorded. */
export interface PlatformPayment {
  id: number
  invoice_id: number
  school_id: number
  amount: number
  method: "cash" | "bank" | "card" | "cheque"
  method_label: string
  reference: string | null
  paid_at: string
  notes: string | null
  recorded_by_name: string | null
  school_name: string | null
  created_at: string
}

/** A help request a school filed with the platform. */
export interface SupportTicket {
  id: number
  school_id: number
  subject: string
  description: string | null
  status: "open" | "in_progress" | "resolved" | "closed"
  status_label: string
  priority: "low" | "normal" | "high" | "urgent"
  priority_label: string
  school_name: string | null
  filed_by: string | null
  resolved_at: string | null
  created_at: string
  updated_at: string
}

/** One row of the platform dashboard's per-school table. */
export interface PlatformSchoolRow {
  id: number
  name: string
  code: string
  is_active: boolean
  students: number
  users: number
  plan_name: string | null
  subscription_status: string | null
  monthly_fee: number | null
  open_tickets: number
  last_invoice_status: string | null
}

/** `GET /platform/dashboard` - the whole business on one screen. */
export interface PlatformDashboard {
  tenants_total: number
  tenants_active: number
  tenants_suspended: number
  mrr: number
  overdue_count: number
  overdue_amount: number
  unpaid_count: number
  unpaid_amount: number
  paid_this_month: number
  open_tickets: number
  platform_users: number
  plans_active: number
  schools: PlatformSchoolRow[]
}

/** The desk at a glance: who is here, who called, what is promised. */
export interface ReceptionDashboard {
  kpis: {
    visitors_today: number
    visitors_on_site: number
    calls_today: number
    calls_incoming: number
    calls_outgoing: number
    appointments_today: number
    appointments_pending: number
    parent_inquiries_open: number
    admission_inquiries_open: number
  }
  recent_visitors: VisitorLog[]
  recent_calls: PhoneCall[]
  upcoming_appointments: Appointment[]
  open_parent_inquiries: ParentInquiry[]
  open_admission_inquiries: AdmissionInquiry[]
  quick_actions: { label: string; href: string }[]
}

/** One login as it appears under a portal it can open (`GET /api/v1/portals/`). */
export interface PortalUser {
  id: number
  username: string
  name: string
  is_active: boolean
  is_school_admin: boolean
  is_superuser: boolean
  /** Every role this login holds - a multi-role login shows under EACH portal. */
  roles: string[]
  active_role: string | null
  school_id: number | null
  school_name: string | null
}

/** One portal of the school with the logins that can open it. */
export interface Portal {
  key: string
  name: string
  description: string
  /** Representative route; the card takes its hue from it (`hueFor`). */
  href: string
  /** Role names that open this portal (empty for the platform layer). */
  roles: string[]
  /** True only for the platform portal, which a school admin never sees. */
  platform_only: boolean
  permission_count: number
  user_count: number
  active_count: number
  users: PortalUser[]
}

/** `GET /api/v1/portals/` - every portal of the scope and who is in it. */
export interface PortalDirectory {
  portals: Portal[]
  total_users: number
  active_users: number
  locked_users: number
  multi_role_users: number
  /** null = "every school"; only the platform superadmin gets that. */
  scope_school_id: number | null
  scope_school_name: string | null
}

// ---------------------------------------------------------------------------
// Paper Generator: the question bank a teacher fills in (keyed by school +
// class + subject + chapter) and the papers drawn out of it.
//
// A paper is a SNAPSHOT. The draw copies the text, options, marks and
// difficulty onto the paper, so editing or deleting a bank question later
// never changes a paper that has already been printed.
// ---------------------------------------------------------------------------

export type QuestionType = "mcq" | "short" | "long"
export type QuestionDifficulty = "easy" | "medium" | "hard"
export type QuestionStatus = "draft" | "active"
/** The language a campus teaches in. Every paper is monolingual. */
export type Medium = "english" | "urdu"

/** How the two mediums are labelled wherever the toggle appears. */
export const MEDIUM_LABEL: Record<Medium, string> = {
  english: "English",
  urdu: "اردو",
}

/** One MCQ choice as stored in the bank - it carries its own id and order. */
export interface QuestionOption {
  id: number
  option_text: string
  is_correct: boolean
  position: number
}

/** One bank question. `created_by_user_id` is audit only, never a gate. */
export interface Question {
  id: number
  school_id: number
  class_id: number
  subject_id: number
  chapter: string
  question_type: QuestionType
  question_text: string
  difficulty: QuestionDifficulty
  marks: number
  answer_text: string | null
  status: QuestionStatus
  /** Which medium this question is WRITTEN in - filters the bank and the draw. */
  medium: Medium
  created_by_user_id: number | null
  options: QuestionOption[]
}

/** What the create/edit form sends; the server assigns ids. */
export interface QuestionPayload {
  class_id: number
  subject_id: number
  chapter: string
  question_type: QuestionType
  question_text: string
  difficulty: QuestionDifficulty
  marks: number
  answer_text?: string | null
  status: QuestionStatus
  /** Omitted = the school's medium. */
  medium?: Medium
  options: { option_text: string; is_correct: boolean }[]
}

/** Per-chapter ACTIVE counts - what a paper could actually draw from. */
export interface ChapterAvailability {
  chapter: string
  mcq: number
  short: number
  long: number
}

export interface Availability {
  class_id: number
  subject_id: number
  /** The medium these counts were taken in - never a mix of both. */
  medium: Medium
  chapters: ChapterAvailability[]
  total_mcq: number
  total_short: number
  total_long: number
}

/** One MCQ choice frozen onto a paper: no ids, because it never re-reads. */
export interface SnapshotOption {
  text: string
  is_correct: boolean
}

/** A drawn question exactly as it was at generation time. */
export interface PaperQuestion {
  id: number
  question_id: number | null
  position: number
  question_type: QuestionType
  chapter: string
  difficulty: QuestionDifficulty
  marks: number
  question_text: string
  answer_text: string | null
  options: SnapshotOption[]
}

export interface Paper {
  id: number
  school_id: number
  class_id: number
  subject_id: number
  title: string
  chapters: string[]
  mcq_count: number
  short_count: number
  long_count: number
  total_marks: number
  duration_minutes: number | null
  /** The medium this paper was drawn in - fixed for good at generation. */
  medium: Medium
  generated_by_user_id: number | null
  /** Present on detail reads; the list endpoint omits it on purpose. */
  questions?: PaperQuestion[]
  created_at?: string
}

export interface PaperGeneratePayload {
  class_id: number
  subject_id: number
  title: string
  chapters: string[]
  mcq_count: number
  short_count: number
  long_count: number
  duration_minutes?: number | null
  /** Omitted = the school's medium. The DRAW filters on it. */
  medium?: Medium
}
