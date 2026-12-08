"use client"

import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { transportApi, studentsApi } from "@/lib/api"
import { usePermission } from "@/lib/auth"
import { Card, CardContent } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import Select from "@/components/ui/select"
import { Modal } from "@/components/ui/modal"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { formatCurrency, formatDate, apiErrorMessage } from "@/lib/utils"
import type { Student, TransportAssignment, TransportRoute, TransportVehicle } from "@/lib/types"
import type { LucideIcon } from "lucide-react"
import { Plus, Pencil, Trash2, Bus, MapPin, Truck, Users, SquareSlash } from "lucide-react"
import { toast } from "sonner"
import { PermissionGate } from "@/components/permission-gate"
import { SearchableSelect } from "@/components/ui/searchable-select"

type Tab = "routes" | "vehicles" | "assignments"
const TODAY = new Date().toISOString().slice(0, 10)

function TransportPageInner() {
  const queryClient = useQueryClient()
  const { can } = usePermission()
  const [tab, setTab] = useState<Tab>("routes")

  const [showRouteModal, setShowRouteModal] = useState(false)
  const [editRouteId, setEditRouteId] = useState<number | null>(null)
  const [routeForm, setRouteForm] = useState({ name: "", description: "", monthly_fee: "" })

  const [stopsRoute, setStopsRoute] = useState<TransportRoute | null>(null)
  const [stopForm, setStopForm] = useState({ name: "", monthly_fee: "" })
  const [editStopId, setEditStopId] = useState<number | null>(null)

  const [showVehicleModal, setShowVehicleModal] = useState(false)
  const [editVehicleId, setEditVehicleId] = useState<number | null>(null)
  const [vehicleForm, setVehicleForm] = useState({ registration_no: "", model: "", capacity: "", driver_name: "", driver_phone: "" })

  const [showAssignModal, setShowAssignModal] = useState(false)
  const [editAssignmentId, setEditAssignmentId] = useState<number | null>(null)
  const [assignForm, setAssignForm] = useState({ student_id: "", route_id: "", stop_id: "", vehicle_id: "", fee_mode: "route", custom_fee: "", start_date: TODAY, end_date: "", is_active: true })
  const [routeFilter, setRouteFilter] = useState("")
  const [activeOnly, setActiveOnly] = useState(true)

  const { data: routes, isLoading: routesLoading } = useQuery({ queryKey: ["transport-routes"], queryFn: () => transportApi.routes.list().then(r => r.data as TransportRoute[]) })
  const { data: vehicles } = useQuery({ queryKey: ["transport-vehicles"], queryFn: () => transportApi.vehicles.list().then(r => r.data as TransportVehicle[]) })
  const { data: assignments, isLoading: assignmentsLoading } = useQuery({
    queryKey: ["transport-assignments", routeFilter, activeOnly],
    queryFn: () => transportApi.assignments.list({ route_id: routeFilter ? Number(routeFilter) : undefined, active_only: activeOnly }).then(r => r.data as TransportAssignment[]),
  })
  const { data: students } = useQuery({ queryKey: ["students-all"], queryFn: () => studentsApi.list({ limit: 500 }).then(r => r.data as Student[]) })

  const invalidate = () => {
    ["transport-routes", "transport-vehicles", "transport-assignments", "fee-assignments", "fee-invoices"].forEach(k => queryClient.invalidateQueries({ queryKey: [k] }))
  }
  const err = (e: unknown) => toast.error(apiErrorMessage(e, "Failed"))

  const createRoute = useMutation({ mutationFn: (d: unknown) => transportApi.routes.create(d), onSuccess: () => { invalidate(); setShowRouteModal(false); setRouteForm({ name: "", description: "", monthly_fee: "" }); toast.success("Route created") }, onError: err })
  const updateRoute = useMutation({ mutationFn: ({ id, d }: { id: number; d: unknown }) => transportApi.routes.update(id, d), onSuccess: () => { invalidate(); setShowRouteModal(false); setEditRouteId(null); toast.success("Route updated") }, onError: err })
  const deleteRoute = useMutation({ mutationFn: (id: number) => transportApi.routes.delete(id), onSuccess: () => { invalidate(); toast.success("Route deleted") }, onError: err })

  const createStop = useMutation({ mutationFn: (d: unknown) => transportApi.stops.create(d), onSuccess: () => { invalidate(); setStopForm({ name: "", monthly_fee: "" }); toast.success("Stop added") }, onError: err })
  const updateStop = useMutation({ mutationFn: ({ id, d }: { id: number; d: unknown }) => transportApi.stops.update(id, d), onSuccess: () => { invalidate(); setStopForm({ name: "", monthly_fee: "" }); setEditStopId(null); toast.success("Stop updated") }, onError: err })
  const deleteStop = useMutation({ mutationFn: (id: number) => transportApi.stops.delete(id), onSuccess: () => { invalidate(); toast.success("Stop deleted") }, onError: err })

  const createVehicle = useMutation({ mutationFn: (d: unknown) => transportApi.vehicles.create(d), onSuccess: () => { invalidate(); setShowVehicleModal(false); setVehicleForm({ registration_no: "", model: "", capacity: "", driver_name: "", driver_phone: "" }); toast.success("Vehicle added") }, onError: err })
  const updateVehicle = useMutation({ mutationFn: ({ id, d }: { id: number; d: unknown }) => transportApi.vehicles.update(id, d), onSuccess: () => { invalidate(); setShowVehicleModal(false); setEditVehicleId(null); toast.success("Vehicle updated") }, onError: err })
  const deleteVehicle = useMutation({ mutationFn: (id: number) => transportApi.vehicles.delete(id), onSuccess: () => { invalidate(); toast.success("Vehicle deleted") }, onError: err })

  const createAssignment = useMutation({ mutationFn: (d: unknown) => transportApi.assignments.create(d), onSuccess: () => { invalidate(); setShowAssignModal(false); toast.success("Transport assigned — fee schedule updated") }, onError: err })
  const updateAssignment = useMutation({ mutationFn: ({ id, d }: { id: number; d: unknown }) => transportApi.assignments.update(id, d), onSuccess: () => { invalidate(); setShowAssignModal(false); setEditAssignmentId(null); toast.success("Assignment updated — fee schedule synced") }, onError: err })
  const deleteAssignment = useMutation({ mutationFn: (id: number) => transportApi.assignments.delete(id), onSuccess: () => { invalidate(); toast.success("Assignment deleted") }, onError: err })

  if (routesLoading || assignmentsLoading) return <Spinner />

  const selectedRoute = routes?.find(r => r.id === Number(assignForm.route_id)) || null
  const stopOptions = selectedRoute?.stops || []
  const previewFee = assignForm.fee_mode === "custom"
    ? Number(assignForm.custom_fee || 0)
    : assignForm.stop_id
      ? stopOptions.find(s => s.id === Number(assignForm.stop_id))?.monthly_fee ?? selectedRoute?.monthly_fee ?? 0
      : selectedRoute?.monthly_fee ?? 0

  const tabs: { key: Tab; label: string; icon: LucideIcon }[] = [
    { key: "routes", label: "Routes & Stops", icon: MapPin },
    { key: "vehicles", label: "Vehicles & Drivers", icon: Truck },
    { key: "assignments", label: "Student Assignments", icon: Users },
  ]

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <h1 className="text-2xl font-bold flex items-center gap-2"><Bus className="w-6 h-6" /> School Transport</h1>
        {tab === "routes" && can("create_transport") && (
          <Button onClick={() => { setEditRouteId(null); setRouteForm({ name: "", description: "", monthly_fee: "" }); setShowRouteModal(true) }}><Plus className="w-4 h-4 mr-2" /> Add Route</Button>
        )}
        {tab === "vehicles" && can("create_transport") && (
          <Button onClick={() => { setEditVehicleId(null); setVehicleForm({ registration_no: "", model: "", capacity: "", driver_name: "", driver_phone: "" }); setShowVehicleModal(true) }}><Plus className="w-4 h-4 mr-2" /> Add Vehicle</Button>
        )}
        {tab === "assignments" && can("create_transport") && (
          <Button onClick={() => { setEditAssignmentId(null); setAssignForm({ student_id: "", route_id: "", stop_id: "", vehicle_id: "", fee_mode: "route", custom_fee: "", start_date: TODAY, end_date: "", is_active: true }); setShowAssignModal(true) }}><Plus className="w-4 h-4 mr-2" /> Assign Transport</Button>
        )}
      </div>

      <div className="flex gap-2 border-b pb-3 flex-wrap">
        {tabs.map((t) => (
          <button key={t.key} onClick={() => setTab(t.key)}
            className={`flex items-center gap-2 px-4 py-2 rounded-lg text-sm font-medium cursor-pointer ${tab === t.key ? "bg-blue-600 text-white" : "bg-white border border-gray-200 text-gray-600 hover:bg-gray-50"}`}>
            <t.icon className="w-4 h-4" /> {t.label}
          </button>
        ))}
      </div>

      {tab === "routes" && (
        <Card>
          <CardContent className="p-0 overflow-x-auto">
            <table className="w-full">
              <thead className="bg-gray-50 border-b">
                <tr>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Route</th>
                  <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Standard Fee</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Stops</th>
                  <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {routes?.map(r => (
                  <tr key={r.id} className="hover:bg-gray-50">
                    <td className="px-6 py-4 text-sm font-medium">{r.name}<p className="text-xs text-gray-500">{r.description || ""}</p></td>
                    <td className="px-6 py-4 text-sm text-right">{formatCurrency(r.monthly_fee)}</td>
                    <td className="px-6 py-4 text-sm">
                      <button className="text-blue-600 hover:underline cursor-pointer" onClick={() => { setStopsRoute(r); setStopForm({ name: "", monthly_fee: "" }); setEditStopId(null) }}>
                        {r.stops.length} stop{r.stops.length === 1 ? "" : "s"}
                      </button>
                    </td>
                    <td className="px-6 py-4 text-right">
                      <div className="flex justify-end gap-2">
                        {can("update_transport") && <Button variant="ghost" size="sm" onClick={() => { setEditRouteId(r.id); setRouteForm({ name: r.name, description: r.description || "", monthly_fee: String(r.monthly_fee) }); setShowRouteModal(true) }}><Pencil className="w-4 h-4" /></Button>}
                        {can("delete_transport") && <Button variant="ghost" size="sm" onClick={() => { if (confirm("Delete this route?")) deleteRoute.mutate(r.id) }}><Trash2 className="w-4 h-4 text-red-500" /></Button>}
                      </div>
                    </td>
                  </tr>
                ))}
                {routes?.length === 0 && <tr><td colSpan={4} className="px-6 py-10 text-center text-gray-400">No routes yet. Add a route with its standard monthly fee.</td></tr>}
              </tbody>
            </table>
          </CardContent>
        </Card>
      )}

      {tab === "vehicles" && (
        <Card>
          <CardContent className="p-0 overflow-x-auto">
            <table className="w-full">
              <thead className="bg-gray-50 border-b">
                <tr>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Registration #</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Model</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Capacity</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Driver</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Driver Phone</th>
                  <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {vehicles?.map(v => (
                  <tr key={v.id} className="hover:bg-gray-50">
                    <td className="px-6 py-4 text-sm font-mono font-medium">{v.registration_no}</td>
                    <td className="px-6 py-4 text-sm">{v.model || "-"}</td>
                    <td className="px-6 py-4 text-sm">{v.capacity ?? "-"}</td>
                    <td className="px-6 py-4 text-sm">{v.driver_name || "-"}</td>
                    <td className="px-6 py-4 text-sm font-mono">{v.driver_phone || "-"}</td>
                    <td className="px-6 py-4 text-right">
                      <div className="flex justify-end gap-2">
                        {can("update_transport") && <Button variant="ghost" size="sm" onClick={() => { setEditVehicleId(v.id); setVehicleForm({ registration_no: v.registration_no, model: v.model || "", capacity: v.capacity != null ? String(v.capacity) : "", driver_name: v.driver_name || "", driver_phone: v.driver_phone || "" }); setShowVehicleModal(true) }}><Pencil className="w-4 h-4" /></Button>}
                        {can("delete_transport") && <Button variant="ghost" size="sm" onClick={() => { if (confirm("Delete this vehicle?")) deleteVehicle.mutate(v.id) }}><Trash2 className="w-4 h-4 text-red-500" /></Button>}
                      </div>
                    </td>
                  </tr>
                ))}
                {vehicles?.length === 0 && <tr><td colSpan={6} className="px-6 py-10 text-center text-gray-400">No vehicles registered yet.</td></tr>}
              </tbody>
            </table>
          </CardContent>
        </Card>
      )}

      {tab === "assignments" && (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center gap-3">
            <Select options={[{ value: "", label: "All Routes" }, ...(routes?.map(r => ({ value: r.id, label: r.name })) || [])]} value={routeFilter} onChange={e => setRouteFilter(e.target.value)} className="w-48" />
            <label className="flex items-center gap-2 text-sm text-gray-600">
              <input type="checkbox" checked={activeOnly} onChange={e => setActiveOnly(e.target.checked)} /> Active only
            </label>
          </div>
          <Card>
            <CardContent className="p-0 overflow-x-auto">
              <table className="w-full">
                <thead className="bg-gray-50 border-b">
                  <tr>
                    <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Student</th>
                    <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Route / Stop</th>
                    <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Vehicle / Driver</th>
                    <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Monthly Fee</th>
                    <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Period</th>
                    <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Status</th>
                    <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {assignments?.map(a => (
                    <tr key={a.id} className="hover:bg-gray-50">
                      <td className="px-6 py-4 text-sm font-medium">{a.student_name}<p className="text-xs font-mono text-gray-500">{a.student_no}</p></td>
                      <td className="px-6 py-4 text-sm">{a.route_name}{a.stop_name ? ` / ${a.stop_name}` : ""}</td>
                      <td className="px-6 py-4 text-sm">{a.vehicle_registration || "-"}{a.driver_name ? <p className="text-xs text-gray-500">{a.driver_name} · {a.driver_phone || ""}</p> : null}</td>
                      <td className="px-6 py-4 text-sm text-right font-medium">{formatCurrency(a.monthly_fee)}
                        {a.fee_mode === "custom" && <Badge variant="warning">Custom</Badge>}
                      </td>
                      <td className="px-6 py-4 text-xs text-gray-500 font-mono">{formatDate(a.start_date)} → {a.end_date ? formatDate(a.end_date) : "…"}</td>
                      <td className="px-6 py-4">{a.is_active ? <Badge variant="success">Active</Badge> : <Badge variant="neutral">Ended</Badge>}</td>
                      <td className="px-6 py-4 text-right">
                        <div className="flex justify-end gap-2">
                          {can("update_transport") && a.is_active && (
                            <Button variant="outline" size="sm" onClick={() => updateAssignment.mutate({ id: a.id, d: { end_date: TODAY, is_active: false } })}>End</Button>
                          )}
                          {can("update_transport") && (
                            <Button variant="ghost" size="sm" onClick={() => { setEditAssignmentId(a.id); setAssignForm({ student_id: String(a.student_id), route_id: String(a.route_id), stop_id: a.stop_id ? String(a.stop_id) : "", vehicle_id: a.vehicle_id ? String(a.vehicle_id) : "", fee_mode: a.fee_mode, custom_fee: a.custom_fee != null ? String(a.custom_fee) : "", start_date: a.start_date, end_date: a.end_date || "", is_active: a.is_active }); setShowAssignModal(true) }}><Pencil className="w-4 h-4" /></Button>
                          )}
                          {can("delete_transport") && (
                            <Button variant="ghost" size="sm" onClick={() => { if (confirm("Delete this assignment?")) deleteAssignment.mutate(a.id) }}><Trash2 className="w-4 h-4 text-red-500" /></Button>
                          )}
                        </div>
                      </td>
                    </tr>
                  ))}
                  {assignments?.length === 0 && <tr><td colSpan={7} className="px-6 py-10 text-center text-gray-400">No transport assignments{activeOnly ? " (active)" : ""}.</td></tr>}
                </tbody>
              </table>
            </CardContent>
          </Card>
        </div>
      )}

      {/* Route modal */}
      <Modal open={showRouteModal} onClose={() => setShowRouteModal(false)} title={editRouteId ? "Edit Route" : "Add Route"}>
        <form onSubmit={e => { e.preventDefault(); const payload = { name: routeForm.name, description: routeForm.description || null, monthly_fee: Number(routeForm.monthly_fee || 0) }; if (editRouteId) updateRoute.mutate({ id: editRouteId, d: payload }); else createRoute.mutate(payload) }} className="space-y-4">
          <Input label="Route Name" placeholder="e.g. Main Bazar, Railway Road" value={routeForm.name} onChange={e => setRouteForm(p => ({ ...p, name: e.target.value }))} required />
          <Input label="Description" value={routeForm.description} onChange={e => setRouteForm(p => ({ ...p, description: e.target.value }))} />
          <Input label="Standard Monthly Fee" type="number" value={routeForm.monthly_fee} onChange={e => setRouteForm(p => ({ ...p, monthly_fee: e.target.value }))} required />
          <div className="flex justify-end gap-3 pt-2">
            <Button variant="secondary" type="button" onClick={() => setShowRouteModal(false)}>Cancel</Button>
            <Button type="submit">{editRouteId ? "Update" : "Create"}</Button>
          </div>
        </form>
      </Modal>

      {/* Stops modal */}
      <Modal open={!!stopsRoute} onClose={() => setStopsRoute(null)} title={`Stops — ${stopsRoute?.name || ""}`}>
        <div className="space-y-4">
          <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="border-b">
              <tr>
                <th className="text-left py-2 font-medium text-gray-500">Stop</th>
                <th className="text-right py-2 font-medium text-gray-500">Monthly Fee</th>
                <th className="text-right py-2 font-medium text-gray-500">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {stopsRoute?.stops.map(s => (
                <tr key={s.id}>
                  <td className="py-2">{s.name}</td>
                  <td className="py-2 text-right">{formatCurrency(s.monthly_fee)}</td>
                  <td className="py-2 text-right">
                    <div className="flex justify-end gap-1">
                      {can("update_transport") && <Button variant="ghost" size="sm" onClick={() => { setEditStopId(s.id); setStopForm({ name: s.name, monthly_fee: String(s.monthly_fee) }) }}><Pencil className="w-4 h-4" /></Button>}
                      {can("delete_transport") && <Button variant="ghost" size="sm" onClick={() => { if (confirm("Delete stop?")) deleteStop.mutate(s.id) }}><Trash2 className="w-4 h-4 text-red-500" /></Button>}
                    </div>
                  </td>
                </tr>
              ))}
              {stopsRoute?.stops.length === 0 && <tr><td colSpan={3} className="py-4 text-center text-gray-400">No stops — students can use the route&apos;s standard fee.</td></tr>}
            </tbody>
          </table>
          </div>
          {can("create_transport") && (
            <form onSubmit={e => { e.preventDefault(); if (!stopsRoute) return; const payload = { route_id: stopsRoute.id, name: stopForm.name, monthly_fee: Number(stopForm.monthly_fee || 0) }; if (editStopId) updateStop.mutate({ id: editStopId, d: { name: stopForm.name, monthly_fee: Number(stopForm.monthly_fee || 0) } }); else createStop.mutate(payload) }} className="flex gap-2 items-end">
              <Input label="Stop Name" value={stopForm.name} onChange={e => setStopForm(p => ({ ...p, name: e.target.value }))} required className="flex-1" />
              <Input label="Fee" type="number" value={stopForm.monthly_fee} onChange={e => setStopForm(p => ({ ...p, monthly_fee: e.target.value }))} className="w-28" />
              <Button type="submit" size="sm">{editStopId ? "Update" : "Add"}</Button>
            </form>
          )}
        </div>
      </Modal>

      {/* Vehicle modal */}
      <Modal open={showVehicleModal} onClose={() => setShowVehicleModal(false)} title={editVehicleId ? "Edit Vehicle" : "Add Vehicle"}>
        <form onSubmit={e => { e.preventDefault(); const payload = { registration_no: vehicleForm.registration_no, model: vehicleForm.model || null, capacity: vehicleForm.capacity ? Number(vehicleForm.capacity) : null, driver_name: vehicleForm.driver_name || null, driver_phone: vehicleForm.driver_phone || null }; if (editVehicleId) updateVehicle.mutate({ id: editVehicleId, d: payload }); else createVehicle.mutate(payload) }} className="space-y-4">
          <Input label="Registration Number" value={vehicleForm.registration_no} onChange={e => setVehicleForm(p => ({ ...p, registration_no: e.target.value }))} required />
          <Input label="Model" value={vehicleForm.model} onChange={e => setVehicleForm(p => ({ ...p, model: e.target.value }))} />
          <Input label="Capacity (seats)" type="number" value={vehicleForm.capacity} onChange={e => setVehicleForm(p => ({ ...p, capacity: e.target.value }))} />
          <Input label="Driver Name" value={vehicleForm.driver_name} onChange={e => setVehicleForm(p => ({ ...p, driver_name: e.target.value }))} />
          <Input label="Driver Phone" value={vehicleForm.driver_phone} onChange={e => setVehicleForm(p => ({ ...p, driver_phone: e.target.value }))} />
          <div className="flex justify-end gap-3 pt-2">
            <Button variant="secondary" type="button" onClick={() => setShowVehicleModal(false)}>Cancel</Button>
            <Button type="submit">{editVehicleId ? "Update" : "Create"}</Button>
          </div>
        </form>
      </Modal>

      {/* Assignment modal */}
      <Modal open={showAssignModal} onClose={() => setShowAssignModal(false)} title={editAssignmentId ? "Edit Transport Assignment" : "Assign Transport"} size="lg">
        <form onSubmit={e => {
          e.preventDefault()
          const payload: Record<string, unknown> = {
            route_id: Number(assignForm.route_id),
            stop_id: assignForm.stop_id ? Number(assignForm.stop_id) : null,
            vehicle_id: assignForm.vehicle_id ? Number(assignForm.vehicle_id) : null,
            fee_mode: assignForm.fee_mode,
            custom_fee: assignForm.fee_mode === "custom" ? Number(assignForm.custom_fee || 0) : null,
            start_date: assignForm.start_date,
            end_date: assignForm.end_date || null,
            is_active: assignForm.is_active,
          }
          if (editAssignmentId) updateAssignment.mutate({ id: editAssignmentId, d: payload })
          else createAssignment.mutate({ ...payload, student_id: Number(assignForm.student_id) })
        }} className="space-y-4">
          {!editAssignmentId && (
            <SearchableSelect
              label="Student"
              options={students?.map(s => ({ value: s.id, label: `${s.first_name} ${s.last_name} (${s.student_id})` })) || []}
              placeholder="Search by name or student ID..."
              emptyText={students?.length ? "No student matches that search" : "No students match the filters"}
              value={assignForm.student_id}
              onChange={v => setAssignForm(p => ({ ...p, student_id: v }))}
              required
            />
          )}
          <Select label="Route" options={routes?.map(r => ({ value: r.id, label: `${r.name} — ${formatCurrency(r.monthly_fee)}/month` })) || []} value={assignForm.route_id} onChange={e => setAssignForm(p => ({ ...p, route_id: e.target.value, stop_id: "" }))} required />
          <Select label="Stop (optional)" options={[{ value: "", label: "Route standard fee" }, ...stopOptions.map(s => ({ value: s.id, label: `${s.name} — ${formatCurrency(s.monthly_fee)}/month` }))]} value={assignForm.stop_id} onChange={e => setAssignForm(p => ({ ...p, stop_id: e.target.value }))} disabled={!assignForm.route_id} />
          <Select label="Vehicle (optional)" options={vehicles?.map(v => ({ value: v.id, label: `${v.registration_no}${v.driver_name ? ` — ${v.driver_name}` : ""}` })) || []} value={assignForm.vehicle_id} onChange={e => setAssignForm(p => ({ ...p, vehicle_id: e.target.value }))} />
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">Transport Fee Calculation</label>
            <div className="flex gap-4 text-sm flex-wrap">
              <label className="flex items-center gap-2"><input type="radio" checked={assignForm.fee_mode === "route"} onChange={() => setAssignForm(p => ({ ...p, fee_mode: "route" }))} /> Use route&apos;s standard fee</label>
              <label className="flex items-center gap-2"><input type="radio" checked={assignForm.fee_mode === "custom"} onChange={() => setAssignForm(p => ({ ...p, fee_mode: "custom" }))} /> Set a student-specific fee</label>
            </div>
          </div>
          {assignForm.fee_mode === "custom" && (
            <Input label="Custom Monthly Fee" type="number" value={assignForm.custom_fee} onChange={e => setAssignForm(p => ({ ...p, custom_fee: e.target.value }))} required />
          )}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <Input label="Effective From" type="date" value={assignForm.start_date} onChange={e => setAssignForm(p => ({ ...p, start_date: e.target.value }))} required />
            <Input label="End Date (blank = ongoing)" type="date" value={assignForm.end_date} onChange={e => setAssignForm(p => ({ ...p, end_date: e.target.value }))} />
          </div>
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={assignForm.is_active} onChange={e => setAssignForm(p => ({ ...p, is_active: e.target.checked }))} /> Active</label>
          <div className="rounded-lg bg-teal-50 border border-teal-200 px-4 py-3 text-sm text-teal-800 flex items-center gap-2">
            <SquareSlash className="w-4 h-4" />
            Monthly transport charge: <strong>{formatCurrency(previewFee)}</strong> — added to this student&apos;s fee challan
          </div>
          <div className="flex justify-end gap-3 pt-2">
            <Button variant="secondary" type="button" onClick={() => setShowAssignModal(false)}>Cancel</Button>
            <Button type="submit" loading={createAssignment.isPending || updateAssignment.isPending}>{editAssignmentId ? "Update" : "Assign"}</Button>
          </div>
        </form>
      </Modal>
    </div>
  )
}

export default function TransportPage() {
  return (
    <PermissionGate codename="view_transport">
      <TransportPageInner />
    </PermissionGate>
  )
}
