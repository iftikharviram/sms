"use client"

import { useState } from "react"
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query"
import { classesApi, papersApi, questionsApi, schoolSettingsApi, subjectsApi } from "@/lib/api"
import { usePermission } from "@/lib/auth"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import Select from "@/components/ui/select"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { MediumToggle, mediumStyle } from "@/components/ui/medium-toggle"
import { PermissionGate } from "@/components/permission-gate"
import { apiErrorMessage, formatDate } from "@/lib/utils"
import type { Availability, Medium, MediumSettings, Paper, SchoolClass, Subject } from "@/lib/types"
import { MEDIUM_LABEL } from "@/lib/types"
import {
  ArrowRightLeft,
  FileText,
  Printer,
  RefreshCw,
  Sparkles,
  Trash2,
  X,
} from "lucide-react"
import { toast } from "sonner"

const TYPE_LABEL: Record<string, string> = {
  mcq: "MCQ",
  short: "Short answer",
  long: "Long answer",
}

const TYPE_ORDER = ["mcq", "short", "long"] as const

const emptyForm = {
  class_id: "",
  subject_id: "",
  title: "",
  duration_minutes: "120",
  mcq_count: "10",
  short_count: "5",
  long_count: "2",
}

const letter = (i: number) => String.fromCharCode(65 + i)

/**
 * Paper Generator: pick a class and a subject, tick the chapter RANGE the
 * paper may draw from, say how many questions of each type it needs, and the
 * bank is drawn at random but spread evenly across those chapters.
 *
 * Nothing is ever generated silently short: the availability panel shows what
 * each chapter can supply, and if the request outruns the bank the draw is
 * refused with the exact shortfall instead of a thinner paper.
 *
 * The result is a SNAPSHOT - preview it, drop or swap individual questions,
 * re-draw the whole thing, then print. Later edits to the bank never reach a
 * paper that has already been made.
 */
