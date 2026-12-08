"use client"

import { useState } from "react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { BadgeCheck, CheckCircle2, Eye, Megaphone, Trophy } from "lucide-react"
import { examsApi, examinerApi } from "@/lib/api"
import { usePermission } from "@/lib/auth"
import { apiErrorMessage, formatDate } from "@/lib/utils"
import type { ExaminerPipelineRow } from "@/lib/types"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Button from "@/components/ui/button"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { Modal } from "@/components/ui/modal"
import { PermissionGate } from "@/components/permission-gate"
import { toast } from "sonner"

/**
 * Result approval: the controller's sign-off. Compiled results for an exam
 * are listed here with who compiled them; approving stamps `approved_by` /
 * `approved_at` on the exam, after which the same screen can publish them
 * (the shared finalize action) so students and parents can read the result.
 *
 * Approving an already-published exam, or one with nothing calculated, is
 * refused by the backend with a message this page shows verbatim.
 */
function ResultApprovalPageInner() {
  const queryClient = useQueryClient()
  const { can } = usePermission()
  const canApprove = can("approve_result")
  const [publishTarget, setPublishTarget] = useState<ExaminerPipelineRow | null>(null)

  const { data: pipeline, isLoading } = useQuery({
    queryKey: ["examiner-pipeline"],
    queryFn: () => examinerApi.pipeline().then((r) => r.data as ExaminerPipelineRow[]),
  })

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ["examiner-pipeline"] })
    queryClient.invalidateQueries({ queryKey: ["examiner-dashboard"] })
    queryClient.invalidateQueries({ queryKey: ["examiner-marks-monitor"] })
  }

  const approveMutation = useMutation({
    mutationFn: (examId: number) => examinerApi.approve(examId),
    onSuccess: () => {
      invalidate()
      toast.success("Results approved")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Approval failed")),
  })

  const publishMutation = useMutation({
    mutationFn: (examId: number) => examsApi.finalize(examId),
    onSuccess: () => {
      invalidate()
      queryClient.invalidateQueries({ queryKey: ["exams"] })
      toast.success("Results published to students and families")
      setPublishTarget(null)
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Publish failed")),
  })

  if (isLoading) return <Spinner />

  const rows = pipeline ?? []
  const awaiting = rows.filter((r) => r.results > 0 && !r.approved_at && !r.is_published)
  const approved = rows.filter((r) => r.approved_at && !r.is_published)
  const published = rows.filter((r) => r.is_published)

  const queue = (list: ExaminerPipelineRow[], title: string, empty: string, showActions: boolean) => (
    <Card>
      <CardHeader>
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <BadgeCheck className="w-5 h-5 text-blue-600" />
            <h2 className="font-semibold">{title}</h2>
          </div>
          <Badge variant={list.length ? "warning" : "success"}>{list.length}</Badge>
        </div>
      </CardHeader>
      <CardContent className="space-y-2">
        {list.length ? (
          list.map((row) => (
            <div key={row.exam_id} className="p-3 rounded-lg border border-gray-100">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="min-w-0">
                  <p className="text-sm font-medium truncate">{row.exam_name}</p>
                  <p className="text-xs text-gray-500">
                    {row.class_name || "Class?"} · {formatDate(row.start_date)} - {formatDate(row.end_date)} ·{" "}
                    {row.results} results
                    {row.approved_by_name ? ` · approved by ${row.approved_by_name}` : ""}
                    {row.approved_at ? ` on ${formatDate(row.approved_at)}` : ""}
                  </p>
                </div>
                <div className="flex items-center gap-2 shrink-0">
                  {row.is_published ? (
                    <Badge variant="success">published</Badge>
                  ) : row.approved_at ? (
                    <Badge variant="info">approved</Badge>
                  ) : (
                    <Badge variant="warning">awaiting approval</Badge>
                  )}
                  {showActions && canApprove && !row.approved_at && !row.is_published && (
                    <Button size="sm" onClick={() => approveMutation.mutate(row.exam_id)} loading={approveMutation.isPending}>
                      <BadgeCheck className="w-4 h-4 mr-1" /> Approve
                    </Button>
                  )}
                  {showActions && row.approved_at && !row.is_published && can("manage_result") && (
                    <Button size="sm" variant="outline" onClick={() => setPublishTarget(row)}>
                      <Megaphone className="w-4 h-4 mr-1" /> Publish
                    </Button>
                  )}
                </div>
              </div>
            </div>
          ))
        ) : (
          <p className="text-sm text-gray-400 py-5 text-center">{empty}</p>
        )}
      </CardContent>
    </Card>
  )

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">Result Approval</h1>
          <p className="text-sm text-gray-500 mt-1">
            Sign off compiled results, then publish them for students and families
          </p>
        </div>
        {!canApprove && <Badge variant="neutral">Read-only - approval needs the approve_result permission</Badge>}
      </div>

      {queue(
        awaiting,
        "Awaiting your sign-off",
        "Nothing is waiting - compile a result on the Result Compilation screen first",
        true
      )}
      {queue(approved, "Approved, ready to publish", "Nothing approved and waiting yet", true)}
      {queue(published, "Published", "No results published yet", false)}

      <div className="grid md:grid-cols-3 gap-4">
        {[
          {
            icon: Eye,
            label: "Approving does not publish",
            text: "Students only see a result after it is published - you can approve, review the numbers, then publish.",
          },
          {
            icon: CheckCircle2,
            label: "Calculated results required",
            text: "An exam with no compiled results cannot be approved - the backend refuses it with that message.",
          },
          {
            icon: Trophy,
            label: "Already published is final",
            text: "Publishing is one-way for results: once published, the approval and recalculation actions are refused.",
          },
        ].map((item) => (
          <Card key={item.label}>
            <CardContent className="py-4 space-y-2">
              <p className="flex items-center gap-2 text-sm font-medium">
                <item.icon className="w-4 h-4 text-blue-600" />
                {item.label}
              </p>
              <p className="text-xs text-gray-500">{item.text}</p>
            </CardContent>
          </Card>
        ))}
      </div>

      <Modal
        open={publishTarget !== null}
        onClose={() => setPublishTarget(null)}
        title={publishTarget ? `Publish ${publishTarget.exam_name}?` : ""}
      >
        <div className="space-y-4">
          <p className="text-sm text-gray-600">
            This makes the compiled result visible to students and their families. Publication is final - the exam
            cannot be re-approved or recalculated afterwards.
          </p>
          <div className="flex justify-end gap-3">
            <Button variant="secondary" onClick={() => setPublishTarget(null)}>
              Cancel
            </Button>
            <Button
              onClick={() => publishTarget && publishMutation.mutate(publishTarget.exam_id)}
              loading={publishMutation.isPending}
            >
              <Megaphone className="w-4 h-4 mr-2" /> Publish results
            </Button>
          </div>
        </div>
      </Modal>
    </div>
  )
}

export default function ResultApprovalPage() {
  return (
    <PermissionGate codename="view_finalresult">
      <ResultApprovalPageInner />
    </PermissionGate>
  )
}
