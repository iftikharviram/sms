"use client"

import { useState } from "react"
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query"
import { leaveApplicationsApi, studentsApi, attendanceApi } from "@/lib/api"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import Select from "@/components/ui/select"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { apiErrorMessage, formatDate } from "@/lib/utils"
import type { MyChild, LeaveApplication } from "@/lib/types"
import { CalendarPlus, Send, XCircle } from "lucide-react"
import { toast } from "sonner"

export function LeaveStatusBadge({ status }: { status: string }) {
  const colors: Record<string, string> = {
    pending: "bg-yellow-100 text-yellow-800",
    approved: "bg-green-100 text-green-800",
    rejected: "bg-red-100 text-red-800",
    cancelled: "bg-gray-100 text-gray-800",
  }
  return <Badge className={colors[status] || "bg-gray-100 text-gray-800"}>{status.charAt(0).toUpperCase() + status.slice(1)}</Badge>
}

export function ParentLeavePortal() {
  const queryClient = useQueryClient()
  const [studentId, setStudentId] = useState("")
  const [fromDate, setFromDate] = useState("")
  const [toDate, setToDate] = useState("")
  const [reason, setReason] = useState("")

  const { data: children, isLoading: childrenLoading } = useQuery({
    queryKey: ["my-children"],
    queryFn: () => studentsApi.myChildren().then(r => r.data as MyChild[]),
  })

  const { data: applications } = useQuery({
    queryKey: ["my-leaves"],
    queryFn: () => leaveApplicationsApi.my().then(r => r.data as LeaveApplication[]),
  })

  const applyMutation = useMutation({
    mutationFn: (data: unknown) => leaveApplicationsApi.create(data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["my-leaves"] })
      toast.success("Leave application submitted")
      setFromDate(""); setToDate(""); setReason("")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to apply")),
  })

  const cancelMutation = useMutation({
    mutationFn: (id: number) => leaveApplicationsApi.cancel(id),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ["my-leaves"] }); toast.success("Application cancelled") },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to cancel")),
  })

  if (childrenLoading) return <Spinner />

  if (!children?.length) {
    return (
      <Card><CardContent className="py-10 text-center text-gray-500">No children linked to this account</CardContent></Card>
    )
  }

  const submit = () => {
    if (!studentId || !fromDate || !toDate || !reason.trim()) {
      toast.error("Please fill all fields")
      return
    }
    if (fromDate > toDate) {
      toast.error("From date must be before to date")
      return
    }
    applyMutation.mutate({ student_id: Number(studentId), from_date: fromDate, to_date: toDate, reason: reason.trim() })
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold">Apply Leave</h1>
        <p className="text-sm text-gray-500 mt-1">Submit a leave application for your child. The class teacher will review it.</p>
      </div>

      <Card>
        <CardHeader><h2 className="font-semibold"><CalendarPlus className="w-4 h-4 inline mr-2" />New Application</h2></CardHeader>
        <CardContent className="space-y-4">
          <Select
            label="Student"
            options={children.map(c => ({ value: c.id, label: `${c.first_name} ${c.last_name} (${c.class_name || ""} - ${c.section_name || ""})` }))}
            placeholder="Select your child"
            value={studentId}
            onChange={(e) => setStudentId(e.target.value)}
          />
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <Input label="From Date" type="date" value={fromDate} onChange={(e) => setFromDate(e.target.value)} />
            <Input label="To Date" type="date" value={toDate} onChange={(e) => setToDate(e.target.value)} />
          </div>
          <Input label="Reason" value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. Student is sick and cannot attend school" />
          <Button onClick={submit} loading={applyMutation.isPending}><Send className="w-4 h-4 mr-2" /> Submit Application</Button>
        </CardContent>
      </Card>

      <Card>
        <CardHeader><h2 className="font-semibold">Application History</h2></CardHeader>
        <CardContent className="p-0 overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="text-left text-gray-500 border-b">
                <th className="px-4 py-2 font-medium">Student</th>
                <th className="px-4 py-2 font-medium">Dates</th>
                <th className="px-4 py-2 font-medium">Reason</th>
                <th className="px-4 py-2 font-medium">Status</th>
                <th className="px-4 py-2 font-medium">Review</th>
                <th className="px-4 py-2 font-medium text-right">Actions</th>
              </tr>
            </thead>
            <tbody>
              {applications?.map((a) => (
                <tr key={a.id} className="border-b last:border-0 hover:bg-gray-50">
                  <td className="px-4 py-3">{a.student_name}<span className="block text-xs text-gray-400">{a.student_no}</span></td>
                  <td className="px-4 py-3">{formatDate(a.from_date)} → {formatDate(a.to_date)}</td>
                  <td className="px-4 py-3 text-gray-700 max-w-xs">{a.reason}</td>
                  <td className="px-4 py-3"><LeaveStatusBadge status={a.status} /></td>
                  <td className="px-4 py-3 text-xs text-gray-600">
                    {a.reviewer_name && <span className="block">{a.reviewer_name}</span>}
                    {a.review_remarks && <span className="block text-gray-400">{a.review_remarks}</span>}
                  </td>
                  <td className="px-4 py-3 text-right">
                    {a.status === "pending" && (
                      <Button size="sm" variant="outline" onClick={() => cancelMutation.mutate(a.id)}>
                        <XCircle className="w-3 h-3 mr-1" /> Cancel
                      </Button>
                    )}
                  </td>
                </tr>
              ))}
              {!applications?.length && <tr><td colSpan={6} className="text-center text-gray-400 py-6">No leave applications yet</td></tr>}
            </tbody>
          </table>
        </CardContent>
      </Card>
    </div>
  )
}

export function StudentAttendanceSummaryCard({ studentId }: { studentId: number }) {
  const { data: report } = useQuery({
    queryKey: ["my-attendance-summary", studentId],
    queryFn: () => attendanceApi.studentReport(studentId).then(r => r.data),
    enabled: !!studentId,
  })
  if (!report) return null
  return (
    <Card>
      <CardContent className="py-3 flex flex-wrap gap-3 text-sm text-gray-600">
        <span><Badge variant="success">Present: {report.present}</Badge></span>
        <span><Badge variant="danger">Absent: {report.absent}</Badge></span>
        <span><Badge variant="warning">Late: {report.late}</Badge></span>
        <span><Badge variant="info">Leave: {report.leave}</Badge></span>
        <span className="ml-auto font-medium">Attendance: {report.percentage}%</span>
      </CardContent>
    </Card>
  )
}