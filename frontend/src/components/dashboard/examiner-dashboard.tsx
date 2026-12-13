"use client"

import Link from "next/link"
import { useQuery } from "@tanstack/react-query"
import { examinerApi } from "@/lib/api"
import { usePermission } from "@/lib/auth"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { formatDate } from "@/lib/utils"
import type { ExaminerDashboard } from "@/lib/types"
import {
  AlertTriangle,
  BadgeCheck,
  BarChart3,
  BookOpen,
  CalendarClock,
  CheckCircle2,
  ClipboardCheck,
  FileCheck2,
  FileSpreadsheet,
  GraduationCap,
  Megaphone,
  Printer,
  ScrollText,
  Trophy,
} from "lucide-react"

/** The eight quick actions an examiner starts a job from. */
const QUICK_ACTIONS = [
  { key: "exam", label: "Create an exam", href: "/exams", icon: FileSpreadsheet, perm: "create_exam" },
  { key: "sheet", label: "Build a date sheet", href: "/date-sheet", icon: CalendarClock, perm: "create_datesheet" },
  { key: "verify", label: "Verify award sheets", href: "/award-sheets", icon: FileCheck2, perm: "review_awardsheet" },
  { key: "compile", label: "Compile results", href: "/result-compilation", icon: ClipboardCheck, perm: "manage_result" },
  { key: "approve", label: "Approve results", href: "/result-approval", icon: BadgeCheck, perm: "approve_result" },
  { key: "grading", label: "Grading policy", href: "/grading-policies", icon: BookOpen, perm: "update_grade" },
  { key: "cards", label: "Print report cards", href: "/report-cards", icon: Printer, perm: "view_reportcard" },
  { key: "reports", label: "Exam reports", href: "/reports", icon: BarChart3, perm: "view_report" },
]

/**
 * The examination controller's landing page: the numbers that say where the
 * school's exams stand right now (date sheets drafted/published, award sheets
 * verified vs pending, results waiting for the sign-off), the queues that need
 * a decision today, and the buttons that start each job.
 *
 * It is read-only by nature: the one write on this page is the approve button
 * in the awaiting-approval queue, and that only appears for holders of
 * `approve_result`.
 */
