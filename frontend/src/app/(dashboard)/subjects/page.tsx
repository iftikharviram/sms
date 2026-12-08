"use client"

import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { subjectsApi } from "@/lib/api"
import { Card, CardContent } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import { Modal } from "@/components/ui/modal"
import { Spinner } from "@/components/ui/spinner"
import { apiErrorMessage } from "@/lib/utils"
import type { Subject } from "@/lib/types"
import { Plus, Pencil, Trash2, BookOpen } from "lucide-react"
import { toast } from "sonner"
import { PermissionGate } from "@/components/permission-gate"

function SubjectsPageInner() {
  const queryClient = useQueryClient()
  const [showModal, setShowModal] = useState(false)
  const [editId, setEditId] = useState<number | null>(null)
  const [form, setForm] = useState({ name: "", code: "", description: "" })

  const { data: subjects, isLoading } = useQuery({
    queryKey: ["subjects"],
    queryFn: () => subjectsApi.list({ limit: 200 }).then(r => r.data as Subject[]),
  })

  const createMutation = useMutation({
    mutationFn: (data: unknown) => subjectsApi.create(data),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ["subjects"] }); setShowModal(false); setForm({ name: "", code: "", description: "" }); toast.success("Subject created") },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed")),
  })

  const updateMutation = useMutation({
    mutationFn: ({ id, data }: { id: number; data: unknown }) => subjectsApi.update(id, data),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ["subjects"] }); setShowModal(false); setForm({ name: "", code: "", description: "" }); setEditId(null); toast.success("Subject updated") },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed")),
  })

  const deleteMutation = useMutation({
    mutationFn: (id: number) => subjectsApi.delete(id),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ["subjects"] }); toast.success("Subject deleted") },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed")),
  })

  if (isLoading) return <Spinner />

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold">Subjects</h1>
        <Button onClick={() => { setEditId(null); setForm({ name: "", code: "", description: "" }); setShowModal(true) }}><Plus className="w-4 h-4 mr-2" /> Add Subject</Button>
      </div>

      <div className="grid md:grid-cols-2 lg:grid-cols-3 gap-4">
        {subjects?.map(s => (
          <Card key={s.id}>
            <CardContent className="py-5">
              <div className="flex items-start justify-between">
                <div className="flex items-start gap-3">
                  <div className="p-2 bg-blue-50 rounded-lg">
                    <BookOpen className="w-5 h-5 text-blue-600" />
                  </div>
                  <div>
                    <h3 className="font-semibold">{s.name}</h3>
                    <p className="text-xs text-gray-500 font-mono">{s.code}</p>
                    {s.description && <p className="text-xs text-gray-400 mt-1">{s.description}</p>}
                  </div>
                </div>
                <div className="flex gap-1">
                  <Button variant="ghost" size="sm" onClick={() => { setEditId(s.id); setForm({ name: s.name, code: s.code, description: s.description || "" }); setShowModal(true) }}><Pencil className="w-4 h-4" /></Button>
                  <Button variant="ghost" size="sm" onClick={() => { if (confirm("Delete?")) deleteMutation.mutate(s.id) }}><Trash2 className="w-4 h-4 text-red-500" /></Button>
                </div>
              </div>
            </CardContent>
          </Card>
        ))}
      </div>

      <Modal open={showModal} onClose={() => setShowModal(false)} title={editId ? "Edit Subject" : "Add Subject"}>
        <form onSubmit={e => { e.preventDefault(); if (editId) updateMutation.mutate({ id: editId, data: form }); else createMutation.mutate(form) }} className="space-y-4">
          <Input label="Subject Name" value={form.name} onChange={e => setForm(p => ({ ...p, name: e.target.value }))} required />
          <Input label="Code" value={form.code} onChange={e => setForm(p => ({ ...p, code: e.target.value }))} required />
          <Input label="Description" value={form.description} onChange={e => setForm(p => ({ ...p, description: e.target.value }))} />
          <div className="flex justify-end gap-3 pt-2">
            <Button variant="secondary" type="button" onClick={() => setShowModal(false)}>Cancel</Button>
            <Button type="submit">{editId ? "Update" : "Create"}</Button>
          </div>
        </form>
      </Modal>
    </div>
  )
}

export default function SubjectsPage() {
  return (
    <PermissionGate codename="view_subject">
      <SubjectsPageInner />
    </PermissionGate>
  )
}
