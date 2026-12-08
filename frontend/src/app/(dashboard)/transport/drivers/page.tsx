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
import { apiErrorMessage } from "@/lib/utils"
import type { TransportDriver, TransportVehicle } from "@/lib/types"
import { IdCard, Pencil, Plus, Trash2 } from "lucide-react"
import { toast } from "sonner"
import { PermissionGate } from "@/components/permission-gate"

const STATUS_OPTIONS = [
  { value: "active", label: "Active" },
  { value: "on_leave", label: "On leave" },
  { value: "inactive", label: "Inactive" },
]

const statusBadge = (status: string) =>
  status === "active" ? "success" : status === "on_leave" ? "warning" : "neutral"

function DriversPageInner() {
  const queryClient = useQueryClient()
  const { can } = usePermission()
  const [showModal, setShowModal] = useState(false)
  const [editId, setEditId] = useState<number | null>(null)
  const [form, setForm] = useState({
    name: "",
    phone: "",
    license_no: "",
    license_expiry: "",
    experience_years: "",
    status: "active",
    vehicle_id: "",
    notes: "",
  })

  const { data: drivers, isLoading } = useQuery({
    queryKey: ["transport-drivers"],
    queryFn: () => transportApi.drivers.list().then((r) => r.data as TransportDriver[]),
  })
  const { data: vehicles } = useQuery({
    queryKey: ["transport-vehicles"],
    queryFn: () => transportApi.vehicles.list().then((r) => r.data as TransportVehicle[]),
  })

  const invalidate = () => {
    ["transport-drivers", "transport-vehicles", "transport-dashboard"].forEach((k) =>
      queryClient.invalidateQueries({ queryKey: [k] })
    )
  }
  const err = (e: unknown) => toast.error(apiErrorMessage(e, "Failed"))

  const createDriver = useMutation({
    mutationFn: (d: unknown) => transportApi.drivers.create(d),
    onSuccess: () => {
      invalidate()
      closeModal()
      toast.success("Driver added")
    },
    onError: err,
  })
  const updateDriver = useMutation({
    mutationFn: ({ id, d }: { id: number; d: unknown }) => transportApi.drivers.update(id, d),
    onSuccess: () => {
      invalidate()
      closeModal()
      toast.success("Driver updated")
    },
    onError: err,
  })
  const deleteDriver = useMutation({
    mutationFn: (id: number) => transportApi.drivers.delete(id),
    onSuccess: () => {
      invalidate()
      toast.success("Driver deleted")
    },
    onError: err,
  })

  function closeModal() {
    setShowModal(false)
    setEditId(null)
    setForm({ name: "", phone: "", license_no: "", license_expiry: "", experience_years: "", status: "active", vehicle_id: "", notes: "" })
  }

  if (isLoading) return <Spinner />

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <h1 className="text-2xl font-bold flex items-center gap-2">
          <IdCard className="w-6 h-6" /> Drivers
        </h1>
        {can("create_transport") && (
          <Button
            onClick={() => {
              closeModal()
              setShowModal(true)
            }}
          >
            <Plus className="w-4 h-4 mr-2" /> Add Driver
          </Button>
        )}
      </div>

      <Card>
        <CardContent className="p-0 overflow-x-auto">
          <table className="w-full">
            <thead className="bg-gray-50 border-b">
              <tr>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Driver</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Phone</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">License</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Experience</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Vehicle</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Status</th>
                <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {drivers?.map((d) => (
                <tr key={d.id} className="hover:bg-gray-50">
                  <td className="px-6 py-4 text-sm font-medium">
                    {d.name}
                    {d.notes ? <p className="text-xs text-gray-500">{d.notes}</p> : null}
                  </td>
                  <td className="px-6 py-4 text-sm font-mono">{d.phone || "-"}</td>
                  <td className="px-6 py-4 text-sm font-mono">
                    {d.license_no || "-"}
                    {d.license_expiry ? <p className="text-xs text-gray-500">exp {d.license_expiry}</p> : null}
                  </td>
                  <td className="px-6 py-4 text-sm">{d.experience_years != null ? `${d.experience_years} yrs` : "-"}</td>
                  <td className="px-6 py-4 text-sm font-mono">{d.vehicle_registration || "-"}</td>
                  <td className="px-6 py-4">
                    <Badge variant={statusBadge(d.status)}>{d.status.replace("_", " ")}</Badge>
                  </td>
                  <td className="px-6 py-4 text-right">
                    <div className="flex justify-end gap-2">
                      {can("update_transport") && (
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => {
                            setEditId(d.id)
                            setForm({
                              name: d.name,
                              phone: d.phone || "",
                              license_no: d.license_no || "",
                              license_expiry: d.license_expiry || "",
                              experience_years: d.experience_years != null ? String(d.experience_years) : "",
                              status: d.status,
                              vehicle_id: d.vehicle_id ? String(d.vehicle_id) : "",
                              notes: d.notes || "",
                            })
                            setShowModal(true)
                          }}
                        >
                          <Pencil className="w-4 h-4" />
                        </Button>
                      )}
                      {can("delete_transport") && (
                        <Button variant="ghost" size="sm" onClick={() => { if (confirm("Delete this driver?")) deleteDriver.mutate(d.id) }}>
                          <Trash2 className="w-4 h-4 text-red-500" />
                        </Button>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
              {drivers?.length === 0 && (
                <tr>
                  <td colSpan={7} className="px-6 py-10 text-center text-gray-400">
                    No drivers yet. Add a driver and link them to a vehicle to keep the contact on the bus record.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </CardContent>
      </Card>

      <Modal open={showModal} onClose={closeModal} title={editId ? "Edit Driver" : "Add Driver"} size="lg">
        <form
          onSubmit={(e) => {
            e.preventDefault()
            const payload = {
              name: form.name,
              phone: form.phone || null,
              license_no: form.license_no || null,
              license_expiry: form.license_expiry || null,
              experience_years: form.experience_years ? Number(form.experience_years) : null,
              status: form.status,
              vehicle_id: form.vehicle_id ? Number(form.vehicle_id) : null,
              notes: form.notes || null,
            }
            if (editId) updateDriver.mutate({ id: editId, d: payload })
            else createDriver.mutate(payload)
          }}
          className="space-y-4"
        >
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <Input label="Full Name" placeholder="e.g. Dan Driver" value={form.name} onChange={(e) => setForm((p) => ({ ...p, name: e.target.value }))} required />
            <Input label="Phone" value={form.phone} onChange={(e) => setForm((p) => ({ ...p, phone: e.target.value }))} />
            <Input label="License No" value={form.license_no} onChange={(e) => setForm((p) => ({ ...p, license_no: e.target.value }))} />
            <Input label="License Expiry" type="date" value={form.license_expiry} onChange={(e) => setForm((p) => ({ ...p, license_expiry: e.target.value }))} />
            <Input label="Experience (years)" type="number" value={form.experience_years} onChange={(e) => setForm((p) => ({ ...p, experience_years: e.target.value }))} />
            <Select label="Status" options={STATUS_OPTIONS} value={form.status} onChange={(e) => setForm((p) => ({ ...p, status: e.target.value }))} />
          </div>
          <Select
            label="Assigned Vehicle (optional)"
            options={[{ value: "", label: "No vehicle yet" }, ...(vehicles?.map((v) => ({ value: v.id, label: `${v.registration_no}${v.driver_name ? ` — ${v.driver_name}` : ""}` })) || [])]}
            value={form.vehicle_id}
            onChange={(e) => setForm((p) => ({ ...p, vehicle_id: e.target.value }))}
          />
          <Input label="Notes" value={form.notes} onChange={(e) => setForm((p) => ({ ...p, notes: e.target.value }))} />
          <div className="rounded-lg bg-blue-50 border border-blue-200 px-4 py-3 text-sm text-blue-800">
            Linking a driver updates the vehicle&apos;s driver contact automatically.
          </div>
          <div className="flex justify-end gap-3 pt-2">
            <Button variant="secondary" type="button" onClick={closeModal}>
              Cancel
            </Button>
            <Button type="submit" loading={createDriver.isPending || updateDriver.isPending}>
              {editId ? "Update" : "Create"}
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  )
}

export default function DriversPage() {
  return (
    <PermissionGate codename="view_transport">
      <DriversPageInner />
    </PermissionGate>
  )
}
