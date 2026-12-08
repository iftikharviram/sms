"use client"

import { useState } from "react"
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query"
import { penaltiesApi, attendancePoliciesApi, studentsApi } from "@/lib/api"
import { usePermission } from "@/lib/auth"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import Select from "@/components/ui/select"
import { Modal } from "@/components/ui/modal"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { apiErrorMessage, formatDate } from "@/lib/utils"
import type { StudentPenalty, AttendancePolicy, Student } from "@/lib/types"
import { Gavel, Plus, ShieldCheck } from "lucide-react"
import { toast } from "sonner"
import { PermissionGate } from "@/components/permission-gate"
import { SearchableSelect } from "@/components/ui/searchable-select"

const PENALTY_TYPES = ["unauthorized_absence", "late", "other"]

function PenaltiesPageInner() {
  const queryClient = useQueryClient()
  const { can, isStaff } = usePermission()
  const [studentFilter, setStudentFilter] = useState("")
  const [createOpen, setCreateOpen] = useState(false)
  const [form, setForm] = useState({
    student_id: "",
    penalty_type: "unauthorized_absence",
    reason: "",
    amount: "",
  })

  const { data: penalties } = useQuery({
    queryKey: ["penalties", studentFilter],
    queryFn: () =>
      penaltiesApi.list(studentFilter ? { student_id: Number(studentFilter) } : undefined)
        .then((r) => r.data as StudentPenalty[]),
    enabled: isStaff,
  })

  const { data: students } = useQuery({
    queryKey: ["students-for-penalty"],
    queryFn: () => studentsApi.list({ limit: 500 }).then((r) => r.data as Student[]),
    enabled: isStaff,
  })

  const { data: settings } = useQuery({
    queryKey: ["penalty-settings"],
    queryFn: () => penaltiesApi.settings().then((r) => r.data),
    enabled: isStaff,
  })

  const { data: policies } = useQuery({
    queryKey: ["attendance-policies"],
    queryFn: () => attendancePoliciesApi.list().then((r) => r.data as AttendancePolicy[]),
    enabled: isStaff && can("view_attendancepolicy"),
  })

  const createMutation = useMutation({
    mutationFn: (data: unknown) => penaltiesApi.create(data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["penalties"] })
      toast.success("Penalty created")
      setCreateOpen(false)
      setForm({ student_id: "", penalty_type: "unauthorized_absence", reason: "", amount: "" })
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to create penalty")),
  })

  const updateMutation = useMutation({
    mutationFn: ({ id, data }: { id: number; data: unknown }) => penaltiesApi.update(id, data),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ["penalties"] }); toast.success("Penalty updated") },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to update")),
  })

  const deleteMutation = useMutation({
    mutationFn: (id: number) => penaltiesApi.delete(id),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ["penalties"] }); toast.success("Penalty deleted") },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to delete")),
  })

  const openCreate = () => {
    setForm({ student_id: "", penalty_type: "unauthorized_absence", reason: "", amount: String(defaultAmount("unauthorized_absence")) })
    setCreateOpen(true)
  }

  function defaultAmount(type: string) {
    return type === "late" ? settings?.policy?.late_fine ?? 0 : settings?.policy?.unauthorized_absence_fine ?? 0
  }

  const submitCreate = () => {
    if (!form.student_id) { toast.error("Select a student"); return }
    createMutation.mutate({
      student_id: Number(form.student_id),
      penalty_type: form.penalty_type,
      reason: form.reason || null,
      amount: Number(form.amount) || 0,
    })
  }

  const statusBadge: Record<string, string> = {
    unpaid: "bg-red-100 text-red-800",
    paid: "bg-green-100 text-green-800",
    waived: "bg-gray-100 text-gray-800",
  }

  if (!isStaff) {
    return (
      <Card><CardContent className="py-10 text-center text-gray-500">
        You do not have permission to view penalties.
      </CardContent></Card>
    )
  }

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between flex-wrap gap-3">
        <div>
          <h1 className="text-2xl font-bold"><Gavel className="w-6 h-6 inline mr-2" />Student Penalties</h1>
          <p className="text-sm text-gray-500 mt-1">
            Penalties are optional school policy — separate from attendance and fee invoices.
          </p>
        </div>
        <Button onClick={openCreate}><Plus className="w-4 h-4 mr-2" /> Add Penalty</Button>
      </div>

      {settings?.policy && (
        <Card>
          <CardContent className="flex flex-wrap items-center gap-4 py-3 text-sm text-gray-600">
            <ShieldCheck className="w-4 h-4 text-blue-600" />
            <span>Active policy:</span>
            <span className="font-medium">Unauthorized absence fine: Rs. {settings.policy.unauthorized_absence_fine}</span>
            <span className="font-medium">Late fine: Rs. {settings.policy.late_fine}</span>
          </CardContent>
        </Card>
      )}

      <Card>
        <CardHeader>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 className="font-semibold">Penalties</h2>
          <SearchableSelect
            options={[{ value: "", label: "All Students" }, ...(students?.map((s) => ({ value: s.id, label: `${s.first_name} ${s.last_name} (${s.student_id})` })) || [])]}
            placeholder="Filter by student..."
            emptyText="No student matches that search"
            value={studentFilter}
            onChange={setStudentFilter}
            className="w-full sm:w-72"
          />
          </div>
        </CardHeader>
        <CardContent className="p-0">
          {!penalties ? <div className="py-10"><Spinner /></div> : (
            <div className="overflow-x-auto">
            <table className="w-full text-sm min-w-[800px]">
              <thead>
                <tr className="text-left text-gray-500 border-b">
                  <th className="px-4 py-2 font-medium">Student</th>
                  <th className="px-4 py-2 font-medium">Type</th>
                  <th className="px-4 py-2 font-medium">Reason</th>
                  <th className="px-4 py-2 font-medium">Amount</th>
                  <th className="px-4 py-2 font-medium">Status</th>
                  <th className="px-4 py-2 font-medium">Date</th>
                  <th className="px-4 py-2 font-medium text-right">Actions</th>
                </tr>
              </thead>
              <tbody>
                {penalties.map((p) => (
                  <tr key={p.id} className="border-b last:border-0 hover:bg-gray-50">
                    <td className="px-4 py-3">
                      {p.student_name}
                      <span className="block text-xs text-gray-400">{p.class_name} - {p.section_name}</span>
                    </td>
                    <td className="px-4 py-3">
                      <Badge variant="neutral">{p.penalty_type.replace("_", " ")}</Badge>
                    </td>
                    <td className="px-4 py-3 text-gray-700 max-w-xs">{p.reason}</td>
                    <td className="px-4 py-3 font-medium">Rs. {p.amount}</td>
                    <td className="px-4 py-3"><Badge className={statusBadge[p.status] || ""}>{p.status}</Badge></td>
                    <td className="px-4 py-3 text-gray-500">{formatDate(p.created_at.slice(0, 10))}</td>
                    <td className="px-4 py-3">
                      <div className="flex justify-end gap-2">
                        {p.status === "unpaid" && (
                          <Button size="sm" variant="outline" onClick={() => updateMutation.mutate({ id: p.id, data: { status: "paid" } })}>
                            Mark Paid
                          </Button>
                        )}
                        {p.status === "unpaid" && (
                          <Button size="sm" variant="ghost" onClick={() => updateMutation.mutate({ id: p.id, data: { status: "waived" } })}>
                            Waive
                          </Button>
                        )}
                        <Button size="sm" variant="danger" onClick={() => deleteMutation.mutate(p.id)}>Delete</Button>
                      </div>
                    </td>
                  </tr>
                ))}
                {!penalties.length && <tr><td colSpan={7} className="text-center text-gray-400 py-6">No penalties</td></tr>}
              </tbody>
            </table>
            </div>
          )}
        </CardContent>
      </Card>

      {policies && policies.length > 0 && (
        <Card>
          <CardHeader><h2 className="font-semibold">Attendance Policies</h2></CardHeader>
          <CardContent className="p-0">
            <div className="overflow-x-auto">
            <table className="w-full text-sm min-w-[560px]">
              <thead>
                <tr className="text-left text-gray-500 border-b">
                  <th className="px-4 py-2 font-medium">Name</th>
                  <th className="px-4 py-2 font-medium">Absence Fine</th>
                  <th className="px-4 py-2 font-medium">Late Fine</th>
                  <th className="px-4 py-2 font-medium">Max Absences</th>
                  <th className="px-4 py-2 font-medium">Status</th>
                </tr>
              </thead>
              <tbody>
                {policies.map((pl) => (
                  <tr key={pl.id} className="border-b last:border-0">
                    <td className="px-4 py-3">{pl.name}</td>
                    <td className="px-4 py-3">Rs. {pl.unauthorized_absence_fine}</td>
                    <td className="px-4 py-3">Rs. {pl.late_fine}</td>
                    <td className="px-4 py-3">{pl.max_absences}</td>
                    <td className="px-4 py-3">{pl.is_active ? <Badge variant="success">Active</Badge> : <Badge variant="neutral">Inactive</Badge>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            </div>
          </CardContent>
        </Card>
      )}

      <Modal open={createOpen} onClose={() => setCreateOpen(false)} title="Add Penalty">
        <div className="space-y-4">
          <SearchableSelect
            label="Student"
            options={students?.map((s) => ({ value: s.id, label: `${s.first_name} ${s.last_name} (${s.student_id})` })) || []}
            placeholder="Search by name or student ID..."
            emptyText={students?.length ? "No student matches that search" : "No students match the filters"}
            value={form.student_id}
            onChange={(v) => setForm((p) => ({ ...p, student_id: v }))}
          />
          <Select
            label="Type"
            options={PENALTY_TYPES.map((t) => ({ value: t, label: t.replace("_", " ") }))}
            value={form.penalty_type}
            onChange={(e) => setForm((p) => ({ ...p, penalty_type: e.target.value, amount: String(defaultAmount(e.target.value)) }))}
          />
          <Input
            label="Amount (Rs.)"
            type="number"
            value={form.amount}
            onChange={(e) => setForm((p) => ({ ...p, amount: e.target.value }))}
          />
          <Input
            label="Reason"
            value={form.reason}
            onChange={(e) => setForm((p) => ({ ...p, reason: e.target.value }))}
            placeholder="e.g. Unauthorized absence on 2026-03-15, leave rejected"
          />
          <div className="flex justify-end gap-2">
            <Button variant="outline" onClick={() => setCreateOpen(false)}>Cancel</Button>
            <Button onClick={submitCreate} loading={createMutation.isPending}><Plus className="w-4 h-4 mr-2" /> Create</Button>
          </div>
        </div>
      </Modal>
    </div>
  )
}

export default function PenaltiesPage() {
  return (
    <PermissionGate codename="view_penalty">
      <PenaltiesPageInner />
    </PermissionGate>
  )
}
