"use client"

import { useMemo, useState } from "react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { receptionApi } from "@/lib/api"
import { usePermission } from "@/lib/auth"
import { Card, CardContent } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import Select from "@/components/ui/select"
import { Modal } from "@/components/ui/modal"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { VoiceInput } from "@/components/ui/voice-input"
import { PermissionGate } from "@/components/permission-gate"
import { apiErrorMessage, formatDate } from "@/lib/utils"
import { toast } from "sonner"
import type { Appointment, ReceptionStudentRow } from "@/lib/types"
import { CalendarClock, CheckCircle2, Pencil, Plus, Search, XCircle } from "lucide-react"

const STATUSES = [
  { value: "scheduled", label: "Scheduled" },
  { value: "completed", label: "Completed" },
  { value: "cancelled", label: "Cancelled" },
  { value: "no_show", label: "No show" },
]

const STATUS_VARIANT: Record<string, "success" | "warning" | "danger" | "info" | "neutral"> = {
  scheduled: "warning",
  completed: "success",
  cancelled: "neutral",
  no_show: "danger",
}

const EMPTY_FORM = {
  title: "",
  person_name: "",
  phone: "",
  appointment_date: new Date().toISOString().slice(0, 10),
  start_time: "",
  end_time: "",
  status: "scheduled",
  notes: "",
  student_id: "",
}

/**
 * The appointment book: parent consultations, visits and interviews promised
 * by the desk. Every booking can be walked through its whole life here -
 * completed, cancelled or marked a no-show - without leaving the page.
 */
