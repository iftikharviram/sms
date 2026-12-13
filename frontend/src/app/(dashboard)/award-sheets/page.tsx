"use client"

import Link from "next/link"
import { useSearchParams } from "next/navigation"
import { Suspense, useMemo, useState } from "react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { AlertTriangle, BadgeCheck, CheckCircle2, Eye, FileCheck2, Layers, XCircle } from "lucide-react"
import { awardSheetsApi, examsApi } from "@/lib/api"
import { usePermission } from "@/lib/auth"
import { apiErrorMessage, formatDate } from "@/lib/utils"
import type { AwardSheet, Exam } from "@/lib/types"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Select from "@/components/ui/select"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { PermissionGate } from "@/components/permission-gate"
import { toast } from "sonner"

const STATUS_FILTERS = [
  { value: "", label: "Any status" },
  { value: "draft", label: "Draft" },
  { value: "submitted", label: "Submitted" },
  { value: "verified", label: "Verified" },
  { value: "correcting", label: "In correction" },
]

const statusVariant = (status: string): "success" | "warning" | "danger" | "info" | "neutral" =>
  status === "verified" ? "success" : status === "submitted" ? "warning" : status === "correcting" ? "danger" : "neutral"

/**
 * The award-sheet oversight desk: every section x subject sheet of the school
 * in one queue, with its teacher, marks progress and status. The controller
 * verifies sheets one by one or in bulk, decides on the corrections teachers
 * asked for, and jumps into the full workbench (marks, Excel import, result
 * override) from the same row.
 */
