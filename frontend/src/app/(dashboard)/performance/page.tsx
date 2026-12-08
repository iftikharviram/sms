"use client"

import { useState } from "react"
import Link from "next/link"
import { useQuery } from "@tanstack/react-query"
import { classesApi, studentsApi } from "@/lib/api"
import { usePermission } from "@/lib/auth"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import Select from "@/components/ui/select"
import { Spinner } from "@/components/ui/spinner"
import { PermissionGate } from "@/components/permission-gate"
import type { SchoolClass, StudentPerformance } from "@/lib/types"
import { AlertTriangle, TrendingUp } from "lucide-react"

function pct(value: number | null, suffix = "%") {
  return value === null || value === undefined ? "-" : `${value}${suffix}`
}

function attendanceBadge(value: number | null) {
  if (value === null) return <Badge variant="neutral">No records</Badge>
  if (value >= 90) return <Badge variant="success">{value}%</Badge>
  if (value >= 75) return <Badge variant="warning">{value}%</Badge>
  return <Badge variant="danger">{value}%</Badge>
}

/**
 * The teacher's watchlist: attendance, published-exam average, homework
 * completion, discipline penalties and open AI risk alerts for every student
 * they teach - so "who needs extra support" is one screen, not five.
 */
function PerformanceWatchlist() {
  const [classId, setClassId] = useState("")
  const { roleName } = usePermission()
  const isAdmin = roleName === "Admin"

  const classesQ = useQuery({
    queryKey: ["classes"],
    queryFn: () => classesApi.list({ limit: 200 }).then((r) => r.data as SchoolClass[]),
    enabled: isAdmin,
  })

  const perfQ = useQuery({
    queryKey: ["students", "performance", classId],
    queryFn: () =>
      studentsApi
        .performance(classId ? { class_id: Number(classId) } : undefined)
        .then((r) => r.data as StudentPerformance[]),
  })

  if (perfQ.isLoading) return <Spinner />
  const rows = perfQ.data ?? []
  const needingSupport = rows.filter((r) => r.open_risk_alerts > 0 || (r.attendance_percentage ?? 100) < 75)

  return (
    <div className="space-y-6">
      {isAdmin && (
        <Card>
          <CardContent className="flex flex-wrap items-end gap-3 py-4">
            <div className="w-full sm:w-64">
              <Select
                label="Class"
                placeholder="All classes"
                value={classId}
                onChange={(e) => setClassId(e.target.value)}
                options={(classesQ.data ?? []).map((c) => ({ value: c.id, label: c.name }))}
              />
            </div>
          </CardContent>
        </Card>
      )}

      {needingSupport.length > 0 && (
        <div className="flex items-center gap-3 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">
          <AlertTriangle className="w-4 h-4 shrink-0" />
          <span>
            {needingSupport.length} student{needingSupport.length === 1 ? "" : "s"} may need additional support (low
            attendance or an open risk alert).
          </span>
        </div>
      )}

      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <TrendingUp className="w-5 h-5 text-blue-600" />
            <h2 className="font-semibold">Student Performance</h2>
          </div>
        </CardHeader>
        <CardContent className="p-0">
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="text-left text-gray-500 border-b">
                  <th className="px-4 py-2 font-medium">Student</th>
                  <th className="px-4 py-2 font-medium">Class</th>
                  <th className="px-4 py-2 font-medium">Attendance</th>
                  <th className="px-4 py-2 font-medium">Exam Average</th>
                  <th className="px-4 py-2 font-medium">Homework</th>
                  <th className="px-4 py-2 font-medium">Penalties</th>
                  <th className="px-4 py-2 font-medium">Risk Alerts</th>
                  <th className="px-4 py-2 font-medium" />
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => (
                  <tr key={row.id} className="border-b last:border-0 hover:bg-gray-50">
                    <td className="px-4 py-2.5">
                      <p className="font-medium">
                        {row.first_name} {row.last_name}
                      </p>
                      <p className="text-xs text-gray-500">{row.student_no}</p>
                    </td>
                    <td className="px-4 py-2.5 text-gray-500">
                      {row.class_name || "-"}
                      {row.section_name ? ` - ${row.section_name}` : ""}
                    </td>
                    <td className="px-4 py-2.5">
                      {attendanceBadge(row.attendance_percentage)}
                      <span className="ml-1 text-xs text-gray-400">
                        {row.attendance_total ? `${row.attendance_absent}/${row.attendance_total} absent` : ""}
                      </span>
                    </td>
                    <td className="px-4 py-2.5">
                      {row.results_count ? (
                        <span className="font-medium">{pct(row.average_percentage)}</span>
                      ) : (
                        <span className="text-gray-400">-</span>
                      )}
                      <span className="ml-1 text-xs text-gray-400">{row.results_count ? `${row.results_count} exams` : ""}</span>
                    </td>
                    <td className="px-4 py-2.5">
                      <span className={row.homework_submitted < row.homework_assigned ? "text-amber-600 font-medium" : "font-medium"}>
                        {row.homework_submitted}/{row.homework_assigned}
                      </span>
                    </td>
                    <td className="px-4 py-2.5">
                      {row.penalties ? <Badge variant="warning">{row.penalties}</Badge> : <span className="text-gray-400">0</span>}
                    </td>
                    <td className="px-4 py-2.5">
                      {row.open_risk_alerts ? (
                        <Badge variant="danger">{row.open_risk_alerts} open</Badge>
                      ) : (
                        <span className="text-gray-400">-</span>
                      )}
                    </td>
                    <td className="px-4 py-2.5 text-right">
                      <Link href={`/students/${row.id}`} className="text-blue-600 hover:underline text-xs">
                        Open
                      </Link>
                    </td>
                  </tr>
                ))}
                {rows.length === 0 && (
                  <tr>
                    <td colSpan={8} className="px-4 py-8 text-center text-gray-400">
                      No students to show yet
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </CardContent>
      </Card>
    </div>
  )
}

export default function StudentPerformancePage() {
  return (
    <PermissionGate codename="view_student">
      <div className="space-y-6">
        <div>
          <h1 className="text-2xl font-bold">Student Performance</h1>
          <p className="text-sm text-gray-500 mt-1">
            Attendance, results, homework and flags for the students you teach. Detailed histories open from a row.
          </p>
        </div>
        <PerformanceWatchlist />
      </div>
    </PermissionGate>
  )
}
