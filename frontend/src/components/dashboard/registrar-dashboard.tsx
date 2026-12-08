"use client"

import Link from "next/link"
import { useQuery } from "@tanstack/react-query"
import { registrarApi } from "@/lib/api"
import { usePermission } from "@/lib/auth"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { formatDate } from "@/lib/utils"
import type { RegistrarDashboard } from "@/lib/types"
import {
  AlertTriangle,
  ArrowRightLeft,
  BadgeCheck,
  BarChart3,
  ClipboardCheck,
  FileCheck2,
  Inbox,
  LayoutGrid,
  Megaphone,
  PhoneCall,
  ScrollText,
  TrendingUp,
  UserCheck,
  UserPlus,
  Users,
  UserX,
} from "lucide-react"

/** The seven things a registrar does from the landing page. */
const QUICK_ACTIONS = [
  { key: "inquiry", label: "Record an Inquiry", href: "/admission-inquiries", icon: PhoneCall, perm: "create_admissioninquiry" },
  { key: "admit", label: "Admit a Student", href: "/admissions/new", icon: UserPlus, perm: "create_admission" },
  { key: "records", label: "Student Records", href: "/students", icon: Users, perm: "view_student" },
  { key: "allocate", label: "Allocate Sections", href: "/allocations", icon: LayoutGrid, perm: "manage_studentallocation" },
  { key: "documents", label: "Verify Documents", href: "/student-documents", icon: FileCheck2, perm: "view_studentdocument" },
  { key: "transfer", label: "Request a Transfer", href: "/transfers", icon: ArrowRightLeft, perm: "create_studenttransfer" },
  { key: "reports", label: "Admission Reports", href: "/registrar-reports", icon: BarChart3, perm: "view_report" },
]

/**
 * The registrar's landing page: the eight numbers that say how full the
 * admission pipeline is right now (inquiries in, applications waiting,
 * documents to verify, students to place, exits this session), the queues
 * that need a decision today, and the buttons that start each job.
 *
 * The approval flag is shown read-only: whether the Registrar may approve an
 * admission themselves or the Principal must sign is the school's setting,
 * not this page's.
 */
