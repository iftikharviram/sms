"use client"

import Link from "next/link"
import { usePathname } from "next/navigation"
import { useQuery } from "@tanstack/react-query"
import { cn } from "@/lib/utils"
import { useAuth } from "@/lib/auth"
import { openAiAssistant } from "@/lib/ai"
import { schoolSettingsApi } from "@/lib/api"
import {
  LayoutDashboard,
  Users,
  GraduationCap,
  BookOpen,
  ClipboardCheck,
  FileSpreadsheet,
  Banknote,
  BarChart3,
  Settings,
  School,
  CalendarClock,
  CalendarPlus,
  BookOpenCheck,
  X,
  KeyRound,
  ShieldCheck,
  HeartHandshake,
  Building2,
  UserCog,
  Wallet,
  Sparkles,
  AlertTriangle,
  Trophy,
  Bus,
  TrendingUp,
  Package,
  User,
  Megaphone,
  MessagesSquare,
  Coins,
  CreditCard,
  HandCoins,
  Landmark,
  ArrowLeftRight,
  BadgeCheck,
  Receipt,
  FolderOpen,
  PhoneCall,
  UserPlus,
  LayoutGrid,
  ArrowRightLeft,
  Award,
  FileCheck2,
  IdCard,
  Wrench,
  Library,
  Globe,
  FileText,
  Ticket,
} from "lucide-react"
import { hueFor, type Hue } from "@/lib/theme"

interface NavItem {
  href: string
  label: string
  icon: typeof LayoutDashboard
  superOnly?: boolean
  perm?: string
  roles?: string[]
}

/**
 * Colour families for the menu. Every ROW is a full colour pill - not just
 * the icon - so the sidebar reads as a wall of colour:
 *
 *   pill        idle row background + label colour
 *   pillHover   deepens one step while the pointer is over it
 *   chip        the solid icon tile inside an idle row
 *   active      the current page: a solid, darker pill with white text
 *   activeChip  the icon tile inverts to white-on-the-pill
 *
 * The active pill uses the 700 shade of every hue on purpose: white text on
 * *-700 clears 4.5:1 for all 18 families (on *-600 the light ones - yellow,
 * lime, cyan, teal, sky - fall short).
 *
 * Every value is a FULL class string on purpose: Tailwind scans the source
 * for literal class names, so `bg-${color}-100` built at runtime would never
 * be generated.
 */
interface Tint {
  pill: string
  pillHover: string
  chip: string
  active: string
  activeChip: string
}

