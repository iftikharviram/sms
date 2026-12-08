"use client"

import { useEffect } from "react"
import { useRouter } from "next/navigation"
import { useQuery } from "@tanstack/react-query"
import { dashboardApi } from "@/lib/api"
import { useAuth } from "@/lib/auth"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import { Spinner } from "@/components/ui/spinner"
import { Badge } from "@/components/ui/badge"
import { formatCurrency } from "@/lib/utils"
import {
  Users,
  GraduationCap,
  School,
  BookOpen,
  Calendar,
  Banknote,
  FileSpreadsheet,
  TrendingUp,
  AlertTriangle,
} from "lucide-react"
import Link from "next/link"
import { TeacherDashboard } from "@/components/dashboard/teacher-dashboard"
import { AccountantDashboard } from "@/components/dashboard/accountant-dashboard"
import { PrincipalDashboard } from "@/components/dashboard/principal-dashboard"
import { RegistrarDashboard } from "@/components/dashboard/registrar-dashboard"
import { ExaminerDashboard } from "@/components/dashboard/examiner-dashboard"
import { ReceptionistDashboard } from "@/components/dashboard/receptionist-dashboard"
import { TransportDashboard } from "@/components/dashboard/transport-dashboard"
import { LibraryDashboard } from "@/components/dashboard/library-dashboard"
import { PlatformDashboard } from "@/components/dashboard/platform-dashboard"
import {
  AttendanceDonutCard,
  AttendanceTrendCard,
  EnrollmentCard,
  FeeCollectionCard,
} from "@/components/charts/dashboard-charts"

