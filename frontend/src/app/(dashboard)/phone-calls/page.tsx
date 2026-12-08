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
import { Spinner } from "@/components/ui/spinner"
import { VoiceInput } from "@/components/ui/voice-input"
import { PermissionGate } from "@/components/permission-gate"
import { apiErrorMessage, formatDate, formatTime } from "@/lib/utils"
import { toast } from "sonner"
import type { PhoneCall, ReceptionStudentRow, AdmissionInquiry } from "@/lib/types"
import { Pencil, Phone, PhoneIncoming, PhoneOutgoing, Plus, Search } from "lucide-react"

const EMPTY_FORM = {
  direction: "incoming",
  caller_name: "",
  phone: "",
  topic: "",
  duration_minutes: "",
  notes: "",
  student_id: "",
  inquiry_id: "",
}

/**
 * The desk's phone log: every call taken or made, which way it went, how long
 * it ran and what it was about - optionally pinned to a student or an
 * admission inquiry so the next call picks up where the last one left off.
 */
function PhoneCallsPageInner() {
  const queryClient = useQueryClient()
  const { can } = usePermission()

  const [search, setSearch] = useState("")
  const [directionFilter, setDirectionFilter] = useState("")
  const [showModal, setShowModal] = useState(false)
  const [editId, setEditId] = useState<number | null>(null)
  const [form, setForm] = useState(EMPTY_FORM)

  const { data: calls, isLoading } = useQuery({
    queryKey: ["reception-calls", directionFilter],
    queryFn: () =>
      receptionApi.calls
        .list({ direction: directionFilter || undefined, limit: 300 })
        .then((r) => r.data as PhoneCall[]),
  })

  const { data: students } = useQuery({
    queryKey: ["reception-students-pick"],
    queryFn: () => receptionApi.students(undefined, 100).then((r) => r.data as ReceptionStudentRow[]),
  })

  const { data: leads } = useQuery({
    queryKey: ["admission-inquiries-pick"],
    queryFn: () => registrarApi.inquiries.list({ limit: 300 }).then((r) => r.data as AdmissionInquiry[]),
  })

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ["reception-calls"] })
    queryClient.invalidateQueries({ queryKey: ["reception-dashboard"] })
  }

  const saveMutation = useMutation({
    mutationFn: (payload: unknown) =>
      editId ? receptionApi.calls.update(editId, payload) : receptionApi.calls.create(payload),
    onSuccess: () => {
      invalidate()
      setShowModal(false)
      setForm(EMPTY_FORM)
      setEditId(null)
      toast.success(editId ? "Call updated" : "Call logged")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to save the call")),
  })

  const openCreate = () => {
    setEditId(null)
    setForm(EMPTY_FORM)
    setShowModal(true)
  }

  const openEdit = (row: PhoneCall) => {
    setEditId(row.id)
    setForm({
      direction: row.direction,
      caller_name: row.caller_name ?? "",
      phone: row.phone,
      topic: row.topic ?? "",
      duration_minutes: row.duration_minutes != null ? String(row.duration_minutes) : "",
      notes: row.notes ?? "",
      student_id: row.student_id ? String(row.student_id) : "",
      inquiry_id: row.inquiry_id ? String(row.inquiry_id) : "",
    })
    setShowModal(true)
  }

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    saveMutation.mutate({
      direction: form.direction,
      caller_name: form.caller_name || null,
      phone: form.phone,
      topic: form.topic || null,
      duration_minutes: form.duration_minutes ? Number(form.duration_minutes) : null,
      notes: form.notes || null,
      student_id: form.student_id ? Number(form.student_id) : null,
      inquiry_id: form.inquiry_id ? Number(form.inquiry_id) : null,
      ...(editId ? {} : { called_at: new Date().toISOString() }),
    })
  }

  const filtered = useMemo(() => {
    const rows = calls ?? []
    const q = search.trim().toLowerCase()
    if (!q) return rows
    return rows.filter((row) =>
      [row.caller_name, row.phone, row.topic, row.notes, row.student_name]
        .filter(Boolean)
        .some((value) => value!.toLowerCase().includes(q))
    )
  }, [calls, search])

  const today = new Date().toDateString()
  const todayCount = (calls ?? []).filter((c) => new Date(c.called_at).toDateString() === today).length

  if (isLoading) return <Spinner />

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">Phone Calls</h1>
          <p className="text-sm text-gray-500 mt-1">
            {todayCount} logged today · {filtered.length} shown
          </p>
        </div>
        {can("create_phonecall") && (
          <Button onClick={openCreate}>
            <Plus className="w-4 h-4 mr-2" /> Log a Call
          </Button>
        )}
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <div className="relative flex-1 min-w-[220px] max-w-sm">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
          <input
            className="pl-10 pr-4 py-2 w-full border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
            placeholder="Search by caller, phone, topic..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            aria-label="Search calls"
          />
        </div>
        <Select
          aria-label="Filter by direction"
          options={[
            { value: "", label: "All directions" },
            { value: "incoming", label: "Incoming" },
            { value: "outgoing", label: "Outgoing" },
          ]}
          value={directionFilter}
          onChange={(e) => setDirectionFilter(e.target.value)}
          className="w-44"
        />
      </div>

      <Card>
        <CardContent className="p-0">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[840px]">
              <thead className="bg-gray-50 border-b">
                <tr>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Direction</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Caller</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Topic</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">About</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">When</th>
                  <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {filtered.map((row) => (
                  <tr key={row.id} className="hover:bg-gray-50">
                    <td className="px-6 py-3">
                      <span className="inline-flex items-center gap-1.5">
                        {row.direction === "incoming" ? (
                          <PhoneIncoming className="w-4 h-4 text-green-600" />
                        ) : (
                          <PhoneOutgoing className="w-4 h-4 text-blue-600" />
                        )}
                        <span className="text-sm text-gray-600 capitalize">{row.direction}</span>
                      </span>
                    </td>
                    <td className="px-6 py-3">
                      <p className="text-sm font-medium">{row.caller_name || row.phone}</p>
                      <p className="text-xs text-gray-500">{row.phone}</p>
                    </td>
                    <td className="px-6 py-3 text-sm text-gray-600">
                      <p>{row.topic || "-"}</p>
                      {row.notes && <p className="text-xs text-gray-400 truncate max-w-[220px]">{row.notes}</p>}
                    </td>
                    <td className="px-6 py-3 text-sm text-gray-600">
                      {row.student_name || row.inquiry_student_name || "-"}
                    </td>
                    <td className="px-6 py-3 text-sm text-gray-600">
                      <p>{formatDate(row.called_at)}</p>
                      <p className="text-xs text-gray-400">
                        {formatTime(row.called_at)}
                        {row.duration_minutes != null ? ` · ${row.duration_minutes} min` : ""}
                      </p>
                    </td>
                    <td className="px-6 py-3">
                      <div className="flex items-center justify-end gap-2">
                        {can("update_phonecall") && (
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
                      <Phone className="w-6 h-6 mx-auto mb-2 text-gray-300" />
                      No calls match - log the first one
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
          Link a call to a student or an admission inquiry so whoever picks up the phone next can see what was
          already promised.
        </CardContent>
      </Card>

      <Modal
        open={showModal}
        onClose={() => setShowModal(false)}
        title={editId ? "Edit Call" : "Log a Call"}
        size="lg"
      >
        <form onSubmit={handleSubmit} className="space-y-4">
          <div className="grid sm:grid-cols-2 gap-4">
            <Select
              label="Direction"
              options={[
                { value: "incoming", label: "Incoming" },
                { value: "outgoing", label: "Outgoing" },
              ]}
              value={form.direction}
              onChange={(e) => setForm({ ...form, direction: e.target.value })}
            />
            <Input
              label="Phone number"
              required
              value={form.phone}
              onChange={(e) => setForm({ ...form, phone: e.target.value })}
            />
            <Input
              label="Caller name"
              value={form.caller_name}
              onChange={(e) => setForm({ ...form, caller_name: e.target.value })}
            />
            <Input
              label="Topic"
              value={form.topic}
              onChange={(e) => setForm({ ...form, topic: e.target.value })}
              placeholder="Admission timing, fee question..."
            />
            <Input
              label="Duration (minutes)"
              type="number"
              min={0}
              value={form.duration_minutes}
              onChange={(e) => setForm({ ...form, duration_minutes: e.target.value })}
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
              label="About an admission inquiry (optional)"
              options={(leads ?? []).map((l) => ({
                value: l.id,
                label: `${l.student_name} (${l.status})`,
              }))}
              placeholder="No linked inquiry"
              value={form.inquiry_id}
              onChange={(e) => setForm({ ...form, inquiry_id: e.target.value })}
            />
          </div>
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">Notes</label>
            <textarea
              className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm shadow-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
              rows={3}
              value={form.notes}
              onChange={(e) => setForm({ ...form, notes: e.target.value })}
              placeholder="What was said, what was promised..."
            />
            <VoiceInput
              value={form.notes}
              onChange={(v) => setForm({ ...form, notes: v })}
              label="the call notes"
              className="mt-1.5"
            />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="secondary" onClick={() => setShowModal(false)}>
              Cancel
            </Button>
            <Button type="submit" loading={saveMutation.isPending}>
              {editId ? "Save changes" : "Log call"}
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  )
}

export default function PhoneCallsPage() {
  return (
    <PermissionGate codename="view_phonecall">
      <PhoneCallsPageInner />
    </PermissionGate>
  )
}
