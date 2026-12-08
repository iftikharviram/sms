"use client"

import { useMemo, useState } from "react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { receptionApi, registrarApi } from "@/lib/api"
import { usePermission } from "@/lib/auth"
import { Card, CardContent } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import Select from "@/components/ui/select"
import { Modal } from "@/components/ui/modal"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { PermissionGate } from "@/components/permission-gate"
import { apiErrorMessage, formatDate } from "@/lib/utils"
import { toast } from "sonner"
import type { ParentInquiry, ReceptionStudentRow, RegistrarParent } from "@/lib/types"
import { CheckCircle2, HeartHandshake, Pencil, Plus, Search } from "lucide-react"

const STATUSES = [
  { value: "open", label: "Open" },
  { value: "follow_up", label: "Follow up" },
  { value: "resolved", label: "Resolved" },
]

const CHANNELS = [
  { value: "phone", label: "Phone" },
  { value: "walk_in", label: "Walk-in" },
  { value: "email", label: "Email" },
  { value: "whatsapp", label: "WhatsApp" },
  { value: "other", label: "Other" },
]

const STATUS_VARIANT: Record<string, "success" | "warning" | "danger" | "info" | "neutral"> = {
  open: "info",
  follow_up: "warning",
  resolved: "success",
}

const EMPTY_FORM = {
  subject: "",
  channel: "phone",
  detail: "",
  status: "open",
  resolution: "",
  phone: "",
  student_id: "",
  parent_id: "",
}

/**
 * Everything a CURRENT family asks the desk about - fees timing, uniform, an
 * absence, a sibling, a document - logged with how it came in and closed off
 * with what answer was given. Pre-admission leads live in Admission Inquiries.
 */