export default function DashboardPage() {
  const router = useRouter()
  const { user, loading: authLoading } = useAuth()
  // Students have no dashboard: they land on their own profile instead.
  const isStudent = !!user && !user.is_superuser && user.role?.name === "Student"
  // Teachers get their OWN dashboard (assigned classes, not school-wide stats).
  const isTeacher = !!user && !user.is_superuser && user.role?.name === "Teacher"
  // The Accountant gets the financial dashboard; the Principal gets their own
  // school-wide board (performance, staff, results, attendance, money).
  const isAccountant = !!user && !user.is_superuser && user.role?.name === "Accountant"
  const isPrincipal = !!user && !user.is_superuser && user.role?.name === "Principal"
  const isFinanceRole = isAccountant || isPrincipal
  // The Registrar gets the admission pipeline dashboard.
  const isRegistrar = !!user && !user.is_superuser && user.role?.name === "Registrar"
  // The Examination Controller gets the exam pipeline dashboard.
  const isExaminer = !!user && !user.is_superuser && user.role?.name === "Examiner"
  // The Receptionist gets the front-desk dashboard.
  const isReceptionist = !!user && !user.is_superuser && user.role?.name === "Receptionist"
  // The Transport Manager gets the fleet dashboard.
  const isTransportManager = !!user && !user.is_superuser && user.role?.name === "Transport Manager"
  // The Librarian gets the library dashboard.
  const isLibrarian = !!user && !user.is_superuser && user.role?.name === "Librarian"
  // The platform superadmin (school-less superuser) gets the platform dashboard:
  // tenants, MRR, overdue money - never a single school's academic numbers.
  const isPlatformSuper = !!user && user.is_superuser && !user.school_id

  const { data, isLoading } = useQuery({
    queryKey: ["dashboard"],
    queryFn: () => dashboardApi.get().then((r) => r.data),
    enabled:
      !!user &&
      !isStudent &&
      !isTeacher &&
      !isFinanceRole &&
      !isRegistrar &&
      !isExaminer &&
      !isReceptionist &&
      !isTransportManager &&
      !isLibrarian &&
      !isPlatformSuper,
  })

  useEffect(() => {
    if (isStudent) router.replace("/profile")
  }, [isStudent, router])

  if (authLoading || isStudent) return <Spinner />
  if (isPlatformSuper) return <PlatformDashboard />
  if (isTeacher) return <TeacherDashboard />
  if (isPrincipal) return <PrincipalDashboard />
  if (isFinanceRole) return <AccountantDashboard />
  if (isRegistrar) return <RegistrarDashboard />
  if (isExaminer) return <ExaminerDashboard />
  if (isReceptionist) return <ReceptionistDashboard />
  if (isTransportManager) return <TransportDashboard />
  if (isLibrarian) return <LibraryDashboard />
  if (isLoading) return <Spinner />

  const stats = [
    { label: "Students", value: data?.total_students || 0, icon: Users, color: "bg-blue-500" },
    { label: "Teachers", value: data?.total_teachers || 0, icon: GraduationCap, color: "bg-green-500" },
    { label: "Classes", value: data?.total_classes || 0, icon: School, color: "bg-purple-500" },
    { label: "Subjects", value: data?.total_subjects || 0, icon: BookOpen, color: "bg-orange-500" },
  ]

  const att = data?.today_attendance
  const fee = data?.fee_summary
  const exam = data?.exam_summary

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-gray-900">Dashboard</h1>
        <p className="text-gray-500 mt-1">
          {data?.active_academic_year && (
            <span className="inline-flex items-center gap-1">
              <Calendar className="w-4 h-4" />
              Academic Year: {data.active_academic_year}
            </span>
          )}
        </p>
      </div>

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        {stats.map((s) => (
          <Card key={s.label}>
            <CardContent className="flex items-center gap-4 py-5">
              <div className={`${s.color} p-3 rounded-lg`}>
                <s.icon className="w-5 h-5 text-white" />
              </div>
              <div>
                <p className="text-2xl font-bold">{s.value}</p>
                <p className="text-sm text-gray-500">{s.label}</p>
              </div>
            </CardContent>
          </Card>
        ))}
      </div>

      <div className="grid lg:grid-cols-3 gap-6">
        <AttendanceDonutCard summary={att} />

        <Card>
          <CardHeader>
            <div className="flex items-center gap-2">
              <Banknote className="w-5 h-5 text-green-600" />
              <h2 className="font-semibold">Fee Summary</h2>
            </div>
          </CardHeader>
          <CardContent className="space-y-3">
            <div className="flex items-center justify-between text-sm">
              <span>Monthly Collection</span>
              <span className="font-medium text-green-600">{formatCurrency(fee?.monthly_collection)}</span>
            </div>
            <div className="flex items-center justify-between text-sm">
              <span className="flex items-center gap-1">
                <AlertTriangle className="w-3.5 h-3.5 text-red-500" /> Outstanding
              </span>
              <span className="font-medium text-red-600">{formatCurrency(fee?.outstanding)}</span>
            </div>
            <div className="flex items-center justify-between text-sm">
              <span>Paid Invoices</span>
              <span className="font-medium">{fee?.paid_invoices}/{fee?.total_invoices}</span>
            </div>
            <div className="flex items-center justify-between text-sm">
              <span>Overdue</span>
              <Badge variant={fee?.overdue_invoices ? "danger" : "success"}>
                {fee?.overdue_invoices || 0}
              </Badge>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <div className="flex items-center gap-2">
              <FileSpreadsheet className="w-5 h-5 text-purple-600" />
              <h2 className="font-semibold">Exams</h2>
            </div>
          </CardHeader>
          <CardContent className="space-y-3">
            <div className="flex items-center justify-between text-sm">
              <span>Total Exams</span>
              <span className="font-medium">{exam?.total || 0}</span>
            </div>
            <div className="flex items-center justify-between text-sm">
              <span className="flex items-center gap-1">
                <TrendingUp className="w-3.5 h-3.5 text-green-500" /> Published
              </span>
              <span className="font-medium">{exam?.published || 0}</span>
            </div>
            <div className="flex items-center justify-between text-sm">
              <span>Upcoming</span>
              <span className="font-medium">{exam?.upcoming || 0}</span>
            </div>
          </CardContent>
        </Card>
      </div>

      {/* Time series: each card fetches its own endpoint, so one slow
          aggregation never holds up the KPI tiles or the lists below. */}
      <div className="grid lg:grid-cols-2 gap-6">
        <AttendanceTrendCard />
        <FeeCollectionCard />
      </div>

      <EnrollmentCard />

      <div className="grid lg:grid-cols-2 gap-6">
        <Card>
          <CardHeader>
            <div className="flex items-center justify-between">
              <h2 className="font-semibold">Recent Students</h2>
              <Link href="/students" className="text-sm text-blue-600 hover:underline">
                View all
              </Link>
            </div>
          </CardHeader>
          <CardContent>
            {data?.recent_students?.length ? (
              <div className="space-y-3">
                {data.recent_students.map((s: { id: number; title: string; subtitle: string }) => (
                  <Link
                    key={s.id}
                    href={`/students/${s.id}`}
                    className="flex items-center gap-3 p-2 rounded-lg hover:bg-gray-50"
                  >
                    <div className="w-8 h-8 rounded-full bg-blue-100 flex items-center justify-center">
                      <Users className="w-4 h-4 text-blue-600" />
                    </div>
                    <div>
                      <p className="text-sm font-medium">{s.title}</p>
                      <p className="text-xs text-gray-500">{s.subtitle}</p>
                    </div>
                  </Link>
                ))}
              </div>
            ) : (
              <p className="text-sm text-gray-400">No students yet</p>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <div className="flex items-center justify-between">
              <h2 className="font-semibold">Recent Payments</h2>
              <Link href="/fees" className="text-sm text-blue-600 hover:underline">
                View all
              </Link>
            </div>
          </CardHeader>
          <CardContent>
            {data?.recent_payments?.length ? (
              <div className="space-y-3">
                {data.recent_payments.map((p: { id: number; title: string; subtitle: string }) => (
                  <div key={p.id} className="flex items-center gap-3 p-2 rounded-lg">
                    <div className="w-8 h-8 rounded-full bg-green-100 flex items-center justify-center">
                      <Banknote className="w-4 h-4 text-green-600" />
                    </div>
                    <div>
                      <p className="text-sm font-medium">{p.title}</p>
                      <p className="text-xs text-gray-500">{p.subtitle}</p>
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-sm text-gray-400">No payments yet</p>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
