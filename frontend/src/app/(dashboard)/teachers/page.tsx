"use client"

import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { teachersApi } from "@/lib/api"
import { Card, CardContent } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import Select from "@/components/ui/select"
import { Modal } from "@/components/ui/modal"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { apiErrorMessage, formatDate } from "@/lib/utils"
import type { Teacher } from "@/lib/types"
import { Plus, Search, Pencil, Trash2 } from "lucide-react"
import { toast } from "sonner"
import { PermissionGate } from "@/components/permission-gate"

function TeachersPageInner() {
  const queryClient = useQueryClient()
  const [search, setSearch] = useState("")
  const [showModal, setShowModal] = useState(false)
  const [editId, setEditId] = useState<number | null>(null)
  const [form, setForm] = useState({
    employee_id: "", first_name: "", last_name: "", gender: "",
    date_of_birth: "", joining_date: "", phone: "", whatsapp: "", email: "",
    address: "", qualification: "", experience: "", employment_status: "active",
    base_salary: "",
  })

  const { data: teachers, isLoading } = useQuery({
    queryKey: ["teachers"],
    queryFn: () => teachersApi.list({ limit: 200 }).then(r => r.data as Teacher[]),
  })

  const createMutation = useMutation({
    mutationFn: (data: unknown) => teachersApi.create(data),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ["teachers"] }); setShowModal(false); resetForm(); toast.success("Teacher created") },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to create teacher")),
  })

  const updateMutation = useMutation({
    mutationFn: ({ id, data }: { id: number; data: unknown }) => teachersApi.update(id, data),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ["teachers"] }); setShowModal(false); resetForm(); toast.success("Teacher updated") },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to update teacher")),
  })

  const deleteMutation = useMutation({
    mutationFn: (id: number) => teachersApi.delete(id),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ["teachers"] }); toast.success("Teacher deleted") },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to delete teacher")),
  })

  const resetForm = () => {
    setForm({
      employee_id: "", first_name: "", last_name: "", gender: "", date_of_birth: "",
      joining_date: "", phone: "", whatsapp: "", email: "", address: "",
      qualification: "", experience: "", employment_status: "active", base_salary: "",
    })
    setEditId(null)
  }

  const openEdit = (t: Teacher) => {
    setEditId(t.id)
    setForm({
      employee_id: t.employee_id, first_name: t.first_name, last_name: t.last_name,
      gender: t.gender || "", date_of_birth: t.date_of_birth?.split("T")[0] || "",
      joining_date: t.joining_date?.split("T")[0] || "", phone: t.phone || "",
      whatsapp: t.whatsapp || "", email: t.email || "", address: t.address || "",
      qualification: t.qualification || "", experience: t.experience || "",
      employment_status: t.employment_status,
      base_salary: t.base_salary != null ? String(t.base_salary) : "",
    })
    setShowModal(true)
  }

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    const payload = { ...form, base_salary: Number(form.base_salary || 0) }
    if (editId) updateMutation.mutate({ id: editId, data: payload })
    else createMutation.mutate(payload)
  }

  const filtered = teachers?.filter(t =>
    !search || t.first_name.toLowerCase().includes(search.toLowerCase()) || t.last_name.toLowerCase().includes(search.toLowerCase()) || t.employee_id.toLowerCase().includes(search.toLowerCase())
  )

  if (isLoading) return <Spinner />

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <h1 className="text-2xl font-bold">Teachers</h1>
        <Button onClick={() => { resetForm(); setShowModal(true) }}><Plus className="w-4 h-4 mr-2" /> Add Teacher</Button>
      </div>

      <div className="relative max-w-sm">
        <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
        <input className="pl-10 pr-4 py-2 w-full border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500" placeholder="Search teachers..." value={search} onChange={e => setSearch(e.target.value)} />
      </div>

      <Card>
        <CardContent className="p-0">
          <div className="overflow-x-auto">
          <table className="w-full min-w-[900px]">
            <thead className="bg-gray-50 border-b">
              <tr>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">ID</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Name</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Gender</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Phone</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">WhatsApp</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Qualification</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Experience</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Salary</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Status</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Joined</th>
                <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {filtered?.map(t => (
                <tr key={t.id} className="hover:bg-gray-50">
                  <td className="px-6 py-4 text-sm font-mono">{t.employee_id}</td>
                  <td className="px-6 py-4 text-sm font-medium">{t.first_name} {t.last_name}</td>
                  <td className="px-6 py-4 text-sm capitalize">{t.gender || "-"}</td>
                  <td className="px-6 py-4 text-sm">{t.phone || "-"}</td>
                  <td className="px-6 py-4 text-sm">{t.whatsapp || "-"}</td>
                  <td className="px-6 py-4 text-sm">{t.qualification || "-"}</td>
                  <td className="px-6 py-4 text-sm">{t.experience || "-"}</td>
                  <td className="px-6 py-4 text-sm">Rs. {Number(t.base_salary || 0).toLocaleString()}</td>
                  <td className="px-6 py-4"><Badge variant={t.employment_status === "active" ? "success" : "warning"}>{t.employment_status}</Badge></td>
                  <td className="px-6 py-4 text-sm">{formatDate(t.joining_date)}</td>
                  <td className="px-6 py-4 text-right">
                    <div className="flex justify-end gap-2">
                      <Button variant="ghost" size="sm" onClick={() => openEdit(t)}><Pencil className="w-4 h-4" /></Button>
                      <Button variant="ghost" size="sm" onClick={() => { if (confirm("Delete this teacher?")) deleteMutation.mutate(t.id) }}><Trash2 className="w-4 h-4 text-red-500" /></Button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          </div>
        </CardContent>
      </Card>

      <Modal open={showModal} onClose={() => { setShowModal(false); resetForm() }} title={editId ? "Edit Teacher" : "Add Teacher"} size="lg">
        <form onSubmit={handleSubmit} className="space-y-4">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <Input label="Employee ID" value={form.employee_id} onChange={e => setForm(p => ({ ...p, employee_id: e.target.value }))} required />
            <Input label="First Name" value={form.first_name} onChange={e => setForm(p => ({ ...p, first_name: e.target.value }))} required />
            <Input label="Last Name" value={form.last_name} onChange={e => setForm(p => ({ ...p, last_name: e.target.value }))} required />
            <Select label="Gender" options={[{ value: "male", label: "Male" }, { value: "female", label: "Female" }]} placeholder="Select" value={form.gender} onChange={e => setForm(p => ({ ...p, gender: e.target.value }))} />
            <Input label="Date of Birth" type="date" value={form.date_of_birth} onChange={e => setForm(p => ({ ...p, date_of_birth: e.target.value }))} />
            <Input label="Joining Date" type="date" value={form.joining_date} onChange={e => setForm(p => ({ ...p, joining_date: e.target.value }))} />
            <Input label="Phone" value={form.phone} onChange={e => setForm(p => ({ ...p, phone: e.target.value }))} />
            <Input label="WhatsApp No" value={form.whatsapp} onChange={e => setForm(p => ({ ...p, whatsapp: e.target.value }))} placeholder="e.g. 923001234567" />
            <Input label="Email" type="email" value={form.email} onChange={e => setForm(p => ({ ...p, email: e.target.value }))} />
            <Input label="Qualification" value={form.qualification} onChange={e => setForm(p => ({ ...p, qualification: e.target.value }))} placeholder="e.g. B.Ed, M.Sc" />
            <Input label="Experience" value={form.experience} onChange={e => setForm(p => ({ ...p, experience: e.target.value }))} placeholder="e.g. 5 years" />
            <Input label="Basic Salary" type="number" min="0" step="any" value={form.base_salary} onChange={e => setForm(p => ({ ...p, base_salary: e.target.value }))} />
            <Select label="Status" options={[{ value: "active", label: "Active" }, { value: "inactive", label: "Inactive" }, { value: "on_leave", label: "On Leave" }]} value={form.employment_status} onChange={e => setForm(p => ({ ...p, employment_status: e.target.value }))} />
          </div>
          <Input label="Address" value={form.address} onChange={e => setForm(p => ({ ...p, address: e.target.value }))} />
          <div className="flex justify-end gap-3 pt-2">
            <Button variant="secondary" type="button" onClick={() => { setShowModal(false); resetForm() }}>Cancel</Button>
            <Button type="submit" loading={createMutation.isPending || updateMutation.isPending}>{editId ? "Update" : "Create"}</Button>
          </div>
        </form>
      </Modal>
    </div>
  )
}

export default function TeachersPage() {
  return (
    <PermissionGate codename="view_teacher">
      <TeachersPageInner />
    </PermissionGate>
  )
}