const PALETTE = {
  sky:      { pill: "bg-sky-100 text-sky-800", pillHover: "hover:bg-sky-200 hover:text-sky-900", chip: "bg-sky-600 text-white", active: "bg-sky-700 text-white", activeChip: "bg-white text-sky-700" },
  blue:     { pill: "bg-blue-100 text-blue-800", pillHover: "hover:bg-blue-200 hover:text-blue-900", chip: "bg-blue-600 text-white", active: "bg-blue-700 text-white", activeChip: "bg-white text-blue-700" },
  indigo:   { pill: "bg-indigo-100 text-indigo-800", pillHover: "hover:bg-indigo-200 hover:text-indigo-900", chip: "bg-indigo-600 text-white", active: "bg-indigo-700 text-white", activeChip: "bg-white text-indigo-700" },
  violet:   { pill: "bg-violet-100 text-violet-800", pillHover: "hover:bg-violet-200 hover:text-violet-900", chip: "bg-violet-600 text-white", active: "bg-violet-700 text-white", activeChip: "bg-white text-violet-700" },
  purple:   { pill: "bg-purple-100 text-purple-800", pillHover: "hover:bg-purple-200 hover:text-purple-900", chip: "bg-purple-600 text-white", active: "bg-purple-700 text-white", activeChip: "bg-white text-purple-700" },
  fuchsia:  { pill: "bg-fuchsia-100 text-fuchsia-800", pillHover: "hover:bg-fuchsia-200 hover:text-fuchsia-900", chip: "bg-fuchsia-600 text-white", active: "bg-fuchsia-700 text-white", activeChip: "bg-white text-fuchsia-700" },
  pink:     { pill: "bg-pink-100 text-pink-800", pillHover: "hover:bg-pink-200 hover:text-pink-900", chip: "bg-pink-600 text-white", active: "bg-pink-700 text-white", activeChip: "bg-white text-pink-700" },
  rose:     { pill: "bg-rose-100 text-rose-800", pillHover: "hover:bg-rose-200 hover:text-rose-900", chip: "bg-rose-600 text-white", active: "bg-rose-700 text-white", activeChip: "bg-white text-rose-700" },
  red:      { pill: "bg-red-100 text-red-800", pillHover: "hover:bg-red-200 hover:text-red-900", chip: "bg-red-600 text-white", active: "bg-red-700 text-white", activeChip: "bg-white text-red-700" },
  orange:   { pill: "bg-orange-100 text-orange-800", pillHover: "hover:bg-orange-200 hover:text-orange-900", chip: "bg-orange-600 text-white", active: "bg-orange-700 text-white", activeChip: "bg-white text-orange-700" },
  amber:    { pill: "bg-amber-100 text-amber-800", pillHover: "hover:bg-amber-200 hover:text-amber-900", chip: "bg-amber-700 text-white", active: "bg-amber-700 text-white", activeChip: "bg-white text-amber-700" },
  yellow:   { pill: "bg-yellow-100 text-yellow-800", pillHover: "hover:bg-yellow-200 hover:text-yellow-900", chip: "bg-yellow-700 text-white", active: "bg-yellow-700 text-white", activeChip: "bg-white text-yellow-700" },
  lime:     { pill: "bg-lime-100 text-lime-800", pillHover: "hover:bg-lime-200 hover:text-lime-900", chip: "bg-lime-700 text-white", active: "bg-lime-700 text-white", activeChip: "bg-white text-lime-700" },
  green:    { pill: "bg-green-100 text-green-800", pillHover: "hover:bg-green-200 hover:text-green-900", chip: "bg-green-600 text-white", active: "bg-green-700 text-white", activeChip: "bg-white text-green-700" },
  emerald:  { pill: "bg-emerald-100 text-emerald-800", pillHover: "hover:bg-emerald-200 hover:text-emerald-900", chip: "bg-emerald-600 text-white", active: "bg-emerald-700 text-white", activeChip: "bg-white text-emerald-700" },
  teal:     { pill: "bg-teal-100 text-teal-800", pillHover: "hover:bg-teal-200 hover:text-teal-900", chip: "bg-teal-600 text-white", active: "bg-teal-700 text-white", activeChip: "bg-white text-teal-700" },
  cyan:     { pill: "bg-cyan-100 text-cyan-800", pillHover: "hover:bg-cyan-200 hover:text-cyan-900", chip: "bg-cyan-600 text-white", active: "bg-cyan-700 text-white", activeChip: "bg-white text-cyan-700" },
  slate:    { pill: "bg-slate-100 text-slate-800", pillHover: "hover:bg-slate-200 hover:text-slate-900", chip: "bg-slate-600 text-white", active: "bg-slate-700 text-white", activeChip: "bg-white text-slate-700" },
} satisfies Record<Hue, Tint>

/** The page hue comes from the shared map; the class pills live in PALETTE. */
function tintFor(href: string): Tint {
  return PALETTE[hueFor(href)]
}

