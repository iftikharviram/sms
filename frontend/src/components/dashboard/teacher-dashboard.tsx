"use client"

import Link from "next/link"
import { useQuery } from "@tanstack/react-query"
import { dashboardApi } from "@/lib/api"
import { formatDate } from "@/lib/utils"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import type { TeacherDashboard } from "@/lib/types"
import {
  AlertTriangle,
  Banknote,
  BookOpenCheck,
  CalendarClock,
  ClipboardCheck,
  FileSpreadsheet,
  Megaphone,
  MessagesSquare,
  Users,
} from "lucide-react"

/**
 * What a teacher wants in the first five seconds after login: how many periods
 * today, whose attendance is still missing, homework waiting for a review,
 * the next exams, the latest notice and the day's own timetable - plus the
 * five buttons that start the day's work.
 */
export function TeacherDashboard() {
  const { data, isLoading, isError } = useQuery({
    queryKey: ["dashboard", "teacher"],
    queryFn: () => dashboardApi.teacher().then((r) => r.data as TeacherDashboard),
    refetchOnWindowFocus: false,
  })

  if (isLoading) return <Spinner />
  if (isError || !data) {
    return (
      <Card>
        <CardContent className="py-10 text-center text-sm text-gray-500">
          Your teacher profile is not linked to this login yet - ask the school admin.
        </CardContent>
      </Card>
    )
  }

  const stats = [
    { label: "Today's Classes", value: data.today_classes, icon: CalendarClock, color: "bg-blue-500", href: "/timetable" },
    { label: "Attendance Pending", value: data.attendance_pending, icon: ClipboardCheck, color: "bg-amber-500", href: "/attendance" },
    { label: "Total Students", value: data.total_students, icon: Users, color: "bg-green-500", href: "/my-classes" },
    { label: "Homework Pending", value: data.homework_pending, icon: BookOpenCheck, color: "bg-purple-500", href: "/homework" },
    { label: "Upcoming Exams", value: data.upcoming_exams_count, icon: FileSpreadsheet, color: "bg-indigo-500", href: "/exams" },
    { label: "Notifications", value: data.notices_count, icon: Megaphone, color: "bg-pink-500", href: "/notices" },
  ]

  const quickActions = [
    { label: "Mark Attendance", href: "/attendance", icon: ClipboardCheck },
    { label: "Add Homework", href: "/homework", icon: BookOpenCheck },
    { label: "Enter Examination Marks", href: "/exams", icon: FileSpreadsheet },
    { label: "View Timetable", href: "/timetable", icon: CalendarClock },
    { label: "Send a Class Announcement", href: "/announcements", icon: MessagesSquare },
  ]

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-gray-900">Teacher Dashboard</h1>
        <p className="text-sm text-gray-500 mt-1">
          {data.full_name} · {data.employee_id} · {data.assigned_sections} assigned section
          {data.assigned_sections === 1 ? "" : "s"}
        </p>
      </div>

      <div className="grid grid-cols-2 lg:grid-cols-3 xl:grid-cols-6 gap-4">
        {stats.map((s) => (
          <Link key={s.label} href={s.href}>
            <Card className="hover:shadow-sm transition-shadow h-full">
              <CardContent className="flex items-center gap-3 py-4">
                <div className={`${s.color} p-2.5 rounded-lg shrink-0`}>
                  <s.icon className="w-4 h-4 text-white" />
                </div>
                <div className="min-w-0">
                  <p className="text-xl font-bold leading-tight">{s.value}</p>
                  <p className="text-xs text-gray-500 truncate">{s.label}</p>
                </div>
              </CardContent>
            </Card>
          </Link>
        ))}
      </div>

      <Card>
        <CardHeader>
          <h2 className="font-semibold">Quick Actions</h2>
        </CardHeader>
        <CardContent className="flex flex-wrap gap-3">
          {quickActions.map((a) => (
            <Link
              key={a.href}
              href={a.href}
              className="inline-flex items-center gap-2 rounded-lg border border-gray-300 bg-white px-3 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50 transition-colors"
            >
              <a.icon className="w-4 h-4 text-blue-600" />
              {a.label}
            </Link>
          ))}
        </CardContent>
      </Card>

      <div className="grid lg:grid-cols-3 gap-6">
        <Card className="lg:col-span-2">
          <CardHeader>
            <div className="flex items-center gap-2">
              <CalendarClock className="w-5 h-5 text-blue-600" />
              <h2 className="font-semibold">Today&apos;s Timetable</h2>
            </div>
          </CardHeader>
          <CardContent className="p-0">
            {data.today_timetable.length ? (
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="text-left text-gray-500 border-b">
                      <th className="px-4 py-2 font-medium">Period</th>
                      <th className="px-4 py-2 font-medium">Subject</th>
                      <th className="px-4 py-2 font-medium">Class</th>
                      <th className="px-4 py-2 font-medium">Room</th>
                      <th className="px-4 py-2 font-medium">Time</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.today_timetable.map((p, index) => (
                      <tr key={`${p.period_name}-${index}`} className="border-b last:border-0 hover:bg-gray-50">
                        <td className="px-4 py-2.5 font-medium">{p.period_name}</td>
                        <td className="px-4 py-2.5">{p.subject}</td>
                        <td className="px-4 py-2.5">
                          {p.class_name} - {p.section_name}
                        </td>
                        <td className="px-4 py-2.5 text-gray-500">{p.room || "-"}</td>
                        <td className="px-4 py-2.5 text-gray-500">
                          {p.start_time} - {p.end_time}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="py-8 text-center text-sm text-gray-400">
                No periods scheduled for you today {data.attendance_pending > 0 ? "- attendance is still pending below" : ""}
              </p>
            )}
          </CardContent>
        </Card>

        <div className="space-y-6">
          <Card>
            <CardHeader>
              <div className="flex items-center gap-2">
                <FileSpreadsheet className="w-5 h-5 text-indigo-600" />
                <h2 className="font-semibold">Upcoming Examinations</h2>
              </div>
            </CardHeader>
            <CardContent className="space-y-3">
              {data.upcoming_exams.length ? (
                data.upcoming_exams.map((exam) => (
                  <div key={exam.id} className="flex items-start justify-between gap-2 text-sm border-b border-gray-50 pb-2 last:border-0">
                    <div>
                      <p className="font-medium">{exam.name}</p>
                      <p className="text-xs text-gray-500">
                        {exam.exam_type}
                        {exam.start_date ? ` · from ${formatDate(exam.start_date)}` : ""}
                      </p>
                    </div>
                    <Badge variant={exam.is_published ? "success" : "info"}>
                      {exam.is_published ? "Published" : "Scheduled"}
                    </Badge>
                  </div>
                ))
              ) : (
                <p className="text-sm text-gray-400">No upcoming exams</p>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <Megaphone className="w-5 h-5 text-pink-600" />
                  <h2 className="font-semibold">Notifications</h2>
                </div>
                <Link href="/notices" className="text-sm text-blue-600 hover:underline">
                  View all
                </Link>
              </div>
            </CardHeader>
            <CardContent className="space-y-3">
              {data.notices.length ? (
                data.notices.map((notice) => (
                  <div key={notice.id} className="text-sm border-b border-gray-50 pb-2 last:border-0">
                    <p className="font-medium">{notice.title}</p>
                    <p className="text-xs text-gray-500">{formatDate(notice.created_at)}</p>
                  </div>
                ))
              ) : (
                <p className="text-sm text-gray-400">No school announcements yet</p>
              )}
            </CardContent>
          </Card>
        </div>
      </div>

      {data.attendance_pending > 0 && (
        <div className="flex items-center gap-3 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">
          <AlertTriangle className="w-4 h-4 shrink-0" />
          <span>
            Attendance is not marked yet for {data.attendance_pending} of your sections today.
          </span>
          <Link href="/attendance" className="ml-auto font-medium underline shrink-0">
            Mark now
          </Link>
        </div>
      )}

      <div className="flex items-center gap-2 text-xs text-gray-400">
        <Banknote className="w-3.5 h-3.5" />
        Fees, school settings and staff management stay with the school admin.
      </div>
    </div>
  )
}
