"use client"

import { useMemo, useState } from "react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { CalendarClock, EyeOff, Megaphone, Plus, Save, Trash2 } from "lucide-react"
import { examsApi, examSchedulesApi } from "@/lib/api"
import { usePermission } from "@/lib/auth"
import { apiErrorMessage, formatDate } from "@/lib/utils"
import type { Exam, ExamSchedule, ExamScheduleItemInput } from "@/lib/types"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import Select from "@/components/ui/select"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { PermissionGate } from "@/components/permission-gate"
import { toast } from "sonner"

interface DraftRow {
  subject_id: string
  exam_date: string
  start_time: string
  end_time: string
  venue: string
  notes: string
}

/**
 * The date-sheet desk: pick an exam, give every one of its papers a day, a
 * time and a venue, save the whole sheet in one action, then publish it -
 * students only ever see a published sheet. Two papers booked at the same
 * moment are refused at publish time, and editing a published sheet drops it
 * back to draft so nobody reads a schedule that has just changed.
 */
function DateSheetPageInner() {
  const queryClient = useQueryClient()
  const { can } = usePermission()
  const canEdit = can("create_datesheet")

  const [examId, setExamId] = useState("")

  const { data: exams, isLoading: loadingExams } = useQuery({
    queryKey: ["exams"],
    queryFn: () => examsApi.list({ limit: 200 }).then((r) => r.data as Exam[]),
  })

  const { data: schedules, isLoading } = useQuery({
    queryKey: ["exam-schedules", examId],
    queryFn: () => examSchedulesApi.list(examId ? { exam_id: Number(examId) } : {}).then((r) => r.data as ExamSchedule[]),
    enabled: !!examId,
  })

  const exam = useMemo(() => exams?.find((e) => String(e.id) === examId), [exams, examId])

  // The rows as the server last saw them: the exam's paper list, filled in
  // from any saved entries. Keyed on the saved content, so a reload, an exam
  // switch or a successful save all drop local edits back to the truth.
  const seedRows: DraftRow[] = useMemo(() => {
    if (!exam) return []
    const saved = schedules ?? []
    return exam.subjects.map((subject) => {
      const row = saved.find((s) => s.subject_id === subject.subject_id)
      return {
        subject_id: String(subject.subject_id),
        exam_date: row?.exam_date?.slice(0, 10) ?? "",
        start_time: row?.start_time ?? "",
        end_time: row?.end_time ?? "",
        venue: row?.venue ?? "",
        notes: row?.notes ?? "",
      }
    })
  }, [exam, schedules])

  const seedKey = useMemo(
    () =>
      `${examId}|${(schedules ?? [])
        .map((s) => [s.subject_id, s.exam_date, s.start_time, s.end_time, s.venue, s.notes].join("~"))
        .join("|")}`,
    [examId, schedules]
  )

  const [override, setOverride] = useState<{ key: string; rows: DraftRow[] } | null>(null)
  const rows = override && override.key === seedKey ? override.rows : seedRows

  const saveMutation = useMutation({
    mutationFn: (items: ExamScheduleItemInput[]) => examSchedulesApi.save({ exam_id: Number(examId), items }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["exam-schedules", examId] })
      queryClient.invalidateQueries({ queryKey: ["examiner-dashboard"] })
      toast.success("Date sheet saved")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Save failed")),
  })

  const publishMutation = useMutation({
    mutationFn: (publish: boolean) => examSchedulesApi.publish(Number(examId), publish),
    onSuccess: (_res, publish) => {
      queryClient.invalidateQueries({ queryKey: ["exam-schedules", examId] })
      queryClient.invalidateQueries({ queryKey: ["examiner-dashboard"] })
      toast.success(publish ? "Date sheet published to students" : "Date sheet unpublished")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Publish failed")),
  })

  const removeMutation = useMutation({
    mutationFn: (id: number) => examSchedulesApi.remove(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["exam-schedules", examId] })
      toast.success("Entry removed")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Remove failed")),
  })

  const updateRow = (index: number, field: keyof DraftRow, value: string) =>
    setOverride({
      key: seedKey,
      rows: rows.map((row, i) => (i === index ? { ...row, [field]: value } : row)),
    })

  const handleSave = () => {
    const items: ExamScheduleItemInput[] = rows
      .filter((row) => row.exam_date)
      .map((row) => ({
        subject_id: Number(row.subject_id),
        exam_date: row.exam_date,
        start_time: row.start_time || null,
        end_time: row.end_time || null,
        venue: row.venue.trim() || null,
        notes: row.notes.trim() || null,
      }))
    if (!items.length) {
      toast.error("Give at least one paper a date before saving")
      return
    }
    saveMutation.mutate(items)
  }

  if (loadingExams) return <Spinner />

  const published = (schedules ?? []).filter((s) => s.status === "published").length
  const isPublished = !!schedules?.length && published === schedules.length

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">Date Sheet</h1>
          <p className="text-sm text-gray-500 mt-1">
            One row per paper - students only see the sheet once you publish it
          </p>
        </div>
        {examId && (
          <div className="flex flex-wrap gap-2">
            <Badge variant={isPublished ? "success" : schedules?.length ? "warning" : "neutral"}>
              {isPublished ? "Published" : schedules?.length ? "Draft" : "Not built yet"}
            </Badge>
            {canEdit && (
              <>
                <Button variant="outline" onClick={handleSave} loading={saveMutation.isPending}>
                  <Save className="w-4 h-4 mr-2" /> Save
                </Button>
                <Button
                  onClick={() => publishMutation.mutate(!isPublished)}
                  loading={publishMutation.isPending}
                  disabled={!schedules?.length}
                >
                  {isPublished ? (
                    <>
                      <EyeOff className="w-4 h-4 mr-2" /> Unpublish
                    </>
                  ) : (
                    <>
                      <Megaphone className="w-4 h-4 mr-2" /> Publish
                    </>
                  )}
                </Button>
              </>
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
            onChange={(e) => setExamId(e.target.value)}
          />
        </CardContent>
      </Card>

      {!examId && (
        <Card>
          <CardContent className="py-12 text-center text-sm text-gray-400">
            Pick an exam to draft its date sheet
          </CardContent>
        </Card>
      )}

      {examId && isLoading && <Spinner />}

      {examId && !isLoading && exam && (
        <Card>
          <CardHeader>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <CalendarClock className="w-5 h-5 text-blue-600" />
                <h2 className="font-semibold">{exam.name}</h2>
                <Badge variant="neutral">{exam.class_name || "Class?"}</Badge>
              </div>
              <span className="text-xs text-gray-500">
                Exam window {formatDate(exam.start_date)} - {formatDate(exam.end_date)}
              </span>
            </div>
          </CardHeader>
          <CardContent className="p-0">
            <div className="overflow-x-auto">
              <table className="w-full min-w-[760px] text-sm">
                <thead className="bg-gray-50 border-b text-xs text-gray-500 uppercase">
                  <tr>
                    <th className="text-left px-5 py-3">Subject</th>
                    <th className="text-left px-3 py-3">Date</th>
                    <th className="text-left px-3 py-3">Start</th>
                    <th className="text-left px-3 py-3">End</th>
                    <th className="text-left px-3 py-3">Venue</th>
                    <th className="text-left px-3 py-3">Notes</th>
                    <th className="text-right px-3 py-3">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-100">
                  {rows.map((row, i) => {
                    const saved = schedules?.find((s) => s.subject_id === Number(row.subject_id))
                    const subject = exam.subjects.find((s) => s.subject_id === Number(row.subject_id))
                    return (
                      <tr key={row.subject_id} className="hover:bg-gray-50">
                        <td className="px-5 py-2.5 font-medium">{subject?.subject_name || "Subject"}</td>
                        <td className="px-3 py-2.5">
                          <Input
                            type="date"
                            value={row.exam_date}
                            disabled={!canEdit}
                            onChange={(e) => updateRow(i, "exam_date", e.target.value)}
                            className="w-36"
                          />
                        </td>
                        <td className="px-3 py-2.5">
                          <Input
                            type="time"
                            value={row.start_time}
                            disabled={!canEdit}
                            onChange={(e) => updateRow(i, "start_time", e.target.value)}
                            className="w-28"
                          />
                        </td>
                        <td className="px-3 py-2.5">
                          <Input
                            type="time"
                            value={row.end_time}
                            disabled={!canEdit}
                            onChange={(e) => updateRow(i, "end_time", e.target.value)}
                            className="w-28"
                          />
                        </td>
                        <td className="px-3 py-2.5">
                          <Input
                            value={row.venue}
                            placeholder="Hall A"
                            disabled={!canEdit}
                            onChange={(e) => updateRow(i, "venue", e.target.value)}
                            className="w-32"
                          />
                        </td>
                        <td className="px-3 py-2.5">
                          <Input
                            value={row.notes}
                            placeholder="Optional"
                            disabled={!canEdit}
                            onChange={(e) => updateRow(i, "notes", e.target.value)}
                            className="w-36"
                          />
                        </td>
                        <td className="px-3 py-2.5 text-right">
                          <div className="inline-flex items-center gap-2">
                            <Badge variant={saved?.status === "published" ? "success" : saved ? "warning" : "neutral"}>
                              {saved?.status ?? "unsaved"}
                            </Badge>
                            {saved && canEdit && (
                              <button
                                onClick={() => removeMutation.mutate(saved.id)}
                                className="text-gray-400 hover:text-red-600"
                                aria-label="Remove entry"
                              >
                                <Trash2 className="w-4 h-4" />
                              </button>
                            )}
                          </div>
                        </td>
                      </tr>
                    )
                  })}
                  {!rows.length && (
                    <tr>
                      <td colSpan={7} className="px-6 py-10 text-center text-sm text-gray-400">
                        This exam has no subjects configured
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
        <Plus className="w-3.5 h-3.5" />
        Saving an already-published sheet drops it back to draft, so students stop seeing it until you publish again.
      </p>
    </div>
  )
}

export default function DateSheetPage() {
  return (
    <PermissionGate codename="view_datesheet">
      <DateSheetPageInner />
    </PermissionGate>
  )
}