function ParentInquiriesPageInner() {
  const queryClient = useQueryClient()
  const { can } = usePermission()

  const [search, setSearch] = useState("")
  const [statusFilter, setStatusFilter] = useState("")
  const [showModal, setShowModal] = useState(false)
  const [editId, setEditId] = useState<number | null>(null)
  const [form, setForm] = useState(EMPTY_FORM)

  const { data: inquiries, isLoading } = useQuery({
    queryKey: ["reception-parent-inquiries", statusFilter],
    queryFn: () =>
      receptionApi.parentInquiries
        .list({ status: statusFilter || undefined, limit: 300 })
        .then((r) => r.data as ParentInquiry[]),
  })

  const { data: students } = useQuery({
    queryKey: ["reception-students-pick"],
    queryFn: () => receptionApi.students(undefined, 100).then((r) => r.data as ReceptionStudentRow[]),
  })

  const { data: parents } = useQuery({
    queryKey: ["reception-parents-pick"],
    queryFn: () => registrarApi.parents.list().then((r) => r.data as RegistrarParent[]),
  })

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ["reception-parent-inquiries"] })
    queryClient.invalidateQueries({ queryKey: ["reception-dashboard"] })
  }

  const saveMutation = useMutation({
    mutationFn: (payload: unknown) =>
      editId
        ? receptionApi.parentInquiries.update(editId, payload)
        : receptionApi.parentInquiries.create(payload),
    onSuccess: () => {
      invalidate()
      setShowModal(false)
      setForm(EMPTY_FORM)
      setEditId(null)
      toast.success(editId ? "Inquiry updated" : "Inquiry recorded")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to save the inquiry")),
  })

  const resolveMutation = useMutation({
    mutationFn: (id: number) => receptionApi.parentInquiries.update(id, { status: "resolved" }),
    onSuccess: () => {
      invalidate()
      toast.success("Inquiry resolved")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Could not resolve the inquiry")),
  })

  const openCreate = () => {
    setEditId(null)
    setForm(EMPTY_FORM)
    setShowModal(true)
  }

  const openEdit = (row: ParentInquiry) => {
    setEditId(row.id)
    setForm({
      subject: row.subject,
      channel: row.channel,
      detail: row.detail ?? "",
      status: row.status,
      resolution: row.resolution ?? "",
      phone: row.phone ?? "",
      student_id: row.student_id ? String(row.student_id) : "",
      parent_id: row.parent_id ? String(row.parent_id) : "",
    })
    setShowModal(true)
  }

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    saveMutation.mutate({
      subject: form.subject,
      channel: form.channel,
      detail: form.detail || null,
      status: form.status,
      resolution: form.resolution || null,
      phone: form.phone || null,
      student_id: form.student_id ? Number(form.student_id) : null,
      parent_id: form.parent_id ? Number(form.parent_id) : null,
    })
  }

  const filtered = useMemo(() => {
    const rows = inquiries ?? []
    const q = search.trim().toLowerCase()
    if (!q) return rows
    return rows.filter((row) =>
      [row.subject, row.detail, row.resolution, row.phone, row.student_name, row.parent_name]
        .filter(Boolean)
        .some((value) => value!.toLowerCase().includes(q))
    )
  }, [inquiries, search])

  const openCount = (inquiries ?? []).filter((i) => i.status !== "resolved").length

  if (isLoading) return <Spinner />

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">Parent Inquiries</h1>
          <p className="text-sm text-gray-500 mt-1">
            {openCount} still open · {filtered.length} shown
          </p>
        </div>
        {can("create_parentinquiry") && (
          <Button onClick={openCreate}>
            <Plus className="w-4 h-4 mr-2" /> Record Inquiry
          </Button>
        )}
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <div className="relative flex-1 min-w-[220px] max-w-sm">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
          <input
            className="pl-10 pr-4 py-2 w-full border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
            placeholder="Search by subject, detail, phone..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            aria-label="Search parent inquiries"
          />
        </div>
        <Select
          aria-label="Filter by status"
          options={[{ value: "", label: "All statuses" }, ...STATUSES]}
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="w-44"
        />
      </div>

      <Card>
        <CardContent className="p-0">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[880px]">
              <thead className="bg-gray-50 border-b">
                <tr>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Subject</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">From</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Channel</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Asked</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Status</th>
                  <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {filtered.map((row) => (
                  <tr key={row.id} className="hover:bg-gray-50">
                    <td className="px-6 py-3">
                      <p className="text-sm font-medium">{row.subject}</p>
                      {row.resolution && (
                        <p className="text-xs text-gray-400 truncate max-w-[220px]">
                          answered: {row.resolution}
                        </p>
                      )}
                    </td>
                    <td className="px-6 py-3 text-sm text-gray-600">
                      <p>{row.parent_name || row.student_name || "-"}</p>
                      {row.phone && <p className="text-xs text-gray-500">{row.phone}</p>}
                    </td>
                    <td className="px-6 py-3 text-sm text-gray-600 capitalize">
                      {row.channel.replace("_", " ")}
                    </td>
                    <td className="px-6 py-3 text-sm text-gray-600">{formatDate(row.created_at)}</td>
                    <td className="px-6 py-3">
                      <Badge variant={STATUS_VARIANT[row.status] ?? "neutral"}>
                        {row.status.replace("_", " ")}
                      </Badge>
                    </td>
                    <td className="px-6 py-3">
                      <div className="flex items-center justify-end gap-2">
                        {can("update_parentinquiry") && row.status !== "resolved" && (
                          <Button
                            variant="outline"
                            size="sm"
                            loading={resolveMutation.isPending && resolveMutation.variables === row.id}
                            onClick={() => resolveMutation.mutate(row.id)}
                          >
                            <CheckCircle2 className="w-3.5 h-3.5 mr-1" /> Resolve
                          </Button>
                        )}
                        {can("update_parentinquiry") && (
                          <Button variant="ghost" size="sm" onClick={() => openEdit(row)}>
                            <Pencil className="w-3.5 h-3.5 mr-1" /> Edit
                          </Button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
                {!filtered.length && (
                  <tr>
                    <td colSpan={6} className="px-6 py-12 text-center text-sm text-gray-400">
                      <HeartHandshake className="w-6 h-6 mx-auto mb-2 text-gray-300" />
                      No parent inquiries here - record the first one
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardContent className="py-4 text-sm text-gray-500">
          Open and follow-up inquiries both count as outstanding on the dashboard; a resolution note in{" "}
          <span className="font-medium">Edit</span> records what answer was given.
        </CardContent>
      </Card>

      <Modal
        open={showModal}
        onClose={() => setShowModal(false)}
        title={editId ? "Edit Inquiry" : "Record a Parent Inquiry"}
        size="lg"
      >
        <form onSubmit={handleSubmit} className="space-y-4">
          <div className="grid sm:grid-cols-2 gap-4">
            <Input
              label="Subject"
              required
              value={form.subject}
              onChange={(e) => setForm({ ...form, subject: e.target.value })}
              placeholder="Uniform sizing, fee timing, absence..."
            />
            <Select
              label="Channel"
              options={CHANNELS}
              value={form.channel}
              onChange={(e) => setForm({ ...form, channel: e.target.value })}
            />
            <Input
              label="Phone"
              value={form.phone}
              onChange={(e) => setForm({ ...form, phone: e.target.value })}
            />
            <Select
              label="Status"
              options={STATUSES}
              value={form.status}
              onChange={(e) => setForm({ ...form, status: e.target.value })}
            />
            <Select
              label="About a student (optional)"
              options={(students ?? []).map((s) => ({
                value: s.id,
                label: `${s.name} - ${s.class_name ?? "?"}`,
              }))}
              placeholder="No linked student"
              value={form.student_id}
              onChange={(e) => setForm({ ...form, student_id: e.target.value })}
            />
            <Select
              label="From a parent (optional)"
              options={(parents ?? []).map((p) => ({
                value: p.id,
                label: `${p.first_name} ${p.last_name}${p.phone ? ` - ${p.phone}` : ""}`,
              }))}
              placeholder="No linked parent"
              value={form.parent_id}
              onChange={(e) => setForm({ ...form, parent_id: e.target.value })}
            />
          </div>
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">What was asked</label>
            <textarea
              className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm shadow-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
              rows={3}
              value={form.detail}
              onChange={(e) => setForm({ ...form, detail: e.target.value })}
              placeholder="The question in the parent's own words..."
            />
          </div>
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">Resolution / answer given</label>
            <textarea
              className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm shadow-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
              rows={2}
              value={form.resolution}
              onChange={(e) => setForm({ ...form, resolution: e.target.value })}
              placeholder="Ordered size 34 from the vendor, will call back Friday..."
            />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="secondary" onClick={() => setShowModal(false)}>
              Cancel
            </Button>
            <Button type="submit" loading={saveMutation.isPending}>
              {editId ? "Save changes" : "Record inquiry"}
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  )
}

export default function ParentInquiriesPage() {
  return (
    <PermissionGate codename="view_parentinquiry">
      <ParentInquiriesPageInner />
    </PermissionGate>
  )
}
