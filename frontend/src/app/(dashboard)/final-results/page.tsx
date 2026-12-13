"use client"

import { useState } from "react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { Calculator, Eye, ListChecks, Table2, Trash2, Trophy } from "lucide-react"
import { classesApi, finalResultsApi, sectionsApi } from "@/lib/api"
import { usePermission } from "@/lib/auth"
import { apiErrorMessage, formatDate } from "@/lib/utils"
import type {
  ByPaperExamRef,
  ByPaperResponse,
  ByPaperRow,
  FinalResultExamOption,
  FinalResultResponse,
  FinalResultRow,
  SchoolClass,
  Section,
} from "@/lib/types"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import Select from "@/components/ui/select"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { Modal } from "@/components/ui/modal"
import { toast } from "sonner"
import { PermissionGate } from "@/components/permission-gate"

function BreakdownModal({ row, onClose }: { row: FinalResultRow | null; onClose: () => void }) {
  return (
    <Modal open={row !== null} onClose={onClose} title={row ? `${row.student_name} - per-exam breakdown` : ""}>
      {row && (
        <div className="space-y-3">
          <div className="flex flex-wrap gap-2 text-sm text-gray-600">
            <Badge variant={row.pass_status === "pass" ? "success" : "danger"}>
              {row.pass_status.toUpperCase()}
            </Badge>
            <Badge variant="neutral">Average: {row.average_percentage}%</Badge>
            {row.grade && <Badge variant="neutral">Grade: {row.grade}</Badge>}
            <span>
              Position #{row.position ?? "-"} &middot; Section #{row.section_rank ?? "-"}
            </span>
          </div>
          <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="bg-gray-50 border-b text-xs text-gray-500 uppercase">
              <tr>
                <th className="text-left px-3 py-2">Exam</th>
                <th className="text-right px-3 py-2">Marks</th>
                <th className="text-right px-3 py-2">%</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {row.breakdown.map((b) => (
                <tr key={b.exam_id}>
                  <td className="px-3 py-2">{b.exam_name}</td>
                  <td className="px-3 py-2 text-right">{b.marks_obtained} / {b.total_marks}</td>
                  <td className="px-3 py-2 text-right font-semibold">{b.percentage}%</td>
                </tr>
              ))}
            </tbody>
          </table>
          </div>
          <p className="text-xs text-gray-500">
            Average = mean of the {row.exams_included} ticked exam(s) &middot; pass threshold {row.pass_threshold}%
          </p>
        </div>
      )}
    </Modal>
  )
}

