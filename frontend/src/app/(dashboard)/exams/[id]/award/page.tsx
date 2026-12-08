"use client"

import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query"
import { useEffect, useRef, useState } from "react"
import Link from "next/link"
import { useParams } from "next/navigation"
import { toast } from "sonner"
import { awardSheetsApi, examsApi } from "@/lib/api"
import { useAuth } from "@/lib/auth"
import type { AwardSheet, AwardSheetDetail, ResultRow } from "@/lib/types"
import { apiErrorMessage } from "@/lib/utils"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { VoiceInput } from "@/components/ui/voice-input"
import { Modal } from "@/components/ui/modal"
import { ArrowLeft, Calculator, CheckCircle, FileDown, FileUp, Lock, Save } from "lucide-react"

export default function AwardWorkbenchPage() {
  const { id } = useParams<{ id: string }>()
  const examId = Number(id)
  const queryClient = useQueryClient()
  const { user } = useAuth()
  // The oversight roles (superuser, Admin, Examination Controller) verify and
  // correct across every section; teachers only ever touch their own sheets.
  const isAdmin = !!user?.is_superuser || user?.role?.name === "Admin" || user?.role?.name === "Examiner"

  const [sheetId, setSheetId] = useState<number | null>(null)
  const [marks, setMarks] = useState<Record<number, Record<number, string>>>({})
  const seededSheets = useRef<Set<number>>(new Set())
  const [correctionOpen, setCorrectionOpen] = useState(false)
  const [correctionReason, setCorrectionReason] = useState("")
  const [overrideTarget, setOverrideTarget] = useState<ResultRow | null>(null)
  const [overrideReason, setOverrideReason] = useState("")
  const [overrideRemarks, setOverrideRemarks] = useState("")
  const [preview, setPreview] = useState<{
    valid: number
    errors: number
    error_rows: string[]
    payload: { student_id: number; marks_obtained: number }[]
  } | null>(null)
  const [importing, setImporting] = useState<number | null>(null)
  const [finalizeConfirmOpen, setFinalizeConfirmOpen] = useState(false)

  const { data: exam, isLoading: examLoading } = useQuery({
    queryKey: ["exam", id],
    queryFn: () => examsApi.get(examId).then(r => r.data),
    enabled: !!user,
  })

  const { data: sheets, isLoading: sheetsLoading } = useQuery({
    queryKey: ["award-sheets", examId],
    queryFn: () => awardSheetsApi.list({ exam_id: examId }).then(r => r.data as AwardSheet[]),
    enabled: !!user && !!exam,
  })

  const { data: detail, isLoading: detailLoading } = useQuery({
    queryKey: ["award-sheet", sheetId],
    queryFn: () => awardSheetsApi.get(sheetId!).then(r => r.data as AwardSheetDetail),
    enabled: !!sheetId && !!user,
  })

  const { data: results } = useQuery({
    queryKey: ["exams-results", examId],
    queryFn: () => examsApi.results(examId).then(r => r.data),
    enabled: isAdmin && !!user && !!exam,
  })

  useEffect(() => {
    if (!detail || !sheetId || seededSheets.current.has(sheetId)) return
    seededSheets.current.add(sheetId)
    const rec: Record<number, string> = {}
    detail.students?.forEach(s => { rec[s.id] = s.marks_obtained == null ? "" : String(s.marks_obtained) })
    setMarks(p => ({ ...p, [sheetId]: rec }))
  }, [detail, sheetId])

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ["award-sheets", examId] })
    queryClient.invalidateQueries({ queryKey: ["award-sheet", sheetId] })
    queryClient.invalidateQueries({ queryKey: ["exams-results", examId] })
  }

  const toastErr = (err: unknown) => toast.error(apiErrorMessage(err, "Request failed"), { duration: 6000 })

  const saveMarksMutation = useMutation({
    mutationFn: ({ sid, rows }: { sid: number; rows: { student_id: number; marks_obtained: number }[] }) =>
      awardSheetsApi.saveMarks(sid, rows),
    onSuccess: (res) => {
      const rec: Record<number, string> = {}
      res.data.students?.forEach((s: { id: number; marks_obtained: number | null }) => {
        rec[s.id] = s.marks_obtained == null ? "" : String(s.marks_obtained)
      })
      setMarks(p => ({ ...p, [res.data.id]: rec }))
      invalidate()
      toast.success("Marks saved (draft)")
    },
    onError: toastErr,
  })

  const submitMutation = useMutation({
    mutationFn: (sid: number) => awardSheetsApi.submit(sid),
    onSuccess: () => { invalidate(); toast.success("Sheet submitted for review") },
    onError: toastErr,
  })

  const verifyMutation = useMutation({
    mutationFn: (sid: number) => awardSheetsApi.verify(sid),
    onSuccess: () => { invalidate(); toast.success("Sheet verified") },
    onError: toastErr,
  })

  const bulkVerifyMutation = useMutation({
    mutationFn: () => awardSheetsApi.bulkVerify(examId),
    onSuccess: (r) => { invalidate(); toast.success(`${r.data.verified} sheet(s) verified`) },
    onError: toastErr,
  })

  const correctionMutation = useMutation({
    mutationFn: ({ sid, reason }: { sid: number; reason: string }) => awardSheetsApi.correctionRequest(sid, reason),
    onSuccess: () => { setCorrectionOpen(false); setCorrectionReason(""); invalidate(); toast.success("Correction requested") },
    onError: toastErr,
  })

  const decisionMutation = useMutation({
    mutationFn: ({ sid, accept }: { sid: number; accept: boolean }) => awardSheetsApi.correctionDecision(sid, accept),
    onSuccess: (r) => {
      invalidate()
      toast.success(r.data.status === "draft" ? "Correction accepted - sheet reopened" : "Correction rejected")
    },
    onError: toastErr,
  })

  const generateMutation = useMutation({
    mutationFn: () => awardSheetsApi.generate(examId),
    onSuccess: (r) => { invalidate(); toast.success(`${r.data.created} sheet(s) generated, ${r.data.skipped} skipped`) },
    onError: toastErr,
  })

  const calculateMutation = useMutation({
    mutationFn: () => examsApi.calculate(examId),
    onSuccess: (r) => { invalidate(); toast.success(`Results calculated for ${r.data.calculated} students`) },
    onError: (err) => {
      const detail = (err as { response?: { data?: { detail?: unknown } } }).response?.data?.detail
      if (Array.isArray(detail)) {
        toast.error(
          detail.map((x: { section_name?: string; message?: string }) => `${x.section_name || "?"}: ${x.message}`).join(" · "),
          { duration: 9000 }
        )
      } else {
        toast.error(apiErrorMessage(err, "Calculation failed"), { duration: 9000 })
      }
    },
  })

  const finalizeMutation = useMutation({
    mutationFn: () => examsApi.finalize(examId),
    onSuccess: () => { invalidate(); toast.success("Results finalized and published") },
    onError: toastErr,
  })

  const overrideMutation = useMutation({
    mutationFn: ({ studentId, reason, remarks }: { studentId: number; reason: string; remarks: string }) =>
      examsApi.overrideResult(examId, studentId, { reason, remarks: remarks || null }),
    onSuccess: () => {
      setOverrideTarget(null); setOverrideReason(""); setOverrideRemarks("")
      invalidate(); toast.success("Pass override applied")
    },
    onError: toastErr,
  })

  const importConfirmMutation = useMutation({
    mutationFn: ({ sid, rows }: { sid: number; rows: { student_id: number; marks_obtained: number }[] }) =>
      awardSheetsApi.importConfirm(sid, rows),
    onSuccess: () => { setPreview(null); setImporting(null); invalidate(); toast.success("Excel marks imported") },
    onError: toastErr,
  })

  function handleSave(sid: number) {
    const rows = Object.entries(marks[sid] || {})
      .filter(([, v]) => v.trim() !== "")
      .map(([studentId, v]) => ({ student_id: Number(studentId), marks_obtained: Number(v) }))
    if (rows.length === 0) { toast.error("Enter marks first"); return }
    saveMarksMutation.mutate({ sid, rows })
  }

  function handleSubmit(sid: number) {
    if (!confirm("Submit this sheet for review? Marks are locked once submitted.")) return
    submitMutation.mutate(sid)
  }

  async function handleTemplateDownload(sid: number) {
    try {
      const res = await awardSheetsApi.downloadTemplate(sid)
      const url = URL.createObjectURL(new Blob([res.data as BlobPart]))
      const a = document.createElement("a")
      a.href = url
      a.download = `award-sheet-${sid}.xlsx`
      a.click()
      URL.revokeObjectURL(url)
    } catch (err) { toast.error(apiErrorMessage(err, "Download failed")) }
  }

  function handleImportFile(e: React.ChangeEvent<HTMLInputElement>, sid: number) {
    const file = e.target.files?.[0]
    e.target.value = ""
    if (!file) return
    setImporting(sid)
    setPreview(null)
    awardSheetsApi.importPreview(sid, file)
      .then(res => {
        setPreview({
          valid: res.data.valid,
          errors: res.data.errors,
          error_rows: (res.data.error_rows ?? []).map((er: { row_no: number | null; student: string; message: string }) =>
            `${er.row_no ?? "-"} ${er.student}: ${er.message}`),
          payload: res.data.rows_payload ?? [],
        })
      })
      .catch((err: unknown) => { setImporting(null); toast.error(apiErrorMessage(err, "Import failed")) })
  }

  const sheet = sheets?.find(s => s.id === sheetId) ?? null
  const editable = !!sheet && sheet.status === "draft"

  if (examLoading || sheetsLoading) return <Spinner />
  if (!exam) return <p className="text-gray-500">Exam not found</p>

  const sections = new Map<number, AwardSheet[]>()
  ;(sheets ?? []).forEach(s => {
    const list = sections.get(s.section_id) ?? []
    list.push(s)
    sections.set(s.section_id, list)
  })

  return (
    <div className="space-y-6">
      <Link href="/exams" className="inline-flex items-center gap-1 text-sm text-gray-500 hover:text-gray-700">
        <ArrowLeft className="w-4 h-4" /> Back to Exams
      </Link>

      <Card>
        <CardHeader>
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div>
              <h1 className="text-2xl font-bold">{exam.name} — Award Sheets</h1>
              <p className="text-sm text-gray-500 capitalize">{exam.exam_type} · {exam.class_name}</p>
            </div>
            <div className="flex flex-wrap gap-2">
              <Button variant="outline" size="sm" onClick={() => generateMutation.mutate()} loading={generateMutation.isPending}>
                Generate Sheets
              </Button>
              {isAdmin && (
                <>
                  <Button variant="outline" size="sm" onClick={() => bulkVerifyMutation.mutate()} loading={bulkVerifyMutation.isPending}>
                    <CheckCircle className="w-4 h-4 mr-1" /> Verify All
                  </Button>
                  <Button variant="outline" size="sm" onClick={() => calculateMutation.mutate()} loading={calculateMutation.isPending}>
                    <Calculator className="w-4 h-4 mr-1" /> Calculate
                  </Button>
                  {!exam.is_published && (results?.total_students ?? 0) > 0 && (
                    <Button size="sm" onClick={() => setFinalizeConfirmOpen(true)} loading={finalizeMutation.isPending}>
                      Finalize
                    </Button>
                  )}
                </>
              )}
              <Badge variant={exam.is_published ? "success" : "warning"}>{exam.is_published ? "Published" : "Open"}</Badge>
            </div>
          </div>
        </CardHeader>
      </Card>

      {sheets && sheets.length === 0 && (
        <Card><CardContent className="py-10 text-center text-gray-500">
          {isAdmin ? "No award sheets yet — click Generate Sheets." : "No award sheets assigned to you."}
        </CardContent></Card>
      )}

      {Array.from(sections.entries()).map(([sectionId, list]) => (
        <div key={sectionId}>
          <h2 className="text-sm font-semibold text-gray-600 uppercase tracking-wide mb-2">{list[0].section_name}</h2>
          <div className="grid md:grid-cols-2 xl:grid-cols-3 gap-4">
            {list.map(s => (
              <Card key={s.id} className={s.id === sheetId ? "ring-2 ring-blue-500" : ""}>
                <CardHeader className="pb-2">
                  <div className="flex items-start justify-between">
                    <div>
                      <h3 className="font-semibold">{s.subject_name} <span className="text-gray-400 text-xs">/ {s.subject_total_marks}</span></h3>
                      <p className="text-xs text-gray-500">by {s.teacher_name || "unassigned"}{s.is_excel ? " · Excel" : ""}</p>
                    </div>
                    <SheetStatusBadge s={s} />
                  </div>
                </CardHeader>
                <CardContent className="text-sm">
                  <div className="flex justify-between"><span className="text-gray-500">Entered</span><span>{s.marks_count}/{s.students_count}</span></div>
                  {s.correction_reason && (
                    <div className="mt-2 text-xs text-yellow-700 bg-yellow-50 rounded px-2 py-1">Correction: {s.correction_reason}</div>
                  )}
                  <div className="mt-3 flex flex-wrap gap-2">
                    <Button size="sm" variant="outline" onClick={() => setSheetId(s.id)}>Open</Button>
                    {/* Same rationale as the detail view: draft sheets must be
                        submittable by the oversight roles, otherwise a sheet with
                        no assigned teacher can never leave draft. */}
                    {s.status === "draft" && (
                      <Button size="sm" onClick={() => handleSubmit(s.id)} loading={submitMutation.isPending}>Submit</Button>
                    )}
                    {isAdmin && s.status === "submitted" && !s.correction_req_at && (
                      <Button size="sm" onClick={() => verifyMutation.mutate(s.id)} loading={verifyMutation.isPending}>Verify</Button>
                    )}
                    {isAdmin && s.correction_req_at && (
                      <>
                        <Button size="sm" variant="outline" onClick={() => decisionMutation.mutate({ sid: s.id, accept: true })} loading={decisionMutation.isPending}>Allow Edit</Button>
                        <Button size="sm" variant="danger" onClick={() => decisionMutation.mutate({ sid: s.id, accept: false })} loading={decisionMutation.isPending}>Reject</Button>
                      </>
                    )}
                  </div>
                </CardContent>
              </Card>
            ))}
          </div>
        </div>
      ))}

      {sheet && (
        <Card>
          <CardHeader>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="font-semibold">{sheet.subject_name} — {sheet.section_name}</h2>
                <p className="text-xs text-gray-500">
                  Total {sheet.subject_total_marks} · Pass marks {sheet.subject_pass_marks} · Entered {sheet.marks_count}/{sheet.students_count}
                </p>
              </div>
              <div className="flex flex-wrap gap-2">
                <Button variant="outline" size="sm" onClick={() => handleTemplateDownload(sheet.id)}><FileDown className="w-4 h-4 mr-1" /> Template</Button>
                <label className="inline-flex items-center">
                  <span className={`inline-flex items-center rounded-lg border border-gray-300 bg-white px-2.5 py-1.5 text-xs font-medium text-gray-700 transition-colors hover:bg-gray-50 cursor-pointer ${editable ? "" : "opacity-50 cursor-not-allowed pointer-events-none"}`}>
                    <FileUp className="w-4 h-4 mr-1" /> Import Excel
                  </span>
                  <input
                    type="file"
                    accept=".xlsx"
                    className="hidden"
                    disabled={!editable}
                    onChange={e => handleImportFile(e, sheet.id)}
                  />
                </label>
                {editable && (
                  <>
                    <Button size="sm" variant="secondary" onClick={() => handleSave(sheet.id)} loading={saveMarksMutation.isPending}>
                      <Save className="w-4 h-4 mr-1" /> Save
                    </Button>
                    {/* Submit is the teacher's step, but an admin must be able to
                        submit too - sheets with no assigned teacher (no matching
                        teacher_subject_assignment) would otherwise be stuck in
                        draft forever: every teacher gets 403 and the oversight
                        roles had no way to move them out of draft. */}
                    <Button size="sm" onClick={() => handleSubmit(sheet.id)} loading={submitMutation.isPending}>
                      <Lock className="w-4 h-4 mr-1" /> Submit
                    </Button>
                  </>
                )}
                {sheet.status === "submitted" && !isAdmin && !sheet.correction_req_at && (
                  <Button size="sm" variant="outline" onClick={() => setCorrectionOpen(true)}>Request Correction</Button>
                )}
                {isAdmin && sheet.status === "submitted" && !sheet.correction_req_at && (
                  <Button size="sm" onClick={() => verifyMutation.mutate(sheet.id)} loading={verifyMutation.isPending}>
                    <CheckCircle className="w-4 h-4 mr-1" /> Verify
                  </Button>
                )}
                {isAdmin && sheet.correction_req_at && (
                  <>
                    <Button size="sm" variant="outline" onClick={() => decisionMutation.mutate({ sid: sheet.id, accept: true })} loading={decisionMutation.isPending}>Accept Edit</Button>
                    <Button size="sm" variant="danger" onClick={() => decisionMutation.mutate({ sid: sheet.id, accept: false })} loading={decisionMutation.isPending}>Reject</Button>
                  </>
                )}
              </div>
            </div>
            {sheet.correction_reason && (
              <p className="text-xs text-yellow-700 mt-1">Correction requested: {sheet.correction_reason}</p>
            )}
          </CardHeader>
          <CardContent className="p-0 overflow-x-auto">
            {detailLoading ? (
              <div className="py-8"><Spinner /></div>
            ) : (
              <table className="w-full">
                <thead className="bg-gray-50 border-b">
                  <tr>
                    <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Roll</th>
                    <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Student</th>
                    <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Adm. No</th>
                    <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Marks (max {sheet.subject_total_marks})</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {(detail?.students ?? []).map(st => (
                    <tr key={st.id} className="hover:bg-gray-50">
                      <td className="px-6 py-3 text-sm text-gray-500">{st.roll_number ?? "-"}</td>
                      <td className="px-6 py-3 text-sm">{st.name}</td>
                      <td className="px-6 py-3 text-sm font-mono">{st.student_no}</td>
                      <td className="px-6 py-3 text-right">
                        <Input
                          type="number"
                          min={0}
                          max={sheet.subject_total_marks}
                          className="w-24 text-right ml-auto"
                          value={marks[sheet.id]?.[st.id] ?? ""}
                          disabled={!editable}
                          onChange={e => setMarks(p => ({ ...p, [sheet.id]: { ...p[sheet.id], [st.id]: e.target.value } }))}
                        />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </CardContent>
        </Card>
      )}

      {isAdmin && results && results.total_students > 0 && (
        <Card>
          <CardHeader>
            <div className="flex items-center justify-between">
              <h2 className="font-semibold">Results ({results.total_students})</h2>
              <Badge variant={results.published ? "success" : "warning"}>{results.published ? "Final" : "Draft"}</Badge>
            </div>
          </CardHeader>
          <CardContent>
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="bg-gray-50 border-b">
                  <tr>
                    <th className="text-left px-4 py-2 text-xs font-medium text-gray-500 uppercase">Rank</th>
                    <th className="text-left px-4 py-2 text-xs font-medium text-gray-500 uppercase">Student</th>
                    <th className="text-left px-4 py-2 text-xs font-medium text-gray-500 uppercase">Section</th>
                    <th className="text-right px-4 py-2 text-xs font-medium text-gray-500 uppercase">Marks</th>
                    <th className="text-right px-4 py-2 text-xs font-medium text-gray-500 uppercase">%</th>
                    <th className="text-right px-4 py-2 text-xs font-medium text-gray-500 uppercase">Grade</th>
                    <th className="text-left px-4 py-2 text-xs font-medium text-gray-500 uppercase">Status</th>
                    <th className="text-right px-4 py-2" />
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {results.results.map((r: ResultRow) => (
                    <tr key={r.id} className="hover:bg-gray-50">
                      <td className="px-4 py-2">{r.position ?? "-"}</td>
                      <td className="px-4 py-2 font-medium">{r.student_name}</td>
                      <td className="px-4 py-2 text-gray-500">{r.section_name ?? "-"}</td>
                      <td className="px-4 py-2 text-right">{r.marks_obtained}/{r.total_marks}</td>
                      <td className="px-4 py-2 text-right">{r.percentage}%</td>
                      <td className="px-4 py-2 text-right">{r.grade ?? "-"}</td>
                      <td className="px-4 py-2">
                        {r.pass_status === "pass" ? (
                          <Badge variant="success">PASS{r.is_overridden ? " (override)" : ""}</Badge>
                        ) : (
                          <Badge variant="danger">FAIL</Badge>
                        )}
                      </td>
                      <td className="px-4 py-2 text-right">
                        {r.pass_status !== "pass" && (
                          <Button size="sm" variant="outline" onClick={() => setOverrideTarget(r)}>Override</Button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </CardContent>
        </Card>
      )}

      <Modal open={!!overrideTarget} onClose={() => setOverrideTarget(null)} title={`Pass Override — ${overrideTarget?.student_name}`}>
        <div className="space-y-4">
          {overrideTarget && (
            <>
              <div className="text-sm text-gray-600">
                Current: <Badge variant="danger">FAIL</Badge> · {overrideTarget.marks_obtained}/{overrideTarget.total_marks} ({overrideTarget.percentage}%)
                {overrideTarget.subject_results.length > 0 && (
                  <div className="mt-1 space-y-0.5">
                    {overrideTarget.subject_results.map((sr, i) => (
                      <div key={i} className="text-xs">{sr.subject_name}: {sr.marks_obtained}/{sr.total_marks}</div>
                    ))}
                  </div>
                )}
              </div>
              <Input label="Reason (required)" value={overrideReason} onChange={e => setOverrideReason(e.target.value)} placeholder="e.g. medical leave, clerical error" />
              <Input label="Remarks" value={overrideRemarks} onChange={e => setOverrideRemarks(e.target.value)} placeholder="optional note" />
              <VoiceInput
                value={overrideRemarks}
                onChange={setOverrideRemarks}
                label="the remark"
                className="-mt-1"
              />
              <div className="flex justify-end gap-3">
                <Button variant="secondary" onClick={() => setOverrideTarget(null)}>Cancel</Button>
                <Button
                  onClick={() => overrideMutation.mutate({ studentId: overrideTarget.student_id, reason: overrideReason, remarks: overrideRemarks })}
                  loading={overrideMutation.isPending}
                >
                  Apply Override
                </Button>
              </div>
            </>
          )}
        </div>
      </Modal>

      <Modal open={!!preview} onClose={() => { setPreview(null); setImporting(null) }} title="Excel Import Preview">
        {preview && (
          <>
            <div className="flex gap-4 mb-4">
              <Badge variant="success">{preview.valid} valid</Badge>
              <Badge variant="danger">{preview.errors} issues</Badge>
            </div>
            {preview.error_rows.length > 0 && (
              <div className="bg-red-50 rounded p-3 mb-4 space-y-1 text-xs text-red-700 max-h-40 overflow-auto">
                {preview.error_rows.map((e, i) => <div key={i}>{e}</div>)}
              </div>
            )}
            {preview.valid === 0 && preview.errors === 0 && (
              <p className="text-sm text-gray-600">No student rows found in the file.</p>
            )}
            <div className="flex justify-end gap-3">
              <Button variant="secondary" onClick={() => { setPreview(null); setImporting(null) }}>Close</Button>
              {preview.valid > 0 && sheetId && (
                <Button onClick={() => importConfirmMutation.mutate({ sid: sheetId, rows: preview.payload })} loading={importConfirmMutation.isPending}>
                  Apply {preview.valid} row{preview.valid > 1 ? "s" : ""}
                </Button>
              )}
            </div>
          </>
        )}
      </Modal>

      <Modal open={finalizeConfirmOpen} onClose={() => setFinalizeConfirmOpen(false)} title="Finalize & Publish Results">
        <div className="space-y-4">
          <p className="text-sm text-gray-600">
            This will finalize all calculated results and publish them to students/parents.
            <strong> No further changes will be allowed after this.</strong>
          </p>
          {sheets && (
            <div className="bg-gray-50 rounded p-4 space-y-2">
              <h4 className="text-sm font-medium text-gray-700">Award Sheet Status Summary</h4>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-sm">
                <div className="flex justify-between"><span className="text-gray-500">Total sheets:</span><span className="font-medium">{sheets.length}</span></div>
                <div className="flex justify-between"><span className="text-gray-500">Verified:</span><span className="font-medium text-green-600">{sheets.filter(s => s.status === "verified").length}</span></div>
                <div className="flex justify-between"><span className="text-gray-500">Submitted:</span><span className="font-medium text-blue-600">{sheets.filter(s => s.status === "submitted").length}</span></div>
                <div className="flex justify-between"><span className="text-gray-500">Draft:</span><span className="font-medium text-gray-600">{sheets.filter(s => s.status === "draft").length}</span></div>
              </div>
              {sheets.some(s => s.status !== "verified") && (
                <p className="text-xs text-amber-600 bg-amber-50 rounded px-2 py-1 mt-2">
                  Warning: Some sheets are not verified yet. Calculate will skip unverified sections.
                </p>
              )}
            </div>
          )}
          {results && (
            <div className="bg-gray-50 rounded p-4 space-y-2">
              <h4 className="text-sm font-medium text-gray-700">Results Summary</h4>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-sm">
                <div className="flex justify-between"><span className="text-gray-500">Total students:</span><span className="font-medium">{results.total_students}</span></div>
                <div className="flex justify-between"><span className="text-gray-500">Pass:</span><span className="font-medium text-green-600">{results.results.filter((r: ResultRow) => r.pass_status === "pass").length}</span></div>
                <div className="flex justify-between"><span className="text-gray-500">Fail:</span><span className="font-medium text-red-600">{results.results.filter((r: ResultRow) => r.pass_status !== "pass").length}</span></div>
                <div className="flex justify-between"><span className="text-gray-500">Overrides:</span><span className="font-medium text-amber-600">{results.results.filter((r: ResultRow) => r.is_overridden).length}</span></div>
              </div>
            </div>
          )}
          <div className="flex justify-end gap-3">
            <Button variant="secondary" onClick={() => setFinalizeConfirmOpen(false)}>Cancel</Button>
            <Button onClick={() => { setFinalizeConfirmOpen(false); finalizeMutation.mutate() }} loading={finalizeMutation.isPending}>
              Confirm Finalize & Publish
            </Button>
          </div>
        </div>
      </Modal>

      <Modal open={correctionOpen} onClose={() => { setCorrectionOpen(false); setCorrectionReason("") }} title="Request Correction">
        <div className="space-y-4">
          <Input label="Reason" value={correctionReason} onChange={e => setCorrectionReason(e.target.value)} required placeholder="what needs fixing?" />
          <div className="flex justify-end gap-3">
            <Button variant="secondary" onClick={() => setCorrectionOpen(false)}>Cancel</Button>
            <Button onClick={() => sheetId && correctionMutation.mutate({ sid: sheetId, reason: correctionReason })} loading={correctionMutation.isPending}>
              Send
            </Button>
          </div>
        </div>
      </Modal>

      {importing && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-gray-900/30">
          <Card><CardContent className="py-8 px-10"><Spinner /></CardContent></Card>
        </div>
      )}
    </div>
  )
}

function SheetStatusBadge({ s }: { s: AwardSheet }) {
  if (s.status === "verified") return <Badge variant="success">Verified</Badge>
  if (s.correction_req_at) return <Badge variant="warning">Correction</Badge>
  if (s.status === "submitted") return <Badge variant="info">Submitted</Badge>
  return <Badge variant="neutral">Draft</Badge>
}