const navItems: NavItem[] = [
  { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
  { href: "/notices", label: "Notifications", icon: Megaphone, perm: "view_notice" },
  { href: "/schools", label: "Schools", icon: Building2, superOnly: true },
  { href: "/students", label: "Students", icon: Users, perm: "view_student" },
  { href: "/families", label: "Families", icon: HeartHandshake, perm: "view_family" },
  { href: "/teachers", label: "Teachers", icon: GraduationCap, perm: "view_teacher" },
  { href: "/employees", label: "Employees", icon: UserCog, perm: "view_employee" },
  { href: "/accounts", label: "IDs & Passwords", icon: KeyRound, perm: "view_user" },
  { href: "/staff", label: "Staff Accounts", icon: ShieldCheck, perm: "view_user" },
  { href: "/portals", label: "Portals", icon: Globe, perm: "view_user" },
  { href: "/classes", label: "Classes", icon: School, perm: "view_class" },
  { href: "/subjects", label: "Subjects", icon: BookOpen, perm: "view_subject" },
  // Sits beside Homework on purpose: planning a lesson and the homework that
  // plan publishes are one workflow, and Admin holds view_lessonplan just as
  // Teacher and Principal do - only this menu was missing the door.
  { href: "/lesson-plans", label: "Lesson Planning", icon: BookOpen, perm: "view_lessonplan" },
  { href: "/homework", label: "Homework", icon: BookOpenCheck, perm: "view_homework" },
  { href: "/attendance", label: "Attendance", icon: ClipboardCheck, perm: "view_attendance" },
  { href: "/timetable", label: "Timetable", icon: CalendarClock, perm: "view_timetable", roles: ["Teacher"] },
  { href: "/exams", label: "Exams", icon: FileSpreadsheet, perm: "view_exam" },
  // The bank a teacher fills in, and the paper drawn out of it - two doors
  // into one workflow, so they sit together beside Exams.
  { href: "/question-bank", label: "Question Bank", icon: Library, perm: "view_question" },
  { href: "/paper-generator", label: "Paper Generator", icon: FileText, perm: "view_paper" },
  // The examination preparation workflow, gated on the date-sheet codenames
  // both halves of it share.
  { href: "/date-sheet", label: "Date Sheet", icon: CalendarClock, perm: "view_datesheet" },
  { href: "/roll-numbers", label: "Roll Numbers", icon: Ticket, perm: "view_datesheet" },
  { href: "/final-results", label: "Final Results", icon: Trophy, perm: "view_finalresult" },
  { href: "/promotions", label: "Promotions", icon: TrendingUp, perm: "view_promotion" },
  { href: "/fees", label: "Fees", icon: Banknote, perm: "view_feeinvoice" },
  { href: "/transport", label: "Transport", icon: Bus, perm: "view_transport" },
  { href: "/inventory", label: "Inventory", icon: Package, perm: "view_inventory" },
  { href: "/finance", label: "Income & Expenses", icon: Wallet, perm: "view_finance" },
  // Beside Income & Expenses: the same money workflow, one door further - the
  // school's accounts and bank book, and the bank name + account number a
  // parent transfers to (printed on the fee challan). Admin holds view_finance
  // and manage_finance, so the link opens for it and the pencil on the row
  // does too.
  { href: "/bank", label: "Bank Management", icon: Landmark, perm: "view_finance" },
  { href: "/reports", label: "Reports", icon: BarChart3 },
  { href: "/risk-alerts", label: "AI Risk Alerts", icon: AlertTriangle, perm: "view_riskalert" },
  { href: "/ai-assistant", label: "AI Assistant", icon: Sparkles, perm: "use_ai_assistant" },
  { href: "/settings", label: "Settings", icon: Settings },
]

/**
 * The teacher's workspace, in daily-workflow order: check the day, teach it,
 * record what happened, then the personal bits (leave, salary, profile).
 * Everything here reads either the teacher's own records or the classes they
 * were actually assigned - never the school's admin or finance controls.
 */
const teacherNavItems: NavItem[] = [
  { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
  { href: "/timetable", label: "My Timetable", icon: CalendarClock },
  { href: "/my-classes", label: "My Classes & Students", icon: Users },
  { href: "/attendance", label: "Attendance", icon: ClipboardCheck },
  { href: "/lesson-plans", label: "Lesson Planning", icon: BookOpen },
  { href: "/homework", label: "Homework & Assignments", icon: BookOpenCheck },
  { href: "/exams", label: "Examinations & Marks", icon: FileSpreadsheet },
  { href: "/question-bank", label: "Question Bank", icon: Library },
  { href: "/paper-generator", label: "Paper Generator", icon: FileText },
  { href: "/performance", label: "Student Performance", icon: TrendingUp },
  { href: "/announcements", label: "Communication", icon: MessagesSquare },
  { href: "/notices", label: "Notifications", icon: Megaphone },
  { href: "/leave-management", label: "Leave Management", icon: CalendarPlus },
  { href: "/salary", label: "My Salary & Payslips", icon: Banknote },
  { href: "/profile", label: "My Profile", icon: User },
  { href: "/settings", label: "Account Settings", icon: Settings },
]

/**
 * The Accountant's workspace, in money-flow order: collect it (fees, other
 * income), spend it (expenses, payroll), watch where it sits (cash, bank,
 * transactions), then recover and report on it. Every page behind these links
 * writes only what the Accountant's permissions allow and never touches
 * academics, users or platform settings.
 */
const accountantNavItems: NavItem[] = [
  { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
  { href: "/fees", label: "Fee Management", icon: Banknote },
  { href: "/fees/ledger", label: "Student Fee Accounts", icon: Wallet },
  { href: "/income", label: "Income Management", icon: Coins },
  { href: "/expenses", label: "Expense Management", icon: CreditCard },
  { href: "/payroll", label: "Salary & Payroll", icon: HandCoins },
  { href: "/cash-book", label: "Cash Book", icon: BookOpen },
  { href: "/bank", label: "Bank Management", icon: Landmark },
  { href: "/transactions", label: "Financial Transactions", icon: ArrowLeftRight },
  { href: "/fee-defaulters", label: "Fee Defaulters", icon: AlertTriangle },
  { href: "/approvals", label: "Financial Approvals", icon: BadgeCheck },
  { href: "/financial-reports", label: "Financial Reports", icon: BarChart3 },
  { href: "/vouchers", label: "Vouchers & Receipts", icon: Receipt },
  { href: "/financial-documents", label: "Financial Documents", icon: FolderOpen },
  { href: "/profile", label: "My Profile", icon: User },
]

/**
 * The Principal's workspace, in leadership order: read the school's
 * performance, walk the people (students, teachers, staff), oversee the
 * teaching operation (attendance, lesson plans, homework, exams, results,
 * report cards), decide what is waiting for a signature (promotions,
 * transfers, admissions), then the money in summary form and the approvals.
 *
 * Every link is a page the Principal's 70 permissions actually open: the
 * academic and money screens are read-only (writes stay with the teachers,
 * exam desk and accountant) while the approval queues are theirs to decide.
 */
const principalNavItems: NavItem[] = [
  { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
  { href: "/students", label: "Students", icon: Users },
  { href: "/teachers", label: "Teachers", icon: GraduationCap },
  { href: "/employees", label: "Staff & Payroll", icon: UserCog },
  { href: "/attendance-overview", label: "Attendance Overview", icon: ClipboardCheck },
  { href: "/lesson-plans", label: "Lesson Plans", icon: BookOpen },
  { href: "/homework", label: "Homework", icon: BookOpenCheck },
  { href: "/exams", label: "Examinations", icon: FileSpreadsheet },
  { href: "/question-bank", label: "Question Bank", icon: Library },
  { href: "/paper-generator", label: "Paper Generator", icon: FileText },
  { href: "/final-results", label: "Final Results", icon: Trophy },
  { href: "/report-cards", label: "Report Cards", icon: FileCheck2 },
  // Read-only for the Principal: download the slips, cannot re-issue them.
  { href: "/roll-numbers", label: "Roll Numbers", icon: Ticket },
  { href: "/promotions", label: "Promotions", icon: TrendingUp },
  { href: "/transfers", label: "Transfers", icon: ArrowRightLeft },
  { href: "/admissions", label: "Admissions", icon: UserPlus },
  { href: "/fees", label: "Fee Overview", icon: Banknote },
  { href: "/approvals", label: "Financial Approvals", icon: BadgeCheck },
  { href: "/financial-reports", label: "Financial Reports", icon: BarChart3 },
  { href: "/risk-alerts", label: "AI Risk Alerts", icon: AlertTriangle },
  { href: "/notices", label: "Notifications", icon: Megaphone },
  { href: "/profile", label: "My Profile", icon: User },
]

/**
 * The Registrar's workspace, in admission-lifecycle order: pull the day's
 * work from the dashboard, work inquiries into applications, admit students
 * and keep their records, place them in sections, verify their documents and
 * issue IDs, then handle the exits (transfers, leaving certificates) and
 * report on all of it. Every page writes only what the Registrar's 38
 * permissions grant - promotions and withdrawals are submit-only, and money,
 * salaries, users and settings stay out of reach entirely.
 */
const registrarNavItems: NavItem[] = [
  { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
  { href: "/admission-inquiries", label: "Admission Inquiries", icon: PhoneCall },
  { href: "/admissions", label: "New Student Admission", icon: UserPlus },
  { href: "/students", label: "Student Records", icon: Users },
  { href: "/parents", label: "Parent & Guardian Management", icon: HeartHandshake },
  { href: "/allocations", label: "Class & Section Allocation", icon: LayoutGrid },
  { href: "/promotions", label: "Student Promotion", icon: TrendingUp },
  { href: "/transfers", label: "Student Transfers", icon: ArrowRightLeft },
  { href: "/leaving-certificates", label: "Leaving Certificates", icon: Award },
  { href: "/student-documents", label: "Student Documents", icon: FileCheck2 },
  { href: "/id-cards", label: "Student ID Cards", icon: IdCard },
  { href: "/attendance-overview", label: "Attendance Overview", icon: ClipboardCheck },
  { href: "/admission-fees", label: "Admission Fee Status", icon: Banknote },
  { href: "/registrar-reports", label: "Admission Reports", icon: BarChart3 },
  { href: "/notices", label: "Notifications", icon: Megaphone },
  { href: "/profile", label: "My Profile", icon: User },
]

/**
 * The Examination Controller's workspace, in exam-pipeline order: plan the
 * exams and their date sheet, watch marks come in, verify the award sheets,
 * compile and approve the results, tune the grading scale, then print the
 * report cards and reports. Money, users, settings, promotions and
 * admissions stay out of reach - those links simply are not here.
 */
const examinerNavItems: NavItem[] = [
  { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
  { href: "/exams", label: "Examinations", icon: FileSpreadsheet },
  { href: "/question-bank", label: "Question Bank", icon: Library },
  { href: "/paper-generator", label: "Paper Generator", icon: FileText },
  { href: "/date-sheet", label: "Date Sheet", icon: CalendarClock },
  // Steps 4 and 5 of the same preparation workflow: number the candidates,
  // then print the slips they carry into the hall.
  { href: "/roll-numbers", label: "Roll Numbers", icon: Ticket },
  { href: "/marks-monitor", label: "Marks Monitoring", icon: ClipboardCheck },
  { href: "/award-sheets", label: "Award Sheets", icon: FileCheck2 },
  { href: "/result-compilation", label: "Result Compilation", icon: Award },
  { href: "/result-approval", label: "Result Approval", icon: BadgeCheck },
  { href: "/grading-policies", label: "Grading Policies", icon: BookOpen },
  { href: "/final-results", label: "Final Results", icon: Trophy },
  { href: "/report-cards", label: "Report Cards", icon: GraduationCap },
  { href: "/reports", label: "Exam Reports", icon: BarChart3 },
  { href: "/notices", label: "Notices", icon: Megaphone },
  { href: "/profile", label: "My Profile", icon: User },
]

/**
 * The Receptionist's workspace, in front-desk order: greet and log who is at
 * the door, keep the phone and appointment book, take parent questions, pull
 * up any student's details on demand, and work the admission-inquiry front
 * door. Notices and announcements are read-only here; money, users, settings,
 * promotions, approvals and exams simply are not in this list.
 */
const receptionistNavItems: NavItem[] = [
  { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
  { href: "/front-desk", label: "Front Desk (Visitors)", icon: Building2 },
  { href: "/phone-calls", label: "Phone Calls", icon: PhoneCall },
  { href: "/appointments", label: "Appointments", icon: CalendarClock },
  { href: "/admission-inquiries", label: "Admission Inquiries", icon: UserPlus },
  { href: "/parent-inquiries", label: "Parent Inquiries", icon: HeartHandshake },
  { href: "/student-search", label: "Student Search", icon: Users },
  { href: "/notices", label: "Notices", icon: Megaphone },
  { href: "/announcements", label: "Announcements", icon: MessagesSquare },
  { href: "/profile", label: "My Profile", icon: User },
]

/**
 * The Transport Manager's workspace, in fleet order: keep the routes, stops
 * and vehicles moving, staff them with drivers, book the upkeep, mark the
 * daily bus sheet, and watch who rides and what the ride earns. Notices are
 * read-only here; money, users, settings, promotions, approvals and exams
 * simply are not in this list.
 */
const transportManagerNavItems: NavItem[] = [
  { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
  { href: "/transport", label: "Fleet (Routes & Vehicles)", icon: Bus },
  { href: "/transport/drivers", label: "Drivers", icon: IdCard },
  { href: "/transport/maintenance", label: "Maintenance", icon: Wrench },
  { href: "/transport/attendance", label: "Bus Attendance", icon: ClipboardCheck },
  { href: "/transport/fees", label: "Transport Fees", icon: Banknote },
  { href: "/notices", label: "Notices", icon: Megaphone },
  { href: "/profile", label: "My Profile", icon: User },
]

/**
 * The Librarian's workspace, in shelf order: keep the catalog and its
 * categories, work the issue-and-return desk, chase what is overdue and
 * settle the fine book. Notices and announcements are read-only here; money
 * collection, users, settings, promotions, approvals and exams simply are
 * not in this list.
 */
const librarianNavItems: NavItem[] = [
  { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
  { href: "/library", label: "Book Catalog", icon: Library },
  { href: "/library/issue", label: "Issue & Returns", icon: BookOpenCheck },
  { href: "/library/overdue", label: "Overdue Books", icon: AlertTriangle },
  { href: "/library/fines", label: "Fines", icon: HandCoins },
  { href: "/notices", label: "Notices", icon: Megaphone },
  { href: "/announcements", label: "Announcements", icon: MessagesSquare },
  { href: "/profile", label: "My Profile", icon: User },
]

/**
 * The Platform Super Admin's workspace, in business order: watch the whole
 * platform from the dashboard, manage the tenants (and suspend the ones who
 * don't pay), set the price list and each school's subscription, run the
 * monthly billing and record the money, staff the platform itself, then work
 * the support desk. No school-owned pages appear here - this layer bills and
 * suspends schools, it never edits their academic data.
 */
const platformNavItems: NavItem[] = [
  { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
  { href: "/schools", label: "Tenants (Schools)", icon: Building2 },
  { href: "/platform/schools", label: "Subscribed Schools", icon: GraduationCap },
  { href: "/platform/subscriptions", label: "Plans & Subscriptions", icon: BadgeCheck },
  { href: "/platform/billing", label: "Billing (Invoices)", icon: Receipt },
  { href: "/platform/payments", label: "Payments", icon: Banknote },
  { href: "/platform/users", label: "Platform Users", icon: UserCog },
  { href: "/portals", label: "Portals", icon: Globe },
  { href: "/platform/support", label: "Support Tickets", icon: MessagesSquare },
  { href: "/profile", label: "My Profile", icon: User },
]

interface SidebarProps {
  open: boolean
  onClose: () => void
}

export function Sidebar({ open, onClose }: SidebarProps) {
  const pathname = usePathname()
  const { user } = useAuth()
  const isSuperAdmin = !!user && user.is_superuser
  // Platform superadmin only: a school-scoped superuser is that school's own
  // admin and must not see the Schools module.
  const isPlatformSuper = isSuperAdmin && !user?.school_id
  // Staff roles run the school; students, parents and families only ever see
  // their own records (the Accountant, Principal, Registrar and Examiner are
  // staff too).
  const staffRoles = ["Admin", "Teacher", "Accountant", "Principal", "Registrar", "Examiner", "Receptionist", "Transport Manager", "Librarian"]
  const isStudentOrParent = !!user && !user.is_superuser && !staffRoles.includes(user.role?.name ?? "")
  const isStudent = isStudentOrParent && user?.role?.name === "Student"
  // Multi-role RBAC: permissions union across every assigned role, and a
  // `roles:`-gated link opens for ANY of them (not just the active one).
  const roleNames = user
    ? [...new Set([...(user.roles ?? []).map(r => r.name), ...(user.role ? [user.role.name] : [])])]
    : []
  const permSet = user
    ? new Set((user.roles ?? []).flatMap(r => r.permissions.map(p => p.codename)).concat(user.role?.permissions.map(p => p.codename) ?? []))
    : new Set<string>()
  const hasPerm = (perm?: string) => !perm || isSuperAdmin || permSet.has(perm)
  const hasRole = (roles?: string[]) => !roles || (!isSuperAdmin && roles.some(r => roleNames.includes(r)))

  // Students only ever see their own records: profile, homework, leave,
  // attendance, results, timetable and fees - plus the school-wide
  // notifications, which they read but never write. Fees are visible by
  // default; the school can opt out in Settings, and until we hear otherwise
  // we assume on.
  const { data: portal } = useQuery({
    queryKey: ["school-settings", "student-portal"],
    queryFn: () => schoolSettingsApi.studentPortal().then((r) => r.data as { show_fees_to_students: boolean }),
    enabled: isStudent,
    staleTime: 60_000,
  })
  const showFees = portal ? portal.show_fees_to_students : true

  /**
   * The curated menu of ONE portal role (the generic, permission-filtered
   * list for roles without their own - Admin above all). Used both for the
   * active role and, in a multi-role login, for every other held role.
   */
  const navListForRole = (roleName: string): NavItem[] => {
    switch (roleName) {
      case "Examiner":
        return examinerNavItems
      case "Receptionist":
        return receptionistNavItems
      case "Transport Manager":
        return transportManagerNavItems
      case "Librarian":
        return librarianNavItems
      case "Registrar":
        return registrarNavItems
      case "Principal":
        return principalNavItems
      case "Accountant":
        return accountantNavItems
      case "Teacher":
        return teacherNavItems
      default:
        return navItems.filter(
          (item) =>
            (!item.superOnly || isPlatformSuper) &&
            (hasPerm(item.perm) || hasRole(item.roles))
        )
    }
  }

  const baseItems: NavItem[] = isPlatformSuper
    ? platformNavItems
    : isStudent
      ? [
        { href: "/profile", label: "My Profile", icon: User },
        { href: "/notices", label: "Notifications", icon: Megaphone },
        { href: "/homework", label: "My To-Do", icon: BookOpenCheck },
        { href: "/attendance/leave", label: "Apply Leave", icon: CalendarPlus },
        { href: "/attendance", label: "My Attendance", icon: ClipboardCheck },
        { href: "/myexams", label: "My Results", icon: FileSpreadsheet },
        { href: "/my-date-sheet", label: "Date Sheet & Slip", icon: Ticket },
        { href: "/timetable", label: "My Timetable", icon: CalendarClock },
        ...(showFees ? [{ href: "/fees", label: "My Fees", icon: Banknote }] : []),
      ]
    : isStudentOrParent
      ? [
          // The family portal mirrors the student portal's eight entries -
          // only the data behind them widens from "me" to "my children".
          { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
          { href: "/profile", label: "My Profile", icon: User },
          { href: "/notices", label: "Notifications", icon: Megaphone },
          { href: "/homework", label: "My Homework", icon: BookOpenCheck },
          { href: "/attendance/leave", label: "Apply Leave", icon: CalendarPlus },
          { href: "/attendance", label: "My Attendance", icon: ClipboardCheck },
          { href: "/myexams", label: "My Results", icon: FileSpreadsheet },
          { href: "/my-date-sheet", label: "Date Sheet & Slip", icon: Ticket },
          { href: "/timetable", label: "My Timetable", icon: CalendarClock },
          { href: "/fees", label: "My Fees", icon: Banknote },
          ...(hasPerm("view_ownriskalert") ? [{ href: "/risk-alerts", label: "My Child's Alerts", icon: AlertTriangle }] : []),
          { href: "/settings", label: "Settings", icon: Settings },
        ]
      : navListForRole(user?.role?.name ?? "")

  /**
   * Multi-role RBAC: a login holding SEVERAL portal roles sees the union of
   * their menus - the active role's list first, then every other held role's
   * entries (deduped by href). Without this, a two-role login would only ever
   * see the active portal's links and could not reach the second one without
   * switching roles first.
   */
  const items: NavItem[] = (() => {
    if (isPlatformSuper || isStudent || isStudentOrParent) return baseItems
    const activeName = user?.role?.name ?? ""
    const seen = new Set(baseItems.map((i) => i.href))
    const merged = [...baseItems]
    for (const name of roleNames) {
      if (name === activeName) continue
      for (const item of navListForRole(name)) {
        if (seen.has(item.href)) continue
        seen.add(item.href)
        merged.push(item)
      }
    }
    return merged
  })()

  const hasExactMatch = items.some((item) => item.href === pathname)

  return (
    <>
      {open && <div className="fixed inset-0 bg-black/50 z-40 lg:hidden" onClick={onClose} />}
      <aside
        className={cn(
          "fixed top-0 left-0 z-50 h-full w-64 bg-white border-r border-gray-200 flex flex-col transform transition-transform duration-200 lg:translate-x-0 lg:static lg:z-auto print:hidden",
          open ? "translate-x-0" : "-translate-x-full"
        )}
      >
        <div className="flex items-center justify-between px-6 py-4 border-b shrink-0">
          <Link href={isStudent ? "/profile" : "/dashboard"} className="flex items-center gap-2" onClick={onClose}>
            <School className="w-6 h-6 text-blue-600" />
            <span className="font-bold text-lg">SMS</span>
          </Link>
          <button onClick={onClose} className="p-1 rounded-lg hover:bg-gray-100 lg:hidden cursor-pointer">
            <X className="w-5 h-5" />
          </button>
        </div>
        <nav className="flex-1 min-h-0 overflow-y-auto overscroll-contain p-4 space-y-1">
          {items.map((item) => {
            // `/attendance/leave` also starts with `/attendance`, so when an
            // item matches exactly only that one lights up.
            const active = hasExactMatch ? pathname === item.href : pathname.startsWith(item.href)
            const tint = tintFor(item.href)
            return (
              <Link
                key={item.href}
                href={item.href}
                onClick={(event) => {
                  if (item.href === "/ai-assistant") {
                    event.preventDefault()
                    openAiAssistant()
                  }
                  onClose()
                }}
                className={cn(
                  "group flex items-center gap-3 px-3 py-2 rounded-xl text-sm font-semibold transition-colors",
                  active ? tint.active : cn(tint.pill, tint.pillHover)
                )}
              >
                {/* The whole row carries the colour; the icon sits in a
                    solid tile that inverts to white on the current page. */}
                <span
                  className={cn(
                    "flex items-center justify-center w-7 h-7 rounded-lg shrink-0 transition-colors",
                    active ? tint.activeChip : tint.chip
                  )}
                >
                  <item.icon className="w-4 h-4" />
                </span>
                {item.label}
              </Link>
            )
          })}
        </nav>
      </aside>
    </>
  )
}
