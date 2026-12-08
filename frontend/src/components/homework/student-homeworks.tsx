"use client"

import { useMemo, useState } from "react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { BookOpen, CalendarDays, CheckCircle2, Download, Eye, ListChecks, Send } from "lucide-react"
import { fileUrl, homeworkApi } from "@/lib/api"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import Select from "@/components/ui/select"
import { Spinner } from "@/components/ui/spinner"
import { HomeworkStatusBadge, dueLabel } from "@/components/homework/status"
import { HomeworkDetailModal } from "@/components/homework/homework-detail-modal"
import { apiErrorMessage, formatDate } from "@/lib/utils"
import type { Homework } from "@/lib/types"
import { toast } from "sonner"

interface Draft {
  file: File | null
  remarks: string
}

/**
 * The student's To-Do list: one list, every subject, nearest deadline first.
 *
 * Sourced from /homeworks/todo rather than grouped by subject, because that is
 * the question a student actually has - "what do I owe, and when?" - not
 * "what did English set?". Subject stays visible on each row and as a filter,
 * so nothing is lost by flattening it.
 *
 * Split into To do / Done: a To-Do list that mixes finished work in with open
 * work stops being a list you can trust at a glance. Only ever the student's
 * own class/section - the API scopes the query.
 */
export function StudentHomeworks() {
  const queryClient = useQueryClient()
  const [subject, setSubject] = useState("")
  const [detail, setDetail] = useState<Homework | null>(null)
  const [drafts, setDrafts] = useState<Record<number, Draft>>({})

  const myQ = useQuery({
    queryKey: ["my-homeworks"],
    queryFn: () => homeworkApi.todo().then((r) => r.data as Homework[]),
  })

  const submitMutation = useMutation({
    mutationFn: ({ id, file, remarks }: { id: number; file: File | null; remarks: string }) =>
      homeworkApi.submit(id, file, remarks),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["my-homeworks"] })
      toast.success("Homework submitted")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Could not submit homework")),
  })

  // Memoised: `all` feeds three hooks below, and `?? []` would otherwise hand
  // them a fresh array on every render and defeat their own caching.
  const all = useMemo(() => myQ.data ?? [], [myQ.data])

  // The API already sorts soonest-first; keep that order inside each bucket.
  const open = useMemo(() => all.filter((hw) => !hw.my_status), [all])
  const done = useMemo(() => all.filter((hw) => !!hw.my_status), [all])

  const subjectOptions = useMemo(() => {
    const names = [...new Set(all.map((hw) => hw.subject_name || "Other"))].sort((a, b) => a.localeCompare(b))
    return names.map((name) => ({ value: name, label: name }))
  }, [all])

  const matches = (hw: Homework) => !subject || (hw.subject_name || "Other") === subject
  const visibleOpen = open.filter(matches)
  const visibleDone = done.filter(matches)
  const total = all.length
  const outstanding = open.length
  const openSubjects = useMemo(() => new Set(open.map((hw) => hw.subject_name || "Other")).size, [open])

  if (myQ.isLoading) return <Spinner />

  const setDraft = (id: number, patch: Partial<Draft>) =>
    setDrafts((prev) => ({ ...prev, [id]: { file: prev[id]?.file ?? null, remarks: prev[id]?.remarks ?? "", ...patch } }))

  const renderItem = (hw: Homework) => {
    const due = dueLabel(hw.due_date)
    const submitted = !!hw.my_status
    const draft = drafts[hw.id] ?? { file: null, remarks: "" }
    return (
      <div key={hw.id} className="rounded-lg border border-gray-100 p-4 hover:bg-gray-50/60">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <p className="font-medium text-gray-900">{hw.title}</p>
              <span className="inline-flex items-center rounded-full bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-700">
                {hw.subject_name || "Other"}
              </span>
              {hw.lesson_plan_id != null && (
                <span className="inline-flex items-center rounded-full bg-indigo-50 px-2 py-0.5 text-xs font-medium text-indigo-700">
                  Lesson work
                </span>
              )}
            </div>
            <p className="text-xs text-gray-500 mt-1 flex flex-wrap items-center gap-x-3 gap-y-1">
              <span className="inline-flex items-center gap-1">
                <CalendarDays className="w-3.5 h-3.5" />
                {formatDate(hw.assigned_date)} → {formatDate(hw.due_date)}
              </span>
              <span className={due.tone === "danger" ? "text-red-600 font-medium" : "text-gray-400"}>
                {due.text}
              </span>
              {hw.teacher_name && <span>By {hw.teacher_name}</span>}
            </p>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            <HomeworkStatusBadge status={hw.my_status ?? (submitted ? "submitted" : "pending")} />
            <Button variant="ghost" size="sm" onClick={() => setDetail(hw)}>
              <Eye className="w-4 h-4" />
            </Button>
          </div>
        </div>

        {hw.description && (
          <p className="text-sm text-gray-600 mt-2 whitespace-pre-wrap">{hw.description}</p>
        )}

        {hw.attachments.length > 0 && (
          <div className="flex flex-wrap gap-2 mt-3">
            {hw.attachments.map((att) => (
              <a
                key={att.id}
                href={fileUrl(att.file_path) ?? "#"}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1 rounded-lg border border-gray-200 bg-white px-2.5 py-1 text-xs text-blue-700 hover:bg-blue-50"
              >
                <Download className="w-3.5 h-3.5" /> {att.file_name}
              </a>
            ))}
          </div>
        )}

        {submitted ? (
          <div className="mt-3 rounded-lg bg-green-50 px-3 py-2 text-xs text-green-800 space-y-1">
            <div className="flex flex-wrap gap-x-4 gap-y-1">
              <span>Submitted {formatDate(hw.my_submission?.submitted_at ?? hw.my_submission?.created_at ?? "")}</span>
              {hw.my_submission?.marks != null && <span>Marks: {hw.my_submission.marks}</span>}
              {hw.my_submission?.remarks && <span>Remarks: {hw.my_submission.remarks}</span>}
            </div>
            {hw.my_submission?.attachment && (
              <a
                href={fileUrl(hw.my_submission.attachment) ?? "#"}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1 text-blue-700 hover:underline"
              >
                <Download className="w-3.5 h-3.5" /> Your submission
              </a>
            )}
          </div>
        ) : (
          <div className="mt-3 flex flex-wrap items-end gap-3 border-t border-gray-100 pt-3">
            <div className="w-full sm:w-64">
              <Input
                type="file"
                label="Attachment (optional)"
                onChange={(e) => setDraft(hw.id, { file: e.target.files?.[0] ?? null })}
              />
            </div>
            <div className="flex-1 min-w-[12rem]">
              <Input
                label="Note (optional)"
                value={draft.remarks}
                onChange={(e) => setDraft(hw.id, { remarks: e.target.value })}
                placeholder="Anything your teacher should know"
              />
            </div>
            <Button
              size="sm"
              disabled={submitMutation.isPending}
              onClick={() =>
                submitMutation.mutate(
                  { id: hw.id, file: draft.file, remarks: draft.remarks },
                  { onSuccess: () => setDrafts((p) => ({ ...p, [hw.id]: { file: null, remarks: "" } })) }
                )
              }
            >
              <Send className="w-4 h-4 mr-1" /> Submit
            </Button>
          </div>
        )}
      </div>
    )
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-gray-900">My To-Do List</h1>
          <p className="text-sm text-gray-500 mt-1">
            {outstanding > 0 ? (
              <>
                <span className="font-medium text-amber-600">{outstanding} to do</span>
                {" across "}
                {openSubjects} subject{openSubjects === 1 ? "" : "s"}
                {done.length > 0 && <span className="text-gray-400"> • {done.length} done</span>}
              </>
            ) : (
              <>
                All caught up - {total} homework{total === 1 ? "" : "s"} set so far
                {done.length > 0 && <span className="text-gray-400"> • {done.length} done</span>}
              </>
            )}
          </p>
        </div>
        {subjectOptions.length > 1 && (
          <div className="w-full sm:w-56">
            <Select
              label="Subject"
              value={subject}
              onChange={(e) => setSubject(e.target.value)}
              placeholder="All subjects"
              options={subjectOptions}
            />
          </div>
        )}
      </div>

      {total === 0 && (
        <Card>
          <CardContent className="py-12 text-center text-gray-500">
            <BookOpen className="w-10 h-10 mx-auto mb-3 text-gray-300" />
            Nothing on your list yet. Homework appears here as soon as your
            teachers cover the lesson it belongs to.
          </CardContent>
        </Card>
      )}

      {visibleOpen.length > 0 && (
        <Card>
          <CardHeader className="flex flex-row items-center justify-between">
            <h2 className="font-semibold flex items-center gap-2">
              <ListChecks className="w-4 h-4 text-amber-600" />
              To do
            </h2>
            <span className="text-xs text-gray-500">
              {visibleOpen.length} item{visibleOpen.length === 1 ? "" : "s"} • soonest first
            </span>
          </CardHeader>
          <CardContent className="space-y-4">{visibleOpen.map(renderItem)}</CardContent>
        </Card>
      )}

      {visibleDone.length > 0 && (
        <Card>
          <CardHeader className="flex flex-row items-center justify-between">
            <h2 className="font-semibold flex items-center gap-2">
              <CheckCircle2 className="w-4 h-4 text-green-600" />
              Done
            </h2>
            <span className="text-xs text-gray-500">
              {visibleDone.length} item{visibleDone.length === 1 ? "" : "s"}
            </span>
          </CardHeader>
          <CardContent className="space-y-4 opacity-90">{visibleDone.map(renderItem)}</CardContent>
        </Card>
      )}

      {total > 0 && visibleOpen.length === 0 && visibleDone.length === 0 && (
        <Card>
          <CardContent className="py-10 text-center text-gray-500">
            No homework in {subject} right now.
          </CardContent>
        </Card>
      )}

      {detail && (
        <HomeworkDetailModal homework={detail} onClose={() => setDetail(null)}>
          <div className="flex items-center gap-2 text-xs text-gray-500">
            <CalendarDays className="w-3.5 h-3.5" />
            Due {formatDate(detail.due_date)}
          </div>
        </HomeworkDetailModal>
      )}
    </div>
  )
}
