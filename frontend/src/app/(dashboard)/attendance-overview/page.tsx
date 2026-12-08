"use client"

import { useState } from "react"
import { useQuery } from "@tanstack/react-query"
import { registrarApi } from "@/lib/api"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import { Spinner } from "@/components/ui/spinner"
import { PermissionGate } from "@/components/permission-gate"
import { ClipboardCheck, Eye } from "lucide-react"

interface AttendanceOverview {
  month: string
  sessions: number
  overall: {
    present: number
    absent: number
    late: number
    leave: number
    marked: number
    percentage: number | null
  }
  sections: {
    section_id: number
    section_name: string | null
    class_name: string | null
    days: number
    present: number
    absent: number
    late: number
    leave: number
    marked: number
    percentage: number | null
  }[]
}

/** The current month as `YYYY-MM`. */
const thisMonth = () => new Date().toISOString().slice(0, 7)

/**
 * Attendance, read-only: how each section is tracking this month. Marking
 * stays with the teachers - this screen exists so the registrar can quote
 * attendance on a transfer or leaving certificate without touching a single
 * mark.
 */
function AttendanceOverviewPageInner() {
  const [month, setMonth] = useState(thisMonth())

  const { data, isLoading, isError } = useQuery({
    queryKey: ["registrar-attendance-overview", month],
    queryFn: () => registrarApi.attendanceOverview({ month }).then((r) => r.data as AttendanceOverview),
    retry: false,
  })

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">Attendance Overview</h1>
          <p className="text-sm text-gray-500 mt-1">Read-only summary per section - marking belongs to teachers</p>
        </div>
        <label className="flex items-center gap-2 text-sm text-gray-600">
          Month
          <input
            type="month"
            value={month}
            onChange={(e) => setMonth(e.target.value || thisMonth())}
            className="rounded-lg border border-gray-300 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
            aria-label="Pick a month"
          />
        </label>
      </div>

      {isLoading && <Spinner />}

      {isError && (
        <Card>
          <CardContent className="py-10 text-center text-sm text-gray-500">
            That month could not be read - months look like 2026-11.
          </CardContent>
        </Card>
      )}

      {data && !isLoading && (
        <>
          <div className="grid grid-cols-2 lg:grid-cols-5 gap-4">
            {[
              { label: "Present", value: data.overall.present, cls: "text-green-600" },
              { label: "Absent", value: data.overall.absent, cls: "text-red-600" },
              { label: "Late", value: data.overall.late, cls: "text-amber-600" },
              { label: "On leave", value: data.overall.leave, cls: "text-blue-600" },
              {
                label: "Attendance %",
                value: data.overall.percentage != null ? `${data.overall.percentage}%` : "-",
                cls: "text-gray-900",
              },
            ].map((s) => (
              <Card key={s.label}>
                <CardContent className="py-4">
                  <p className={`text-2xl font-bold ${s.cls}`}>{s.value}</p>
                  <p className="text-xs text-gray-500 mt-0.5">{s.label}</p>
                </CardContent>
              </Card>
            ))}
          </div>

          <Card>
            <CardHeader>
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <ClipboardCheck className="w-5 h-5 text-blue-600" />
                  <h2 className="font-semibold">
                    Section-wise · {data.month} · {data.sessions} day{data.sessions === 1 ? "" : "s"} marked
                  </h2>
                </div>
                <Eye className="w-4 h-4 text-gray-400" />
              </div>
            </CardHeader>
            <CardContent className="p-0">
              <div className="overflow-x-auto">
                <table className="w-full min-w-[760px]">
                  <thead className="bg-gray-50 border-b">
                    <tr>
                      <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Section</th>
                      <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Days</th>
                      <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Present</th>
                      <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Absent</th>
                      <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Late</th>
                      <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Leave</th>
                      <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Rate</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-gray-100">
                    {data.sections.map((row) => (
                      <tr key={row.section_id} className="hover:bg-gray-50">
                        <td className="px-6 py-3 text-sm font-medium">
                          {row.class_name ?? "Class?"} - {row.section_name ?? "Section?"}
                        </td>
                        <td className="px-6 py-3 text-sm text-gray-600 text-right">{row.days}</td>
                        <td className="px-6 py-3 text-sm text-gray-600 text-right">{row.present}</td>
                        <td className="px-6 py-3 text-sm text-gray-600 text-right">{row.absent}</td>
                        <td className="px-6 py-3 text-sm text-gray-600 text-right">{row.late}</td>
                        <td className="px-6 py-3 text-sm text-gray-600 text-right">{row.leave}</td>
                        <td className="px-6 py-3 text-sm text-right">
                          <span
                            className={
                              row.percentage == null
                                ? "text-gray-400"
                                : row.percentage >= 90
                                  ? "text-green-600 font-medium"
                                  : row.percentage >= 75
                                    ? "text-amber-600 font-medium"
                                    : "text-red-600 font-medium"
                            }
                          >
                            {row.percentage != null ? `${row.percentage}%` : "-"}
                          </span>
                        </td>
                      </tr>
                    ))}
                    {!data.sections.length && (
                      <tr>
                        <td colSpan={7} className="px-6 py-12 text-center text-sm text-gray-400">
                          No attendance was marked in {data.month}
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            </CardContent>
          </Card>

          <p className="text-xs text-gray-400">
            This desk never marks or edits attendance - it only reads it, e.g. to quote a student&apos;s record on a
            transfer or leaving certificate.
          </p>
        </>
      )}
    </div>
  )
}

export default function AttendanceOverviewPage() {
  return (
    <PermissionGate codename="view_attendance">
      <AttendanceOverviewPageInner />
    </PermissionGate>
  )
}