function ByPaperModal({
  row,
  exams,
  onClose,
}: {
  row: ByPaperRow | null
  exams: ByPaperExamRef[]
  onClose: () => void
}) {
  const examName = (id: number) => exams.find((e) => e.exam_id === id)?.name || `Exam #${id}`
  return (
    <Modal open={row !== null} onClose={onClose} title={row ? `${row.student_name} - per-paper breakdown` : ""}>
      {row && (
        <div className="space-y-3">
          <div className="flex flex-wrap gap-2 text-sm text-gray-600">
            <Badge variant="neutral">Overall: {row.average_percentage}%</Badge>
            <span>{row.exams_included} ticked exam(s)</span>
            {row.section_name && <span>Section {row.section_name}</span>}
          </div>
          {row.subjects.map((subject) => (
            <div key={subject.subject_id} className="rounded-lg border border-gray-200 overflow-hidden">
              <div className="flex items-center justify-between gap-2 px-3 py-2 bg-gray-50 border-b text-sm">
                <span className="font-medium truncate">{subject.subject_name}</span>
                <span className="text-gray-600 whitespace-nowrap">
                  Avg {subject.average_percentage}% &middot; {subject.average_marks} marks
                </span>
              </div>
              <table className="w-full text-sm">
                <tbody className="divide-y">
                  {subject.marks.map((m) => (
                    <tr key={m.exam_id}>
                      <td className="px-3 py-2">{examName(m.exam_id)}</td>
                      <td className="px-3 py-2 text-right text-gray-600">
                        {m.marks_obtained} / {m.total_marks}
                      </td>
                      <td className="px-3 py-2 text-right font-semibold">{m.percentage}%</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ))}
          <p className="text-xs text-gray-500">
            Each paper&apos;s average = mean of that paper&apos;s percentage in the ticked exams where the student has a
            mark. Read-only - nothing is saved.
          </p>
        </div>
      )}
    </Modal>
  )
}

function FinalResultsInner() {
  const queryClient = useQueryClient()
  const { can } = usePermission()

  const [classId, setClassId] = useState("")
  const [selected, setSelected] = useState<number[]>([])
  const [threshold, setThreshold] = useState("33")
  const [sectionFilter, setSectionFilter] = useState("")
  const [statusFilter, setStatusFilter] = useState("")
  const [detailRow, setDetailRow] = useState<FinalResultRow | null>(null)
  const [view, setView] = useState<"overall" | "paper">("overall")
  const [paperRow, setPaperRow] = useState<ByPaperRow | null>(null)

  const { data: classes } = useQuery({
    queryKey: ["classes"],
    queryFn: () => classesApi.list().then((r) => r.data as SchoolClass[]),
  })

  const { data: options, isLoading: optionsLoading } = useQuery({
    queryKey: ["final-result-exams", classId],
    queryFn: () => finalResultsApi.examOptions(Number(classId)).then((r) => r.data as FinalResultExamOption[]),
    enabled: !!classId,
  })

  const { data: sections } = useQuery({
    queryKey: ["sections", classId],
    queryFn: () => sectionsApi.list(Number(classId)).then((r) => r.data as Section[]),
    enabled: !!classId,
  })

  const { data: result, isLoading: resultLoading } = useQuery({
    queryKey: ["final-results", classId, sectionFilter, statusFilter],
    queryFn: () =>
      finalResultsApi
        .list(Number(classId), {
          section_id: sectionFilter ? Number(sectionFilter) : undefined,
          pass_status: statusFilter || undefined,
        })
        .then((r) => r.data as FinalResultResponse),
    enabled: !!classId,
  })

  // Read-only per-paper view over whatever is ticked right now - it never
  // waits for (or touches) the stored final result.
  const {
    data: byPaper,
    isLoading: byPaperLoading,
    isError: byPaperFailed,
    error: byPaperError,
  } = useQuery({
    queryKey: ["final-results-by-paper", classId, selected],
    queryFn: () =>
      finalResultsApi.byPaper(Number(classId), selected).then((r) => r.data as ByPaperResponse),
    enabled: !!classId && selected.length > 0 && view === "paper",
  })

  const pickClass = (value: string) => {
    setClassId(value)
    setSelected([])
    setSectionFilter("")
    setStatusFilter("")
  }

  const calculateMutation = useMutation({
    mutationFn: () =>
      finalResultsApi.calculate({
        class_id: Number(classId),
        exam_ids: selected,
        pass_threshold: Number(threshold) || 33,
      }),
    onSuccess: (res) => {
      const body = res.data as FinalResultResponse
      toast.success(`Final result calculated for ${body.calculated} students (${body.passed} passed, ${body.failed} failed)`)
      queryClient.invalidateQueries({ queryKey: ["final-results"] })
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to calculate final result")),
  })

  const clearMutation = useMutation({
    mutationFn: () => finalResultsApi.clear(Number(classId)),
    onSuccess: () => {
      toast.success("Final result cleared")
      queryClient.invalidateQueries({ queryKey: ["final-results"] })
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to clear")),
  })

  const toggleExam = (examId: number) =>
    setSelected((prev) => (prev.includes(examId) ? prev.filter((id) => id !== examId) : [...prev, examId]))

  const canCalculate = can("manage_finalresult") && selected.length > 0 && !calculateMutation.isPending
  const rows = result?.rows || []
  const classAverage =
    rows.length > 0 ? Math.round((rows.reduce((sum, r) => sum + r.average_percentage, 0) / rows.length) * 10) / 10 : null

  // The section filter applies to both views (client-side for the by-paper
  // table, since that view is not stored server-side).
  const paperRows = (byPaper?.rows || []).filter(
    (r) => !sectionFilter || r.section_id === Number(sectionFilter)
  )
  const paperClassAverage =
    paperRows.length > 0
      ? Math.round((paperRows.reduce((sum, r) => sum + r.average_percentage, 0) / paperRows.length) * 10) / 10
      : null
  const switchView = (next: "overall" | "paper") => {
    setView(next)
    setPaperRow(null)
  }

  return (
    <div className="space-y-6">
      <div className="flex items-start justify-between flex-wrap gap-3">
        <div>
          <h1 className="text-2xl font-bold flex items-center gap-2">
            <Trophy className="w-6 h-6 text-amber-500" />
            Final Results
          </h1>
          <p className="text-sm text-gray-500 mt-1">
            Tick any number of earlier exams - the average decides each student&apos;s result, position and pass/fail.
          </p>
        </div>
        {result && result.calculated > 0 && can("manage_finalresult") && (
          <Button
            variant="outline"
            loading={clearMutation.isPending}
            onClick={() => {
              if (confirm("Clear the calculated final result for this class?")) clearMutation.mutate()
            }}
          >
            <Trash2 className="w-4 h-4 mr-2" /> Clear
          </Button>
        )}
      </div>

      <Card>
        <CardHeader>
          <h2 className="font-semibold flex items-center gap-2">
            <span className="w-6 h-6 rounded-full bg-blue-100 text-blue-700 text-xs font-bold flex items-center justify-center">1</span>
            Choose class
          </h2>
        </CardHeader>
        <CardContent>
          <Select
            label="Class"
            className="w-72"
            options={classes?.map((c) => ({ value: c.id, label: c.name })) || []}
            placeholder="Select class"
            value={classId}
            onChange={(e) => pickClass(e.target.value)}
          />
        </CardContent>
      </Card>

      {classId && (
        <Card>
          <CardHeader>
            <div className="flex items-center justify-between flex-wrap gap-2">
              <h2 className="font-semibold flex items-center gap-2">
                <span className="w-6 h-6 rounded-full bg-blue-100 text-blue-700 text-xs font-bold flex items-center justify-center">2</span>
                <span className="flex items-center gap-2">
                  <ListChecks className="w-4 h-4" /> Tick the exams to include
                </span>
              </h2>
              <span className="text-xs text-gray-500">{selected.length} selected</span>
            </div>
          </CardHeader>
          <CardContent className="space-y-4">
            {optionsLoading && <Spinner />}
            {!optionsLoading && options?.length === 0 && (
              <p className="text-sm text-gray-500">
                No published exams for this class yet. Calculate and finalize exams first.
              </p>
            )}
            {options && options.length > 0 && (
              <>
                <div className="flex gap-2">
                  <Button size="sm" variant="outline" onClick={() => setSelected(options.map((o) => o.exam_id))}>
                    Select all
                  </Button>
                  <Button size="sm" variant="ghost" onClick={() => setSelected([])}>
                    Clear selection
                  </Button>
                </div>
                <div className="grid md:grid-cols-2 lg:grid-cols-3 gap-3">
                  {options.map((exam) => {
                    const checked = selected.includes(exam.exam_id)
                    return (
                      <label
                        key={exam.exam_id}
                        className={`flex items-start gap-3 rounded-lg border p-3 cursor-pointer transition-colors ${
                          checked ? "border-blue-600 bg-blue-50" : "border-gray-200 bg-white hover:bg-gray-50"
                        }`}
                      >
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={() => toggleExam(exam.exam_id)}
                          className="mt-1 rounded border-gray-300"
                        />
                        <span className="min-w-0">
                          <span className="block text-sm font-medium text-gray-900 truncate">{exam.name}</span>
                          <span className="block text-xs text-gray-500 capitalize">
                            {exam.exam_type.replace("_", " ")}
                            {exam.start_date ? ` · ${formatDate(exam.start_date)}` : ""}
                          </span>
                          <span className="block text-xs text-gray-400">{exam.results_count} results</span>
                        </span>
                      </label>
                    )
                  })}
                </div>
                <p className="text-xs text-gray-500">
                  Tick any number of exams (typically 3-4). Each student&apos;s average is taken over only the ticked
                  exams that have a result.
                </p>
              </>
            )}
            <div className="flex flex-wrap items-end gap-4 pt-2 border-t">
              <Input
                label="Pass mark from average (%)"
                type="number"
                min={0}
                max={100}
                className="w-56"
                value={threshold}
                onChange={(e) => setThreshold(e.target.value)}
              />
              <Button
                onClick={() => calculateMutation.mutate()}
                loading={calculateMutation.isPending}
                disabled={!canCalculate}
              >
                <Calculator className="w-4 h-4 mr-2" />
                Calculate Final Result
              </Button>
            </div>
          </CardContent>
        </Card>
      )}

      {classId && (
        <Card>
          <CardHeader>
            <div className="flex items-center justify-between flex-wrap gap-3">
              <h2 className="font-semibold flex items-center gap-2">
                <span className="w-6 h-6 rounded-full bg-blue-100 text-blue-700 text-xs font-bold flex items-center justify-center">3</span>
                Result
              </h2>
              <div className="flex flex-wrap items-center gap-3">
                <div className="flex rounded-lg border border-gray-200 overflow-hidden" role="group" aria-label="Result view">
                  <button
                    type="button"
                    onClick={() => switchView("overall")}
                    className={`px-3 py-1.5 text-sm font-medium cursor-pointer transition-colors ${
                      view === "overall" ? "bg-blue-600 text-white" : "bg-white text-gray-600 hover:bg-gray-50"
                    }`}
                  >
                    Overall
                  </button>
                  <button
                    type="button"
                    onClick={() => switchView("paper")}
                    className={`px-3 py-1.5 text-sm font-medium cursor-pointer transition-colors flex items-center gap-1.5 ${
                      view === "paper" ? "bg-blue-600 text-white" : "bg-white text-gray-600 hover:bg-gray-50"
                    }`}
                  >
                    <Table2 className="w-4 h-4" /> By paper
                  </button>
                </div>
                <Select
                  className="w-40"
                  value={sectionFilter}
                  onChange={(e) => setSectionFilter(e.target.value)}
                  placeholder="All sections"
                  options={sections?.map((s) => ({ value: s.id, label: s.name })) || []}
                />
                {view === "overall" && (
                  <Select
                    className="w-40"
                    value={statusFilter}
                    onChange={(e) => setStatusFilter(e.target.value)}
                    placeholder="Pass & fail"
                    options={[
                      { value: "pass", label: "Pass" },
                      { value: "fail", label: "Fail" },
                    ]}
                  />
                )}
              </div>
            </div>
          </CardHeader>
          <CardContent className="space-y-4">
            {view === "overall" && resultLoading && <Spinner />}

            {view === "overall" && !resultLoading && result && result.calculated > 0 && (
              <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
                <div className="rounded-lg bg-gray-50 px-4 py-3">
                  <p className="text-xs text-gray-500 uppercase">Students</p>
                  <p className="text-xl font-bold mt-0.5">{result.calculated}</p>
                </div>
                <div className="rounded-lg bg-green-50 px-4 py-3">
                  <p className="text-xs text-green-700 uppercase">Passed</p>
                  <p className="text-xl font-bold text-green-700 mt-0.5">{result.passed}</p>
                </div>
                <div className="rounded-lg bg-red-50 px-4 py-3">
                  <p className="text-xs text-red-700 uppercase">Failed</p>
                  <p className="text-xl font-bold text-red-700 mt-0.5">{result.failed}</p>
                </div>
                <div className="rounded-lg bg-blue-50 px-4 py-3">
                  <p className="text-xs text-blue-700 uppercase">Class average</p>
                  <p className="text-xl font-bold text-blue-700 mt-0.5">{classAverage ?? "-"}%</p>
                </div>
              </div>
            )}

            {view === "overall" && !resultLoading && result && result.calculated === 0 && (
              <p className="text-sm text-gray-500 py-6 text-center">
                No final result calculated yet - tick exams above and press Calculate.
              </p>
            )}

            {view === "overall" && !resultLoading && result && result.calculated > 0 && (
              <>
                <div className="flex flex-wrap gap-1.5">
                  {result.exam_ids.map((examId) => {
                    const exam = options?.find((o) => o.exam_id === examId)
                    return (
                      <Badge key={examId} variant="neutral">
                        {exam?.name || `Exam #${examId}`}
                      </Badge>
                    )
                  })}
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full text-sm">
                    <thead className="bg-gray-50 border-b text-xs text-gray-500 uppercase">
                      <tr>
                        <th className="text-left px-4 py-3">Position</th>
                        <th className="text-left px-4 py-3">Section rank</th>
                        <th className="text-left px-4 py-3">Student</th>
                        <th className="text-left px-4 py-3">Section</th>
                        <th className="text-right px-4 py-3">Average %</th>
                        <th className="text-right px-4 py-3">Exams</th>
                        <th className="text-left px-4 py-3">Grade</th>
                        <th className="text-left px-4 py-3">Status</th>
                        <th className="px-4 py-3" />
                      </tr>
                    </thead>
                    <tbody className="divide-y">
                      {rows.map((row) => (
                        <tr key={row.id} className="hover:bg-gray-50">
                          <td className="px-4 py-3 font-semibold">#{row.position ?? "-"}</td>
                          <td className="px-4 py-3 text-gray-600">#{row.section_rank ?? "-"}</td>
                          <td className="px-4 py-3">
                            {row.student_name}
                            {row.student_no && (
                              <span className="ml-2 text-xs text-gray-400 font-mono">#{row.student_no}</span>
                            )}
                          </td>
                          <td className="px-4 py-3 text-gray-600">{row.section_name || "-"}</td>
                          <td className="px-4 py-3 text-right font-semibold">{row.average_percentage}%</td>
                          <td className="px-4 py-3 text-right text-gray-600">{row.exams_included}</td>
                          <td className="px-4 py-3">{row.grade || "-"}</td>
                          <td className="px-4 py-3">
                            <Badge variant={row.pass_status === "pass" ? "success" : "danger"}>
                              {row.pass_status.toUpperCase()}
                            </Badge>
                          </td>
                          <td className="px-4 py-3 text-right">
                            <Button size="sm" variant="outline" onClick={() => setDetailRow(row)}>
                              <Eye className="w-4 h-4 mr-1" /> Details
                            </Button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </>
            )}

            {view === "paper" && selected.length === 0 && (
              <p className="text-sm text-gray-500 py-6 text-center">
                Tick the exams in step 2 to see each paper&apos;s average across them.
              </p>
            )}

            {view === "paper" && selected.length > 0 && byPaperLoading && <Spinner />}

            {view === "paper" && selected.length > 0 && !byPaperLoading && byPaperFailed && (
              <p className="text-sm text-red-600 py-6 text-center">
                {apiErrorMessage(byPaperError, "Failed to load per-paper averages")}
              </p>
            )}

            {view === "paper" && selected.length > 0 && !byPaperLoading && !byPaperFailed && byPaper && (
              <>
                <p className="text-xs text-gray-500">
                  Read-only: each paper&apos;s average across the {byPaper.exam_ids.length} ticked exam(s). Percentages
                  are averaged (not raw marks), so papers set out of different totals stay comparable. Nothing here is
                  saved.
                </p>

                <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
                  <div className="rounded-lg bg-gray-50 px-4 py-3">
                    <p className="text-xs text-gray-500 uppercase">Students</p>
                    <p className="text-xl font-bold mt-0.5">{byPaper.students}</p>
                  </div>
                  <div className="rounded-lg bg-gray-50 px-4 py-3">
                    <p className="text-xs text-gray-500 uppercase">Papers</p>
                    <p className="text-xl font-bold mt-0.5">{byPaper.subjects.length}</p>
                  </div>
                  <div className="rounded-lg bg-gray-50 px-4 py-3">
                    <p className="text-xs text-gray-500 uppercase">Exams ticked</p>
                    <p className="text-xl font-bold mt-0.5">{byPaper.exam_ids.length}</p>
                  </div>
                  <div className="rounded-lg bg-blue-50 px-4 py-3">
                    <p className="text-xs text-blue-700 uppercase">Class average</p>
                    <p className="text-xl font-bold text-blue-700 mt-0.5">{paperClassAverage ?? "-"}%</p>
                  </div>
                </div>

                <div className="flex flex-wrap gap-1.5">
                  {byPaper.exams.map((exam) => (
                    <Badge key={exam.exam_id} variant="neutral">
                      {exam.name}
                    </Badge>
                  ))}
                </div>

                {paperRows.length === 0 && (
                  <p className="text-sm text-gray-500 py-6 text-center">No students match the section filter.</p>
                )}

                {paperRows.length > 0 && (
                  <div className="overflow-x-auto">
                    <table className="w-full text-sm">
                      <thead className="bg-gray-50 border-b text-xs text-gray-500 uppercase">
                        <tr>
                          <th className="text-left px-4 py-3">Student</th>
                          <th className="text-left px-4 py-3">Section</th>
                          {byPaper.subjects.map((subject) => (
                            <th key={subject.subject_id} className="text-right px-4 py-3">
                              {subject.subject_name}
                            </th>
                          ))}
                          <th className="text-right px-4 py-3">Overall %</th>
                          <th className="text-right px-4 py-3">Exams</th>
                          <th className="px-4 py-3" />
                        </tr>
                      </thead>
                      <tbody className="divide-y">
                        {paperRows.map((row) => (
                          <tr key={row.student_id} className="hover:bg-gray-50">
                            <td className="px-4 py-3">
                              {row.student_name}
                              {row.student_no && (
                                <span className="ml-2 text-xs text-gray-400 font-mono">#{row.student_no}</span>
                              )}
                            </td>
                            <td className="px-4 py-3 text-gray-600">{row.section_name || "-"}</td>
                            {byPaper.subjects.map((subject) => {
                              const cell = row.subjects.find((c) => c.subject_id === subject.subject_id)
                              return (
                                <td key={subject.subject_id} className="px-4 py-3 text-right">
                                  {cell ? (
                                    <>
                                      <span className="font-semibold">{cell.average_percentage}%</span>
                                      <span className="block text-xs text-gray-400">{cell.average_marks} marks</span>
                                    </>
                                  ) : (
                                    <span className="text-gray-300">-</span>
                                  )}
                                </td>
                              )
                            })}
                            <td className="px-4 py-3 text-right font-semibold">{row.average_percentage}%</td>
                            <td className="px-4 py-3 text-right text-gray-600">{row.exams_included}</td>
                            <td className="px-4 py-3 text-right">
                              <Button size="sm" variant="outline" onClick={() => setPaperRow(row)}>
                                <Eye className="w-4 h-4 mr-1" /> Details
                              </Button>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </>
            )}
          </CardContent>
        </Card>
      )}

      <BreakdownModal row={detailRow} onClose={() => setDetailRow(null)} />
      <ByPaperModal
        row={paperRow}
        exams={byPaper?.exams || []}
        onClose={() => setPaperRow(null)}
      />
    </div>
  )
}

export default function FinalResultsPage() {
  return (
    <PermissionGate codename="view_finalresult">
      <FinalResultsInner />
    </PermissionGate>
  )
}
