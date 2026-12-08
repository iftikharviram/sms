"use client"

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useMemo, useState } from "react"
import { Plus, Pencil, Trash2, Eye, Upload, Paperclip, CalendarClock, ClipboardCheck, AlertTriangle, CheckCircle2 } from "lucide-react"
import { toast } from "sonner"
import { homeworkApi, teachersApi } from "@/lib/api"
import { Card, CardContent } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import Select from "@/components/ui/select"
import { Modal } from "@/components/ui/modal"
import { Spinner } from "@/components/ui/spinner"
import { VoiceInput } from "@/components/ui/voice-input"
import { HomeworkStatusBadge, dueLabel } from "@/components/homework/status"
import { HomeworkDetailModal } from "@/components/homework/homework-detail-modal"
import { formatDate, apiErrorMessage } from "@/lib/utils"
import { useAuth } from "@/lib/auth"
import type { Homework, HomeworkAssignment, HomeworkStats, Teacher } from "@/lib/types"

interface HomeworkForm {
  class_id: string
  section_id: string
  subject_id: string
  teacher_id: string
  title: string
  description: string
  assigned_date: string
  due_date: string
}

const emptyForm: HomeworkForm = {
  class_id: "",
  section_id: "",
  subject_id: "",
  teacher_id: "",
  title: "",
  description: "",
  assigned_date: new Date().toISOString().slice(0, 10),
  due_date: new Date(Date.now() + 86400000).toISOString().slice(0, 10),
}

const ALLOWED_ATTACHMENT = ".pdf,.doc,.docx,.xls,.xlsx,.ppt,.pptx,.txt,.jpg,.jpeg,.png,.gif,.webp"

