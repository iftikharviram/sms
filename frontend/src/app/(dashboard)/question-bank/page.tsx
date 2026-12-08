"use client"

import { useMemo, useState } from "react"
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query"
import { classesApi, questionsApi, schoolSettingsApi, subjectsApi } from "@/lib/api"
import { usePermission } from "@/lib/auth"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import Select from "@/components/ui/select"
import { Badge } from "@/components/ui/badge"
import { Modal } from "@/components/ui/modal"
import { Spinner } from "@/components/ui/spinner"
import { VoiceInput } from "@/components/ui/voice-input"
import { MediumToggle, mediumStyle } from "@/components/ui/medium-toggle"
import { PermissionGate } from "@/components/permission-gate"
import { apiErrorMessage } from "@/lib/utils"
import type {
  Medium,
  MediumSettings,
  Question,
  QuestionDifficulty,
  QuestionStatus,
  QuestionType,
  SchoolClass,
  Subject,
} from "@/lib/types"
import { Library, Pencil, Plus, Trash2 } from "lucide-react"
import { toast } from "sonner"

const TYPE_LABEL: Record<QuestionType, string> = {
  mcq: "MCQ",
  short: "Short answer",
  long: "Long answer",
}

const TYPE_BADGE: Record<QuestionType, "info" | "warning" | "success"> = {
  mcq: "info",
  short: "warning",
  long: "success",
}

interface OptionDraft {
  text: string
  correct: boolean
}

const emptyForm = {
  combo: "",
  chapter: "",
  question_type: "mcq" as QuestionType,
  question_text: "",
  difficulty: "medium" as QuestionDifficulty,
  marks: "1",
  answer_text: "",
  status: "active" as QuestionStatus,
  medium: "english" as Medium,
}

/**
 * The Question Bank: every MCQ, short and long question a school holds for a
 * class + subject, filed under the chapter it belongs to. This is the pool the
 * Paper Generator draws from, so a question added here (active, not draft) is
 * immediately drawable.
 *
 * Adding is gated by the teacher's own assignment - you may only bank
 * questions for a class/subject you actually teach - while the school admin
 * may bank anything. The author is recorded for audit only; the school always
 * comes from the logged-in tenant, never from the form.
 */
