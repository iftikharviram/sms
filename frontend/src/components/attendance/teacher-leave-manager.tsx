"use client"

import { useState } from "react"
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query"
import type { AxiosResponse } from "axios"
import { leaveApplicationsApi } from "@/lib/api"
import { Card, CardContent } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import Select from "@/components/ui/select"
import { Modal } from "@/components/ui/modal"
import { Spinner } from "@/components/ui/spinner"
import { apiErrorMessage, formatDate } from "@/lib/utils"
import type { LeaveApplication } from "@/lib/types"
import { Check, X, Inbox } from "lucide-react"
import { toast } from "sonner"
import { LeaveStatusBadge } from "./parent-leave-portal"

type ReviewKind = "approve" | "reject"

export function TeacherLeaveManager() {
  const queryClient = useQueryClient()
  const [tab, setTab] = useState<"pending" | "history">("pending")
  const [reviewTarget, setReviewTarget] = useState<{ app: LeaveApplication; kind: ReviewKind } | null>(null)
  const [remarks, setRemarks] = useState("")
  const [statusFilter, setStatusFilter] = useState("")

  const pendingQuery = useQuery({
    queryKey: ["leave-pending"],
    queryFn: () => leaveApplicationsApi.pending().then((r) => r.data as LeaveApplication[]),
  })

  const historyQuery = useQuery({
    queryKey: ["leave-history", statusFilter],
    queryFn: () =>
      leaveApplicationsApi.list(statusFilter ? { status: statusFilter, limit: 200 } : { limit: 200 })
        .then((r) => r.data as LeaveApplication[]),
    enabled: tab === "history",
  })

  const reviewMutation = useMutation({
    // Spelled out: approve and reject send differently-typed bodies, so the
    // inferred return type is a union that no single TData can satisfy.
    mutationFn: ({
      id,
      kind,
      remarks,
    }: {
      id: number
      kind: ReviewKind
      remarks: string
    }): Promise<AxiosResponse<unknown>> => {
      if (kind === "approve") return leaveApplicationsApi.approve(id, remarks)
      return leaveApplicationsApi.reject(id, remarks)
    },
    onSuccess: (_data, vars) => {
      queryClient.invalidateQueries({ queryKey: ["leave-pending"] })
      queryClient.invalidateQueries({ queryKey: ["leave-history"] })
      toast.success(vars.kind === "approve" ? "Leave approved - attendance marked as leave" : "Leave rejected - attendance stays absent")
      setReviewTarget(null)
      setRemarks("")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to review")),
  })

  const submitReview = () => {
    if (!reviewTarget) return
    if (reviewTarget.kind === "reject" && !remarks.trim()) {
      toast.error("Rejection remarks are required")
      return
    }
    reviewMutation.mutate({
      id: reviewTarget.app.id,
      kind: reviewTarget.kind,
      remarks: remarks.trim(),
    })
  }

  const pending = pendingQuery.data || []

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold">Leave Applications</h1>
        <p className="text-sm text-gray-500 mt-1">
          Approve leaves so attendance is marked as Leave. Rejected leaves remain absent.
        </p>
      </div>

      <div className="flex gap-2">
        <Button size="sm" variant={tab === "pending" ? "primary" : "outline"} onClick={() => setTab("pending")}>
          Pending {pending.length > 0 && `(${pending.length})`}
        </Button>
        <Button size="sm" variant={tab === "history" ? "primary" : "outline"} onClick={() => setTab("history")}>History</Button>
      </div>

      {tab === "pending" && (
        <Card>
          <CardContent className="p-0 overflow-x-auto">
            {pendingQuery.isLoading ? (
              <div className="py-10"><Spinner /></div>
            ) : pending.length === 0 ? (
              <div className="py-10 text-center text-gray-400">
                <Inbox className="w-8 h-8 mx-auto mb-2" />
                No pending leave applications
              </div>
            ) : (
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-left text-gray-500 border-b">
                    <th className="px-4 py-2 font-medium">Student</th>
                    <th className="px-4 py-2 font-medium">Class</th>
                    <th className="px-4 py-2 font-medium">Dates</th>
                    <th className="px-4 py-2 font-medium">Reason</th>
                    <th className="px-4 py-2 font-medium">Applied By</th>
                    <th className="px-4 py-2 font-medium text-right">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {pending.map((a) => (
                    <tr key={a.id} className="border-b last:border-0 hover:bg-gray-50">
                      <td className="px-4 py-3">
                        {a.student_name}
                        <span className="block text-xs text-gray-400">{a.student_no}</span>
                      </td>
                      <td className="px-4 py-3">{a.class_name} - {a.section_name}</td>
                      <td className="px-4 py-3">{formatDate(a.from_date)} → {formatDate(a.to_date)}</td>
                      <td className="px-4 py-3 text-gray-700 max-w-xs">{a.reason}</td>
                      <td className="px-4 py-3 text-xs text-gray-500">
                        {a.applicant_type === "parent" ? "Parent" : "Student"}
                        {a.applied_by_name && <span className="block text-gray-400">{a.applied_by_name}</span>}
                      </td>
                      <td className="px-4 py-3">
                        <div className="flex justify-end gap-2">
                          <Button size="sm" onClick={() => setReviewTarget({ app: a, kind: "approve" })}>
                            <Check className="w-3 h-3 mr-1" /> Approve
                          </Button>
                          <Button size="sm" variant="danger" onClick={() => setReviewTarget({ app: a, kind: "reject" })}>
                            <X className="w-3 h-3 mr-1" /> Reject
                          </Button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </CardContent>
        </Card>
      )}

      {tab === "history" && (
        <>
          <div className="flex items-center gap-3">
            <Select
              options={[
                { value: "", label: "All Statuses" },
                { value: "pending", label: "Pending" },
                { value: "approved", label: "Approved" },
                { value: "rejected", label: "Rejected" },
                { value: "cancelled", label: "Cancelled" },
              ]}
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="w-48"
            />
          </div>
          <Card>
            <CardContent className="p-0 overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-left text-gray-500 border-b">
                    <th className="px-4 py-2 font-medium">Student</th>
                    <th className="px-4 py-2 font-medium">Dates</th>
                    <th className="px-4 py-2 font-medium">Reason</th>
                    <th className="px-4 py-2 font-medium">Status</th>
                    <th className="px-4 py-2 font-medium">Reviewer / Remarks</th>
                  </tr>
                </thead>
                <tbody>
                  {(historyQuery.data || []).map((a) => (
                    <tr key={a.id} className="border-b last:border-0 hover:bg-gray-50">
                      <td className="px-4 py-3">{a.student_name}<span className="block text-xs text-gray-400">{a.class_name} - {a.section_name}</span></td>
                      <td className="px-4 py-3">{formatDate(a.from_date)} → {formatDate(a.to_date)}</td>
                      <td className="px-4 py-3 text-gray-700 max-w-xs">{a.reason}</td>
                      <td className="px-4 py-3"><LeaveStatusBadge status={a.status} /></td>
                      <td className="px-4 py-3 text-xs text-gray-600">
                        {a.reviewer_name && <span className="block">{a.reviewer_name} • {a.reviewed_at ? formatDate(a.reviewed_at.slice(0, 10)) : ""}</span>}
                        {a.review_remarks && <span className="block text-gray-400">{a.review_remarks}</span>}
                      </td>
                    </tr>
                  ))}
                  {!historyQuery.data?.length && <tr><td colSpan={5} className="text-center text-gray-400 py-6">No applications found</td></tr>}
                </tbody>
              </table>
            </CardContent>
          </Card>
        </>
      )}

      <Modal
        open={!!reviewTarget}
        onClose={() => { setReviewTarget(null); setRemarks("") }}
        title={reviewTarget?.kind === "approve" ? "Approve Leave" : "Reject Leave"}
      >
        {reviewTarget && (
          <div className="space-y-4">
            <div className="text-sm text-gray-700 space-y-1">
              <p><strong>{reviewTarget.app.student_name}</strong> • {reviewTarget.app.class_name} - {reviewTarget.app.section_name}</p>
              <p>{formatDate(reviewTarget.app.from_date)} → {formatDate(reviewTarget.app.to_date)}</p>
              <p>{reviewTarget.app.reason}</p>
            </div>
            <Input
              label={reviewTarget.kind === "reject" ? "Remarks (required)" : "Remarks (optional)"}
              value={remarks}
              onChange={(e) => setRemarks(e.target.value)}
              placeholder={reviewTarget.kind === "reject" ? "e.g. Reason does not meet school policy" : "e.g. Approved, get well soon"}
            />
            <div className="flex justify-end gap-2">
              <Button variant="outline" onClick={() => { setReviewTarget(null); setRemarks("") }}>Cancel</Button>
              <Button
                variant={reviewTarget.kind === "approve" ? "primary" : "danger"}
                onClick={submitReview}
                loading={reviewMutation.isPending}
              >
                {reviewTarget.kind === "approve" ? "Approve" : "Reject"}
              </Button>
            </div>
          </div>
        )}
      </Modal>
    </div>
  )
}