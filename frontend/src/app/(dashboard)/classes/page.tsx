"use client"

import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { classesApi, roomsApi, sectionsApi } from "@/lib/api"
import { usePermission } from "@/lib/auth"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import Select from "@/components/ui/select"
import { Modal } from "@/components/ui/modal"
import { Spinner } from "@/components/ui/spinner"
import { apiErrorMessage } from "@/lib/utils"
import type { Room, SchoolClass, Section } from "@/lib/types"
import { Plus, Pencil, Trash2, Layers } from "lucide-react"
import { toast } from "sonner"
import { PermissionGate } from "@/components/permission-gate"

function ClassesPageInner() {
  const queryClient = useQueryClient()
  const { can } = usePermission()
  const [showModal, setShowModal] = useState(false)
  const [showSectionModal, setShowSectionModal] = useState(false)
  const [editId, setEditId] = useState<number | null>(null)
  const [selectedClassId, setSelectedClassId] = useState<number | null>(null)
  const [classForm, setClassForm] = useState({ name: "", code: "", description: "" })
  const [sectionForm, setSectionForm] = useState({ name: "", capacity: "", room_id: "" })

  const { data: classes, isLoading } = useQuery({
    queryKey: ["classes"],
    queryFn: () => classesApi.list({ limit: 200 }).then(r => r.data as SchoolClass[]),
  })

  const { data: sections } = useQuery({
    queryKey: ["sections-all"],
    queryFn: () => sectionsApi.list().then(r => r.data as Section[]),
  })

  const { data: rooms } = useQuery({
    queryKey: ["rooms"],
    queryFn: () => roomsApi.list({ limit: 200 }).then(r => r.data as Room[]),
    enabled: can("view_room"),
  })

  const createClass = useMutation({
    mutationFn: (data: unknown) => classesApi.create(data),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ["classes"] }); setShowModal(false); setClassForm({ name: "", code: "", description: "" }); toast.success("Class created") },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed")),
  })

  const updateClass = useMutation({
    mutationFn: ({ id, data }: { id: number; data: unknown }) => classesApi.update(id, data),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ["classes"] }); setShowModal(false); setClassForm({ name: "", code: "", description: "" }); setEditId(null); toast.success("Class updated") },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed")),
  })

  const deleteClass = useMutation({
    mutationFn: (id: number) => classesApi.delete(id),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ["classes"] }); toast.success("Class deleted") },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed")),
  })

  const createSection = useMutation({
    mutationFn: (data: unknown) => sectionsApi.create(data),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ["sections-all"] }); setShowSectionModal(false); setSectionForm({ name: "", capacity: "", room_id: "" }); toast.success("Section created") },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed")),
  })

  const updateSectionRoom = useMutation({
    mutationFn: ({ id, room_id }: { id: number; room_id: number | null }) =>
      sectionsApi.update(id, { room_id }),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ["sections-all"] }); toast.success("Room assigned") },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed")),
  })

  const deleteSection = useMutation({
    mutationFn: (id: number) => sectionsApi.delete(id),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ["sections-all"] }); toast.success("Section deleted") },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed")),
  })

  if (isLoading) return <Spinner />

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold">Classes</h1>
        {can("create_class") && <Button onClick={() => { setEditId(null); setClassForm({ name: "", code: "", description: "" }); setShowModal(true) }}><Plus className="w-4 h-4 mr-2" /> Add Class</Button>}
      </div>

      <div className="grid md:grid-cols-2 lg:grid-cols-3 gap-4">
        {classes?.map(c => (
          <Card key={c.id}>
            <CardHeader>
              <div className="flex items-center justify-between">
                <div>
                  <h3 className="font-semibold">{c.name}</h3>
                  <p className="text-xs text-gray-500 font-mono">{c.code}</p>
                </div>
                {can("update_class") || can("delete_class") ? (
                  <div className="flex gap-1">
                    {can("update_class") && <Button variant="ghost" size="sm" onClick={() => { setEditId(c.id); setClassForm({ name: c.name, code: c.code, description: c.description || "" }); setShowModal(true) }}><Pencil className="w-4 h-4" /></Button>}
                    {can("delete_class") && <Button variant="ghost" size="sm" onClick={() => { if (confirm("Delete this class?")) deleteClass.mutate(c.id) }}><Trash2 className="w-4 h-4 text-red-500" /></Button>}
                  </div>
                ) : <span />}
              </div>
            </CardHeader>
            <CardContent>
              <div className="flex items-center justify-between mb-3">
                <span className="text-sm text-gray-500 flex items-center gap-1"><Layers className="w-4 h-4" /> Sections</span>
                {can("create_section") && <Button variant="ghost" size="sm" onClick={() => { setSelectedClassId(c.id); setSectionForm({ name: "", capacity: "", room_id: "" }); setShowSectionModal(true) }}><Plus className="w-4 h-4" /></Button>}
              </div>
              <div className="flex flex-wrap gap-2">
                {(sections?.filter(s => s.class_id === c.id) || []).map(s => (
                  <span key={s.id} className="inline-flex items-center gap-1 px-2 py-1 bg-gray-100 rounded text-xs">
                    {s.name} {s.capacity && <span className="text-gray-400">({s.capacity})</span>}
                    {can("update_section") ? (
                      <select
                        className="ml-1 border rounded px-1 py-0.5 text-[11px] bg-white max-w-[7rem]"
                        value={s.room_id ?? ""}
                        onChange={e => updateSectionRoom.mutate({ id: s.id, room_id: e.target.value ? Number(e.target.value) : null })}
                        title="Assigned room"
                      >
                        <option value="">No room</option>
                        {rooms?.map(r => (
                          <option key={r.id} value={r.id}>{r.room_name}</option>
                        ))}
                      </select>
                    ) : s.room_id ? (
                      <span className="ml-1 text-[11px] text-gray-500">Rm {s.room_id}</span>
                    ) : null}
                    {can("delete_section") && <button onClick={() => { if (confirm("Delete section?")) deleteSection.mutate(s.id) }} className="text-red-400 hover:text-red-600 cursor-pointer"><Trash2 className="w-3 h-3" /></button>}
                  </span>
                ))}
                {(!sections || sections.filter(s => s.class_id === c.id).length === 0) && (
                  <span className="text-xs text-gray-400">No sections</span>
                )}
              </div>
            </CardContent>
          </Card>
        ))}
      </div>

      <Modal open={showModal} onClose={() => { setShowModal(false) }} title={editId ? "Edit Class" : "Add Class"}>
        <form onSubmit={e => { e.preventDefault(); const data = { ...classForm }; if (editId) updateClass.mutate({ id: editId, data }); else createClass.mutate(data) }} className="space-y-4">
          <Input label="Class Name" value={classForm.name} onChange={e => setClassForm(p => ({ ...p, name: e.target.value }))} required />
          <Input label="Code" value={classForm.code} onChange={e => setClassForm(p => ({ ...p, code: e.target.value }))} required />
          <Input label="Description" value={classForm.description} onChange={e => setClassForm(p => ({ ...p, description: e.target.value }))} />
          <div className="flex justify-end gap-3 pt-2">
            <Button variant="secondary" type="button" onClick={() => setShowModal(false)}>Cancel</Button>
            <Button type="submit">{editId ? "Update" : "Create"}</Button>
          </div>
        </form>
      </Modal>

      <Modal open={showSectionModal} onClose={() => setShowSectionModal(false)} title="Add Section">
        <form onSubmit={e => {
          e.preventDefault()
          createSection.mutate({
            name: sectionForm.name,
            class_id: selectedClassId,
            capacity: sectionForm.capacity ? Number(sectionForm.capacity) : null,
            room_id: sectionForm.room_id ? Number(sectionForm.room_id) : null,
          })
        }} className="space-y-4">
          <Input label="Section Name" value={sectionForm.name} onChange={e => setSectionForm(p => ({ ...p, name: e.target.value }))} required />
          <Input label="Capacity" type="number" value={sectionForm.capacity} onChange={e => setSectionForm(p => ({ ...p, capacity: e.target.value }))} />
          <Select
            label="Assigned Room"
            value={sectionForm.room_id}
            onChange={e => setSectionForm(p => ({ ...p, room_id: e.target.value }))}
            options={[
              { value: "", label: "— None —" },
              ...(rooms || []).map(r => ({ value: String(r.id), label: `${r.room_name}${r.room_type !== "class" ? ` (${r.room_type})` : ""}` })),
            ]}
          />
          <div className="flex justify-end gap-3 pt-2">
            <Button variant="secondary" type="button" onClick={() => setShowSectionModal(false)}>Cancel</Button>
            <Button type="submit">Create</Button>
          </div>
        </form>
      </Modal>
    </div>
  )
}

export default function ClassesPage() {
  return (
    <PermissionGate codename="view_class">
      <ClassesPageInner />
    </PermissionGate>
  )
}
