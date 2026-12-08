"use client"

import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { transportApi } from "@/lib/api"
import { usePermission } from "@/lib/auth"
import { Card, CardContent } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import Select from "@/components/ui/select"
import { Modal } from "@/components/ui/modal"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { formatCurrency, formatDate, apiErrorMessage } from "@/lib/utils"
import type { TransportMaintenance, TransportVehicle } from "@/lib/types"
import { Pencil, Plus, Wrench } from "lucide-react"
import { toast } from "sonner"
import { PermissionGate } from "@/components/permission-gate"

const TYPE_OPTIONS = [
  { value: "service", label: "Service" },
  { value: "oil_change", label: "Oil change" },
  { value: "tyres", label: "Tyres" },
  { value: "repair", label: "Repair" },
  { value: "insurance", label: "Insurance" },
  { value: "fitness", label: "Fitness" },
  { value: "other", label: "Other" },
]

const STATUS_OPTIONS = [
  { value: "scheduled", label: "Scheduled" },
  { value: "in_progress", label: "In progress" },
  { value: "completed", label: "Completed" },
]

const statusBadge = (status: string) =>
  status === "completed" ? "success" : status === "in_progress" ? "warning" : "info"

const emptyForm = {
  vehicle_id: "",
  maintenance_type: "service",
  description: "",
  cost: "",
  service_date: new Date().toISOString().slice(0, 10),
  status: "scheduled",
  next_due_date: "",
  vendor: "",
  notes: "",
}

