"use client"

import Link from "next/link"
import { useState } from "react"
import { useQuery } from "@tanstack/react-query"
import { principalApi } from "@/lib/api"
import { usePermission } from "@/lib/auth"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import Select from "@/components/ui/select"
import { Spinner } from "@/components/ui/spinner"
import { formatCurrency } from "@/lib/utils"
import type { PrincipalDashboard } from "@/lib/types"
import {
  AlertTriangle,
  ArrowDownRight,
  ArrowUpRight,
  BadgeCheck,
  BookOpenCheck,
  Building2,
  ClipboardCheck,
  FileSpreadsheet,
  GraduationCap,
  HandCoins,
  Inbox,
  TrendingUp,
  Users,
} from "lucide-react"

const PERIODS = [
  { value: "today", label: "Today" },
  { value: "yesterday", label: "Yesterday" },
  { value: "this_week", label: "This Week" },
  { value: "this_month", label: "This Month" },
  { value: "this_year", label: "This Year" },
  { value: "custom", label: "Custom Range" },
]

/**
 * The principal's landing page: one board with the seven answers they open
 * the system for - how the school is performing, whether attendance was
 * taken, where the results stand, how the staff is doing, what the month
 * cost, what is waiting for a signature and where the classrooms are.
 *
 * Read-only by design: every number comes from `/principal/dashboard`
 * (tenant-scoped) and every link is filtered by the login's permissions, so
 * the board never offers a door that returns 403. The decisions themselves
 * live on the pages behind those links.
 */
