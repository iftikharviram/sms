"use client"

import { useMemo, useState } from "react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import {
  BadgeCheck,
  Download,
  FileText,
  Hash,
  Pencil,
  RefreshCw,
  Ticket,
  Trash2,
  X,
} from "lucide-react"
import { examsApi, examRollsApi, studentsApi } from "@/lib/api"
import { usePermission } from "@/lib/auth"
import { apiErrorMessage, downloadBlob, formatDate } from "@/lib/utils"
import type { Exam, ExamRollNumber, RollAssignSettings, RollAssignResult, Student } from "@/lib/types"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import Select from "@/components/ui/select"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { PermissionGate } from "@/components/permission-gate"
import { toast } from "sonner"

const DEFAULT_SETTINGS: RollAssignSettings = {
  prefix_mode: "class_code",
  prefix: "",
  class_prefix_len: 2,
  start: 1,
  padding: 3,
  preserve: true,
  student_ids: [],
}

/**
 * The roll-number desk: issue this examination's roll numbers, correct any by
 * hand, then print the slips - one student, one section, or the whole exam in
 * a single PDF.
 *
 * Two rules the page is built around. Issued numbers are *stable*: a
 * regeneration with "keep existing" on never moves a number that has already
 * gone out on a printed slip, it only fills in students who joined later. And
 * the numbers belong to this exam alone - the permanent registration number
 * stays on the student's record, so admitting or withdrawing someone mid-year
 * cannot invalidate paper that has been printed.
 */