export function ExaminerDashboard() {
  const { can } = usePermission()

  const { data, isLoading, isError } = useQuery({
    queryKey: ["examiner-dashboard"],
    queryFn: () => examinerApi.dashboard().then((r) => r.data as ExaminerDashboard),
    refetchOnWindowFocus: false,
  })

  if (isLoading && !data) return <Spinner />
  if (isError || !data) {
    return (
      <Card>
        <CardContent className="py-10 text-center text-sm text-gray-500">
          The examination dashboard could not be loaded yet - try refreshing.
        </CardContent>
      </Card>
    )
  }

  const k = data.kpis
  const stats = [
    { label: "Exams", value: k.exams_total, icon: FileSpreadsheet, color: "bg-blue-500", href: "/exams" },
    { label: "Published", value: k.exams_published, icon: Trophy, color: "bg-green-500", href: "/final-results" },
    { label: "Awaiting Approval", value: k.exams_awaiting_approval, icon: BadgeCheck, color: "bg-amber-500", href: "/result-approval" },
    { label: "Date Sheets Published", value: k.date_sheet_published, icon: CalendarClock, color: "bg-purple-500", href: "/date-sheet" },
    { label: "Award Sheets Verified", value: `${k.sheets_verified}/${k.sheets_total}`, icon: CheckCircle2, color: "bg-teal-500", href: "/award-sheets" },
    { label: "Corrections Pending", value: k.corrections_pending, icon: AlertTriangle, color: "bg-orange-500", href: "/marks-monitor" },
    { label: "Exams Without a Date Sheet", value: k.exams_without_date_sheet, icon: ScrollText, color: "bg-indigo-500", href: "/date-sheet" },
    { label: "Grading Bands", value: k.grading_bands, icon: BookOpen, color: "bg-rose-500", href: "/grading-policies" },
  ]

  const quickActions = QUICK_ACTIONS.filter((a) => can(a.perm))

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-gray-900">Examination Dashboard</h1>
          <p className="text-sm text-gray-500 mt-1">
            {k.sheets_pending === 0
              ? "Every award sheet is verified - results are ready to compile"
              : `${k.sheets_pending} award sheet${k.sheets_pending === 1 ? "" : "s"} still to verify before results can be compiled`}
          </p>
        </div>
        <Badge variant={data.read_only ? "neutral" : "info"}>
          {data.read_only ? "Read-only access" : "Examination Controller"}
        </Badge>
      </div>

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        {stats.map((s) => (
          <Link key={s.label} href={s.href}>
            <Card className="hover:shadow-sm transition-shadow h-full">
              <CardContent className="flex items-center gap-3 py-4">
                <div className={`${s.color} p-2.5 rounded-lg shrink-0`}>
                  <s.icon className="w-4 h-4 text-white" />
                </div>
                <div className="min-w-0">
                  <p className="text-lg font-bold leading-tight">{s.value}</p>
                  <p className="text-xs text-gray-500">{s.label}</p>
                </div>
              </CardContent>
            </Card>
          </Link>
        ))}
      </div>

      <div className="grid lg:grid-cols-3 gap-6">
        <Card className="lg:col-span-2">
          <CardHeader>
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <BadgeCheck className="w-5 h-5 text-blue-600" />
                <h2 className="font-semibold">Awaiting Your Sign-off</h2>
              </div>
              <Link href="/result-approval" className="text-sm text-blue-600 hover:underline">
                View all
              </Link>
            </div>
          </CardHeader>
          <CardContent>
            {data.awaiting_approval.length ? (
              <div className="space-y-2">
                {data.awaiting_approval.map((exam) => (
                  <div
                    key={exam.id}
                    className="flex items-center justify-between gap-3 p-3 rounded-lg border border-gray-100"
                  >
                    <div className="min-w-0">
                      <p className="text-sm font-medium truncate">{exam.name}</p>
                      <p className="text-xs text-gray-500">
                        {exam.class_name || "Class?"} · {formatDate(exam.start_date)} - {formatDate(exam.end_date)} ·{" "}
                        {exam.results} results
                      </p>
                    </div>
                    <div className="flex items-center gap-2 shrink-0">
                      <Badge variant="warning">awaiting approval</Badge>
                      <Link href="/result-approval" className="text-sm text-blue-600 hover:underline">
                        Review
                      </Link>
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-sm text-gray-400 py-6 text-center">
                Nothing is waiting for approval - compile a result first
              </p>
            )}
          </CardContent>
        </Card>

        <div className="space-y-6">
          <Card>
            <CardHeader>
              <div className="flex items-center gap-2">
                <GraduationCap className="w-5 h-5 text-purple-600" />
                <h2 className="font-semibold">Quick Actions</h2>
              </div>
            </CardHeader>
            <CardContent className="flex flex-col gap-2">
              {quickActions.length ? (
                quickActions.map((a) => (
                  <Link
                    key={a.key}
                    href={a.href}
                    className="flex items-center gap-2 rounded-lg border border-gray-300 bg-white px-3 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50 transition-colors"
                  >
                    <a.icon className="w-4 h-4 text-gray-500" />
                    {a.label}
                  </Link>
                ))
              ) : (
                <p className="text-sm text-gray-400">No actions available for your role</p>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <CalendarClock className="w-5 h-5 text-amber-600" />
                  <h2 className="font-semibold">Upcoming Exams</h2>
                </div>
                <Link href="/exams" className="text-sm text-blue-600 hover:underline">
                  View all
                </Link>
              </div>
            </CardHeader>
            <CardContent>
              {data.upcoming_exams.length ? (
                <div className="space-y-2">
                  {data.upcoming_exams.map((exam) => (
                    <Link
                      key={exam.id}
                      href={`/exams/${exam.id}`}
                      className="flex items-center justify-between gap-3 p-2 rounded-lg hover:bg-gray-50"
                    >
                      <div className="min-w-0">
                        <p className="text-sm font-medium truncate">{exam.name}</p>
                        <p className="text-xs text-gray-500">
                          {exam.class_name || "Class?"} · {formatDate(exam.start_date)}
                        </p>
                      </div>
                      <Badge variant={exam.is_published ? "success" : "neutral"}>
                        {exam.is_published ? "published" : "open"}
                      </Badge>
                    </Link>
                  ))}
                </div>
              ) : (
                <p className="text-sm text-gray-400 py-4 text-center">No upcoming exams</p>
              )}
            </CardContent>
          </Card>
        </div>
      </div>

      <div className="grid lg:grid-cols-2 gap-6">
        <Card>
          <CardHeader>
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <FileCheck2 className="w-5 h-5 text-teal-600" />
                <h2 className="font-semibold">Recent Award Sheets</h2>
              </div>
              <Link href="/award-sheets" className="text-sm text-blue-600 hover:underline">
                View all
              </Link>
            </div>
          </CardHeader>
          <CardContent>
            {data.recent_sheets.length ? (
              <div className="space-y-2">
                {data.recent_sheets.map((sheet) => (
                  <Link
                    key={sheet.id}
                    href={`/award-sheets?exam_id=${sheet.exam_id}`}
                    className="flex items-center justify-between gap-3 p-2 rounded-lg hover:bg-gray-50"
                  >
                    <div className="min-w-0">
                      <p className="text-sm font-medium truncate">
                        {sheet.subject_name || "Subject"} - {sheet.section_name || "Section"}
                      </p>
                      <p className="text-xs text-gray-500 truncate">
                        {sheet.exam_name || "Exam"}
                        {sheet.teacher_name ? ` · ${sheet.teacher_name}` : ""}
                      </p>
                    </div>
                    <Badge variant={sheet.status === "verified" ? "success" : sheet.status === "submitted" ? "warning" : "neutral"}>
                      {sheet.status}
                    </Badge>
                  </Link>
                ))}
              </div>
            ) : (
              <p className="text-sm text-gray-400 py-6 text-center">No award sheets yet</p>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <div className="flex items-center gap-2">
              <AlertTriangle className="w-5 h-5 text-orange-600" />
              <h2 className="font-semibold">Needs Your Attention</h2>
            </div>
          </CardHeader>
          <CardContent className="space-y-2">
            {[
              { label: "Award sheets waiting to be verified", value: k.sheets_pending, href: "/award-sheets", perm: "view_awardsheet" },
              { label: "Corrections requested by teachers", value: k.corrections_pending, href: "/marks-monitor", perm: "view_awardsheet" },
              { label: "Results waiting for your sign-off", value: k.exams_awaiting_approval, href: "/result-approval", perm: "approve_result" },
              { label: "Exams with no date sheet yet", value: k.exams_without_date_sheet, href: "/date-sheet", perm: "view_datesheet" },
              { label: "Date sheets still in draft", value: k.date_sheet_draft, href: "/date-sheet", perm: "view_datesheet" },
            ]
              .filter((row) => can(row.perm))
              .map((row) => (
                <Link
                  key={row.label}
                  href={row.href}
                  className="flex items-center justify-between gap-3 p-3 rounded-lg border border-gray-100 hover:bg-gray-50"
                >
                  <span className="flex items-center gap-2 text-sm text-gray-600">
                    <ClipboardCheck className="w-4 h-4 text-gray-400" />
                    {row.label}
                  </span>
                  <Badge variant={row.value > 0 ? "warning" : "success"}>{row.value}</Badge>
                </Link>
              ))}
            {k.sheets_pending === 0 && k.exams_awaiting_approval === 0 && k.exams_without_date_sheet === 0 && (
              <p className="flex items-center justify-center gap-2 pt-2 text-sm text-green-700">
                <CheckCircle2 className="w-4 h-4" />
                Nothing is queued up
              </p>
            )}
          </CardContent>
        </Card>
      </div>

      <p className="flex items-center gap-2 text-xs text-gray-400">
        <Megaphone className="w-3.5 h-3.5" />
        Fees, salaries, users, school settings and admissions stay with their own desks - this portal never changes them.
      </p>
    </div>
  )
}