export function TeacherHomeworks() {
  const queryClient = useQueryClient()
  const { user } = useAuth()
  const isAdmin = user?.is_superuser || user?.role?.name === "Admin"
  const [filters, setFilters] = useState({ class_id: "", section_id: "", subject_id: "", scope: "mine" })
  const [showForm, setShowForm] = useState(false)
  const [editId, setEditId] = useState<number | null>(null)
  const [editing, setEditing] = useState<Homework | null>(null)
  const [form, setForm] = useState<HomeworkForm>(emptyForm)
  const [newFiles, setNewFiles] = useState<File[]>([])
  const [detail, setDetail] = useState<Homework | null>(null)
  const [review, setReview] = useState<Record<number, { marks: string; status: string }>>({})

  const teachersQuery = useQuery({
    queryKey: ["teachers"],
    queryFn: () => teachersApi.list({ limit: 200 }).then((r) => r.data as Teacher[]),
    enabled: !!isAdmin,
  })

  const listQuery = useQuery({
    queryKey: ["homeworks", filters],
    queryFn: () =>
      homeworkApi
        .list({
          class_id: filters.class_id ? Number(filters.class_id) : undefined,
          section_id: filters.section_id ? Number(filters.section_id) : undefined,
          subject_id: filters.subject_id ? Number(filters.subject_id) : undefined,
          // Any teacher may edit any homework of the school, so the list has
          // to be able to show it - but "mine" stays the default, because the
          // homework a teacher opens day to day is their own.
          scope: filters.scope as "mine" | "all",
        })
        .then((r) => r.data as Homework[]),
  })

  const statsQuery = useQuery({
    queryKey: ["homework-stats"],
    queryFn: () => homeworkApi.stats().then((r) => r.data as HomeworkStats),
  })

  const assignedQuery = useQuery({
    queryKey: ["homework-assigned"],
    queryFn: () => homeworkApi.assigned().then((r) => r.data as HomeworkAssignment[]),
  })

  const submissionsQuery = useQuery({
    queryKey: ["homework-submissions", detail?.id],
    queryFn: () => homeworkApi.submissions(detail!.id).then((r) => r.data),
    enabled: !!detail,
  })

  const classes = useMemo(() => {
    const map = new Map<number, HomeworkAssignment>()
    assignedQuery.data?.forEach((a) => { if (!map.has(a.class_id)) map.set(a.class_id, a) })
    return Array.from(map.values())
  }, [assignedQuery.data])

  const sections = useMemo(() => {
    const cid = Number(filters.class_id || form.class_id) || 0
    const map = new Map<number, HomeworkAssignment>()
    assignedQuery.data?.forEach((a) => {
      if (a.class_id === cid && !map.has(a.section_id)) map.set(a.section_id, a)
    })
    return Array.from(map.values())
  }, [assignedQuery.data, filters.class_id, form.class_id])

  const subjects = useMemo(() => {
    const cid = Number(filters.class_id || form.class_id) || 0
    const sid = Number(filters.section_id || form.section_id) || 0
    const map = new Map<number, HomeworkAssignment>()
    assignedQuery.data?.forEach((a) => {
      if (a.class_id === cid && a.section_id === sid && !map.has(a.subject_id)) map.set(a.subject_id, a)
    })
    return Array.from(map.values())
  }, [assignedQuery.data, filters.class_id, filters.section_id, form.class_id, form.section_id])

  const createMutation = useMutation({
    mutationFn: (data: HomeworkForm) => {
      const payload: Record<string, unknown> = {
        class_id: Number(data.class_id),
        section_id: Number(data.section_id),
        subject_id: Number(data.subject_id),
        title: data.title,
        description: data.description || null,
        assigned_date: data.assigned_date,
        due_date: data.due_date,
      }
      if (isAdmin && data.teacher_id) {
        payload.teacher_id = Number(data.teacher_id)
      }
      return homeworkApi.create(payload)
    },
    onSuccess: async (res) => {
      const hw = res.data as Homework
      for (const file of newFiles) {
        await homeworkApi.uploadAttachment(hw.id, file)
      }
      queryClient.invalidateQueries({ queryKey: ["homeworks"] })
      queryClient.invalidateQueries({ queryKey: ["homework-stats"] })
      setShowForm(false)
      setForm(emptyForm)
      setNewFiles([])
      toast.success("Homework created")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to create homework")),
  })

  const updateMutation = useMutation({
    mutationFn: ({ id, data }: { id: number; data: HomeworkForm }) => {
      const payload = {
        title: data.title,
        description: data.description || null,
        assigned_date: data.assigned_date,
        due_date: data.due_date,
      }
      return homeworkApi.update(id, payload)
    },
    onSuccess: async (res) => {
      const hw = res.data as Homework
      for (const file of newFiles) {
        await homeworkApi.uploadAttachment(hw.id, file)
      }
      queryClient.invalidateQueries({ queryKey: ["homeworks"] })
      setShowForm(false)
      setEditId(null)
      setForm(emptyForm)
      setNewFiles([])
      toast.success("Homework updated")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to update homework")),
  })

  const deleteMutation = useMutation({
    mutationFn: (id: number) => homeworkApi.delete(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["homeworks"] })
      queryClient.invalidateQueries({ queryKey: ["homework-stats"] })
      toast.success("Homework deleted")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to delete homework")),
  })

  const deleteAttachmentMutation = useMutation({
    mutationFn: (attachmentId: number) => homeworkApi.deleteAttachment(attachmentId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["homeworks"] })
      toast.success("Attachment deleted")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to delete attachment")),
  })

  const reviewMutation = useMutation({
    mutationFn: ({ id, data }: { id: number; data: { marks?: number | null; status?: string } }) =>
      homeworkApi.review(id, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["homework-submissions", detail?.id] })
      queryClient.invalidateQueries({ queryKey: ["homework-stats"] })
      toast.success("Submission reviewed")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to review submission")),
  })

  const stats = statsQuery.data
  const statsCards = [
    { label: "Total Homework", value: stats?.total || 0, icon: CalendarClock, color: "bg-blue-500" },
    { label: "Assigned Today", value: stats?.today || 0, icon: ClipboardCheck, color: "bg-green-500" },
    { label: "Pending Review", value: stats?.pending_review || 0, icon: AlertTriangle, color: "bg-yellow-500" },
    { label: "Late Submissions", value: stats?.late_submissions || 0, icon: CheckCircle2, color: "bg-red-500" },
  ]

  function openCreate() {
    setEditId(null)
    setEditing(null)
    setForm(emptyForm)
    setNewFiles([])
    setShowForm(true)
  }

  function openEdit(hw: Homework) {
    setEditId(hw.id)
    setEditing(hw)
    setForm({
      class_id: String(hw.class_id),
      section_id: String(hw.section_id),
      subject_id: String(hw.subject_id),
      teacher_id: String(hw.teacher_id),
      title: hw.title,
      description: hw.description || "",
      assigned_date: hw.assigned_date.slice(0, 10),
      due_date: hw.due_date.slice(0, 10),
    })
    setNewFiles([])
    setShowForm(true)
  }

  function submitForm(e: React.FormEvent) {
    e.preventDefault()
    if (form.due_date < form.assigned_date) {
      toast.error("Due date cannot be before assigned date")
      return
    }
    if (editId) updateMutation.mutate({ id: editId, data: form })
    else createMutation.mutate(form)
  }

  const activeDetail = detail
  const detailSubmissions = submissionsQuery.data
  const formClassOptions = classes.map((c) => ({ value: c.class_id, label: c.class_name || `Class ${c.class_id}` }))
  const formSectionOptions = sections.map((s) => ({ value: s.section_id, label: `Section ${s.section_name || s.section_id}` }))
  const formSubjectOptions = subjects.map((s) => ({ value: s.subject_id, label: s.subject_name || `Subject ${s.subject_id}` }))

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold text-gray-900">Homework</h1>
        <Button onClick={openCreate}><Plus className="w-4 h-4 mr-2" /> Create Homework</Button>
      </div>

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        {statsCards.map((s) => (
          <Card key={s.label}>
            <CardContent className="flex items-center gap-4 py-5">
              <div className={`${s.color} p-3 rounded-lg`}>
                <s.icon className="w-5 h-5 text-white" />
              </div>
              <div>
                <p className="text-2xl font-bold">{s.value}</p>
                <p className="text-sm text-gray-500">{s.label}</p>
              </div>
            </CardContent>
          </Card>
        ))}
      </div>

      <Card>
        <CardContent className={`py-4 grid gap-4 ${isAdmin ? "md:grid-cols-3" : "md:grid-cols-4"}`}>
          <Select
            label="Class"
            placeholder="All classes"
            options={formClassOptions}
            value={filters.class_id}
            onChange={(e) => {
              const v = e.target.value
              setFilters({ ...filters, class_id: v, section_id: "", subject_id: "" })
            }}
          />
          <Select
            label="Section"
            placeholder="All sections"
            options={sections.map((s) => ({ value: String(s.section_id), label: `Section ${s.section_name}` }))}
            value={filters.section_id}
            onChange={(e) => {
              const v = e.target.value
              setFilters((p) => ({ ...p, section_id: v, subject_id: "" }))
            }}
          />
          <Select
            label="Subject"
            placeholder="All subjects"
            options={subjects.map((s) => ({ value: String(s.subject_id), label: s.subject_name || `Subject ${s.subject_id}` }))}
            value={filters.subject_id}
            onChange={(e) => setFilters((p) => ({ ...p, subject_id: e.target.value }))}
          />
          {!isAdmin && (
            <Select
              label="Whose homework"
              options={[
                { value: "mine", label: "Mine" },
                { value: "all", label: "Everyone in school" },
              ]}
              value={filters.scope}
              onChange={(e) => setFilters((p) => ({ ...p, scope: e.target.value }))}
            />
          )}
        </CardContent>
      </Card>

      {listQuery.isLoading ? (
        <Spinner />
      ) : (
        <Card>
          <CardContent className="p-0 overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="text-left text-gray-500 border-b">
                  <th className="px-6 py-3 font-medium">Subject</th>
                  <th className="px-6 py-3 font-medium">Homework</th>
                  <th className="px-6 py-3 font-medium">Class</th>
                  <th className="px-6 py-3 font-medium">Teacher</th>
                  <th className="px-6 py-3 font-medium">Assigned</th>
                  <th className="px-6 py-3 font-medium">Due</th>
                  <th className="px-6 py-3 font-medium">Status</th>
                  <th className="px-6 py-3 font-medium text-right">Actions</th>
                </tr>
              </thead>
              <tbody>
                {(listQuery.data || []).map((hw) => (
                  <tr key={hw.id} className="border-b last:border-0 hover:bg-gray-50">
                    <td className="px-6 py-3 font-medium">{hw.subject_name}</td>
                    <td className="px-6 py-3">
                      <p>{hw.title}</p>
                      {hw.attachments.length > 0 && (
                        <p className="text-xs text-gray-400 flex items-center gap-1 mt-0.5">
                          <Paperclip className="w-3 h-3" /> {hw.attachments.length} file(s)
                        </p>
                      )}
                    </td>
                    <td className="px-6 py-3 text-gray-600">{hw.class_name} - {hw.section_name}</td>
                    <td className="px-6 py-3 text-gray-600">{hw.teacher_name || "-"}</td>
                    <td className="px-6 py-3 text-gray-600">{formatDate(hw.assigned_date)}</td>
                    <td className="px-6 py-3">
                      <span className={dueLabel(hw.due_date).tone === "danger" ? "text-red-600" : "text-gray-600"}>
                        {formatDate(hw.due_date)}
                      </span>
                    </td>
                    <td className="px-6 py-3"><HomeworkStatusBadge status={hw.status} /></td>
                    <td className="px-6 py-3">
                      <div className="flex justify-end gap-1">
                        <Button variant="ghost" size="sm" onClick={() => setDetail(hw)}><Eye className="w-4 h-4" /></Button>
                        <Button variant="ghost" size="sm" onClick={() => openEdit(hw)}><Pencil className="w-4 h-4" /></Button>
                        {/* Deletion stays with the author/admin, and /auth/me
                            carries no teacher_id to compare against - so only
                            offer it where every row is provably the caller's
                            own ("mine"), or the caller is an admin who may
                            delete any of them. In "all" scope a teacher can
                            switch back to Mine to delete their own. */}
                        {(filters.scope === "mine" || isAdmin) && (
                          <Button variant="ghost" size="sm" onClick={() => { if (confirm("Delete this homework?")) deleteMutation.mutate(hw.id) }}><Trash2 className="w-4 h-4 text-red-500" /></Button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {!listQuery.data?.length && (
              <p className="text-sm text-gray-400 text-center py-8">No homework found</p>
            )}
          </CardContent>
        </Card>
      )}

      <Modal open={showForm} onClose={() => { setShowForm(false); setEditing(null) }} title={editId ? "Edit Homework" : "Create Homework"} size="lg">
        <form onSubmit={submitForm} className="space-y-4">
          {isAdmin && (
            <Select
              label="Teacher"
              placeholder="Select teacher"
              options={teachersQuery.data?.map((t) => ({ value: t.id, label: `${t.first_name} ${t.last_name}` })) || []}
              value={form.teacher_id}
              onChange={(e) => setForm((p) => ({ ...p, teacher_id: e.target.value }))}
              required
            />
          )}
          <div className="grid sm:grid-cols-3 gap-4">
            <Select
              label="Class"
              placeholder="Select class"
              options={formClassOptions}
              value={form.class_id}
              onChange={(e) => setForm((p) => ({ ...p, class_id: e.target.value, section_id: "", subject_id: "" }))}
              required
            />
            <Select
              label="Section"
              placeholder="Select section"
              options={formSectionOptions}
              value={form.section_id}
              onChange={(e) => setForm((p) => ({ ...p, section_id: e.target.value, subject_id: "" }))}
              required
            />
            <Select
              label="Subject"
              placeholder="Select subject"
              options={formSubjectOptions}
              value={form.subject_id}
              onChange={(e) => setForm((p) => ({ ...p, subject_id: e.target.value }))}
              required
            />
          </div>
          <Input
            label="Title"
            value={form.title}
            onChange={(e) => setForm((p) => ({ ...p, title: e.target.value }))}
            placeholder="e.g. Chapter 5 Exercise"
            required
          />
          <div>
            <label htmlFor="homework-description" className="block text-sm font-medium text-gray-700 mb-1">
              Description
            </label>
            <textarea
              id="homework-description"
              value={form.description}
              onChange={(e) => setForm((p) => ({ ...p, description: e.target.value }))}
              rows={4}
              placeholder="Instructions for students"
              className="block w-full rounded-lg border border-gray-300 px-3 py-2 text-sm shadow-sm focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500"
            />
            <VoiceInput
              value={form.description}
              onChange={(v) => setForm((p) => ({ ...p, description: v }))}
              label="homework instructions"
              className="mt-1.5"
            />
          </div>
          <div className="grid sm:grid-cols-2 gap-4">
            <Input
              label="Assigned Date"
              type="date"
              value={form.assigned_date}
              onChange={(e) => setForm((p) => ({ ...p, assigned_date: e.target.value }))}
              required
            />
            <Input
              label="Due Date"
              type="date"
              value={form.due_date}
              onChange={(e) => setForm((p) => ({ ...p, due_date: e.target.value }))}
              required
            />
          </div>
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">Attachments</label>
            <label className="flex items-center justify-center gap-2 rounded-lg border-2 border-dashed border-gray-300 px-4 py-4 text-sm text-gray-500 cursor-pointer hover:border-blue-400 hover:text-blue-600">
              <Upload className="w-4 h-4" />
              Choose files (PDF, Word, images...)
              <input
                type="file"
                multiple
                accept={ALLOWED_ATTACHMENT}
                className="hidden"
                onChange={(e) => setNewFiles(Array.from(e.target.files || []))}
              />
            </label>
            {newFiles.length > 0 && (
              <ul className="mt-2 space-y-1">
                {newFiles.map((f, i) => (
                  <li key={i} className="text-xs text-gray-500 flex items-center gap-1">
                    <Paperclip className="w-3 h-3" /> {f.name}
                  </li>
                ))}
              </ul>
            )}
            {editId && editing && editing.attachments.length > 0 && (
              <div className="mt-3">
                <p className="text-sm font-medium text-gray-700 mb-1">Existing attachments</p>
                <div className="space-y-2">
                  {editing.attachments.map((a) => (
                    <div key={a.id} className="flex items-center justify-between gap-2 rounded-lg border border-gray-200 px-3 py-2 text-sm">
                      <span className="truncate flex items-center gap-2 min-w-0">
                        <Paperclip className="w-3.5 h-3.5 text-gray-400 shrink-0" />
                        {a.file_name}
                      </span>
                      <Button
                        variant="ghost"
                        size="sm"
                        onClick={() => { if (confirm("Delete this attachment?")) deleteAttachmentMutation.mutate(a.id) }}
                      >
                        <Trash2 className="w-4 h-4 text-red-500" />
                      </Button>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
          <div className="flex justify-end gap-3 pt-2">
            <Button variant="secondary" type="button" onClick={() => setShowForm(false)}>Cancel</Button>
            <Button type="submit" loading={createMutation.isPending || updateMutation.isPending || deleteAttachmentMutation.isPending}>
              {editId ? "Update" : "Create"}
            </Button>
          </div>
        </form>
      </Modal>

      {activeDetail && (
        <HomeworkDetailModal homework={activeDetail} onClose={() => setDetail(null)}>
          <div>
            <div className="flex items-center justify-between mb-3">
              <p className="text-sm font-medium text-gray-700">
                Submissions <span className="text-gray-400">({activeDetail.submission_count})</span>
              </p>
            </div>
            {detailSubmissions?.length ? (
              <div className="space-y-2">
                {detailSubmissions.map((s: { id: number; student_name?: string | null; status: string; submitted_at: string; remarks: string | null; attachment: string | null; marks: number | null }) => (
                  <div key={s.id} className="rounded-lg border border-gray-200 p-3 space-y-2">
                    <div className="flex items-center justify-between">
                      <p className="text-sm font-medium">{s.student_name}</p>
                      <HomeworkStatusBadge status={s.status} />
                    </div>
                    <div className="text-xs text-gray-500 flex items-center gap-3">
                      <span>Submitted {formatDate(s.submitted_at)}</span>
                      {s.marks != null && <span className="font-medium text-gray-700">Marks: {s.marks}</span>}
                    </div>
                    {s.attachment && (
                      <a
                        href={new URL(s.attachment, (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace("/api/v1", "")).toString()}
                        target="_blank"
                        rel="noreferrer"
                        className="text-xs text-blue-600 hover:underline flex items-center gap-1"
                      >
                        <Paperclip className="w-3 h-3" /> View submitted file
                      </a>
                    )}
                    {s.remarks && <p className="text-xs text-gray-600 italic">&ldquo;{s.remarks}&rdquo;</p>}
                    <div className="flex items-end gap-2 pt-1">
                      <Input
                        type="number"
                        placeholder="Marks"
                        value={review[s.id]?.marks ?? ""}
                        onChange={(e) => setReview((p) => ({ ...p, [s.id]: { marks: e.target.value, status: review[s.id]?.status || s.status } }))}
                        className="max-w-[120px]"
                      />
                      <Select
                        options={[
                          { value: "submitted", label: "Submitted" },
                          { value: "late", label: "Late" },
                          { value: "checked", label: "Checked" },
                        ]}
                        value={review[s.id]?.status ?? s.status}
                        onChange={(e) => setReview((p) => ({ ...p, [s.id]: { marks: review[s.id]?.marks ?? "", status: e.target.value } }))}
                        className="w-[130px]"
                      />
                      <Button
                        size="sm"
                        onClick={() =>
                          reviewMutation.mutate({
                            id: s.id,
                            data: {
                              marks: review[s.id]?.marks ? Number(review[s.id].marks) : null,
                              status: review[s.id]?.status || s.status,
                            },
                          })
                        }
                      >
                        Save
                      </Button>
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-sm text-gray-400">No submissions yet</p>
            )}
          </div>
        </HomeworkDetailModal>
      )}
    </div>
  )
}