function AppointmentsPageInner() {
  const queryClient = useQueryClient()
  const { can } = usePermission()

  const [search, setSearch] = useState("")
  const [statusFilter, setStatusFilter] = useState("")
  const [showModal, setShowModal] = useState(false)
  const [editId, setEditId] = useState<number | null>(null)
  const [form, setForm] = useState(EMPTY_FORM)

  const { data: appointments, isLoading } = useQuery({
    queryKey: ["reception-appointments", statusFilter],
    queryFn: () =>
      receptionApi.appointments
        .list({ status: statusFilter || undefined, limit: 300 })
        .then((r) => r.data as Appointment[]),
  })

  const { data: students } = useQuery({
    queryKey: ["reception-students-pick"],
    queryFn: () => receptionApi.students(undefined, 100).then((r) => r.data as ReceptionStudentRow[]),
  })

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ["reception-appointments"] })
    queryClient.invalidateQueries({ queryKey: ["reception-dashboard"] })
  }

  const saveMutation = useMutation({
    mutationFn: (payload: unknown) =>
      editId ? receptionApi.appointments.update(editId, payload) : receptionApi.appointments.create(payload),
    onSuccess: () => {
      invalidate()
      setShowModal(false)
      setForm(EMPTY_FORM)
      setEditId(null)
      toast.success(editId ? "Appointment updated" : "Appointment booked")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to save the appointment")),
  })

  const statusMutation = useMutation({
    mutationFn: ({ id, status }: { id: number; status: string }) =>
      receptionApi.appointments.update(id, { status }),
    onSuccess: (_res, vars) => {
      invalidate()
      toast.success(`Marked ${vars.status.replace("_", " ")}`)
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Could not change the status")),
  })

  const openCreate = () => {
    setEditId(null)
    setForm(EMPTY_FORM)
    setShowModal(true)
  }

  const openEdit = (row: Appointment) => {
    setEditId(row.id)
    setForm({
      title: row.title,
      person_name: row.person_name,
      phone: row.phone ?? "",
      appointment_date: row.appointment_date,
      start_time: row.start_time ?? "",
      end_time: row.end_time ?? "",
      status: row.status,
      notes: row.notes ?? "",
      student_id: row.student_id ? String(row.student_id) : "",
    })
    setShowModal(true)
  }

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    saveMutation.mutate({
      title: form.title,
      person_name: form.person_name,
      phone: form.phone || null,
      appointment_date: form.appointment_date,
      start_time: form.start_time || null,
      end_time: form.end_time || null,
      status: form.status,
      notes: form.notes || null,
      student_id: form.student_id ? Number(form.student_id) : null,
    })
  }

  const filtered = useMemo(() => {
    const rows = appointments ?? []
    const q = search.trim().toLowerCase()
    if (!q) return rows
    return rows.filter((row) =>
      [row.title, row.person_name, row.phone, row.notes, row.student_name]
        .filter(Boolean)
        .some((value) => value!.toLowerCase().includes(q))
    )
  }, [appointments, search])

  const upcoming = (appointments ?? []).filter(
    (a) => a.status === "scheduled" && a.appointment_date >= new Date().toISOString().slice(0, 10)
  ).length

  if (isLoading) return <Spinner />

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">Appointments</h1>
          <p className="text-sm text-gray-500 mt-1">
            {upcoming} still scheduled · {filtered.length} shown
          </p>
        </div>
        {can("create_appointment") && (
          <Button onClick={openCreate}>
            <Plus className="w-4 h-4 mr-2" /> Book Appointment
          </Button>
        )}
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <div className="relative flex-1 min-w-[220px] max-w-sm">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
          <input
            className="pl-10 pr-4 py-2 w-full border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
            placeholder="Search by title, person, phone..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            aria-label="Search appointments"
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
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Appointment</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Person</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">When</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">About</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Status</th>
                  <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {filtered.map((row) => (
                  <tr key={row.id} className="hover:bg-gray-50">
                    <td className="px-6 py-3">
                      <p className="text-sm font-medium">{row.title}</p>
                      {row.notes && (
                        <p className="text-xs text-gray-400 truncate max-w-[200px]">{row.notes}</p>
                      )}
                    </td>
                    <td className="px-6 py-3">
                      <p className="text-sm text-gray-600">{row.person_name}</p>
                      <p className="text-xs text-gray-500">{row.phone || "no phone"}</p>
                    </td>
                    <td className="px-6 py-3 text-sm text-gray-600">
                      <p>{formatDate(row.appointment_date)}</p>
                      <p className="text-xs text-gray-400">
                        {row.start_time || "?"}
                        {row.end_time ? ` - ${row.end_time}` : ""}
                      </p>
                    </td>
                    <td className="px-6 py-3 text-sm text-gray-600">{row.student_name || "-"}</td>
                    <td className="px-6 py-3">
                      <Badge variant={STATUS_VARIANT[row.status] ?? "neutral"}>
                        {row.status.replace("_", " ")}
                      </Badge>
                    </td>
                    <td className="px-6 py-3">
                      <div className="flex items-center justify-end gap-2">
                        {can("update_appointment") && row.status === "scheduled" && (
                          <>
                            <Button
                              variant="outline"
                              size="sm"
                              loading={statusMutation.isPending && statusMutation.variables?.id === row.id}
                              onClick={() => statusMutation.mutate({ id: row.id, status: "completed" })}
                            >
                              <CheckCircle2 className="w-3.5 h-3.5 mr-1" /> Done
                            </Button>
                            <Button
                              variant="ghost"
                              size="sm"
                              loading={statusMutation.isPending && statusMutation.variables?.id === row.id}
                              onClick={() => statusMutation.mutate({ id: row.id, status: "no_show" })}
                            >
                              No show
                            </Button>
                            <Button
                              variant="ghost"
                              size="sm"
                              loading={statusMutation.isPending && statusMutation.variables?.id === row.id}
                              onClick={() => statusMutation.mutate({ id: row.id, status: "cancelled" })}
                            >
                              <XCircle className="w-3.5 h-3.5 mr-1" /> Cancel
                            </Button>
                          </>
                        )}
                        {can("update_appointment") && row.status !== "scheduled" && (
                          <Button
                            variant="ghost"
                            size="sm"
                            loading={statusMutation.isPending && statusMutation.variables?.id === row.id}
                            onClick={() => statusMutation.mutate({ id: row.id, status: "scheduled" })}
                          >
                            Rebook
                          </Button>
                        )}
                        {can("update_appointment") && (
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
                      <CalendarClock className="w-6 h-6 mx-auto mb-2 text-gray-300" />
                      Nothing booked - create the first appointment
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
          Only <span className="font-medium">scheduled</span> bookings from today onwards count as pending on the
          dashboard - completed, cancelled and no-show rows step out of the queue automatically.
        </CardContent>
      </Card>

      <Modal
        open={showModal}
        onClose={() => setShowModal(false)}
        title={editId ? "Edit Appointment" : "Book an Appointment"}
        size="lg"
      >
        <form onSubmit={handleSubmit} className="space-y-4">
          <div className="grid sm:grid-cols-2 gap-4">
            <Input
              label="Title"
              required
              value={form.title}
              onChange={(e) => setForm({ ...form, title: e.target.value })}
              placeholder="Parent meeting, campus visit..."
            />
            <Input
              label="Person"
              required
              value={form.person_name}
              onChange={(e) => setForm({ ...form, person_name: e.target.value })}
            />
            <Input
              label="Phone"
              value={form.phone}
              onChange={(e) => setForm({ ...form, phone: e.target.value })}
            />
            <Input
              label="Date"
              type="date"
              required
              value={form.appointment_date}
              onChange={(e) => setForm({ ...form, appointment_date: e.target.value })}
            />
            <Input
              label="Start time"
              type="time"
              value={form.start_time}
              onChange={(e) => setForm({ ...form, start_time: e.target.value })}
            />
            <Input
              label="End time"
              type="time"
              value={form.end_time}
              onChange={(e) => setForm({ ...form, end_time: e.target.value })}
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
          </div>
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">Notes</label>
            <textarea
              className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm shadow-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
              rows={3}
              value={form.notes}
              onChange={(e) => setForm({ ...form, notes: e.target.value })}
              placeholder="What is the meeting about..."
            />
            <VoiceInput
              value={form.notes}
              onChange={(v) => setForm({ ...form, notes: v })}
              label="the appointment notes"
              className="mt-1.5"
            />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="secondary" onClick={() => setShowModal(false)}>
              Cancel
            </Button>
            <Button type="submit" loading={saveMutation.isPending}>
              {editId ? "Save changes" : "Book it"}
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  )
}

export default function AppointmentsPage() {
  return (
    <PermissionGate codename="view_appointment">
      <AppointmentsPageInner />
    </PermissionGate>
  )
}
