"use client"

import { useState } from "react"
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query"
import { leaveApplicationsApi, studentsApi } from "@/lib/api"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import { Spinner } from "@/components/ui/spinner"
import { LeaveStatusBadge } from "@/components/attendance/parent-leave-portal"
import { apiErrorMessage, formatDate } from "@/lib/utils"
import type { LeaveApplication, MyChild } from "@/lib/types"
import { CalendarPlus, Send, XCircle } from "lucide-react"
import { toast } from "sonner"

/**
 * A student applies for their own leave and tracks it here.
 * The API only ever lets a student touch their own applications: POST /
 * resolves the student from the login, /my is scoped server-side, and cancel
 * refuses anything that is not theirs.
 */
export function StudentLeavePortal() {
  const queryClient = useQueryClient()
  const [fromDate, setFromDate] = useState("")
  const [toDate, setToDate] = useState("")
  const [reason, setReason] = useState("")

  const meQ = useQuery({
    queryKey: ["students", "me"],
    queryFn: () => studentsApi.me().then((r) => r.data as MyChild),
  })

  const myQ = useQuery({
    queryKey: ["my-leaves"],
    queryFn: () => leaveApplicationsApi.my().then((r) => r.data as LeaveApplication[]),
  })

  const applyMutation = useMutation({
    mutationFn: (data: unknown) => leaveApplicationsApi.create(data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["my-leaves"] })
      toast.success("Leave application submitted")
      setFromDate("")
      setToDate("")
      setReason("")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to apply")),
  })

  const cancelMutation = useMutation({
    mutationFn: (id: number) => leaveApplicationsApi.cancel(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["my-leaves"] })
      toast.success("Application cancelled")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to cancel")),
  })

  if (meQ.isLoading) return <Spinner />

  const submit = () => {
    if (!fromDate || !toDate || !reason.trim()) {
      toast.error("Please fill in dates and a reason")
      return
    }
    if (fromDate > toDate) {
      toast.error("From date must be before or equal to to date")
      return
    }
    applyMutation.mutate({
      student_id: meQ.data?.id,
      from_date: fromDate,
      to_date: toDate,
      reason: reason.trim(),
    })
  }

  const applications = myQ.data ?? []
  const pendingCount = applications.filter((a) => a.status === "pending").length

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold">Apply Leave</h1>
        <p className="text-sm text-gray-500 mt-1">
          {meQ.data ? (
            <>
              Leave for <span className="font-medium text-gray-700">{meQ.data.first_name} {meQ.data.last_name}</span>
              {" "}({meQ.data.class_name} - {meQ.data.section_name}). Your class teacher reviews every request.
            </>
          ) : (
            "Your class teacher reviews every request."
          )}
        </p>
      </div>

      <Card>
        <CardHeader>
          <h2 className="font-semibold">
            <CalendarPlus className="w-4 h-4 inline mr-2" />
            New Application
          </h2>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <Input
              label="From Date"
              type="date"
              value={fromDate}
              onChange={(e) => setFromDate(e.target.value)}
            />
            <Input
              label="To Date"
              type="date"
              value={toDate}
              onChange={(e) => setToDate(e.target.value)}
            />
          </div>
          <Input
            label="Reason"
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            placeholder="e.g. I am unwell and need to rest at home"
          />
          <Button onClick={submit} loading={applyMutation.isPending}>
            <Send className="w-4 h-4 mr-2" /> Submit Application
          </Button>
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="flex flex-row items-center justify-between">
          <h2 className="font-semibold">My Applications</h2>
          <span className="text-xs text-gray-500">
            {applications.length} total{pendingCount > 0 && ` • ${pendingCount} pending`}
          </span>
        </CardHeader>
        <CardContent className="p-0">
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="text-left text-gray-500 border-b">
                  <th className="px-4 py-2 font-medium">Dates</th>
                  <th className="px-4 py-2 font-medium">Reason</th>
                  <th className="px-4 py-2 font-medium">Status</th>
                  <th className="px-4 py-2 font-medium">Review</th>
                  <th className="px-4 py-2 font-medium text-right">Actions</th>
                </tr>
              </thead>
              <tbody>
                {applications.map((a) => (
                  <tr key={a.id} className="border-b last:border-0 hover:bg-gray-50">
                    <td className="px-4 py-3 whitespace-nowrap">
                      {formatDate(a.from_date)} → {formatDate(a.to_date)}
                    </td>
                    <td className="px-4 py-3 text-gray-700 max-w-xs">{a.reason}</td>
                    <td className="px-4 py-3">
                      <LeaveStatusBadge status={a.status} />
                    </td>
                    <td className="px-4 py-3 text-xs text-gray-600">
                      {a.reviewer_name && <span className="block">{a.reviewer_name}</span>}
                      {a.review_remarks && <span className="block text-gray-400">{a.review_remarks}</span>}
                    </td>
                    <td className="px-4 py-3 text-right">
                      {a.status === "pending" && (
                        <Button
                          size="sm"
                          variant="outline"
                          disabled={cancelMutation.isPending}
                          onClick={() => cancelMutation.mutate(a.id)}
                        >
                          <XCircle className="w-3 h-3 mr-1" /> Cancel
                        </Button>
                      )}
                    </td>
                  </tr>
                ))}
                {applications.length === 0 && (
                  <tr>
                    <td colSpan={5} className="text-center text-gray-400 py-6">
                      No leave applications yet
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