export function PrincipalDashboard() {
  const { can } = usePermission()
  const [period, setPeriod] = useState("this_month")
  const [fromDate, setFromDate] = useState("")
  const [toDate, setToDate] = useState("")

  const custom = period === "custom"
  const { data, isLoading, isError } = useQuery({
    queryKey: ["principal-dashboard", period, fromDate, toDate],
    queryFn: () =>
      principalApi
        .dashboard({
          period,
          from_date: custom ? fromDate : undefined,
          to_date: custom ? toDate : undefined,
        })
        .then((r) => r.data as PrincipalDashboard),
    refetchOnWindowFocus: false,
    enabled: !custom || (!!fromDate && !!toDate),
  })

  if (isLoading && !data) return <Spinner />
  if (isError || !data) {
    return (
      <Card>
        <CardContent className="py-10 text-center text-sm text-gray-500">
          The principal dashboard could not be loaded yet - try refreshing.
        </CardContent>
      </Card>
    )
  }

  const { kpis, attendance_today: att, queues, academics } = data
  const awaitingSignature = queues.reduce((total, q) => total + q.count, 0)

  const stats = [
    { label: "Active Students", value: kpis.students_active, icon: Users, color: "bg-blue-500", href: "/students" },
    { label: "Teaching Staff", value: kpis.teachers_total, icon: GraduationCap, color: "bg-emerald-500", href: "/teachers" },
    { label: "Attendance Today", value: `${kpis.attendance_pct}%`, icon: ClipboardCheck, color: "bg-teal-500", href: "/attendance-overview" },
    { label: "Exams Published", value: `${kpis.exams_published}/${kpis.exams_total}`, icon: FileSpreadsheet, color: "bg-purple-500", href: "/exams" },
    { label: "Results Awaiting Approval", value: kpis.exams_awaiting_approval, icon: BadgeCheck, color: "bg-amber-500", href: "/result-approval" },
    { label: `Income (${data.period.label})`, value: formatCurrency(kpis.income_month), icon: ArrowUpRight, color: "bg-green-500", href: "/financial-reports" },
    { label: `Expenses (${data.period.label})`, value: formatCurrency(kpis.expenses_month), icon: ArrowDownRight, color: "bg-orange-500", href: "/financial-reports" },
    { label: "Outstanding Fees", value: formatCurrency(kpis.outstanding_fees), icon: AlertTriangle, color: "bg-red-500", href: "/fees" },
  ]

  const quickActions = data.quick_actions.filter((a) => can(a.perm))
  const attendanceRows = [
    { label: "Present", value: att.present, dot: "bg-green-500" },
    { label: "Absent", value: att.absent, dot: "bg-red-500" },
    { label: "Late", value: att.late, dot: "bg-yellow-500" },
    { label: "Leave", value: att.leave, dot: "bg-purple-500" },
    { label: "Excused", value: att.excused, dot: "bg-blue-500" },
  ]

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-gray-900">Principal Dashboard</h1>
          <p className="text-sm text-gray-500 mt-1">
            {data.period.label} · Classes {kpis.classes_total} · Subjects {kpis.subjects_total} · Net{" "}
            <span className={kpis.net_month >= 0 ? "text-green-600" : "text-red-600"}>
              {formatCurrency(kpis.net_month)}
            </span>
          </p>
        </div>
        <div className="flex flex-wrap items-end gap-3">
          <Select
            label="Period"
            options={PERIODS}
            value={period}
            onChange={(e) => setPeriod(e.target.value)}
            className="w-44"
            aria-label="Dashboard period"
          />
          {custom && (
            <>
              <input
                type="date"
                aria-label="From date"
                value={fromDate}
                onChange={(e) => setFromDate(e.target.value)}
                className="rounded-lg border border-gray-300 px-3 py-2 text-sm shadow-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
              />
              <input
                type="date"
                aria-label="To date"
                value={toDate}
                onChange={(e) => setToDate(e.target.value)}
                className="rounded-lg border border-gray-300 px-3 py-2 text-sm shadow-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
              />
            </>
          )}
        </div>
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
                  <p className="text-lg font-bold leading-tight truncate">{s.value}</p>
                  <p className="text-xs text-gray-500 truncate">{s.label}</p>
                </div>
              </CardContent>
            </Card>
          </Link>
        ))}
      </div>

      <div className="grid lg:grid-cols-3 gap-6">
        <Card>
          <CardHeader>
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <ClipboardCheck className="w-5 h-5 text-teal-600" />
                <h2 className="font-semibold">Attendance Today</h2>
              </div>
              <Badge variant={att.total ? (kpis.attendance_pct >= 75 ? "success" : "warning") : "neutral"}>
                {att.total ? `${kpis.attendance_pct}%` : "not taken"}
              </Badge>
            </div>
          </CardHeader>
          <CardContent className="space-y-3">
            {att.total > 0 ? (
              <>
                {attendanceRows.map((row) => (
                  <div key={row.label} className="flex items-center justify-between text-sm">
                    <span className="flex items-center gap-2">
                      <span className={`w-2 h-2 rounded-full ${row.dot}`} /> {row.label}
                    </span>
                    <span className="font-medium">{row.value}</span>
                  </div>
                ))}
                <div className="pt-2 border-t text-sm text-gray-500 text-center">
                  {att.total} marks recorded
                </div>
              </>
            ) : (
              <p className="text-sm text-gray-400">No attendance recorded today yet</p>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <div className="flex items-center gap-2">
              <TrendingUp className="w-5 h-5 text-green-600" />
              <h2 className="font-semibold">Financial Summary</h2>
            </div>
          </CardHeader>
          <CardContent className="space-y-3">
            <div className="flex items-center justify-between text-sm">
              <span>Income</span>
              <span className="font-medium text-green-600">{formatCurrency(kpis.income_month)}</span>
            </div>
            <div className="flex items-center justify-between text-sm">
              <span>Expenses</span>
              <span className="font-medium text-red-600">{formatCurrency(kpis.expenses_month)}</span>
            </div>
            <div className="flex items-center justify-between text-sm">
              <span>Net</span>
              <Badge variant={kpis.net_month >= 0 ? "success" : "danger"}>
                {formatCurrency(kpis.net_month)}
              </Badge>
            </div>
            <div className="flex items-center justify-between text-sm">
              <span>Outstanding fees</span>
              <span className="font-medium text-red-600">{formatCurrency(kpis.outstanding_fees)}</span>
            </div>
            <div className="flex items-center justify-between text-sm">
              <span className="flex items-center gap-1">
                <HandCoins className="w-3.5 h-3.5 text-purple-500" /> Payroll to approve
              </span>
              <Badge variant={kpis.payroll_pending ? "warning" : "neutral"}>{kpis.payroll_pending}</Badge>
            </div>
            <Link
              href="/financial-reports"
              className="block pt-2 border-t text-sm text-blue-600 hover:underline"
            >
              Open financial reports
            </Link>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <div className="flex items-center gap-2">
              <Building2 className="w-5 h-5 text-blue-600" />
              <h2 className="font-semibold">Quick Actions</h2>
            </div>
          </CardHeader>
          <CardContent className="flex flex-col gap-2">
            {quickActions.length ? (
              quickActions.map((a) => (
                <Link
                  key={a.key}
                  href={a.href}
                  className="rounded-lg border border-gray-300 bg-white px-3 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50 transition-colors"
                >
                  {a.label}
                </Link>
              ))
            ) : (
              <p className="text-sm text-gray-400">No actions available for your role</p>
            )}
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Inbox className="w-5 h-5 text-amber-600" />
              <h2 className="font-semibold">Waiting for Your Signature</h2>
            </div>
            <Badge variant={awaitingSignature ? "warning" : "success"}>
              {awaitingSignature} pending
            </Badge>
          </div>
        </CardHeader>
        <CardContent>
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
            {queues
              .filter((q) => can(q.perm))
              .map((q) => (
                <Link
                  key={q.key}
                  href={q.href}
                  className="rounded-lg border border-gray-200 bg-white p-3 hover:bg-gray-50 transition-colors"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-sm font-medium text-gray-700">{q.label}</span>
                    <Badge variant={q.count ? "warning" : "neutral"}>{q.count}</Badge>
                  </div>
                  {q.count > 0 && (
                    <p className="mt-1 text-xs text-amber-700">Needs a decision</p>
                  )}
                </Link>
              ))}
            {!queues.some((q) => can(q.perm)) && (
              <p className="col-span-full text-sm text-gray-400">
                No queues are open to your role
              </p>
            )}
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <BookOpenCheck className="w-5 h-5 text-purple-600" />
              <h2 className="font-semibold">Academic Oversight</h2>
            </div>
            <Link href="/lesson-plans" className="text-sm text-blue-600 hover:underline">
              Lesson plans
            </Link>
          </div>
        </CardHeader>
        <CardContent className="grid grid-cols-2 lg:grid-cols-4 gap-4">
          <Link href="/lesson-plans" className="rounded-lg bg-purple-50 p-3 hover:bg-purple-100 transition-colors">
            <p className="text-xs text-purple-700">Lesson plans completed</p>
            <p className="text-xl font-bold text-purple-700">
              {academics.lesson_plans_completed}/{academics.lesson_plans_total}
            </p>
            <p className="mt-1 text-xs text-purple-600">Syllabus progress per subject</p>
          </Link>
          <Link href="/homework" className="rounded-lg bg-blue-50 p-3 hover:bg-blue-100 transition-colors">
            <p className="text-xs text-blue-700">Active homework</p>
            <p className="text-xl font-bold text-blue-700">
              {academics.homework_active}/{academics.homework_total}
            </p>
            <p className="mt-1 text-xs text-blue-600">School-wide assignments</p>
          </Link>
          <Link href="/attendance-overview" className="rounded-lg bg-teal-50 p-3 hover:bg-teal-100 transition-colors">
            <p className="text-xs text-teal-700">Sections marked today</p>
            <p className="text-xl font-bold text-teal-700">
              {academics.sections_marked_today}/{academics.sections_total}
            </p>
            <p className="mt-1 text-xs text-teal-600">Attendance sheets in by section</p>
          </Link>
          <Link href="/risk-alerts" className="rounded-lg bg-amber-50 p-3 hover:bg-amber-100 transition-colors">
            <p className="text-xs text-amber-700">Open risk alerts</p>
            <p className="text-xl font-bold text-amber-700">{academics.risk_alerts_open}</p>
            <p className="mt-1 text-xs text-amber-600">Students flagged for review</p>
          </Link>
        </CardContent>
      </Card>

      <div className="flex items-center gap-2 text-xs text-gray-400">
        <AlertTriangle className="w-3.5 h-3.5" />
        Read-only board: the numbers come from the same tables the teachers, exam desk and money desk write to.
      </div>
    </div>
  )
}