function MaintenancePageInner() {
  const queryClient = useQueryClient()
  const { can } = usePermission()
  const [showModal, setShowModal] = useState(false)
  const [editId, setEditId] = useState<number | null>(null)
  const [form, setForm] = useState(emptyForm)
  const [statusFilter, setStatusFilter] = useState("")
  const [vehicleFilter, setVehicleFilter] = useState("")

  const { data: records, isLoading } = useQuery({
    queryKey: ["transport-maintenance", statusFilter, vehicleFilter],
    queryFn: () =>
      transportApi.maintenance
        .list({
          status: statusFilter || undefined,
          vehicle_id: vehicleFilter ? Number(vehicleFilter) : undefined,
        })
        .then((r) => r.data as TransportMaintenance[]),
  })
  const { data: vehicles } = useQuery({
    queryKey: ["transport-vehicles"],
    queryFn: () => transportApi.vehicles.list().then((r) => r.data as TransportVehicle[]),
  })

  const invalidate = () => {
    ["transport-maintenance", "transport-dashboard"].forEach((k) => queryClient.invalidateQueries({ queryKey: [k] }))
  }
  const err = (e: unknown) => toast.error(apiErrorMessage(e, "Failed"))

  const saveRecord = useMutation({
    mutationFn: ({ id, d }: { id: number | null; d: unknown }) =>
      id ? transportApi.maintenance.update(id, d) : transportApi.maintenance.create(d),
    onSuccess: () => {
      invalidate()
      closeModal()
      toast.success(editId ? "Maintenance updated" : "Maintenance booked")
    },
    onError: err,
  })

  function closeModal() {
    setShowModal(false)
    setEditId(null)
    setForm(emptyForm)
  }

  if (isLoading) return <Spinner />

  const open = records?.filter((r) => r.status !== "completed").length ?? 0

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <div>
          <h1 className="text-2xl font-bold flex items-center gap-2">
            <Wrench className="w-6 h-6" /> Vehicle Maintenance
          </h1>
          <p className="text-sm text-gray-500 mt-1">{open} open job{open === 1 ? "" : "s"} · records are kept, never deleted</p>
        </div>
        {can("create_maintenance") && (
          <Button
            onClick={() => {
              closeModal()
              setShowModal(true)
            }}
          >
            <Plus className="w-4 h-4 mr-2" /> Book Maintenance
          </Button>
        )}
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <Select
          options={[{ value: "", label: "All Statuses" }, ...STATUS_OPTIONS]}
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="w-44"
        />
        <Select
          options={[{ value: "", label: "All Vehicles" }, ...(vehicles?.map((v) => ({ value: v.id, label: v.registration_no })) || [])]}
          value={vehicleFilter}
          onChange={(e) => setVehicleFilter(e.target.value)}
          className="w-44"
        />
      </div>

      <Card>
        <CardContent className="p-0 overflow-x-auto">
          <table className="w-full">
            <thead className="bg-gray-50 border-b">
              <tr>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Vehicle</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Work</th>
                <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Cost</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Service Date</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Next Due</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Vendor</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Status</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Recorded By</th>
                <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {records?.map((m) => (
                <tr key={m.id} className="hover:bg-gray-50">
                  <td className="px-6 py-4 text-sm font-mono font-medium">{m.vehicle_registration || "-"}</td>
                  <td className="px-6 py-4 text-sm">
                    <span className="capitalize">{m.maintenance_type.replace("_", " ")}</span>
                    {m.description ? <p className="text-xs text-gray-500">{m.description}</p> : null}
                  </td>
                  <td className="px-6 py-4 text-sm text-right">{formatCurrency(m.cost)}</td>
                  <td className="px-6 py-4 text-sm text-gray-500">{formatDate(m.service_date)}</td>
                  <td className="px-6 py-4 text-sm text-gray-500">{m.next_due_date ? formatDate(m.next_due_date) : "-"}</td>
                  <td className="px-6 py-4 text-sm">{m.vendor || "-"}</td>
                  <td className="px-6 py-4">
                    <Badge variant={statusBadge(m.status)}>{m.status.replace("_", " ")}</Badge>
                  </td>
                  <td className="px-6 py-4 text-sm text-gray-500">{m.recorded_by_name || "-"}</td>
                  <td className="px-6 py-4 text-right">
                    {can("update_maintenance") && (
                      <div className="flex justify-end">
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => {
                            setEditId(m.id)
                            setForm({
                              vehicle_id: String(m.vehicle_id),
                              maintenance_type: m.maintenance_type,
                              description: m.description || "",
                              cost: String(m.cost),
                              service_date: m.service_date,
                              status: m.status,
                              next_due_date: m.next_due_date || "",
                              vendor: m.vendor || "",
                              notes: m.notes || "",
                            })
                            setShowModal(true)
                          }}
                        >
                          <Pencil className="w-4 h-4" />
                        </Button>
                      </div>
                    )}
                  </td>
                </tr>
              ))}
              {records?.length === 0 && (
                <tr>
                  <td colSpan={9} className="px-6 py-10 text-center text-gray-400">
                    No maintenance records{statusFilter || vehicleFilter ? " match these filters" : " yet"}.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </CardContent>
      </Card>

      <Modal open={showModal} onClose={closeModal} title={editId ? "Edit Maintenance Record" : "Book Maintenance"} size="lg">
        <form
          onSubmit={(e) => {
            e.preventDefault()
            const payload = {
              vehicle_id: Number(form.vehicle_id),
              maintenance_type: form.maintenance_type,
              description: form.description || null,
              cost: Number(form.cost || 0),
              service_date: form.service_date,
              status: form.status,
              next_due_date: form.next_due_date || null,
              vendor: form.vendor || null,
              notes: form.notes || null,
            }
            saveRecord.mutate({ id: editId, d: payload })
          }}
          className="space-y-4"
        >
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <Select
              label="Vehicle"
              options={vehicles?.map((v) => ({ value: v.id, label: v.registration_no })) || []}
              value={form.vehicle_id}
              onChange={(e) => setForm((p) => ({ ...p, vehicle_id: e.target.value }))}
              required
            />
            <Select label="Work Type" options={TYPE_OPTIONS} value={form.maintenance_type} onChange={(e) => setForm((p) => ({ ...p, maintenance_type: e.target.value }))} />
            <Input label="Cost" type="number" value={form.cost} onChange={(e) => setForm((p) => ({ ...p, cost: e.target.value }))} />
            <Input label="Service Date" type="date" value={form.service_date} onChange={(e) => setForm((p) => ({ ...p, service_date: e.target.value }))} required />
            <Select label="Status" options={STATUS_OPTIONS} value={form.status} onChange={(e) => setForm((p) => ({ ...p, status: e.target.value }))} />
            <Input label="Next Due Date" type="date" value={form.next_due_date} onChange={(e) => setForm((p) => ({ ...p, next_due_date: e.target.value }))} />
            <Input label="Vendor / Workshop" value={form.vendor} onChange={(e) => setForm((p) => ({ ...p, vendor: e.target.value }))} />
            <Input label="Description" value={form.description} onChange={(e) => setForm((p) => ({ ...p, description: e.target.value }))} />
          </div>
          <Input label="Notes" value={form.notes} onChange={(e) => setForm((p) => ({ ...p, notes: e.target.value }))} />
          <div className="flex justify-end gap-3 pt-2">
            <Button variant="secondary" type="button" onClick={closeModal}>
              Cancel
            </Button>
            <Button type="submit" loading={saveRecord.isPending}>
              {editId ? "Update" : "Book"}
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  )
}

export default function MaintenancePage() {
  return (
    <PermissionGate codename="view_maintenance">
      <MaintenancePageInner />
    </PermissionGate>
  )
}
