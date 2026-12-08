"use client"

import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { examsApi, classesApi, sectionsApi, subjectsApi } from "@/lib/api"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import Select from "@/components/ui/select"
import { Modal } from "@/components/ui/modal"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { Plus, Eye } from "lucide-react"
import { formatDate, apiErrorMessage } from "@/lib/utils"
import type { Exam, SchoolClass, Section, Subject } from "@/lib/types"
import Link from "next/link"
import { toast } from "sonner"
import { PermissionGate } from "@/components/permission-gate"

function ExamsPageInner() {
  const queryClient = useQueryClient()
  const [showModal, setShowModal] = useState(false)
  const [form, setForm] = useState({
    name: "", exam_type: "midterm", class_id: "", section_ids: [] as string[],
    start_date: "", end_date: "", description: "",
    overall_pass_percentage: "33",
    subjects: [{ subject_id: "", total_marks: "100", pass_marks: "33" }],
  })

  const { data: exams, isLoading } = useQuery({ queryKey: ["exams"], queryFn: () => examsApi.list({ limit: 200 }).then(r => r.data as Exam[]) })
  const { data: classes } = useQuery({ queryKey: ["classes"], queryFn: () => classesApi.list().then(r => r.data as SchoolClass[]) })
  const { data: subjects } = useQuery({ queryKey: ["subjects-all"], queryFn: () => subjectsApi.list().then(r => r.data as Subject[]) })

  const { data: sections } = useQuery({
    queryKey: ["sections", form.class_id],
    queryFn: () => sectionsApi.list(Number(form.class_id)).then(r => r.data as Section[]),
    enabled: !!form.class_id,
  })

  const createMutation = useMutation({
    mutationFn: (data: unknown) => examsApi.create(data),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ["exams"] }); setShowModal(false); toast.success("Exam created") },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed")),
  })

  const deleteMutation = useMutation({
    mutationFn: (id: number) => examsApi.delete(id),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ["exams"] }); toast.success("Exam deleted") },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed")),
  })

  const addSubject = () => setForm(p => ({ ...p, subjects: [...p.subjects, { subject_id: "", total_marks: "100", pass_marks: "33" }] }))
  const removeSubject = (i: number) => setForm(p => ({ ...p, subjects: p.subjects.filter((_, idx) => idx !== i) }))
  const updateSubject = (i: number, field: string, value: string) => setForm(p => ({
    ...p, subjects: p.subjects.map((s, idx) => idx === i ? { ...s, [field]: value } : s),
  }))

  const toggleSection = (sectionId: string) => {
    setForm(p => ({
      ...p,
      section_ids: p.section_ids.includes(sectionId)
        ? p.section_ids.filter(id => id !== sectionId)
        : [...p.section_ids, sectionId],
    }))
  }

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    const payload = {
      ...form,
      class_id: Number(form.class_id),
      section_ids: form.section_ids.length > 0 ? form.section_ids.map(Number) : null,
      overall_pass_percentage: Number(form.overall_pass_percentage),
      subjects: form.subjects.map(s => ({ subject_id: Number(s.subject_id), total_marks: Number(s.total_marks), pass_marks: Number(s.pass_marks) })),
    }
    createMutation.mutate(payload)
  }

  if (isLoading) return <Spinner />

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <h1 className="text-2xl font-bold">Exams</h1>
        <Button onClick={() => setShowModal(true)}><Plus className="w-4 h-4 mr-2" /> Create Exam</Button>
      </div>

      <div className="grid md:grid-cols-2 lg:grid-cols-3 gap-4">
        {exams?.map(e => (
          <Card key={e.id}>
            <CardHeader>
              <div className="flex items-start justify-between">
                <div>
                  <h3 className="font-semibold">{e.name}</h3>
                  <p className="text-xs text-gray-500 capitalize">{e.exam_type.replace("_", " ")}</p>
                </div>
                <Badge variant={e.is_published ? "success" : "warning"}>{e.is_published ? "Published" : "Draft"}</Badge>
              </div>
            </CardHeader>
            <CardContent>
              <div className="space-y-2 text-sm">
                <div className="flex justify-between"><span className="text-gray-500">Class</span><span>{e.class_name || "-"}</span></div>
                <div className="flex justify-between"><span className="text-gray-500">Start</span><span>{formatDate(e.start_date)}</span></div>
                <div className="flex justify-between"><span className="text-gray-500">End</span><span>{formatDate(e.end_date)}</span></div>
                <div className="flex justify-between"><span className="text-gray-500">Subjects</span><span>{e.subjects?.length || 0}</span></div>
              </div>
              <div className="mt-4 flex gap-2">
                <Link href={`/exams/${e.id}`}><Button size="sm" variant="outline"><Eye className="w-4 h-4 mr-1" /> View</Button></Link>
                <Link href={`/exams/${e.id}/award`}><Button size="sm">Award Sheets</Button></Link>
                <Button size="sm" variant="ghost" onClick={() => { if (confirm("Delete?")) deleteMutation.mutate(e.id) }}>Delete</Button>
              </div>
            </CardContent>
          </Card>
        ))}
      </div>

      <Modal open={showModal} onClose={() => setShowModal(false)} title="Create Exam">
        <form onSubmit={handleSubmit} className="space-y-4">
          <Input label="Exam Name" value={form.name} onChange={e => setForm(p => ({ ...p, name: e.target.value }))} required />
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <Select
              label="Type"
              options={[
                { value: "weekly_test", label: "Weekly Test" },
                { value: "monthly", label: "Monthly Test" },
                { value: "midterm", label: "Mid Term" },
                { value: "final", label: "Final" },
              ]}
              value={form.exam_type}
              onChange={e => setForm(p => ({ ...p, exam_type: e.target.value }))}
            />
            <Select
              label="Class"
              options={classes?.map(c => ({ value: c.id, label: c.name })) || []}
              placeholder="Select Class"
              value={form.class_id}
              onChange={e => setForm(p => ({ ...p, class_id: e.target.value, section_ids: [] }))}
              required
            />
            <Input label="Start Date" type="date" value={form.start_date} onChange={e => setForm(p => ({ ...p, start_date: e.target.value }))} required />
            <Input label="End Date" type="date" value={form.end_date} onChange={e => setForm(p => ({ ...p, end_date: e.target.value }))} required />
          </div>

          {sections && sections.length > 0 && (
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">Sections (optional — leave empty for all)</label>
              <div className="flex flex-wrap gap-2">
                {sections.map(s => (
                  <button
                    key={s.id}
                    type="button"
                    onClick={() => toggleSection(String(s.id))}
                    className={`px-3 py-1.5 rounded-lg border text-sm font-medium transition-colors ${
                      form.section_ids.includes(String(s.id))
                        ? "bg-blue-600 text-white border-blue-600"
                        : "bg-white text-gray-700 border-gray-300 hover:bg-gray-50"
                    }`}
                  >
                    {s.name}
                  </button>
                ))}
              </div>
            </div>
          )}

          <Input label="Description" value={form.description} onChange={e => setForm(p => ({ ...p, description: e.target.value }))} />
          <Input label="Overall Pass Percentage (%)" type="number" value={form.overall_pass_percentage} onChange={e => setForm(p => ({ ...p, overall_pass_percentage: e.target.value }))} min="0" max="100" required />

          <div className="space-y-3">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-medium">Subjects</h3>
              <Button type="button" size="sm" variant="outline" onClick={addSubject}>+ Add Subject</Button>
            </div>
            {form.subjects.map((s, i) => (
              <div key={i} className="flex gap-2 items-start">
                <Select options={subjects?.map(sub => ({ value: sub.id, label: sub.name })) || []} placeholder="Subject" value={s.subject_id} onChange={e => updateSubject(i, "subject_id", e.target.value)} className="flex-1" />
                <Input type="number" placeholder="Total" value={s.total_marks} onChange={e => updateSubject(i, "total_marks", e.target.value)} className="w-20" />
                <Input type="number" placeholder="Pass" value={s.pass_marks} onChange={e => updateSubject(i, "pass_marks", e.target.value)} className="w-20" />
                {form.subjects.length > 1 && <Button type="button" variant="ghost" size="sm" onClick={() => removeSubject(i)}>X</Button>}
              </div>
            ))}
          </div>

          <div className="flex justify-end gap-3 pt-2">
            <Button variant="secondary" type="button" onClick={() => setShowModal(false)}>Cancel</Button>
            <Button type="submit" loading={createMutation.isPending}>Create</Button>
          </div>
        </form>
      </Modal>
    </div>
  )
}

export default function ExamsPage() {
  return (
    <PermissionGate codename="view_exam">
      <ExamsPageInner />
    </PermissionGate>
  )
}
