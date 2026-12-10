"use client"

import { useMemo, useState } from "react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import {
  AlertTriangle,
  CalendarClock,
  CalendarOff,
  EyeOff,
  Megaphone,
  Plus,
  Save,
  SlidersHorizontal,
  Trash2,
  Wand2,
  XCircle,
} from "lucide-react"
import { examsApi, examRollsApi, examSchedulesApi, holidaysApi } from "@/lib/api"
import { usePermission } from "@/lib/auth"
import { apiErrorMessage, formatDate } from "@/lib/utils"
import type {
  Exam,
  ExamDateSheetRules,
  ExamSchedule,
  ExamScheduleItemInput,
  ScheduleConflict,
  SchoolHoliday,
} from "@/lib/types"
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

/** Weekday chips, 0 = Monday .. 6 = Sunday, matching the backend. */
const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

const DEFAULT_SESSION = { label: "Morning", start: "09:00", end: "11:00" }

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

  // ---- scheduling rules ------------------------------------------------- //
  // Same override pattern as the rows: the server copy is the truth, local
  // edits only stick while the server content is unchanged, so switching
  // exams or saving drops the draft back to what is actually stored.
  const { data: serverRules } = useQuery({
    queryKey: ["exam-rules", examId],
    queryFn: () => examRollsApi.rules(Number(examId)).then((r) => r.data as ExamDateSheetRules),
    enabled: !!examId,
  })

  const rulesKey = useMemo(
    () =>
      `${examId}|${
        serverRules
          ? JSON.stringify([
              serverRules.exam_days,
              serverRules.sessions,
              serverRules.papers_per_day,
              serverRules.gap_days,
              serverRules.hard_subject_ids,
              serverRules.hard_gap_days,
              serverRules.blackout_dates,
              serverRules.skip_holidays,
              serverRules.venue,
            ])
          : ""
      }`,
    [examId, serverRules]
  )

  const [rulesOverride, setRulesOverride] = useState<{ key: string; rules: ExamDateSheetRules } | null>(null)
  const rules = rulesOverride && rulesOverride.key === rulesKey ? rulesOverride.rules : serverRules ?? null

  const updateRules = (patch: Partial<ExamDateSheetRules>) => {
    if (!rules) return
    setRulesOverride({ key: rulesKey, rules: { ...rules, ...patch } })
  }

  // Open by default only while there is nothing built yet: the first thing a
  // controller needs is the rules panel, and after that the table is the work.
  const [panelChoice, setPanelChoice] = useState<boolean | null>(null)
  const panelOpen = panelChoice ?? (!isLoading && !schedules?.length)

  // What is wrong with the sheet as it stands. Re-keyed on seedKey so every
  // save, edit or regeneration re-answers the question.
  const { data: conflicts } = useQuery({
    queryKey: ["exam-conflicts", examId, seedKey],
    queryFn: () => examRollsApi.conflicts(Number(examId)).then((r) => r.data as ScheduleConflict[]),
    enabled: !!examId,
  })

  const { data: holidays } = useQuery({
    queryKey: ["holidays"],
    queryFn: () => holidaysApi.list().then((r) => r.data as SchoolHoliday[]),
    enabled: !!examId,
  })

  const [newHoliday, setNewHoliday] = useState({ holiday_date: "", name: "" })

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

  const saveRulesMutation = useMutation({
    mutationFn: (payload: ExamDateSheetRules) => examRollsApi.saveRules(Number(examId), payload),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["exam-rules", examId] })
      toast.success("Scheduling rules saved")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Could not save rules")),
  })

  const generateMutation = useMutation({
    mutationFn: (payload: { exam_id: number; rules?: ExamDateSheetRules }) =>
      examRollsApi.generate(payload),
    onSuccess: (res) => {
      const result = res.data as { entries: unknown[]; exam_days_used: number }
      queryClient.invalidateQueries({ queryKey: ["exam-schedules", examId] })
      queryClient.invalidateQueries({ queryKey: ["exam-rules", examId] })
      queryClient.invalidateQueries({ queryKey: ["exam-conflicts", examId] })
      queryClient.invalidateQueries({ queryKey: ["examiner-dashboard"] })
      toast.success(
        `Date sheet built: ${result.entries.length} paper(s) over ${result.exam_days_used} day(s)`
      )
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Could not build the date sheet")),
  })

  const addHolidayMutation = useMutation({
    mutationFn: (payload: { holiday_date: string; name: string }) => holidaysApi.create(payload),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["holidays"] })
      setNewHoliday({ holiday_date: "", name: "" })
      toast.success("Holiday added - the generator will avoid it")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Could not add holiday")),
  })

  const removeHolidayMutation = useMutation({
    mutationFn: (id: number) => holidaysApi.remove(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["holidays"] })
      toast.success("Holiday removed")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Could not remove holiday")),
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

  // Persist the rules and solve in one action, so what is stored and what is
  // obeyed can never drift apart.
  const handleGenerate = () => {
    if (!rules) return
    if (!rules.sessions.length) {
      toast.error("Add at least one session with a start and end time")
      return
    }
    if (!rules.exam_days.length) {
      toast.error("Allow at least one weekday to hold a paper")
      return
    }
    generateMutation.mutate({ exam_id: Number(examId), rules })
  }

  const toggleWeekday = (day: number) => {
    if (!rules) return
    const current = rules.exam_days
    updateRules({
      exam_days: current.includes(day) ? current.filter((d) => d !== day) : [...current, day].sort(),
    })
  }

  const toggleHardSubject = (subjectId: number) => {
    if (!rules) return
    const current = rules.hard_subject_ids
    updateRules({
      hard_subject_ids: current.includes(subjectId)
        ? current.filter((id) => id !== subjectId)
        : [...current, subjectId],
    })
  }

  const updateSession = (index: number, patch: Partial<{ label: string; start: string; end: string }>) => {
    if (!rules) return
    updateRules({
      sessions: rules.sessions.map((session, i) => (i === index ? { ...session, ...patch } : session)),
    })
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

      {examId && !!conflicts?.length && (
        <Card>
          <CardContent className="py-4">
            <p
              className={`flex items-center gap-2 text-sm font-semibold ${
                conflicts.some((c) => c.severity === "error") ? "text-red-700" : "text-amber-700"
              }`}
            >
              <AlertTriangle className="w-4 h-4 shrink-0" />
              {conflicts.filter((c) => c.severity === "error").length} blocking, {conflicts.filter((c) => c.severity === "warning").length} advisory issue
              {conflicts.length === 1 ? "" : "s"} on this sheet
            </p>
            <ul className="mt-2 space-y-1.5">
              {conflicts.map((issue, i) => (
                <li key={i} className="flex items-start gap-2 text-sm text-gray-600">
                  {issue.severity === "error" ? (
                    <XCircle className="w-4 h-4 shrink-0 mt-0.5 text-red-600" />
                  ) : (
                    <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5 text-amber-600" />
                  )}
                  <span>{issue.message}</span>
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      )}

      {examId && exam && rules && (
        <Card>
          <CardHeader>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <SlidersHorizontal className="w-5 h-5 text-purple-600" />
                <h2 className="font-semibold">Scheduling rules</h2>
                <Badge variant="neutral">{rules.sessions.length} session(s)/day max</Badge>
              </div>
              <Button variant="outline" size="sm" onClick={() => setPanelChoice(!panelOpen)}>
                {panelOpen ? "Hide" : "Edit rules"}
              </Button>
            </div>
          </CardHeader>
          {panelOpen && (
            <CardContent className="space-y-6">
              <div className="space-y-2">
                <label className="text-sm font-medium">Days allowed to hold a paper</label>
                <div className="flex flex-wrap gap-2">
                  {WEEKDAYS.map((label, day) => {
                    const on = rules.exam_days.includes(day)
                    return (
                      <button
                        key={label}
                        type="button"
                        disabled={!canEdit}
                        aria-pressed={on}
                        onClick={() => toggleWeekday(day)}
                        className={`px-3 py-2.5 sm:py-1.5 text-sm rounded-lg border transition-colors disabled:opacity-50 ${
                          on
                            ? "bg-[var(--pane-accent,#2563eb)] text-white border-transparent"
                            : "bg-white text-gray-600 border-gray-300 hover:bg-gray-50"
                        }`}
                      >
                        {label}
                      </button>
                    )
                  })}
                </div>
              </div>

              <div className="space-y-2">
                <div className="flex items-center justify-between">
                  <label className="text-sm font-medium">Daily sessions</label>
                  {canEdit && (
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() => updateRules({ sessions: [...rules.sessions, { ...DEFAULT_SESSION, label: `Session ${rules.sessions.length + 1}` }] })}
                    >
                      <Plus className="w-4 h-4 mr-1" /> Add session
                    </Button>
                  )}
                </div>
                <div className="space-y-2">
                  {rules.sessions.map((session, i) => (
                    <div key={i} className="flex flex-wrap items-end gap-2">
                      <Input
                        value={session.label}
                        disabled={!canEdit}
                        placeholder="Morning"
                        onChange={(e) => updateSession(i, { label: e.target.value })}
                        className="w-32"
                      />
                      <Input
                        type="time"
                        value={session.start}
                        disabled={!canEdit}
                        onChange={(e) => updateSession(i, { start: e.target.value })}
                        className="w-32"
                      />
                      <Input
                        type="time"
                        value={session.end}
                        disabled={!canEdit}
                        onChange={(e) => updateSession(i, { end: e.target.value })}
                        className="w-32"
                      />
                      {canEdit && rules.sessions.length > 1 && (
                        <button
                          type="button"
                          aria-label="Remove session"
                          onClick={() => updateRules({ sessions: rules.sessions.filter((_, idx) => idx !== i) })}
                          className="text-gray-400 hover:text-red-600 pb-2.5"
                        >
                          <Trash2 className="w-4 h-4" />
                        </button>
                      )}
                    </div>
                  ))}
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
                <div className="space-y-1">
                  <label className="text-sm font-medium">Papers per day</label>
                  <Input
                    type="number"
                    min={1}
                    max={6}
                    value={rules.papers_per_day}
                    disabled={!canEdit}
                    onChange={(e) => updateRules({ papers_per_day: Math.max(1, Number(e.target.value) || 1) })}
                  />
                </div>
                <div className="space-y-1">
                  <label className="text-sm font-medium">Gap between papers (days)</label>
                  <Input
                    type="number"
                    min={0}
                    max={30}
                    value={rules.gap_days}
                    disabled={!canEdit}
                    onChange={(e) => updateRules({ gap_days: Math.max(0, Number(e.target.value) || 0) })}
                  />
                </div>
                <div className="space-y-1">
                  <label className="text-sm font-medium">Gap around difficult papers</label>
                  <Input
                    type="number"
                    min={0}
                    max={30}
                    value={rules.hard_gap_days}
                    disabled={!canEdit}
                    onChange={(e) => updateRules({ hard_gap_days: Math.max(0, Number(e.target.value) || 0) })}
                  />
                </div>
                <div className="space-y-1">
                  <label className="text-sm font-medium">Venue stamped on every paper</label>
                  <Input
                    value={rules.venue ?? ""}
                    placeholder="Main Hall"
                    disabled={!canEdit}
                    onChange={(e) => updateRules({ venue: e.target.value })}
                  />
                </div>
              </div>

              <div className="space-y-2">
                <label className="text-sm font-medium">
                  Difficult subjects - never scheduled on consecutive days
                </label>
                <div className="flex flex-wrap gap-2">
                  {exam.subjects.map((subject) => {
                    const on = rules.hard_subject_ids.includes(subject.subject_id)
                    return (
                      <button
                        key={subject.subject_id}
                        type="button"
                        disabled={!canEdit}
                        aria-pressed={on}
                        onClick={() => toggleHardSubject(subject.subject_id)}
                        className={`px-3 py-2.5 sm:py-1.5 text-sm rounded-lg border transition-colors disabled:opacity-50 ${
                          on
                            ? "bg-red-600 text-white border-transparent"
                            : "bg-white text-gray-600 border-gray-300 hover:bg-gray-50"
                        }`}
                      >
                        {subject.subject_name}
                      </button>
                    )
                  })}
                </div>
              </div>

              <div className="space-y-2 border-t pt-4">
                <div className="flex items-center gap-2">
                  <CalendarOff className="w-4 h-4 text-gray-500" />
                  <label className="text-sm font-medium">Holidays the generator must not use</label>
                  <label className="flex items-center gap-1.5 text-sm text-gray-600 ml-auto">
                    <input
                      type="checkbox"
                      checked={rules.skip_holidays}
                      disabled={!canEdit}
                      onChange={(e) => updateRules({ skip_holidays: e.target.checked })}
                      className="w-4 h-4"
                    />
                    Avoid them
                  </label>
                </div>
                {!!holidays?.length && (
                  <ul className="space-y-1.5">
                    {holidays.map((holiday) => (
                      <li key={holiday.id} className="flex items-center gap-3 text-sm text-gray-600">
                        <span className="w-28 shrink-0">{formatDate(holiday.holiday_date)}</span>
                        <span className="flex-1">{holiday.name}</span>
                        {canEdit && (
                          <button
                            type="button"
                            aria-label={`Remove ${holiday.name}`}
                            onClick={() => removeHolidayMutation.mutate(holiday.id)}
                            className="text-gray-400 hover:text-red-600"
                          >
                            <Trash2 className="w-4 h-4" />
                          </button>
                        )}
                      </li>
                    ))}
                  </ul>
                )}
                {canEdit && (
                  <div className="flex flex-wrap items-end gap-2">
                    <Input
                      type="date"
                      value={newHoliday.holiday_date}
                      onChange={(e) => setNewHoliday((h) => ({ ...h, holiday_date: e.target.value }))}
                      className="w-40"
                    />
                    <Input
                      value={newHoliday.name}
                      placeholder="Holiday name"
                      onChange={(e) => setNewHoliday((h) => ({ ...h, name: e.target.value }))}
                      className="w-48"
                    />
                    <Button
                      variant="outline"
                      size="sm"
                      loading={addHolidayMutation.isPending}
                      disabled={!newHoliday.holiday_date || !newHoliday.name.trim()}
                      onClick={() => addHolidayMutation.mutate(newHoliday)}
                    >
                      <Plus className="w-4 h-4 mr-1" /> Add
                    </Button>
                  </div>
                )}
              </div>

              {canEdit && (
                <div className="flex flex-wrap gap-2 border-t pt-4">
                  <Button
                    variant="outline"
                    loading={saveRulesMutation.isPending}
                    onClick={() => saveRulesMutation.mutate(rules)}
                  >
                    <Save className="w-4 h-4 mr-2" /> Save rules
                  </Button>
                  <Button loading={generateMutation.isPending} onClick={handleGenerate}>
                    <Wand2 className="w-4 h-4 mr-2" /> Auto-generate date sheet
                  </Button>
                </div>
              )}
            </CardContent>
          )}
        </Card>
      )}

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