function QuestionBankWorkspace() {
  const queryClient = useQueryClient()
  const { can } = usePermission()

  const [filters, setFilters] = useState({
    class_id: "",
    subject_id: "",
    question_type: "",
    status: "",
    search: "",
  })

  const [showForm, setShowForm] = useState(false)
  const [editing, setEditing] = useState<Question | null>(null)
  const [form, setForm] = useState(emptyForm)
  const [options, setOptions] = useState<OptionDraft[]>([])
  // null = follow the school's medium until the teacher picks one himself.
  const [mediumChoice, setMediumChoice] = useState<Medium | null>(null)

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

  const questionsQ = useQuery({
    queryKey: ["questions", filters, medium],
    queryFn: () =>
      questionsApi
        .list({
          class_id: filters.class_id ? Number(filters.class_id) : undefined,
          subject_id: filters.subject_id ? Number(filters.subject_id) : undefined,
          question_type: filters.question_type || undefined,
          status: filters.status || undefined,
          medium,
          search: filters.search.trim() || undefined,
          limit: 500,
        })
        .then((r) => r.data as Question[]),
  })

  const saveMutation = useMutation({
    mutationFn: (payload: Record<string, unknown>) =>
      editing ? questionsApi.update(editing.id, payload) : questionsApi.create(payload),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["questions"] })
      queryClient.invalidateQueries({ queryKey: ["questions", "availability"] })
      toast.success(editing ? "Question updated" : "Question added to the bank")
      setShowForm(false)
      setEditing(null)
      setForm(emptyForm)
      setOptions([])
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to save question")),
  })

  const deleteMutation = useMutation({
    mutationFn: (id: number) => questionsApi.delete(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["questions"] })
      toast.success("Question deleted")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to delete question")),
  })

  const classNames = useMemo(() => {
    const map = new Map<number, string>()
    for (const c of classesQ.data ?? []) map.set(c.id, c.name)
    return map
  }, [classesQ.data])

  const subjectNames = useMemo(() => {
    const map = new Map<number, string>()
    for (const s of subjectsQ.data ?? []) map.set(s.id, s.name)
    return map
  }, [subjectsQ.data])

  const questions = questionsQ.data ?? []

  const openCreate = () => {
    setEditing(null)
    setForm({
      ...emptyForm,
      combo: filters.class_id && filters.subject_id ? `${filters.class_id}:${filters.subject_id}` : "",
      chapter: "",
      // New questions land in whichever medium the switch is on, so an
      // Urdu-medium teacher's default is Urdu without a form field to fill.
      medium,
    })
    // Two blank choices so an MCQ is addable straight away; the correct one
    // is picked by radio, which can never produce two keys.
    setOptions([
      { text: "", correct: true },
      { text: "", correct: false },
    ])
    setShowForm(true)
  }

  const openEdit = (q: Question) => {
    setEditing(q)
    setForm({
      combo: `${q.class_id}:${q.subject_id}`,
      chapter: q.chapter,
      question_type: q.question_type,
      question_text: q.question_text,
      difficulty: q.difficulty,
      marks: String(q.marks),
      answer_text: q.answer_text ?? "",
      status: q.status,
      medium: q.medium,
    })
    setOptions(
      q.options.length
        ? [...q.options]
            .sort((a, b) => a.position - b.position)
            .map((o) => ({ text: o.option_text, correct: o.is_correct }))
        : [
            { text: "", correct: true },
            { text: "", correct: false },
          ]
    )
    setShowForm(true)
  }

  const setOption = (index: number, patch: Partial<OptionDraft>) =>
    setOptions((rows) => rows.map((row, i) => (i === index ? { ...row, ...patch } : row)))

  const removeOption = (index: number) => setOptions((rows) => rows.filter((_, i) => i !== index))

  const addOption = () => setOptions((rows) => [...rows, { text: "", correct: false }])

  const submit = () => {
    const [classId, subjectId] = form.combo.split(":")
    if (!classId || !subjectId) {
      toast.error("Pick a class and subject")
      return
    }
    if (!form.chapter.trim()) {
      toast.error("Chapter is required - it is what a paper draws from")
      return
    }
    if (!form.question_text.trim()) {
      toast.error("The question text is required")
      return
    }
    const marks = Number(form.marks)
    if (!Number.isInteger(marks) || marks < 1 || marks > 100) {
      toast.error("Marks must be a whole number between 1 and 100")
      return
    }

    const payload: Record<string, unknown> = {
      class_id: Number(classId),
      subject_id: Number(subjectId),
      chapter: form.chapter.trim(),
      question_type: form.question_type,
      question_text: form.question_text.trim(),
      difficulty: form.difficulty,
      marks,
      answer_text: form.answer_text.trim() || null,
      status: form.status,
      medium: form.medium,
      options: [],
    }

    if (form.question_type === "mcq") {
      const filled = options.filter((o) => o.text.trim())
      if (filled.length < 2) {
        toast.error("An MCQ needs at least 2 options")
        return
      }
      if (filled.filter((o) => o.correct).length !== 1) {
        toast.error("An MCQ needs exactly 1 correct option")
        return
      }
      payload.options = filled.map((o) => ({ option_text: o.text.trim(), is_correct: o.correct }))
    }

    saveMutation.mutate(payload)
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">Question Bank</h1>
          <p className="text-sm text-gray-500 mt-1">
            File every MCQ, short and long question by class, subject and chapter.
            Only <span className="font-medium text-gray-700">active</span> questions are drawn
            into a paper, so keep unfinished ones as drafts.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <MediumToggle
            value={medium}
            onChange={setMediumChoice}
            label="Bank shown · new questions filed here"
          />
          <Button onClick={openCreate}>
            <Plus className="w-4 h-4 mr-2" /> Add Question
          </Button>
        </div>
      </div>

      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <Library className="w-5 h-5 text-[var(--pane-accent,#2563eb)]" />
            <h2 className="font-semibold">Bank</h2>
            <span className="text-xs text-gray-400">{questions.length} shown</span>
          </div>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
            <Select
              label="Class"
              placeholder="All classes"
              value={filters.class_id}
              onChange={(e) => setFilters((p) => ({ ...p, class_id: e.target.value }))}
              options={(classesQ.data ?? []).map((c) => ({ value: c.id, label: c.name }))}
            />
            <Select
              label="Subject"
              placeholder="All subjects"
              value={filters.subject_id}
              onChange={(e) => setFilters((p) => ({ ...p, subject_id: e.target.value }))}
              options={(subjectsQ.data ?? []).map((s) => ({ value: s.id, label: s.name }))}
            />
            <Select
              label="Type"
              placeholder="Any type"
              value={filters.question_type}
              onChange={(e) => setFilters((p) => ({ ...p, question_type: e.target.value }))}
              options={[
                { value: "mcq", label: "MCQ" },
                { value: "short", label: "Short answer" },
                { value: "long", label: "Long answer" },
              ]}
            />
            <Select
              label="Status"
              placeholder="Any status"
              value={filters.status}
              onChange={(e) => setFilters((p) => ({ ...p, status: e.target.value }))}
              options={[
                { value: "active", label: "Active (drawable)" },
                { value: "draft", label: "Draft" },
              ]}
            />
            <Input
              label="Search"
              value={filters.search}
              onChange={(e) => setFilters((p) => ({ ...p, search: e.target.value }))}
              placeholder="Text or chapter"
            />
          </div>

          {questionsQ.isLoading ? (
            <div className="py-8">
              <Spinner />
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-left text-gray-500 border-b">
                    <th className="px-4 py-2 font-medium">Chapter</th>
                    <th className="px-4 py-2 font-medium">Type</th>
                    <th className="px-4 py-2 font-medium">Question</th>
                    <th className="px-4 py-2 font-medium">Difficulty</th>
                    <th className="px-4 py-2 font-medium w-16">Marks</th>
                    <th className="px-4 py-2 font-medium">Status</th>
                    <th className="px-4 py-2 font-medium" />
                  </tr>
                </thead>
                <tbody>
                  {questions.map((q) => (
                    <tr key={q.id} className="border-b last:border-0 hover:bg-gray-50 align-top">
                      <td className="px-4 py-2.5">
                        <p className="font-medium">{q.chapter}</p>
                        <p className="text-xs text-gray-400 mt-0.5">
                          {classNames.get(q.class_id) ?? `Class ${q.class_id}`} ·{" "}
                          {subjectNames.get(q.subject_id) ?? `Subject ${q.subject_id}`}
                        </p>
                      </td>
                      <td className="px-4 py-2.5">
                        <Badge variant={TYPE_BADGE[q.question_type]}>
                          {TYPE_LABEL[q.question_type]}
                        </Badge>
                      </td>
                      <td className="px-4 py-2.5 max-w-md">
                        <p className="text-gray-800" {...mediumStyle(q.medium)}>
                          {q.question_text}
                        </p>
                        {q.question_type === "mcq" && q.options.length > 0 && (
                          <ul className="mt-1 space-y-0.5 text-xs text-gray-500" {...mediumStyle(q.medium)}>
                            {[...q.options]
                              .sort((a, b) => a.position - b.position)
                              .map((o, i) => (
                                <li key={o.id} className={o.is_correct ? "text-green-700 font-medium" : ""}>
                                  {String.fromCharCode(65 + i)}. {o.option_text}
                                  {o.is_correct ? "  ✓" : ""}
                                </li>
                              ))}
                          </ul>
                        )}
                        {q.answer_text && (
                          <p className="mt-1 text-xs text-gray-400" {...mediumStyle(q.medium)}>
                            Ans: {q.answer_text}
                          </p>
                        )}
                      </td>
                      <td className="px-4 py-2.5 capitalize text-gray-600">{q.difficulty}</td>
                      <td className="px-4 py-2.5">{q.marks}</td>
                      <td className="px-4 py-2.5">
                        {q.status === "active" ? (
                          <Badge variant="success">Active</Badge>
                        ) : (
                          <Badge variant="neutral">Draft</Badge>
                        )}
                      </td>
                      <td className="px-4 py-2.5 text-right whitespace-nowrap">
                        <button
                          onClick={() => openEdit(q)}
                          className="text-blue-600 hover:underline text-xs mr-3 cursor-pointer"
                        >
                          <Pencil className="w-3.5 h-3.5 inline" /> Edit
                        </button>
                        {can("delete_question") && (
                          <button
                            onClick={() => deleteMutation.mutate(q.id)}
                            className="text-red-600 hover:underline text-xs cursor-pointer"
                          >
                            <Trash2 className="w-3.5 h-3.5 inline" /> Delete
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                  {questions.length === 0 && (
                    <tr>
                      <td colSpan={7} className="px-4 py-8 text-center text-gray-400">
                        No questions match - add your first one.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>

      <Modal
        open={showForm}
        onClose={() => setShowForm(false)}
        title={editing ? "Edit Question" : "Add Question"}
        size="lg"
      >
        <div className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-3">
            <Select
              label="Class · Subject *"
              placeholder="Select class and subject"
              value={form.combo}
              onChange={(e) => setForm((p) => ({ ...p, combo: e.target.value }))}
              options={(classesQ.data ?? []).flatMap((c) =>
                (subjectsQ.data ?? []).map((s) => ({
                  value: `${c.id}:${s.id}`,
                  label: `${c.name} · ${s.name}`,
                }))
              )}
            />
            <Input
              label="Chapter *"
              value={form.chapter}
              onChange={(e) => setForm((p) => ({ ...p, chapter: e.target.value }))}
              placeholder="e.g. Chapter 3 - Algebra"
            />
            <Select
              label="Medium *"
              value={form.medium}
              onChange={(e) => setForm((p) => ({ ...p, medium: e.target.value as Medium }))}
              options={[
                { value: "english", label: "English" },
                { value: "urdu", label: "اردو" },
              ]}
            />
          </div>

          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">Question *</label>
            <textarea
              value={form.question_text}
              onChange={(e) => setForm((p) => ({ ...p, question_text: e.target.value }))}
              rows={3}
              placeholder="Type or dictate the question"
              className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
              {...mediumStyle(form.medium)}
            />
            <VoiceInput
              value={form.question_text}
              onChange={(v) => setForm((p) => ({ ...p, question_text: v }))}
              label="the question"
              className="mt-1.5"
            />
          </div>

          <div className="grid gap-3 sm:grid-cols-4">
            <Select
              label="Type *"
              value={form.question_type}
              onChange={(e) => setForm((p) => ({ ...p, question_type: e.target.value as QuestionType }))}
              options={[
                { value: "mcq", label: "MCQ" },
                { value: "short", label: "Short answer" },
                { value: "long", label: "Long answer" },
              ]}
            />
            <Select
              label="Difficulty"
              value={form.difficulty}
              onChange={(e) =>
                setForm((p) => ({ ...p, difficulty: e.target.value as QuestionDifficulty }))
              }
              options={[
                { value: "easy", label: "Easy" },
                { value: "medium", label: "Medium" },
                { value: "hard", label: "Hard" },
              ]}
            />
            <Input
              label="Marks *"
              type="number"
              min={1}
              max={100}
              value={form.marks}
              onChange={(e) => setForm((p) => ({ ...p, marks: e.target.value }))}
            />
            <Select
              label="Status"
              value={form.status}
              onChange={(e) => setForm((p) => ({ ...p, status: e.target.value as QuestionStatus }))}
              options={[
                { value: "active", label: "Active" },
                { value: "draft", label: "Draft" },
              ]}
            />
          </div>

          {form.question_type === "mcq" ? (
            <div className="rounded-lg border border-gray-200 p-3">
              <div className="flex items-center justify-between mb-2">
                <span className="text-sm font-medium text-gray-700">
                  Options * <span className="font-normal text-gray-400">(pick the key)</span>
                </span>
                <Button variant="ghost" size="sm" onClick={addOption}>
                  <Plus className="w-3.5 h-3.5 mr-1" /> Add option
                </Button>
              </div>
              <div className="space-y-2">
                {options.map((opt, i) => (
                  <div key={i} className="flex items-center gap-2">
                    <input
                      type="radio"
                      name="correct-option"
                      checked={opt.correct}
                      onChange={() =>
                        setOptions((rows) => rows.map((row, j) => ({ ...row, correct: j === i })))
                      }
                      className="h-4 w-4 cursor-pointer shrink-0"
                      aria-label={`Mark option ${i + 1} as correct`}
                    />
                    <span className="w-4 text-xs font-semibold text-gray-400 shrink-0">
                      {String.fromCharCode(65 + i)}
                    </span>
                    <Input
                      value={opt.text}
                      onChange={(e) => setOption(i, { text: e.target.value })}
                      placeholder={`Option ${i + 1}`}
                      {...mediumStyle(form.medium)}
                    />
                    <button
                      onClick={() => removeOption(i)}
                      className="p-1.5 text-gray-400 hover:text-red-600 cursor-pointer shrink-0"
                      aria-label={`Remove option ${i + 1}`}
                    >
                      <Trash2 className="w-4 h-4" />
                    </button>
                  </div>
                ))}
              </div>
              <p className="mt-2 text-xs text-gray-500">
                At least 2 options, exactly 1 correct - the radio enforces the key.
              </p>
            </div>
          ) : (
            <p className="text-xs text-gray-500">
              Only MCQs carry options; {TYPE_LABEL[form.question_type].toLowerCase()} questions are
              graded from the model answer below.
            </p>
          )}

          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">Model answer</label>
            <textarea
              value={form.answer_text}
              onChange={(e) => setForm((p) => ({ ...p, answer_text: e.target.value }))}
              rows={2}
              placeholder="What a full-mark answer looks like"
              className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
              {...mediumStyle(form.medium)}
            />
            <VoiceInput
              value={form.answer_text}
              onChange={(v) => setForm((p) => ({ ...p, answer_text: v }))}
              label="the model answer"
              className="mt-1.5"
            />
          </div>

          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={() => setShowForm(false)}>
              Cancel
            </Button>
            <Button onClick={submit} loading={saveMutation.isPending}>
              {editing ? "Save changes" : "Add to bank"}
            </Button>
          </div>
        </div>
      </Modal>
    </div>
  )
}

export default function QuestionBankPage() {
  return (
    <PermissionGate codename="view_question">
      <QuestionBankWorkspace />
    </PermissionGate>
  )
}
