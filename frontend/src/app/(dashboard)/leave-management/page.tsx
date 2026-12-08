"use client"

import { useState } from "react"
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query"
import { employeeApi, teachersApi } from "@/lib/api"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { VoiceInput } from "@/components/ui/voice-input"
import { TeacherLeaveManager } from "@/components/attendance/teacher-leave-manager"
import { apiErrorMessage, formatDate } from "@/lib/utils"
import type { EmployeeLeave } from "@/lib/types"
import { CalendarPlus, CalendarDays } from "lucide-react"
import { toast } from "sonner"

const statusVariant = (status: string) =>
  status === "approved" ? "success" : status === "rejected" ? "danger" : "warning"

/**
 * A teacher's own leave: file a request and follow its approval status. The
 * teacher only ever reads THEIR OWN staff-leave rows - the backend forces
 * teacher_id to the login's own profile regardless of what is sent. The queue
 * below is the student-leave review they are allowed to act on.
 */
function MyLeaveSection() {
  const queryClient = useQueryClient()
  const [form, setForm] = useState({ from_date: "", to_date: "", reason: "" })

  const meQ = useQuery({
    queryKey: ["teachers", "me"],
    queryFn: () => teachersApi.me().then((r) => r.data),
  })

  const leavesQ = useQuery({
    queryKey: ["my-employee-leaves"],
    queryFn: () => employeeApi.leaves.list({ limit: 100 }).then((r) => r.data as EmployeeLeave[]),
  })

  const applyMutation = useMutation({
    mutationFn: (data: Record<string, unknown>) => employeeApi.leaves.create(data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["my-employee-leaves"] })
      toast.success("Leave application submitted")
      setForm({ from_date: "", to_date: "", reason: "" })
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to apply for leave")),
  })

  const apply = () => {
    const teacherId = (meQ.data as { id?: number } | undefined)?.id
    if (!teacherId) {
      toast.error("Your teacher profile is not linked yet")
      return
    }
    if (!form.from_date || !form.to_date || !form.reason.trim()) {
      toast.error("Dates and reason are required")
      return
    }
    applyMutation.mutate({
      teacher_id: teacherId,
      from_date: form.from_date,
      to_date: form.to_date,
      reason: form.reason.trim(),
    })
  }

  const leaves = leavesQ.data ?? []

  return (
    <div className="grid lg:grid-cols-3 gap-6">
      <Card className="lg:col-span-1">
        <CardHeader>
          <div className="flex items-center gap-2">
            <CalendarPlus className="w-5 h-5 text-blue-600" />
            <h2 className="font-semibold">Apply for Leave</h2>
          </div>
        </CardHeader>
        <CardContent className="space-y-4">
          <Input
            label="From *"
            type="date"
            value={form.from_date}
            onChange={(e) => setForm((p) => ({ ...p, from_date: e.target.value }))}
          />
          <Input
            label="To *"
            type="date"
            value={form.to_date}
            onChange={(e) => setForm((p) => ({ ...p, to_date: e.target.value }))}
          />
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">Reason *</label>
            <textarea
              value={form.reason}
              onChange={(e) => setForm((p) => ({ ...p, reason: e.target.value }))}
              rows={3}
              placeholder="Why do you need the leave?"
              className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
            />
            <VoiceInput
              value={form.reason}
              onChange={(v) => setForm((p) => ({ ...p, reason: v }))}
              label="the leave reason"
              className="mt-1.5"
            />
          </div>
          <Button onClick={apply} loading={applyMutation.isPending} className="w-full">
            Submit application
          </Button>
          <p className="text-xs text-gray-400">
            The principal reviews it - you will see the status below.
          </p>
        </CardContent>
      </Card>

      <Card className="lg:col-span-2">
        <CardHeader>
          <div className="flex items-center gap-2">
            <CalendarDays className="w-5 h-5 text-indigo-600" />
            <h2 className="font-semibold">My Leave History</h2>
          </div>
        </CardHeader>
        <CardContent className="p-0">
          {leavesQ.isLoading ? (
            <div className="py-8">
              <Spinner />
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-left text-gray-500 border-b">
                    <th className="px-4 py-2 font-medium">Dates</th>
                    <th className="px-4 py-2 font-medium">Reason</th>
                    <th className="px-4 py-2 font-medium">Status</th>
                    <th className="px-4 py-2 font-medium">Reviewed</th>
                  </tr>
                </thead>
                <tbody>
                  {leaves.map((leave) => (
                    <tr key={leave.id} className="border-b last:border-0 hover:bg-gray-50">
                      <td className="px-4 py-2.5 whitespace-nowrap">
                        {formatDate(leave.from_date)} → {formatDate(leave.to_date)}
                      </td>
                      <td className="px-4 py-2.5 text-gray-600">{leave.reason}</td>
                      <td className="px-4 py-2.5">
                        <Badge variant={statusVariant(leave.status)}>{leave.status}</Badge>
                      </td>
                      <td className="px-4 py-2.5 text-xs text-gray-500">
                        {leave.review_remarks || (leave.reviewed_at ? formatDate(leave.reviewed_at) : "Awaiting review")}
                      </td>
                    </tr>
                  ))}
                  {leaves.length === 0 && (
                    <tr>
                      <td colSpan={4} className="px-4 py-8 text-center text-gray-400">
                        You have not applied for leave yet.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  )
}

export default function LeaveManagementPage() {
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold">Leave Management</h1>
        <p className="text-sm text-gray-500 mt-1">
          Your own leave applications and approval status, plus student leave requests you can review.
        </p>
      </div>
      <MyLeaveSection />
      <Card>
        <CardHeader>
          <h2 className="font-semibold">Student Leave Requests</h2>
        </CardHeader>
        <CardContent>
          <TeacherLeaveManager />
        </CardContent>
      </Card>
    </div>
  )
}
