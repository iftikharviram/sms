"use client"

import { useState } from "react"
import { useQuery } from "@tanstack/react-query"
import { Link as LinkIcon } from "lucide-react"
import Link from "next/link"
import { attendanceApi, leaveApplicationsApi, studentsApi } from "@/lib/api"
import { useAuth } from "@/lib/auth"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import Select from "@/components/ui/select"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { formatDate } from "@/lib/utils"
import type { LeaveApplication, MyChild } from "@/lib/types"
import { CalendarCheck2, ClipboardCheck } from "lucide-react"

interface ChildAttendanceReport {
  student_id: number
  student_name: string
  total_days: number
  present: number
  absent: number
  late: number
  leave: number
  percentage: number
}

/** Attendance view for students (own) and parents (their children). */
export function SelfAttendancePortal() {
  const { user, loading: authLoading } = useAuth()
  const [childId, setChildId] = useState("")
  const [fromDate, setFromDate] = useState("")
  const [toDate, setToDate] = useState("")
  const isParent = user?.role?.name === "Parent"
  const isStudent = user?.role?.name === "Student"

  const childrenQ = useQuery({
    queryKey: ["my-children"],
    queryFn: () => studentsApi.myChildren().then((r) => r.data as MyChild[]),
    enabled: isParent,
  })

  const meQ = useQuery({
    queryKey: ["my-student-profile"],
    queryFn: () => studentsApi.me().then((r) => r.data as MyChild),
    enabled: !isParent,
  })

  const children: MyChild[] = isParent ? childrenQ.data ?? [] : meQ.data ? [meQ.data] : []
  const selected = children.find((c) => String(c.id) === childId) ?? children[0]
  const studentId = selected?.id

  const reportQ = useQuery({
    queryKey: ["attendance-report", studentId, fromDate, toDate],
    queryFn: () =>
      attendanceApi
        .studentReport(studentId as number, {
          from_date: fromDate || undefined,
          to_date: toDate || undefined,
        })
        .then((r) => r.data as ChildAttendanceReport),
    enabled: !!studentId,
  })

  const leavesQ = useQuery({
    queryKey: ["attendance-leaves", studentId],
    queryFn: () =>
      leaveApplicationsApi.list({ student_id: studentId as number, limit: 50 }).then(
        (r) => r.data as LeaveApplication[]
      ),
    // Students no longer touch the leave module at all - only parents do.
    enabled: !!studentId && !isStudent,
  })

  if (authLoading || (isParent ? childrenQ.isLoading : meQ.isLoading)) return <Spinner />
  if (!studentId) {
    return (
      <Card>
        <CardContent className="py-10 text-center text-gray-500">No student profile linked</CardContent>
      </Card>
    )
  }

  const report = reportQ.data

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">Attendance</h1>
          <p className="text-sm text-gray-500 mt-1">
            {selected?.first_name} {selected?.last_name}
            {selected?.class_name ? ` • ${selected.class_name} - ${selected.section_name}` : ""}
          </p>
        </div>
        {!isStudent && (
          <Link href="/attendance/leave">
            <Button variant="secondary" size="sm">
              <LinkIcon className="w-4 h-4 mr-2" /> Leave Applications
            </Button>
          </Link>
        )}
      </div>

      {children.length > 1 && (
        <Select
          label="Select Child"
          value={String(selected?.id ?? "")}
          onChange={(e) => setChildId(e.target.value)}
          options={children.map((c) => ({
            value: String(c.id),
            label: `${c.first_name} ${c.last_name}${c.class_name ? ` — ${c.class_name} ${c.section_name}` : ""}`,
          }))}
        />
      )}

      <Card>
        <CardHeader className="flex flex-row items-center justify-between">
          <h2 className="font-semibold">
            <CalendarCheck2 className="w-4 h-4 inline mr-2" />Summary
          </h2>
          <div className="flex flex-wrap gap-2">
            <Input
              type="date"
              value={fromDate}
              onChange={(e) => setFromDate(e.target.value)}
              className="!w-auto"
            />
            <Input
              type="date"
              value={toDate}
              onChange={(e) => setToDate(e.target.value)}
              className="!w-auto"
            />
          </div>
        </CardHeader>
        <CardContent>
          {reportQ.isLoading ? (
            <Spinner />
          ) : report ? (
            <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-4 text-center">
              {[
                { label: "Total Days", value: report.total_days },
                { label: "Present", value: report.present },
                { label: "Absent", value: report.absent },
                { label: "Late", value: report.late },
                { label: "Leave", value: report.leave },
                { label: "Percentage", value: `${report.percentage}%` },
              ].map((s) => (
                <div key={s.label} className="rounded-lg border border-gray-100 bg-gray-50 py-4">
                  <div className="text-2xl font-bold">{s.value}</div>
                  <div className="text-xs uppercase tracking-wide text-gray-500 mt-1">{s.label}</div>
                </div>
              ))}
            </div>
          ) : (
            <p className="text-sm text-gray-500 text-center py-4">No attendance recorded yet.</p>
          )}
        </CardContent>
      </Card>

      {!isStudent && (
        <Card>
          <CardHeader>
            <h2 className="font-semibold">
              <ClipboardCheck className="w-4 h-4 inline mr-2" />Leave Applications
            </h2>
          </CardHeader>
          <CardContent className="p-0 overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="text-left text-gray-500 border-b">
                  <th className="px-4 py-2 font-medium">Dates</th>
                  <th className="px-4 py-2 font-medium">Reason</th>
                  <th className="px-4 py-2 font-medium">Status</th>
                  <th className="px-4 py-2 font-medium">Review</th>
                </tr>
              </thead>
              <tbody>
                {(leavesQ.data ?? []).map((a) => (
                  <tr key={a.id} className="border-b last:border-0 hover:bg-gray-50">
                    <td className="px-4 py-3 whitespace-nowrap">
                      {formatDate(a.from_date)} → {formatDate(a.to_date)}
                    </td>
                    <td className="px-4 py-3 text-gray-700 max-w-xs">{a.reason}</td>
                    <td className="px-4 py-3">
                      <Badge
                        variant={
                          a.status === "approved" ? "success" : a.status === "rejected" ? "danger" : "warning"
                        }
                      >
                        {a.status.toUpperCase()}
                      </Badge>
                    </td>
                    <td className="px-4 py-3 text-xs text-gray-600">
                      {a.reviewer_name && <div>{a.reviewer_name}</div>}
                      {a.review_remarks && <div className="text-gray-400">{a.review_remarks}</div>}
                    </td>
                  </tr>
                ))}
                {!leavesQ.isLoading && !(leavesQ.data ?? []).length && (
                  <tr>
                    <td colSpan={4} className="text-center text-gray-400 py-6">
                      No leave applications yet
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </CardContent>
        </Card>
      )}
    </div>
  )
}
