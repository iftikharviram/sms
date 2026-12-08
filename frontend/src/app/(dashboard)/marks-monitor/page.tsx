"use client"

import Link from "next/link"
import { useState } from "react"
import { useQuery } from "@tanstack/react-query"
import { AlertTriangle, ClipboardCheck, Eye, Search } from "lucide-react"
import { examinerApi } from "@/lib/api"
import { formatDate } from "@/lib/utils"
import type { MarksMonitorRow, MarksMonitorSheet } from "@/lib/types"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Button from "@/components/ui/button"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { PermissionGate } from "@/components/permission-gate"

const STAGE_VARIANT: Record<string, "success" | "warning" | "danger" | "info" | "neutral"> = {
  published: "success",
  approved: "success",
  "awaiting-approval": "warning",
  "ready-to-calculate": "info",
  "awaiting-verification": "warning",
  "marks-entry": "info",
  "no-sheets": "neutral",
}

/**
 * Marks-entry monitoring: one row per exam saying how far its award sheets
 * have got (draft / submitted / verified / in correction) and which pipeline
 * stage it sits at. Pick an exam to drill into every section x subject sheet
 * with its teacher, roster size and marks-progress.
 */
function MarksMonitorPageInner() {
  const [examId, setExamId] = useState<number | null>(null)
  const [search, setSearch] = useState("")

  const { data, isLoading, isError } = useQuery({
    queryKey: ["examiner-marks-monitor"],
    queryFn: () => examinerApi.marksMonitor().then((r) => r.data as { scope: string; rows: MarksMonitorRow[] }),
  })

  const { data: detail, isLoading: loadingDetail } = useQuery({
    queryKey: ["examiner-marks-monitor", examId],
    queryFn: () => examinerApi.marksMonitor(examId ?? undefined).then((r) => r.data),
    enabled: examId !== null,
  })

  if (isLoading) return <Spinner />
  if (isError || !data) {
    return (
      <Card>
        <CardContent className="py-10 text-center text-sm text-gray-500">
          The marks monitor could not be loaded - try refreshing.
        </CardContent>
      </Card>
    )
  }

  const term = search.trim().toLowerCase()
  const rows = data.rows.filter(
    (row) => !term || row.exam_name.toLowerCase().includes(term) || (row.class_name ?? "").toLowerCase().includes(term)
  )
  const totals = rows.reduce(
    (acc, row) => ({
      sheets: acc.sheets + row.sheets_total,
      verified: acc.verified + row.verified,
      corrections: acc.corrections + row.corrections,
    }),
    { sheets: 0, verified: 0, corrections: 0 }
  )

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">Marks Monitoring</h1>
          <p className="text-sm text-gray-500 mt-1">
            {totals.verified} of {totals.sheets} award sheets verified
            {totals.corrections > 0 ? ` · ${totals.corrections} in correction` : ""}
          </p>
        </div>
        <div className="relative w-64">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
          <input
            className="pl-10 pr-4 py-2 w-full border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
            placeholder="Search exams..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            aria-label="Search exams"
          />
        </div>
      </div>

      <div className="grid grid-cols-2 sm:grid-cols-3 gap-4">
        {[
          { label: "Award sheets", value: totals.sheets, color: "bg-blue-500" },
          { label: "Verified", value: totals.verified, color: "bg-green-500" },
          { label: "In correction", value: totals.corrections, color: "bg-orange-500" },
        ].map((s) => (
          <Card key={s.label}>
            <CardContent className="flex items-center gap-3 py-4">
              <div className={`${s.color} p-2.5 rounded-lg`}>
                <ClipboardCheck className="w-4 h-4 text-white" />
              </div>
              <div>
                <p className="text-lg font-bold leading-tight">{s.value}</p>
                <p className="text-xs text-gray-500">{s.label}</p>
              </div>
            </CardContent>
          </Card>
        ))}
      </div>

      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <ClipboardCheck className="w-5 h-5 text-blue-600" />
            <h2 className="font-semibold">Every exam at a glance</h2>
          </div>
        </CardHeader>
        <CardContent className="p-0">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[880px] text-sm">
              <thead className="bg-gray-50 border-b text-xs text-gray-500 uppercase">
                <tr>
                  <th className="text-left px-5 py-3">Exam</th>
                  <th className="text-left px-3 py-3">Class</th>
                  <th className="text-left px-3 py-3">Window</th>
                  <th className="text-right px-3 py-3">Sheets</th>
                  <th className="text-right px-3 py-3">Verified</th>
                  <th className="text-right px-3 py-3">Submitted</th>
                  <th className="text-right px-3 py-3">Draft</th>
                  <th className="text-right px-3 py-3">Corrections</th>
                  <th className="text-right px-3 py-3">Results</th>
                  <th className="text-left px-3 py-3">Stage</th>
                  <th className="text-right px-5 py-3"></th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {rows.map((row) => (
                  <tr key={row.exam_id} className="hover:bg-gray-50">
                    <td className="px-5 py-2.5 font-medium">{row.exam_name}</td>
                    <td className="px-3 py-2.5 text-gray-600">{row.class_name || "-"}</td>
                    <td className="px-3 py-2.5 text-gray-600 whitespace-nowrap">
                      {formatDate(row.start_date)} - {formatDate(row.end_date)}
                    </td>
                    <td className="px-3 py-2.5 text-right">{row.sheets_total}</td>
                    <td className="px-3 py-2.5 text-right text-green-700 font-medium">{row.verified}</td>
                    <td className="px-3 py-2.5 text-right">{row.submitted}</td>
                    <td className="px-3 py-2.5 text-right">{row.draft}</td>
                    <td className="px-3 py-2.5 text-right">
                      {row.corrections > 0 ? (
                        <span className="inline-flex items-center gap-1 text-orange-700">
                          <AlertTriangle className="w-3.5 h-3.5" />
                          {row.corrections}
                        </span>
                      ) : (
                        0
                      )}
                    </td>
                    <td className="px-3 py-2.5 text-right">{row.results}</td>
                    <td className="px-3 py-2.5">
                      <Badge variant={STAGE_VARIANT[row.stage] ?? "neutral"}>{row.stage}</Badge>
                    </td>
                    <td className="px-5 py-2.5 text-right">
                      <Button size="sm" variant="outline" onClick={() => setExamId(row.exam_id)}>
                        <Eye className="w-4 h-4 mr-1" /> Sheets
                      </Button>
                    </td>
                  </tr>
                ))}
                {!rows.length && (
                  <tr>
                    <td colSpan={11} className="px-6 py-10 text-center text-sm text-gray-400">
                      No exams match that search
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </CardContent>
      </Card>

      {examId !== null && (
        <Card>
          <CardHeader>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Eye className="w-5 h-5 text-teal-600" />
                <h2 className="font-semibold">{detail?.exam?.name ?? "Exam"} - sheet by sheet</h2>
                {detail?.counts && (
                  <Badge variant={detail.counts.verified === detail.counts.total ? "success" : "warning"}>
                    {detail.counts.verified}/{detail.counts.total} verified
                  </Badge>
                )}
              </div>
              <div className="flex gap-2">
                <Link href={`/award-sheets?exam_id=${examId}`}>
                  <Button size="sm">Open in Award Sheets</Button>
                </Link>
                <Button size="sm" variant="ghost" onClick={() => setExamId(null)}>
                  Close
                </Button>
              </div>
            </div>
          </CardHeader>
          <CardContent className="p-0">
            {loadingDetail ? (
              <div className="py-8">
                <Spinner />
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[760px] text-sm">
                  <thead className="bg-gray-50 border-b text-xs text-gray-500 uppercase">
                    <tr>
                      <th className="text-left px-5 py-3">Subject</th>
                      <th className="text-left px-3 py-3">Section</th>
                      <th className="text-left px-3 py-3">Teacher</th>
                      <th className="text-right px-3 py-3">Marks entered</th>
                      <th className="text-left px-3 py-3">Progress</th>
                      <th className="text-left px-3 py-3">Status</th>
                      <th className="text-left px-5 py-3">Note</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-gray-100">
                    {(detail?.rows ?? []).map((sheet: MarksMonitorSheet) => (
                      <tr key={sheet.id} className="hover:bg-gray-50">
                        <td className="px-5 py-2.5 font-medium">{sheet.subject_name || "-"}</td>
                        <td className="px-3 py-2.5">{sheet.section_name || "-"}</td>
                        <td className="px-3 py-2.5 text-gray-600">{sheet.teacher_name || "unassigned"}</td>
                        <td className="px-3 py-2.5 text-right">
                          {sheet.marks_count}/{sheet.students_count}
                        </td>
                        <td className="px-3 py-2.5">
                          <div className="w-28 h-2 rounded-full bg-gray-100 overflow-hidden">
                            <div
                              className={`h-full ${sheet.complete ? "bg-green-500" : "bg-blue-500"}`}
                              style={{
                                width: `${
                                  sheet.students_count
                                    ? Math.round((sheet.marks_count / sheet.students_count) * 100)
                                    : 0
                                }%`,
                              }}
                            />
                          </div>
                        </td>
                        <td className="px-3 py-2.5">
                          <Badge variant={sheet.status === "verified" ? "success" : sheet.status === "submitted" ? "warning" : "neutral"}>
                            {sheet.status}
                          </Badge>
                        </td>
                        <td className="px-5 py-2.5 text-xs text-gray-500">
                          {sheet.correction_reason || (sheet.complete ? "complete" : "marks missing")}
                        </td>
                      </tr>
                    ))}
                    {!detail?.rows?.length && (
                      <tr>
                        <td colSpan={7} className="px-6 py-10 text-center text-sm text-gray-400">
                          No award sheets for this exam yet - generate them from the exam&apos;s award-sheet screen
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            )}
          </CardContent>
        </Card>
      )}
    </div>
  )
}

export default function MarksMonitorPage() {
  return (
    <PermissionGate codename="view_awardsheet">
      <MarksMonitorPageInner />
    </PermissionGate>
  )
}