export function RegistrarDashboard() {
  const { can } = usePermission()

  const { data, isLoading, isError } = useQuery({
    queryKey: ["registrar-dashboard"],
    queryFn: () => registrarApi.dashboard().then((r) => r.data as RegistrarDashboard),
    refetchOnWindowFocus: false,
  })

  if (isLoading && !data) return <Spinner />
  if (isError || !data) {
    return (
      <Card>
        <CardContent className="py-10 text-center text-sm text-gray-500">
          The registrar dashboard could not be loaded yet - try refreshing.
        </CardContent>
      </Card>
    )
  }

  const needsApproval = data.config?.admission_requires_approval

  const stats = [
    { label: "Total Students", value: data.total_students, icon: Users, color: "bg-blue-500", href: "/students" },
    { label: "New Admissions This Month", value: data.new_admissions_this_month, icon: UserCheck, color: "bg-green-500", href: "/students" },
    { label: "Pending Inquiries", value: data.pending_inquiries, icon: Inbox, color: "bg-amber-500", href: "/admission-inquiries" },
    { label: "Applications Awaiting Review", value: data.applications_pending, icon: ScrollText, color: "bg-purple-500", href: "/admissions" },
    { label: "Documents Pending", value: data.documents_pending, icon: FileCheck2, color: "bg-orange-500", href: "/student-documents" },
    { label: "Awaiting Class Allocation", value: data.awaiting_allocation, icon: LayoutGrid, color: "bg-indigo-500", href: "/allocations" },
    { label: "Recently Admitted", value: data.recent_students.length, icon: UserCheck, color: "bg-teal-500", href: "/students" },
    { label: "Withdrawn", value: data.withdrawn_students, icon: UserX, color: "bg-red-500", href: "/leaving-certificates" },
  ]

  const quickActions = QUICK_ACTIONS.filter((a) => can(a.perm))

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-gray-900">Registrar Dashboard</h1>
          <p className="text-sm text-gray-500 mt-1">
            {needsApproval
              ? "Admissions on this campus need Principal approval before enrollment"
              : "The Registrar may approve admissions directly on this campus"}
          </p>
        </div>
        <Badge variant={needsApproval ? "warning" : "success"}>
          {needsApproval ? "Principal approval required" : "Registrar may approve"}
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
                <ScrollText className="w-5 h-5 text-blue-600" />
                <h2 className="font-semibold">Applications Awaiting Review</h2>
              </div>
              <Link href="/admissions" className="text-sm text-blue-600 hover:underline">
                View all
              </Link>
            </div>
          </CardHeader>
          <CardContent>
            {data.pending_applications.length ? (
              <div className="space-y-2">
                {data.pending_applications.map((app) => (
                  <Link
                    key={app.id}
                    href={`/admissions/${app.id}`}
                    className="flex items-center justify-between gap-3 p-3 rounded-lg border border-gray-100 hover:bg-gray-50"
                  >
                    <div className="min-w-0">
                      <p className="text-sm font-medium truncate">{app.name}</p>
                      <p className="text-xs text-gray-500">
                        {app.admission_number || "No admission number yet"}
                        {app.updated_at ? ` · updated ${formatDate(app.updated_at)}` : ""}
                      </p>
                    </div>
                    <Badge variant={app.status === "submitted" ? "warning" : "info"}>{app.status.replace("_", " ")}</Badge>
                  </Link>
                ))}
              </div>
            ) : (
              <p className="text-sm text-gray-400 py-6 text-center">No applications waiting - the queue is clear</p>
            )}
          </CardContent>
        </Card>

        <div className="space-y-6">
          <Card>
            <CardHeader>
              <div className="flex items-center gap-2">
                <BadgeCheck className="w-5 h-5 text-purple-600" />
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
                  <PhoneCall className="w-5 h-5 text-amber-600" />
                  <h2 className="font-semibold">Recent Inquiries</h2>
                </div>
                <Link href="/admission-inquiries" className="text-sm text-blue-600 hover:underline">
                  View all
                </Link>
              </div>
            </CardHeader>
            <CardContent>
              {data.recent_inquiries.length ? (
                <div className="space-y-2">
                  {data.recent_inquiries.map((inq) => (
                    <Link
                      key={inq.id}
                      href="/admission-inquiries"
                      className="flex items-center justify-between gap-2 p-2 rounded-lg hover:bg-gray-50"
                    >
                      <div className="min-w-0">
                        <p className="text-sm font-medium truncate">{inq.student_name}</p>
                        <p className="text-xs text-gray-500 truncate">
                          {inq.guardian_name || "No guardian"}
                          {inq.contact_number ? ` · ${inq.contact_number}` : ""}
                        </p>
                      </div>
                      <Badge variant={inq.status === "new" ? "warning" : "info"}>{inq.status.replace("_", " ")}</Badge>
                    </Link>
                  ))}
                </div>
              ) : (
                <p className="text-sm text-gray-400 py-4 text-center">No inquiries yet</p>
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
                <Users className="w-5 h-5 text-blue-600" />
                <h2 className="font-semibold">Recently Admitted</h2>
              </div>
              <Link href="/students" className="text-sm text-blue-600 hover:underline">
                View all
              </Link>
            </div>
          </CardHeader>
          <CardContent>
            {data.recent_students.length ? (
              <div className="space-y-2">
                {data.recent_students.map((s) => (
                  <Link
                    key={s.id}
                    href={`/students/${s.id}`}
                    className="flex items-center justify-between gap-3 p-2 rounded-lg hover:bg-gray-50"
                  >
                    <div className="min-w-0">
                      <p className="text-sm font-medium truncate">{s.name}</p>
                      <p className="text-xs text-gray-500 truncate">
                        {s.admission_number || s.student_id}
                        {s.class_name ? ` · ${s.class_name}${s.section_name ? ` - ${s.section_name}` : ""}` : " · not placed yet"}
                      </p>
                    </div>
                    {s.admission_date && <span className="text-xs text-gray-400 shrink-0">{formatDate(s.admission_date)}</span>}
                  </Link>
                ))}
              </div>
            ) : (
              <p className="text-sm text-gray-400 py-6 text-center">No students yet</p>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <div className="flex items-center gap-2">
              <TrendingUp className="w-5 h-5 text-indigo-600" />
              <h2 className="font-semibold">Needs Your Attention</h2>
            </div>
          </CardHeader>
          <CardContent className="space-y-2">
            {[
              { label: "Inquiries waiting to be contacted", value: data.pending_inquiries, href: "/admission-inquiries", perm: "view_admissioninquiry", icon: PhoneCall },
              { label: "Documents waiting to be verified", value: data.documents_pending, href: "/student-documents", perm: "view_studentdocument", icon: FileCheck2 },
              { label: "Students without a section", value: data.awaiting_allocation, href: "/allocations", perm: "view_class", icon: LayoutGrid },
              { label: "Withdrawn or transferred students", value: data.withdrawn_students, href: "/leaving-certificates", perm: "view_studentwithdrawal", icon: UserX },
            ]
              .filter((row) => can(row.perm))
              .map((row) => (
                <Link
                  key={row.label}
                  href={row.href}
                  className="flex items-center justify-between gap-3 p-3 rounded-lg border border-gray-100 hover:bg-gray-50"
                >
                  <span className="flex items-center gap-2 text-sm text-gray-600">
                    <row.icon className="w-4 h-4 text-gray-400" />
                    {row.label}
                  </span>
                  <Badge variant={row.value > 0 ? "warning" : "success"}>{row.value}</Badge>
                </Link>
              ))}
            {data.documents_pending === 0 && data.awaiting_allocation === 0 && data.pending_inquiries === 0 && (
              <p className="flex items-center justify-center gap-2 pt-2 text-sm text-green-700">
                <ClipboardCheck className="w-4 h-4" />
                Nothing is queued up
              </p>
            )}
          </CardContent>
        </Card>
      </div>

      <p className="flex items-center gap-2 text-xs text-gray-400">
        <Megaphone className="w-3.5 h-3.5" />
        Financial clearance, fee collection and salary records stay with the Accountant - this dashboard never changes them.
        {data.withdrawn_students > 0 && (
          <span className="flex items-center gap-1 ml-auto text-gray-500">
            <AlertTriangle className="w-3.5 h-3.5" />
            Withdrawn students keep their academic and financial history
          </span>
        )}
      </p>
    </div>
  )
}