function PaperGeneratorWorkspace() {
  const queryClient = useQueryClient()
  const { can } = usePermission()

  const [form, setForm] = useState(emptyForm)
  const [previewId, setPreviewId] = useState<number | null>(null)
  /** The teacher's own ticks per medium:class:subject; absent = everything. */
  const [overrides, setOverrides] = useState<Record<string, string[]>>({})
  // null = follow the school's medium until the teacher picks one himself.
  const [mediumChoice, setMediumChoice] = useState<Medium | null>(null)

  const classId = form.class_id ? Number(form.class_id) : null
  const subjectId = form.subject_id ? Number(form.subject_id) : null

  const classesQ = useQuery({
    queryKey: ["classes"],
    queryFn: () => classesApi.list({ limit: 500 }).then((r) => r.data as SchoolClass[]),
  })

  const subjectsQ = useQuery({
    queryKey: ["subjects"],
    queryFn: () => subjectsApi.list({ limit: 500 }).then((r) => r.data as Subject[]),
  })

  const mediumQ = useQuery({
    queryKey: ["school-settings", "medium"],
    queryFn: () => schoolSettingsApi.medium().then((r) => r.data as MediumSettings),
  })

  const medium: Medium = mediumChoice ?? mediumQ.data?.medium ?? "english"

  const availabilityQ = useQuery({
    queryKey: ["questions", "availability", classId, subjectId, medium],
    queryFn: () =>
      questionsApi
        .availability(classId as number, subjectId as number, medium)
        .then((r) => r.data as Availability),
    enabled: !!classId && !!subjectId,
  })

  const papersQ = useQuery({
    queryKey: ["papers", medium],
    queryFn: () => papersApi.list({ medium, limit: 100 }).then((r) => r.data as Paper[]),
  })

  const previewQ = useQuery({
    queryKey: ["papers", previewId],
    queryFn: () => papersApi.get(previewId as number).then((r) => r.data as Paper),
    enabled: previewId !== null,
  })

  const availability = availabilityQ.data
  const targetKey = classId && subjectId ? `${medium}:${classId}:${subjectId}` : null
  const chapterList = availability ? availability.chapters.map((c) => c.chapter) : []
  // Derived, never seeded by an effect: until the teacher ticks anything, the
  // whole range counts as selected (which is also the first paint after
  // availability arrives, so the shortfall banner cannot flash an empty range).
  // Chapters that leave the bank are pruned here rather than written back.
  const override = targetKey ? overrides[targetKey] : undefined
  const activeSelection = override ? override.filter((c) => chapterList.includes(c)) : chapterList

  const selectChapters = (chapters: string[]) => {
    if (!targetKey) return
    setOverrides((prev) => ({ ...prev, [targetKey]: chapters }))
  }

  const toggleChapter = (chapter: string) => {
    if (!targetKey) return
    const current = overrides[targetKey] ?? chapterList
    selectChapters(
      current.includes(chapter) ? current.filter((c) => c !== chapter) : [...current, chapter]
    )
  }

  const selectedCounts = (availability?.chapters ?? []).filter((c) => activeSelection.includes(c.chapter))
  const have = {
    mcq: selectedCounts.reduce((n, c) => n + c.mcq, 0),
    short: selectedCounts.reduce((n, c) => n + c.short, 0),
    long: selectedCounts.reduce((n, c) => n + c.long, 0),
  }
  const want = {
    mcq: Number(form.mcq_count) || 0,
    short: Number(form.short_count) || 0,
    long: Number(form.long_count) || 0,
  }
  const shortfalls = TYPE_ORDER.filter((t) => want[t] > have[t])
  const totalWanted = want.mcq + want.short + want.long

  const generateMutation = useMutation({
    mutationFn: () =>
      papersApi.generate({
        class_id: classId,
        subject_id: subjectId,
        title: form.title.trim(),
        chapters: activeSelection,
        mcq_count: want.mcq,
        short_count: want.short,
        long_count: want.long,
        duration_minutes: form.duration_minutes ? Number(form.duration_minutes) : null,
        medium,
      }),
    onSuccess: (res) => {
      const paper = res.data as Paper
      queryClient.invalidateQueries({ queryKey: ["papers"] })
      setPreviewId(paper.id)
      toast.success(`"${paper.title}" drawn - ${paper.questions?.length ?? 0} questions, ${paper.total_marks} marks`)
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Could not draw the paper")),
  })

  const paperAction = useMutation({
    mutationFn: ({ kind, paper, pqId }: { kind: string; paper: Paper; pqId?: number }) => {
      if (kind === "remove") return papersApi.removeQuestion(paper.id, pqId as number)
      if (kind === "replace") return papersApi.replaceQuestion(paper.id, pqId as number)
      if (kind === "regenerate") return papersApi.regenerate(paper.id)
      return papersApi.delete(paper.id)
    },
    onSuccess: (res, vars) => {
      queryClient.invalidateQueries({ queryKey: ["papers"] })
      if (vars.kind === "delete") {
        if (previewId === vars.paper.id) setPreviewId(null)
        toast.success("Paper deleted")
        return
      }
      // Remove / replace / regenerate all answer with the paper itself, and a
      // regenerate hands back a NEW id (the old one is gone).
      const updated = res.data as Paper
      setPreviewId(updated.id)
      toast.success(
        vars.kind === "remove"
          ? "Question dropped - the rest renumbered"
          : vars.kind === "replace"
            ? "Question swapped for another of the same chapter and type"
            : "Paper re-drawn from its original configuration"
      )
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Action failed")),
  })

  const classNames = new Map((classesQ.data ?? []).map((c) => [c.id, c.name]))
  const subjectNames = new Map((subjectsQ.data ?? []).map((s) => [s.id, s.name]))
  const nameOfClass = (id: number) => classNames.get(id) ?? `Class ${id}`
  const nameOfSubject = (id: number) => subjectNames.get(id) ?? `Subject ${id}`

  const canGenerate =
    !!classId &&
    !!subjectId &&
    !!form.title.trim() &&
    activeSelection.length > 0 &&
    totalWanted > 0 &&
    shortfalls.length === 0 &&
    !generateMutation.isPending

  const preview = previewQ.data
  // The detail payload carries no created_at (only the list rows do), so the
  // "Generated" date is read back off the matching list row.
  const listedPaper = (papersQ.data ?? []).find((p) => p.id === previewId)
  const drawn = [...(preview?.questions ?? [])].sort((a, b) => a.position - b.position)

  const answerFor = (q: (typeof drawn)[number]) => {
    if (q.question_type === "mcq") {
      const index = q.options.findIndex((o) => o.is_correct)
      return index >= 0 ? `${letter(index)}. ${q.options[index].text}` : "—"
    }
    return q.answer_text?.trim() || "—"
  }

  const renderBody = (q: (typeof drawn)[number]) => (
    <div className="mt-1.5 space-y-1">
      {q.question_type === "mcq" && (
        <ul className="grid gap-x-6 gap-y-0.5 sm:grid-cols-2" {...mediumStyle(preview?.medium)}>
          {q.options.map((o, i) => (
            <li key={i}>{letter(i)}. {o.text}</li>
          ))}
        </ul>
      )}
    </div>
  )

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3 print:hidden">
        <div>
          <h1 className="text-2xl font-bold">Paper Generator</h1>
          <p className="text-sm text-gray-500 mt-1">
            Choose a chapter range and how many of each question type you need - the bank is drawn
            at random and spread across those chapters, never silently short.
          </p>
        </div>
        {preview && (
          <Button variant="outline" onClick={() => window.print()}>
            <Printer className="w-4 h-4 mr-2" /> Print Paper
          </Button>
        )}
      </div>

      {/* ---------------------------------------------------- configuration */}
      <Card className="print:hidden">
        <CardHeader>
          <div className="flex items-center gap-2">
            <Sparkles className="w-5 h-5 text-[var(--pane-accent,#2563eb)]" />
            <h2 className="font-semibold">Configure the paper</h2>
          </div>
        </CardHeader>
        <CardContent className="space-y-4">
          {/* Which half of the bank this paper is drawn from. One paper is
              monolingual: the availability counts, the chapter ticks and the
              draw itself all follow this switch. */}
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-gray-200 bg-gray-50 px-3 py-2.5">
            <div>
              <p className="text-sm font-medium text-gray-700">Paper medium *</p>
              <p className="text-xs text-gray-400 mt-0.5">
                Only questions written in this language are counted and drawn.
              </p>
            </div>
            <MediumToggle
              value={medium}
              onChange={setMediumChoice}
              label={`School default: ${MEDIUM_LABEL[mediumQ.data?.medium ?? "english"]}`}
            />
          </div>

          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <Select
              label="Class *"
              placeholder="Select a class"
              value={form.class_id}
              onChange={(e) => setForm((p) => ({ ...p, class_id: e.target.value }))}
              options={(classesQ.data ?? []).map((c) => ({ value: c.id, label: c.name }))}
            />
            <Select
              label="Subject *"
              placeholder="Select a subject"
              value={form.subject_id}
              onChange={(e) => setForm((p) => ({ ...p, subject_id: e.target.value }))}
              options={(subjectsQ.data ?? []).map((s) => ({ value: s.id, label: s.name }))}
            />
            <Input
              label="Paper title *"
              value={form.title}
              onChange={(e) => setForm((p) => ({ ...p, title: e.target.value }))}
              placeholder="e.g. Unit Test 2 - Mathematics"
            />
            <Input
              label="Duration (minutes)"
              type="number"
              min={1}
              max={600}
              value={form.duration_minutes}
              onChange={(e) => setForm((p) => ({ ...p, duration_minutes: e.target.value }))}
            />
          </div>

          {/* chapter range + what each chapter can supply */}
          <div className="rounded-lg border border-gray-200">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-gray-200 px-3 py-2">
              <span className="text-sm font-medium text-gray-700">
                Chapter range *{" "}
                <span className="font-normal text-gray-400">
                  ({activeSelection.length} of {availability?.chapters.length ?? 0} selected)
                </span>
              </span>
              <div className="flex gap-2">
                <Button variant="ghost" size="sm" onClick={() => selectChapters(chapterList)}>
                  All
                </Button>
                <Button variant="ghost" size="sm" onClick={() => selectChapters([])}>
                  None
                </Button>
              </div>
            </div>
            <div className="p-3">
              {!classId || !subjectId ? (
                <p className="text-sm text-gray-400">Pick a class and subject to see the bank.</p>
              ) : availabilityQ.isLoading ? (
                <div className="py-4">
                  <Spinner />
                </div>
              ) : (availability?.chapters.length ?? 0) === 0 ? (
                <p className="text-sm text-gray-400">
                  No active {MEDIUM_LABEL[medium]} questions yet for this class and subject - add
                  some in the <span className="font-medium text-gray-600">Question Bank</span>{" "}
                  first.
                </p>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-sm">
                    <thead>
                      <tr className="text-left text-xs text-gray-400">
                        <th className="pb-2 font-medium w-8" />
                        <th className="pb-2 font-medium">Chapter</th>
                        <th className="pb-2 font-medium text-center w-20">MCQ</th>
                        <th className="pb-2 font-medium text-center w-24">Short</th>
                        <th className="pb-2 font-medium text-center w-20">Long</th>
                      </tr>
                    </thead>
                    <tbody>
                      {(availability?.chapters ?? []).map((c) => {
                        const on = activeSelection.includes(c.chapter)
                        return (
                          <tr
                            key={c.chapter}
                            onClick={() => toggleChapter(c.chapter)}
                            className={`cursor-pointer border-t border-gray-100 ${on ? "bg-[var(--pane-wash,#eff6ff)]" : ""}`}
                          >
                            <td className="py-2">
                              <input
                                type="checkbox"
                                checked={on}
                                onChange={() => toggleChapter(c.chapter)}
                                onClick={(e) => e.stopPropagation()}
                                className="h-4 w-4 cursor-pointer rounded border-gray-300"
                                aria-label={`Include ${c.chapter}`}
                              />
                            </td>
                            <td className="py-2 font-medium text-gray-700">{c.chapter}</td>
                            <td className="py-2 text-center">{c.mcq}</td>
                            <td className="py-2 text-center">{c.short}</td>
                            <td className="py-2 text-center">{c.long}</td>
                          </tr>
                        )
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </div>

          <div className="grid gap-3 sm:grid-cols-3">
            <Input
              label="MCQ questions"
              type="number"
              min={0}
              max={200}
              value={form.mcq_count}
              onChange={(e) => setForm((p) => ({ ...p, mcq_count: e.target.value }))}
            />
            <Input
              label="Short-answer questions"
              type="number"
              min={0}
              max={200}
              value={form.short_count}
              onChange={(e) => setForm((p) => ({ ...p, short_count: e.target.value }))}
            />
            <Input
              label="Long-answer questions"
              type="number"
              min={0}
              max={200}
              value={form.long_count}
              onChange={(e) => setForm((p) => ({ ...p, long_count: e.target.value }))}
            />
          </div>

          {availability && shortfalls.length > 0 && (
            <div className="rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-800">
              The selected chapters cannot cover this request:{" "}
              {shortfalls.map((t) => `${have[t]} eligible ${TYPE_LABEL[t]} question(s) exist (you asked for ${want[t]})`).join("; ")}.
              Add questions to the bank or widen the chapter range.
            </div>
          )}

          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="text-xs text-gray-500">
              {activeSelection.length} chapter(s) · {totalWanted} question(s) requested
              {availability ? ` · ${have.mcq + have.short + have.long} available in range` : ""}
            </p>
            <Button
              onClick={() => generateMutation.mutate()}
              disabled={!canGenerate}
              loading={generateMutation.isPending}
            >
              <Sparkles className="w-4 h-4 mr-2" /> Generate Paper
            </Button>
          </div>
        </CardContent>
      </Card>

      {/* ---------------------------------------------------------- papers */}
      <Card className="print:hidden">
        <CardHeader>
          <div className="flex items-center gap-2">
            <FileText className="w-5 h-5 text-[var(--pane-accent,#2563eb)]" />
            <h2 className="font-semibold">Generated papers</h2>
            <span className="text-xs text-gray-400">{papersQ.data?.length ?? 0} total</span>
          </div>
        </CardHeader>
        <CardContent className="p-0">
          {papersQ.isLoading ? (
            <div className="py-8">
              <Spinner />
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-left text-gray-500 border-b">
                    <th className="px-4 py-2 font-medium">Title</th>
                    <th className="px-4 py-2 font-medium">Class · Subject</th>
                    <th className="px-4 py-2 font-medium">Chapters</th>
                    <th className="px-4 py-2 font-medium">Draw</th>
                    <th className="px-4 py-2 font-medium">Marks</th>
                    <th className="px-4 py-2 font-medium">Created</th>
                    <th className="px-4 py-2 font-medium" />
                  </tr>
                </thead>
                <tbody>
                  {(papersQ.data ?? []).map((p) => (
                    <tr key={p.id} className="border-b last:border-0 hover:bg-gray-50">
                      <td className="px-4 py-2.5 font-medium">
                        <span className="flex flex-wrap items-center gap-2">
                          {p.title}
                          <Badge variant="neutral">{MEDIUM_LABEL[p.medium] ?? p.medium}</Badge>
                        </span>
                      </td>
                      <td className="px-4 py-2.5 text-gray-600">
                        {nameOfClass(p.class_id)} · {nameOfSubject(p.subject_id)}
                      </td>
                      <td className="px-4 py-2.5 text-xs text-gray-500 max-w-52">
                        {p.chapters.join(", ")}
                      </td>
                      <td className="px-4 py-2.5 whitespace-nowrap">
                        <span className="text-blue-700">{p.mcq_count}</span>
                        <span className="text-gray-400"> / </span>
                        <span className="text-amber-700">{p.short_count}</span>
                        <span className="text-gray-400"> / </span>
                        <span className="text-green-700">{p.long_count}</span>
                        <span className="ml-1 text-xs text-gray-400">(mcq/short/long)</span>
                      </td>
                      <td className="px-4 py-2.5">{p.total_marks}</td>
                      <td className="px-4 py-2.5 text-gray-500">{formatDate(p.created_at)}</td>
                      <td className="px-4 py-2.5 text-right whitespace-nowrap">
                        <button
                          onClick={() => setPreviewId(p.id)}
                          className="text-blue-600 hover:underline text-xs mr-3 cursor-pointer"
                        >
                          Open
                        </button>
                        {can("delete_paper") && (
                          <button
                            onClick={() => paperAction.mutate({ kind: "delete", paper: p })}
                            className="text-red-600 hover:underline text-xs cursor-pointer"
                          >
                            <Trash2 className="w-3.5 h-3.5 inline" /> Delete
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                  {(papersQ.data ?? []).length === 0 && (
                    <tr>
                      <td colSpan={7} className="px-4 py-8 text-center text-gray-400">
                        No papers yet - configure one above and press Generate.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>

      {/* ----------------------------------------------------- print sheet */}
      {previewId !== null && (
        <Card>
          <CardHeader className="print:border-b-2 print:border-black">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <h2 className="font-semibold text-lg">{preview?.title ?? "…"}</h2>
                <p className="text-sm text-gray-500 mt-0.5">
                  {preview ? `${nameOfClass(preview.class_id)} · ${nameOfSubject(preview.subject_id)}` : ""}
                  {preview?.duration_minutes ? ` · ${preview.duration_minutes} minutes` : ""}
                  {preview ? ` · ${preview.total_marks} marks` : ""}
                </p>
                {preview && (
                  <p className="text-xs text-gray-400 mt-0.5">
                    {MEDIUM_LABEL[preview.medium] ?? preview.medium} medium · Chapters:{" "}
                    {preview.chapters.join(", ")} · Generated{" "}
                    {formatDate(listedPaper?.created_at ?? null)}
                  </p>
                )}
              </div>
              <div className="flex flex-wrap gap-2 print:hidden">
                <Button variant="ghost" size="sm" onClick={() => setPreviewId(null)}>
                  <X className="w-3.5 h-3.5 mr-1" /> Close
                </Button>
                {can("update_paper") && (
                  <>
                    <Button
                      variant="outline"
                      size="sm"
                      disabled={paperAction.isPending}
                      onClick={() => preview && paperAction.mutate({ kind: "regenerate", paper: preview })}
                    >
                      <RefreshCw className="w-3.5 h-3.5 mr-1" /> Re-draw
                    </Button>
                    <Button variant="outline" size="sm" onClick={() => window.print()}>
                      <Printer className="w-3.5 h-3.5 mr-1" /> Print
                    </Button>
                  </>
                )}
                {can("delete_paper") && (
                  <Button
                    variant="danger"
                    size="sm"
                    disabled={paperAction.isPending}
                    onClick={() => preview && paperAction.mutate({ kind: "delete", paper: preview })}
                  >
                    <Trash2 className="w-3.5 h-3.5 mr-1" /> Delete
                  </Button>
                )}
              </div>
            </div>
          </CardHeader>
          <CardContent>
            {previewQ.isLoading ? (
              <div className="py-8">
                <Spinner />
              </div>
            ) : preview ? (
              <>
                <div className="mb-4 flex flex-wrap gap-6 text-sm text-gray-600 print:mb-6">
                  <span>
                    Name: <span className="inline-block w-40 border-b border-gray-400" />
                  </span>
                  <span>
                    Roll no: <span className="inline-block w-28 border-b border-gray-400" />
                  </span>
                  <span>
                    Date: <span className="inline-block w-32 border-b border-gray-400" />
                  </span>
                </div>

                <ol className="space-y-4">
                  {drawn.map((q, i) => {
                    const previous = drawn[i - 1]
                    const startsSection = !previous || previous.question_type !== q.question_type
                    return (
                      <li key={q.id}>
                        {startsSection && (
                          <div className="mb-2 mt-4 first:mt-0 flex items-center gap-2">
                            <h3 className="text-sm font-semibold uppercase tracking-wide text-gray-500">
                              {TYPE_LABEL[q.question_type]}
                            </h3>
                            <span className="h-px flex-1 bg-gray-200" />
                          </div>
                        )}
                        <div className="flex items-start gap-3">
                          <span className="mt-0.5 inline-flex h-6 min-w-6 shrink-0 items-center justify-center rounded-full bg-gray-100 px-1.5 text-xs font-semibold text-gray-700">
                            {q.position}.
                          </span>
                          <div className="min-w-0 flex-1">
                            <p className="text-gray-800" {...mediumStyle(preview.medium)}>
                              {q.question_text}
                            </p>
                            {renderBody(q)}
                            <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-gray-400 print:hidden">
                              <Badge variant="neutral">{q.marks} mark{q.marks === 1 ? "" : "s"}</Badge>
                              <Badge variant="neutral" className="capitalize">{q.difficulty}</Badge>
                              <Badge variant="neutral">{q.chapter}</Badge>
                              {can("update_paper") && (
                                <>
                                  <button
                                    onClick={() => paperAction.mutate({ kind: "replace", paper: preview, pqId: q.id })}
                                    disabled={paperAction.isPending}
                                    className="text-blue-600 hover:underline cursor-pointer"
                                  >
                                    <ArrowRightLeft className="w-3 h-3 inline mr-0.5" /> Swap
                                  </button>
                                  <button
                                    onClick={() => paperAction.mutate({ kind: "remove", paper: preview, pqId: q.id })}
                                    disabled={paperAction.isPending}
                                    className="text-red-600 hover:underline cursor-pointer"
                                  >
                                    <X className="w-3 h-3 inline mr-0.5" /> Remove
                                  </button>
                                </>
                              )}
                            </div>
                          </div>
                        </div>
                      </li>
                    )
                  })}
                  {drawn.length === 0 && (
                    <li className="text-center text-gray-400">This paper has no questions left.</li>
                  )}
                </ol>

                <div className="mt-8 border-t border-dashed border-gray-300 pt-4">
                  <h3 className="text-sm font-semibold uppercase tracking-wide text-gray-500">
                    Answer key
                  </h3>
                  <ul
                    className="mt-2 grid gap-1.5 text-sm text-gray-600 sm:grid-cols-2"
                    {...mediumStyle(preview?.medium)}
                  >
                    {drawn.map((q) => (
                      <li key={q.id}>
                        <span className="font-medium">{q.position}.</span> {answerFor(q)}
                      </li>
                    ))}
                  </ul>
                </div>
              </>
            ) : (
              <p className="py-8 text-center text-gray-400">Paper not found.</p>
            )}
          </CardContent>
        </Card>
      )}
    </div>
  )
}

export default function PaperGeneratorPage() {
  return (
    <PermissionGate codename="view_paper">
      <PaperGeneratorWorkspace />
    </PermissionGate>
  )
}
