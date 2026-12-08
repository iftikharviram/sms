"use client"

import Link from "next/link"
import { useState } from "react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { Calculator, CheckCircle2, FileSpreadsheet, Lock, Trophy } from "lucide-react"
import { examsApi, examinerApi } from "@/lib/api"
import { usePermission } from "@/lib/auth"
import { apiErrorMessage, formatDate } from "@/lib/utils"
import type { ExaminerPipelineRow } from "@/lib/types"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Select from "@/components/ui/select"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { PermissionGate } from "@/components/permission-gate"
import { toast } from "sonner"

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
 * Result compilation: pick an exam whose award sheets are all verified, run
 * the calculation (totals, percentage, grade, position per student), then
 * read the compiled rows. Compiling never publishes - the sign-off on the
 * next screen does that after the controller has looked at the numbers.
 */
function ResultCompilationPageInner() {
  const queryClient = useQueryClient()
  const { can } = usePermission()
  const canCompile = can("manage_result")
  const [examId, setExamId] = useState("")

  const { data: pipeline, isLoading } = useQuery({
    queryKey: ["examiner-pipeline"],
    queryFn: () => examinerApi.pipeline().then((r) => r.data as ExaminerPipelineRow[]),
  })

  const { data: results, isFetching: loadingResults } = useQuery({
    queryKey: ["exam-results", examId],
    queryFn: () => examsApi.results(Number(examId)).then((r) => r.data),
    enabled: !!examId,
  })

  const calculateMutation = useMutation({
    mutationFn: (id: number) => examsApi.calculate(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["examiner-pipeline"] })
      queryClient.invalidateQueries({ queryKey: ["examiner-marks-monitor"] })
      queryClient.invalidateQueries({ queryKey: ["examiner-dashboard"] })
      queryClient.invalidateQueries({ queryKey: ["exam-results", examId] })
      toast.success("Results compiled")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Compilation failed")),
  })

  if (isLoading) return <Spinner />

  const rows = pipeline ?? []
  const selectable = rows.filter((r) => !r.is_published && r.sheets_total > 0)
  const selected = rows.find((r) => String(r.exam_id) === examId)

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">Result Compilation</h1>
          <p className="text-sm text-gray-500 mt-1">
            Totals, grades and positions computed from the verified award sheets
          </p>
        </div>
        <Badge variant="neutral">{rows.filter((r) => r.results > 0).length} exams compiled</Badge>
      </div>

      <Card>
        <CardContent className="flex flex-wrap items-end gap-4 py-4">
          <Select
            label="Exam"
            options={selectable.map((r) => ({
              value: r.exam_id,
              label: `${r.exam_name} - ${r.class_name || "Class?"} (${r.verified}/${r.sheets_total} verified)`,
            }))}
            placeholder="Choose an exam"
            value={examId}
            onChange={(e) => setExamId(e.target.value)}
            className="w-full sm:w-96"
          />
          {examId && (
            <Button
              onClick={() => calculateMutation.mutate(Number(examId))}
              loading={calculateMutation.isPending}
              disabled={!canCompile}
            >
              <Calculator className="w-4 h-4 mr-2" />
              {selected?.results ? "Recalculate" : "Calculate results"}
            </Button>
          )}
        </CardContent>
      </Card>

      {selected && (
        <Card>
          <CardHeader>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Trophy className="w-5 h-5 text-blue-600" />
                <h2 className="font-semibold">{selected.exam_name}</h2>
                <Badge variant={STAGE_VARIANT[selected.stage] ?? "neutral"}>{selected.stage}</Badge>
              </div>
              <span className="text-xs text-gray-500">
                {formatDate(selected.start_date)} - {formatDate(selected.end_date)} · {selected.results} results
              </span>
            </div>
          </CardHeader>
          <CardContent className="space-y-3">
            {selected.sheets_total === 0 && (
              <p className="text-sm text-gray-500">
                No award sheets yet -{" "}
                <Link href={`/exams/${selected.exam_id}/award`} className="text-blue-600 hover:underline">
                  generate them first
                </Link>
                .
              </p>
            )}
            {selected.sheets_total > 0 && selected.verified < selected.sheets_total && (
              <p className="text-sm text-amber-700 flex items-center gap-2">
                <Lock className="w-4 h-4" />
                {selected.verified} of {selected.sheets_total} award sheets verified - the rest must be verified
                before the numbers are complete.
              </p>
            )}
            {selected.results > 0 && selected.stage === "awaiting-approval" && (
              <p className="text-sm text-green-700 flex items-center gap-2">
                <CheckCircle2 className="w-4 h-4" />
                Compiled. Next step:{" "}
                <Link href="/result-approval" className="text-blue-600 hover:underline">
                  approve the results
                </Link>
                .
              </p>
            )}
          </CardContent>
        </Card>
      )}

      {examId && (
        <Card>
          <CardHeader>
            <div className="flex items-center gap-2">
              <FileSpreadsheet className="w-5 h-5 text-teal-600" />
              <h2 className="font-semibold">Compiled results</h2>
              {results && <span className="text-xs text-gray-500">{results.total_students} students</span>}
            </div>
          </CardHeader>
          <CardContent className="p-0">
            {loadingResults ? (
              <div className="py-8">
                <Spinner />
              </div>
            ) : results?.results?.length ? (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[760px] text-sm">
                  <thead className="bg-gray-50 border-b text-xs text-gray-500 uppercase">
                    <tr>
                      <th className="text-left px-5 py-3">Student</th>
                      <th className="text-left px-3 py-3">Section</th>
                      <th className="text-right px-3 py-3">Marks</th>
                      <th className="text-right px-3 py-3">%</th>
                      <th className="text-left px-3 py-3">Grade</th>
                      <th className="text-right px-3 py-3">Position</th>
                      <th className="text-left px-5 py-3">Result</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-gray-100">
                    {results.results.map((row: {
                      student_id: number
                      student_name: string
                      section_name?: string | null
                      marks_obtained: number
                      total_marks: number
                      percentage: number
                      grade?: string | null
                      position?: number | null
                      pass_status: string
                      is_overridden?: boolean
                    }) => (
                      <tr key={row.student_id} className="hover:bg-gray-50">
                        <td className="px-5 py-2.5 font-medium">
                          {row.student_name}
                          {row.is_overridden && (
                            <span className="ml-2 text-xs text-purple-600">(overridden)</span>
                          )}
                        </td>
                        <td className="px-3 py-2.5 text-gray-600">{row.section_name || "-"}</td>
                        <td className="px-3 py-2.5 text-right">
                          {row.marks_obtained} / {row.total_marks}
                        </td>
                        <td className="px-3 py-2.5 text-right">{row.percentage}%</td>
                        <td className="px-3 py-2.5">{row.grade || "-"}</td>
                        <td className="px-3 py-2.5 text-right">{row.position ?? "-"}</td>
                        <td className="px-5 py-2.5">
                          <Badge variant={row.pass_status === "pass" ? "success" : "danger"}>
                            {row.pass_status.toUpperCase()}
                          </Badge>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="py-10 text-center text-sm text-gray-400">
                Nothing compiled for this exam yet - press Calculate results
              </p>
            )}
          </CardContent>
        </Card>
      )}

      <div className="grid md:grid-cols-2 gap-4">
        <Card>
          <CardHeader>
            <h2 className="font-semibold">Waiting to be compiled</h2>
          </CardHeader>
          <CardContent className="space-y-2">
            {rows
              .filter((r) => !r.is_published && r.results === 0 && r.sheets_total > 0)
              .map((r) => (
                <button
                  key={r.exam_id}
                  onClick={() => setExamId(String(r.exam_id))}
                  className="w-full flex items-center justify-between gap-3 p-3 rounded-lg border border-gray-100 hover:bg-gray-50 text-left"
                >
                  <span className="min-w-0">
                    <span className="block text-sm font-medium truncate">{r.exam_name}</span>
                    <span className="block text-xs text-gray-500">
                      {r.class_name || "Class?"} · {r.verified}/{r.sheets_total} verified
                    </span>
                  </span>
                  <Badge variant={STAGE_VARIANT[r.stage] ?? "neutral"}>{r.stage}</Badge>
                </button>
              ))}
            {!rows.filter((r) => !r.is_published && r.results === 0 && r.sheets_total > 0).length && (
              <p className="text-sm text-gray-400 py-4 text-center">Every exam with sheets is compiled</p>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <h2 className="font-semibold">Already compiled</h2>
          </CardHeader>
          <CardContent className="space-y-2">
            {rows
              .filter((r) => r.results > 0)
              .slice(0, 8)
              .map((r) => (
                <button
                  key={r.exam_id}
                  onClick={() => setExamId(String(r.exam_id))}
                  className="w-full flex items-center justify-between gap-3 p-3 rounded-lg border border-gray-100 hover:bg-gray-50 text-left"
                >
                  <span className="min-w-0">
                    <span className="block text-sm font-medium truncate">{r.exam_name}</span>
                    <span className="block text-xs text-gray-500">{r.results} results</span>
                  </span>
                  <Badge variant={STAGE_VARIANT[r.stage] ?? "neutral"}>{r.stage}</Badge>
                </button>
              ))}
            {!rows.filter((r) => r.results > 0).length && (
              <p className="text-sm text-gray-400 py-4 text-center">Nothing compiled yet</p>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  )
}

export default function ResultCompilationPage() {
  return (
    <PermissionGate codename="view_finalresult">
      <ResultCompilationPageInner />
    </PermissionGate>
  )
}