function AwardSheetsPageInner() {
  const queryClient = useQueryClient()
  const { can } = usePermission()
  const canReview = can("review_awardsheet")

  // The dashboard links here with ?exam_id= so the queue opens on the exam
  // the user came from instead of always landing on "All exams".
  const searchParams = useSearchParams()
  const examFromUrl = searchParams.get("exam_id") ?? ""

  const [examFilter, setExamFilter] = useState(examFromUrl)
  const [statusFilter, setStatusFilter] = useState("")

  const { data: exams } = useQuery({
    queryKey: ["exams"],
    queryFn: () => examsApi.list({ limit: 200 }).then((r) => r.data as Exam[]),
  })

  const { data: sheets, isLoading } = useQuery({
    queryKey: ["award-sheets-all", examFilter, statusFilter],
    queryFn: () =>
      awardSheetsApi
        .list({
          exam_id: examFilter ? Number(examFilter) : undefined,
          status: statusFilter || undefined,
        })
        .then((r) => r.data as AwardSheet[]),
  })

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ["award-sheets-all"] })
    queryClient.invalidateQueries({ queryKey: ["examiner-dashboard"] })
    queryClient.invalidateQueries({ queryKey: ["examiner-marks-monitor"] })
  }

  const verifyMutation = useMutation({
    mutationFn: (id: number) => awardSheetsApi.verify(id),
    onSuccess: () => {
      invalidate()
      toast.success("Award sheet verified")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Verification failed")),
  })

  const bulkMutation = useMutation({
    mutationFn: (examId: number) => awardSheetsApi.bulkVerify(examId),
    onSuccess: (res) => {
      invalidate()
      const { verified, skipped } = (res.data ?? {}) as { verified?: number; skipped?: number }
      toast.success(`${verified ?? 0} verified${skipped ? `, ${skipped} skipped` : ""}`)
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Bulk verify failed")),
  })

  const correctionMutation = useMutation({
    mutationFn: ({ id, accept }: { id: number; accept: boolean }) => awardSheetsApi.correctionDecision(id, accept),
    onSuccess: (_res, vars) => {
      invalidate()
      toast.success(vars.accept ? "Correction accepted - sheet reopened" : "Correction rejected")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Decision failed")),
  })

  const examName = (id: number) => exams?.find((e) => e.id === id)?.name ?? `Exam #${id}`
  const examClass = (id: number) => exams?.find((e) => e.id === id)?.class_name ?? ""

  // Group by exam so the queue reads like the pipeline (and so bulk-verify
  // has a per-exam button to press).
  const grouped = useMemo(() => {
    const map = new Map<number, AwardSheet[]>()
    for (const sheet of sheets ?? []) {
      const list = map.get(sheet.exam_id) ?? []
      list.push(sheet)
      map.set(sheet.exam_id, list)
    }
    return [...map.entries()]
  }, [sheets])

  const totals = (sheets ?? []).reduce(
    (acc, sheet) => {
      acc[sheet.status] = (acc[sheet.status] ?? 0) + 1
      return acc
    },
    {} as Record<string, number>
  )

  if (isLoading) return <Spinner />

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">Award Sheets</h1>
          <p className="text-sm text-gray-500 mt-1">
            Verify what teachers submitted and decide on requested corrections
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Badge variant="success">{totals.verified ?? 0} verified</Badge>
          <Badge variant="warning">{totals.submitted ?? 0} submitted</Badge>
          <Badge variant="neutral">{totals.draft ?? 0} draft</Badge>
          {(totals.correcting ?? 0) > 0 && <Badge variant="danger">{totals.correcting} correcting</Badge>}
        </div>
      </div>

      <Card>
        <CardContent className="flex flex-wrap items-end gap-4 py-4">
          <Select
            label="Exam"
            options={[{ value: "", label: "All exams" }, ...(exams ?? []).map((e) => ({ value: e.id, label: e.name }))]}
            value={examFilter}
            onChange={(e) => setExamFilter(e.target.value)}
            className="w-64"
          />
          <Select
            label="Status"
            options={STATUS_FILTERS}
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="w-44"
          />
          {canReview && examFilter && (
            <Button
              variant="secondary"
              onClick={() => bulkMutation.mutate(Number(examFilter))}
              loading={bulkMutation.isPending}
            >
              <Layers className="w-4 h-4 mr-2" /> Verify all of this exam
            </Button>
          )}
        </CardContent>
      </Card>

      {grouped.map(([eid, rows]) => {
        const allVerified = rows.every((s) => s.status === "verified")
        return (
          <Card key={eid}>
            <CardHeader>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <FileCheck2 className="w-5 h-5 text-teal-600" />
                  <h2 className="font-semibold">{examName(eid)}</h2>
                  {examClass(eid) && <Badge variant="neutral">{examClass(eid)}</Badge>}
                  <span className="text-xs text-gray-500">{rows.length} sheets</span>
                </div>
                <div className="flex items-center gap-2">
                  {allVerified ? (
                    <Badge variant="success">all verified</Badge>
                  ) : canReview ? (
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => bulkMutation.mutate(eid)}
                      loading={bulkMutation.isPending}
                    >
                      <CheckCircle2 className="w-4 h-4 mr-1" /> Verify all
                    </Button>
                  ) : null}
                  <Link href={`/exams/${eid}/award`}>
                    <Button size="sm" variant="outline">
                      <Eye className="w-4 h-4 mr-1" /> Workbench
                    </Button>
                  </Link>
                </div>
              </div>
            </CardHeader>
            <CardContent className="p-0">
              <div className="overflow-x-auto">
                <table className="w-full min-w-[860px] text-sm">
                  <thead className="bg-gray-50 border-b text-xs text-gray-500 uppercase">
                    <tr>
                      <th className="text-left px-5 py-3">Subject</th>
                      <th className="text-left px-3 py-3">Section</th>
                      <th className="text-left px-3 py-3">Teacher</th>
                      <th className="text-right px-3 py-3">Marks</th>
                      <th className="text-left px-3 py-3">Status</th>
                      <th className="text-left px-3 py-3">Submitted</th>
                      <th className="text-left px-3 py-3">Verified</th>
                      <th className="text-right px-5 py-3">Action</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-gray-100">
                    {rows.map((sheet) => (
                      <tr key={sheet.id} className="hover:bg-gray-50">
                        <td className="px-5 py-2.5 font-medium">{sheet.subject_name || "-"}</td>
                        <td className="px-3 py-2.5">{sheet.section_name || "-"}</td>
                        <td className="px-3 py-2.5 text-gray-600">{sheet.teacher_name || "unassigned"}</td>
                        <td className="px-3 py-2.5 text-right">
                          {sheet.marks_count}/{sheet.students_count}
                        </td>
                        <td className="px-3 py-2.5">
                          <Badge variant={statusVariant(sheet.status)}>{sheet.status}</Badge>
                        </td>
                        <td className="px-3 py-2.5 text-xs text-gray-500 whitespace-nowrap">
                          {sheet.submitted_at ? `${formatDate(sheet.submitted_at)}${sheet.submitted_name ? ` · ${sheet.submitted_name}` : ""}` : "-"}
                        </td>
                        <td className="px-3 py-2.5 text-xs text-gray-500 whitespace-nowrap">
                          {sheet.verified_at ? `${formatDate(sheet.verified_at)}${sheet.verified_name ? ` · ${sheet.verified_name}` : ""}` : "-"}
                        </td>
                        <td className="px-5 py-2.5 text-right">
                          <div className="inline-flex items-center gap-2">
                            {sheet.status === "submitted" && !sheet.correction_req_at && canReview && (
                              <Button size="sm" onClick={() => verifyMutation.mutate(sheet.id)} loading={verifyMutation.isPending}>
                                <BadgeCheck className="w-4 h-4 mr-1" /> Verify
                              </Button>
                            )}
                            {sheet.correction_req_at && canReview && (
                              <>
                                <Button
                                  size="sm"
                                  variant="outline"
                                  onClick={() => correctionMutation.mutate({ id: sheet.id, accept: true })}
                                  loading={correctionMutation.isPending}
                                >
                                  <CheckCircle2 className="w-4 h-4 mr-1" /> Accept
                                </Button>
                                <Button
                                  size="sm"
                                  variant="ghost"
                                  onClick={() => correctionMutation.mutate({ id: sheet.id, accept: false })}
                                  loading={correctionMutation.isPending}
                                >
                                  <XCircle className="w-4 h-4 mr-1" /> Reject
                                </Button>
                              </>
                            )}
                            {!canReview && <span className="text-xs text-gray-400">read-only</span>}
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </CardContent>
          </Card>
        )
      })}

      {!grouped.length && (
        <Card>
          <CardContent className="py-12 text-center text-sm text-gray-400">
            No award sheets match these filters - generate them from an exam&apos;s workbench first
          </CardContent>
        </Card>
      )}

      <p className="flex items-center gap-2 text-xs text-gray-400">
        <AlertTriangle className="w-3.5 h-3.5" />
        A sheet can only be submitted while it is a draft; verification (and correction decisions) is for the
        school admin and the Examination Controller.
      </p>
    </div>
  )
}

export default function AwardSheetsPage() {
  return (
    <PermissionGate codename="view_awardsheet">
      {/* useSearchParams needs a Suspense boundary on static routes */}
      <Suspense fallback={<Spinner />}>
        <AwardSheetsPageInner />
      </Suspense>
    </PermissionGate>
  )
}