function RollNumbersPageInner() {
  const queryClient = useQueryClient()
  const { can } = usePermission()
  const canEdit = can("create_datesheet")

  const [examId, setExamId] = useState("")
  const [settings, setSettings] = useState<RollAssignSettings>(DEFAULT_SETTINGS)
  const [sectionFilter, setSectionFilter] = useState("")
  // "all" numbers everybody eligible (the default); "picked" narrows the run
  // to a hand-chosen subset via settings.student_ids.
  const [scope, setScope] = useState<"all" | "picked">("all")
  const [editing, setEditing] = useState<{ id: number; value: string } | null>(null)
  const [busy, setBusy] = useState<string | null>(null)

  const { data: exams, isLoading: loadingExams } = useQuery({
    queryKey: ["exams"],
    queryFn: () => examsApi.list({ limit: 200 }).then((r) => r.data as Exam[]),
  })

  const { data: rolls, isLoading } = useQuery({
    queryKey: ["exam-rolls", examId],
    queryFn: () => examRollsApi.rolls(Number(examId)).then((r) => r.data as ExamRollNumber[]),
    enabled: !!examId,
  })

  const exam = useMemo(() => exams?.find((e) => String(e.id) === examId), [exams, examId])

  // The class roster is only fetched once the controller narrows the run down
  // to particular students - issuing to everybody needs no list at all.
  const { data: roster, isLoading: rosterLoading } = useQuery({
    queryKey: ["students", "roster", exam?.class_id],
    queryFn: () =>
      studentsApi.list({ class_id: exam?.class_id, limit: 500 }).then((r) => r.data as Student[]),
    enabled: !!exam && scope === "picked",
  })

  // Derived from what is issued rather than a separate sections query, so the
  // filter only ever offers sections that actually have slips to print.
  const sections = useMemo(() => {
    const seen = new Map<number, string>()
    for (const roll of rolls ?? []) {
      if (roll.section_id != null && !seen.has(roll.section_id)) {
        seen.set(roll.section_id, roll.section_name || `Section ${roll.section_id}`)
      }
    }
    return [...seen.entries()].map(([value, label]) => ({ value: String(value), label }))
  }, [rolls])

  const visible = useMemo(() => {
    if (!sectionFilter) return rolls ?? []
    return (rolls ?? []).filter((roll) => String(roll.section_id) === sectionFilter)
  }, [rolls, sectionFilter])

  const assignMutation = useMutation({
    mutationFn: (payload: RollAssignSettings) => examRollsApi.assign(Number(examId), payload),
    onSuccess: (res) => {
      const result = res.data as RollAssignResult
      queryClient.invalidateQueries({ queryKey: ["exam-rolls", examId] })
      toast.success(
        result.preserved
          ? `${result.assigned} new roll number(s) issued, ${result.preserved} kept as they were`
          : `${result.assigned} roll number(s) issued`
      )
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Could not issue roll numbers")),
  })

  const updateMutation = useMutation({
    mutationFn: ({ id, roll_number }: { id: number; roll_number: string }) =>
      examRollsApi.updateRoll(id, { roll_number }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["exam-rolls", examId] })
      setEditing(null)
      toast.success("Roll number updated")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Could not update roll number")),
  })

  const clearMutation = useMutation({
    mutationFn: () => examRollsApi.clear(Number(examId)),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["exam-rolls", examId] })
      toast.success("Roll numbers withdrawn")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Could not withdraw roll numbers")),
  })

  /** Blob responses carry their error as JSON inside the body, so read it. */
  const blobError = async (err: unknown, fallback: string) => {
    try {
      const data = (err as { response?: { data?: Blob } })?.response?.data
      if (data && typeof data.text === "function") {
        const parsed = JSON.parse(await data.text())
        if (typeof parsed?.detail === "string") return parsed.detail
      }
    } catch {
      // not JSON - fall through to the generic message
    }
    return apiErrorMessage(err, fallback)
  }

  const download = async (kind: "all" | "section" | "one", roll?: ExamRollNumber) => {
    if (!examId) return
    const tag = kind === "one" ? `one-${roll?.id}` : kind === "section" ? `section-${sectionFilter}` : "all"
    setBusy(tag)
    try {
      const res =
        kind === "one"
          ? await examRollsApi.slipPdf(roll!.id)
          : kind === "section"
            ? await examRollsApi.slipsPdf(Number(examId), { sectionId: Number(sectionFilter) })
            : await examRollsApi.slipsPdf(Number(examId))
      const label =
        kind === "one"
          ? `roll-slip-${roll!.roll_number}.pdf`
          : kind === "section"
            ? `roll-slips-section-${sectionFilter}.pdf`
            : `roll-slips-${exam?.name?.replace(/[^a-z0-9]+/gi, "-").toLowerCase() ?? examId}.pdf`
      downloadBlob(res.data, label)
    } catch (err) {
      toast.error(await blobError(err, "Download failed"))
    } finally {
      setBusy(null)
    }
  }

  if (loadingExams) return <Spinner />

  const issued = rolls?.length ?? 0

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">Roll Numbers &amp; Slips</h1>
          <p className="text-sm text-gray-500 mt-1">
            Numbers belong to this exam only - issuing them again never moves a number already printed
          </p>
        </div>
        {examId && (
          <div className="flex flex-wrap gap-2">
            <Button
              variant="outline"
              onClick={() => download("all")}
              disabled={!issued}
              loading={busy === "all"}
            >
              <Download className="w-4 h-4 mr-2" /> All slips (PDF)
            </Button>
            {sectionFilter && (
              <Button variant="outline" onClick={() => download("section")} disabled={!issued}>
                <FileText className="w-4 h-4 mr-2" /> Section slips
              </Button>
            )}
          </div>
        )}
      </div>

      <Card>
        <CardContent className="py-4">
          <Select
            label="Exam"
            options={(exams ?? []).map((e) => ({
              value: e.id,
              label: `${e.name} - ${e.class_name || "Class?"} (${formatDate(e.start_date)})`,
            }))}
            placeholder="Choose an exam"
            value={examId}
            onChange={(e) => {
              setExamId(e.target.value)
              setSectionFilter("")
              setEditing(null)
            }}
          />
        </CardContent>
      </Card>

      {!examId && (
        <Card>
          <CardContent className="py-12 text-center text-sm text-gray-400">
            Pick an exam to issue its roll numbers
          </CardContent>
        </Card>
      )}

      {examId && isLoading && <Spinner />}

      {examId && exam && !isLoading && (
        <>
          <Card>
            <CardHeader>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Hash className="w-5 h-5 text-emerald-600" />
                  <h2 className="font-semibold">Issue roll numbers</h2>
                  <Badge variant={issued ? "success" : "neutral"}>
                    {issued ? `${issued} issued` : "None yet"}
                  </Badge>
                </div>
                <span className="text-xs text-gray-500">
                  {exam.class_name || "Class?"} · {exam.subjects.length} paper(s)
                </span>
              </div>
            </CardHeader>
            <CardContent className="space-y-5">
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-4">
                <div className="space-y-1">
                  <label className="text-sm font-medium">Numbering</label>
                  <Select
                    options={[
                      { value: "class_code", label: "Class-wise (06001)" },
                      { value: "custom", label: "Custom prefix" },
                      { value: "none", label: "Plain sequence (001)" },
                    ]}
                    value={settings.prefix_mode}
                    disabled={!canEdit}
                    onChange={(e) =>
                      setSettings((s) => ({ ...s, prefix_mode: e.target.value as RollAssignSettings["prefix_mode"] }))
                    }
                  />
                </div>
                {settings.prefix_mode === "custom" && (
                  <div className="space-y-1">
                    <label className="text-sm font-medium">Prefix</label>
                    <Input
                      value={settings.prefix}
                      placeholder="GV-"
                      disabled={!canEdit}
                      onChange={(e) => setSettings((s) => ({ ...s, prefix: e.target.value }))}
                    />
                  </div>
                )}
                <div className="space-y-1">
                  <label className="text-sm font-medium">Start at</label>
                  <Input
                    type="number"
                    min={0}
                    value={settings.start}
                    disabled={!canEdit}
                    onChange={(e) => setSettings((s) => ({ ...s, start: Number(e.target.value) || 0 }))}
                  />
                </div>
                <div className="space-y-1">
                  <label className="text-sm font-medium">Digits</label>
                  <Input
                    type="number"
                    min={1}
                    max={8}
                    value={settings.padding}
                    disabled={!canEdit}
                    onChange={(e) => setSettings((s) => ({ ...s, padding: Number(e.target.value) || 1 }))}
                  />
                </div>
                <div className="space-y-1">
                  <label className="text-sm font-medium">Class prefix width</label>
                  <Input
                    type="number"
                    min={1}
                    max={6}
                    value={settings.class_prefix_len}
                    disabled={!canEdit || settings.prefix_mode !== "class_code"}
                    onChange={(e) => setSettings((s) => ({ ...s, class_prefix_len: Number(e.target.value) || 1 }))}
                  />
                </div>
              </div>

              <label className="flex items-start gap-2 text-sm text-gray-600">
                <input
                  type="checkbox"
                  checked={settings.preserve}
                  disabled={!canEdit}
                  onChange={(e) => setSettings((s) => ({ ...s, preserve: e.target.checked }))}
                  className="w-4 h-4 mt-0.5"
                />
                <span>
                  Keep roll numbers already issued for this exam
                  {settings.preserve ? (
                    <> - new students get the next free number, nothing already printed moves.</>
                  ) : (
                    <strong className="text-red-600">
                      {" "}
                      - every number will be re-issued, so slips printed earlier become invalid.
                    </strong>
                  )}
                </span>
              </label>

              {/* Who gets a number: everybody eligible (the default) or a
                  hand-picked subset - a class sitting a supplementary paper,
                  or candidates handled outside the regular roster. */}
              <div className="space-y-2">
                <span className="text-sm font-medium">Who gets a number</span>
                <div className="flex flex-wrap gap-4">
                  <label className="flex items-center gap-2 text-sm text-gray-600">
                    <input
                      type="radio"
                      name="roll-scope"
                      checked={scope === "all"}
                      disabled={!canEdit}
                      onChange={() => {
                        setScope("all")
                        setSettings((s) => ({ ...s, student_ids: [] }))
                      }}
                      className="w-4 h-4"
                    />
                    Every eligible student in the class
                  </label>
                  <label className="flex items-center gap-2 text-sm text-gray-600">
                    <input
                      type="radio"
                      name="roll-scope"
                      checked={scope === "picked"}
                      disabled={!canEdit}
                      onChange={() => setScope("picked")}
                      className="w-4 h-4"
                    />
                    Only the students I pick
                  </label>
                </div>

                {scope === "picked" && (
                  <div className="rounded-lg border border-gray-200">
                    <div className="flex items-center justify-between gap-2 border-b bg-gray-50 px-3 py-2 text-xs">
                      <span className="text-gray-600">
                        {settings.student_ids.length} of {roster?.length ?? 0} selected
                      </span>
                      <span className="flex gap-3">
                        <button
                          type="button"
                          className="text-blue-600 hover:underline"
                          disabled={!canEdit}
                          onClick={() =>
                            setSettings((s) => ({ ...s, student_ids: (roster ?? []).map((st) => st.id) }))
                          }
                        >
                          All
                        </button>
                        <button
                          type="button"
                          className="text-blue-600 hover:underline"
                          disabled={!canEdit}
                          onClick={() => setSettings((s) => ({ ...s, student_ids: [] }))}
                        >
                          None
                        </button>
                      </span>
                    </div>
                    <div className="max-h-56 divide-y divide-gray-100 overflow-y-auto">
                      {rosterLoading && (
                        <div className="px-3 py-4 text-sm text-gray-500">Loading the class list...</div>
                      )}
                      {roster?.map((st) => {
                        const on = settings.student_ids.includes(st.id)
                        return (
                          <label
                            key={st.id}
                            className="flex cursor-pointer items-center gap-3 px-3 py-2 text-sm hover:bg-gray-50"
                          >
                            <input
                              type="checkbox"
                              checked={on}
                              disabled={!canEdit}
                              onChange={() =>
                                setSettings((s) => ({
                                  ...s,
                                  student_ids: on
                                    ? s.student_ids.filter((id) => id !== st.id)
                                    : [...s.student_ids, st.id],
                                }))
                              }
                              className="w-4 h-4"
                            />
                            <span className="font-medium">
                              {st.first_name} {st.last_name}
                            </span>
                            <span className="text-xs text-gray-500">{st.admission_number || st.student_id}</span>
                          </label>
                        )
                      })}
                      {!rosterLoading && roster?.length === 0 && (
                        <div className="px-3 py-4 text-sm text-gray-400">No students in this class yet</div>
                      )}
                    </div>
                  </div>
                )}
                {scope === "picked" && settings.student_ids.length === 0 && (
                  <p className="text-xs text-amber-600">
                    Pick at least one student before issuing - an empty selection would number everybody.
                  </p>
                )}
              </div>

              {canEdit && (
                <div className="flex flex-wrap gap-2">
                  <Button
                    loading={assignMutation.isPending}
                    onClick={() => {
                      // An empty student_ids list means "everybody" to the API,
                      // so a half-made selection has to be stopped here.
                      if (scope === "picked" && settings.student_ids.length === 0) {
                        toast.error("Pick at least one student to number")
                        return
                      }
                      assignMutation.mutate(settings)
                    }}
                  >
                    <BadgeCheck className="w-4 h-4 mr-2" />
                    {issued ? "Issue for new students" : "Issue roll numbers"}
                  </Button>
                  {issued > 0 && (
                    <Button
                      variant="outline"
                      loading={clearMutation.isPending}
                      onClick={() => {
                        if (window.confirm("Withdraw every roll number issued for this exam?")) {
                          clearMutation.mutate()
                        }
                      }}
                    >
                      <Trash2 className="w-4 h-4 mr-2" /> Withdraw all
                    </Button>
                  )}
                </div>
              )}
            </CardContent>
          </Card>

          {issued > 0 && (
            <Card>
              <CardHeader>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <Ticket className="w-5 h-5 text-blue-600" />
                    <h2 className="font-semibold">Issued roll numbers</h2>
                  </div>
                  {sections.length > 1 && (
                    <div className="w-full sm:w-56">
                      <Select
                        options={[{ value: "", label: "All sections" }, ...sections]}
                        value={sectionFilter}
                        onChange={(e) => setSectionFilter(e.target.value)}
                      />
                    </div>
                  )}
                </div>
              </CardHeader>
              <CardContent className="p-0">
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[760px] text-sm">
                    <thead className="bg-gray-50 border-b text-xs text-gray-500 uppercase">
                      <tr>
                        <th className="text-left px-5 py-3">Roll</th>
                        <th className="text-left px-3 py-3">Student</th>
                        <th className="text-left px-3 py-3">Father</th>
                        <th className="text-left px-3 py-3">Class / Section</th>
                        <th className="text-left px-3 py-3">Admission No</th>
                        <th className="text-right px-3 py-3">Slip</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-gray-100">
                      {visible.map((roll) => (
                        <tr key={roll.id} className="hover:bg-gray-50">
                          <td className="px-5 py-2.5">
                            {editing?.id === roll.id ? (
                              <div className="flex items-center gap-1">
                                <div className="w-32">
                                  <Input
                                    autoFocus
                                    value={editing.value}
                                    onChange={(e) => setEditing({ id: roll.id, value: e.target.value })}
                                    onKeyDown={(e) => {
                                      if (e.key === "Enter" && editing.value.trim()) {
                                        updateMutation.mutate({ id: roll.id, roll_number: editing.value.trim() })
                                      }
                                      if (e.key === "Escape") setEditing(null)
                                    }}
                                  />
                                </div>
                                <button
                                  aria-label="Save roll number"
                                  disabled={updateMutation.isPending}
                                  onClick={() =>
                                    updateMutation.mutate({ id: roll.id, roll_number: editing.value.trim() })
                                  }
                                  className="text-emerald-600 hover:text-emerald-700"
                                >
                                  <BadgeCheck className="w-4 h-4" />
                                </button>
                                <button
                                  aria-label="Cancel"
                                  onClick={() => setEditing(null)}
                                  className="text-gray-400 hover:text-gray-600"
                                >
                                  <X className="w-4 h-4" />
                                </button>
                              </div>
                            ) : (
                              <div className="flex items-center gap-2">
                                <span className="font-mono font-semibold">{roll.roll_number}</span>
                                {canEdit && (
                                  <button
                                    aria-label={`Edit roll number for ${roll.student_name}`}
                                    onClick={() => setEditing({ id: roll.id, value: roll.roll_number })}
                                    className="text-gray-300 hover:text-gray-600"
                                  >
                                    <Pencil className="w-3.5 h-3.5" />
                                  </button>
                                )}
                              </div>
                            )}
                          </td>
                          <td className="px-3 py-2.5">
                            <div className="font-medium">{roll.student_name}</div>
                            {roll.student_no && (
                              <div className="text-xs text-gray-400">{roll.student_no}</div>
                            )}
                          </td>
                          <td className="px-3 py-2.5 text-gray-600">{roll.father_name || "-"}</td>
                          <td className="px-3 py-2.5 text-gray-600">
                            {roll.class_name || "-"} / {roll.section_name || "-"}
                          </td>
                          <td className="px-3 py-2.5 text-gray-600">{roll.admission_number || "-"}</td>
                          <td className="px-3 py-2.5 text-right">
                            <Button
                              variant="ghost"
                              size="sm"
                              onClick={() => download("one", roll)}
                              loading={busy === `one-${roll.id}`}
                            >
                              <Download className="w-4 h-4 mr-1" /> PDF
                            </Button>
                          </td>
                        </tr>
                      ))}
                      {!visible.length && (
                        <tr>
                          <td colSpan={6} className="px-6 py-10 text-center text-sm text-gray-400">
                            No students match this filter
                          </td>
                        </tr>
                      )}
                    </tbody>
                  </table>
                </div>
              </CardContent>
            </Card>
          )}

          <p className="flex items-center gap-2 text-xs text-gray-400">
            <RefreshCw className="w-3.5 h-3.5" />
            Slips show the exam&apos;s date sheet - publish it first if students should see their papers.
          </p>
        </>
      )}
    </div>
  )
}

export default function RollNumbersPage() {
  return (
    <PermissionGate codename="view_datesheet">
      <RollNumbersPageInner />
    </PermissionGate>
  )
}
