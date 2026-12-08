"use client"

import { useState } from "react"
import Link from "next/link"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { registrarApi, studentsApi, classesApi, sectionsApi } from "@/lib/api"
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
import type { SchoolClass, Section, Student, StudentTransferRow } from "@/lib/types"
import { ArrowRightLeft, CheckCircle2, Plus, Search, XCircle } from "lucide-react"

const STATUS_VARIANT: Record<string, "success" | "warning" | "danger" | "info" | "neutral"> = {
  submitted: "warning",
  approved: "success",
  rejected: "danger",
}

const TYPES = [
  { value: "school", label: "To another school (transfer out)" },
  { value: "class", label: "To another class" },
  { value: "section", label: "To another section" },
]

/**
 * Student transfers: the registrar raises a request (with its destination
 * and reason) and the Principal decides it. Approving a section/class move
 * also re-checks the seat, and every decision is stamped with who and when.
 *
 * Section moves raised here land in the same log the allocation board
 * writes to, so the whole movement history of a student is in one place.
 */
function TransfersPageInner() {
  const queryClient = useQueryClient()
  const { can } = usePermission()

  const [statusFilter, setStatusFilter] = useState("")
  const [showCreate, setShowCreate] = useState(false)
  const [search, setSearch] = useState("")
  const [picked, setPicked] = useState<Student | null>(null)
  const [form, setForm] = useState({
    transfer_type: "school",
    to_class_id: "",
    to_section_id: "",
    to_school_name: "",
    effective_date: new Date().toISOString().slice(0, 10),
    reason: "",
  })
  const [decideFor, setDecideFor] = useState<{ transfer: StudentTransferRow; action: "approve" | "reject" } | null>(null)
  const [note, setNote] = useState("")

  const { data: transfers, isLoading } = useQuery({
    queryKey: ["registrar-transfers", statusFilter],
    queryFn: () =>
      registrarApi.transfers.list({ status: statusFilter || undefined }).then((r) => r.data as StudentTransferRow[]),
  })

  const { data: candidates } = useQuery({
    queryKey: ["students-for-transfer", search],
    queryFn: () => studentsApi.list({ q: search, limit: 40 }).then((r) => r.data as Student[]),
    enabled: showCreate && search.trim().length >= 3,
  })

  const { data: classes } = useQuery({
    queryKey: ["classes"],
    queryFn: () => classesApi.list().then((r) => r.data as SchoolClass[]),
  })

  // A class move narrows to that class's sections; a section move offers
  // every section in the school (the student keeps their class).
  const sectionsNarrowed = form.transfer_type === "class" && !!form.to_class_id
  const { data: sections } = useQuery({
    queryKey: ["sections", form.transfer_type, form.to_class_id],
    queryFn: () =>
      sectionsApi.list(sectionsNarrowed ? Number(form.to_class_id) : undefined).then((r) => r.data as Section[]),
    enabled: showCreate && form.transfer_type !== "school" && (form.transfer_type === "section" || sectionsNarrowed),
  })

  const refresh = () => {
    queryClient.invalidateQueries({ queryKey: ["registrar-transfers"] })
    queryClient.invalidateQueries({ queryKey: ["registrar-dashboard"] })
    queryClient.invalidateQueries({ queryKey: ["students"] })
  }

  const createMutation = useMutation({
    mutationFn: () =>
      registrarApi.transfers.create({
        student_id: picked!.id,
        transfer_type: form.transfer_type,
        to_class_id: form.transfer_type === "class" && form.to_class_id ? Number(form.to_class_id) : null,
        to_section_id: form.transfer_type !== "school" && form.to_section_id ? Number(form.to_section_id) : null,
        to_school_name: form.transfer_type === "school" ? form.to_school_name || null : null,
        effective_date: form.effective_date || null,
        reason: form.reason || null,
      }),
    onSuccess: () => {
      refresh()
      setShowCreate(false)
      setPicked(null)
      setSearch("")
      setNote("")
      toast.success("Transfer request submitted - it waits for the Principal's decision")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Could not raise the transfer")),
  })

  const decideMutation = useMutation({
    mutationFn: ({ id, action, note: n }: { id: number; action: "approve" | "reject"; note?: string }) =>
      registrarApi.transfers.decide(id, action, n),
    onSuccess: (_res, vars) => {
      refresh()
      setDecideFor(null)
      setNote("")
      toast.success(vars.action === "approve" ? "Transfer approved" : "Transfer rejected")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Could not decide that transfer")),
  })

  const canSubmit = can("create_studenttransfer")
  const canDecide = can("approve_studenttransfer")

  if (isLoading) return <Spinner />

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">Student Transfers</h1>
          <p className="text-sm text-gray-500 mt-1">
            {(transfers ?? []).filter((t) => t.status === "submitted").length} awaiting a decision
          </p>
        </div>
        {canSubmit && (
          <Button
            onClick={() => {
              setPicked(null)
              setSearch("")
              setShowCreate(true)
            }}
          >
            <Plus className="w-4 h-4 mr-2" /> New transfer request
          </Button>
        )}
      </div>

      <Select
        aria-label="Filter by status"
        className="w-52"
        options={[
          { value: "", label: "All statuses" },
          { value: "submitted", label: "Awaiting approval" },
          { value: "approved", label: "Approved" },
          { value: "rejected", label: "Rejected" },
        ]}
        value={statusFilter}
        onChange={(e) => setStatusFilter(e.target.value)}
      />

      <Card>
        <CardContent className="p-0">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[900px]">
              <thead className="bg-gray-50 border-b">
                <tr>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Student</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Type</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">From</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">To</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Effective</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Status</th>
                  <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {(transfers ?? []).map((row) => (
                  <tr key={row.id} className="hover:bg-gray-50">
                    <td className="px-6 py-3">
                      <Link href={`/students/${row.student_id}`} className="text-sm font-medium hover:text-blue-600">
                        {row.student_name ?? `Student #${row.student_id}`}
                      </Link>
                      <p className="text-xs text-gray-500">{row.student_number}</p>
                    </td>
                    <td className="px-6 py-3 text-sm text-gray-600">
                      {row.transfer_type === "school"
                        ? "School transfer"
                        : row.transfer_type === "class"
                          ? "Class change"
                          : "Section change"}
                    </td>
                    <td className="px-6 py-3 text-sm text-gray-600">
                      {row.from_class_name ?? "-"}
                      {row.from_section_name ? ` - ${row.from_section_name}` : ""}
                    </td>
                    <td className="px-6 py-3 text-sm text-gray-600">
                      {row.to_school_name || (
                        <>
                          {row.to_class_name ?? "-"}
                          {row.to_section_name ? ` - ${row.to_section_name}` : ""}
                        </>
                      )}
                    </td>
                    <td className="px-6 py-3 text-sm text-gray-600">
                      {formatDate(row.effective_date) || "-"}
                      {row.reason && <p className="text-xs text-gray-400 max-w-[200px] truncate">{row.reason}</p>}
                    </td>
                    <td className="px-6 py-3">
                      <Badge variant={STATUS_VARIANT[row.status] ?? "neutral"}>{row.status}</Badge>
                      {row.decision_note && (
                        <p className="text-xs text-gray-400 max-w-[160px] truncate mt-0.5">{row.decision_note}</p>
                      )}
                    </td>
                    <td className="px-6 py-3 text-right">
                      {row.status === "submitted" && canDecide && (
                        <div className="flex items-center justify-end gap-2">
                          <Button
                            variant="ghost"
                            size="sm"
                            onClick={() => {
                              setDecideFor({ transfer: row, action: "approve" })
                              setNote("")
                            }}
                          >
                            <CheckCircle2 className="w-3.5 h-3.5 mr-1" /> Approve
                          </Button>
                          <Button
                            variant="ghost"
                            size="sm"
                            className="text-red-600"
                            onClick={() => {
                              setDecideFor({ transfer: row, action: "reject" })
                              setNote("")
                            }}
                          >
                            <XCircle className="w-3.5 h-3.5 mr-1" /> Reject
                          </Button>
                        </div>
                      )}
                      {row.status === "submitted" && !canDecide && (
                        <span className="text-xs text-gray-400">awaiting Principal approval</span>
                      )}
                    </td>
                  </tr>
                ))}
                {!(transfers ?? []).length && (
                  <tr>
                    <td colSpan={7} className="px-6 py-12 text-center text-sm text-gray-400">
                      No transfers{statusFilter ? ` with status ${statusFilter}` : " yet"}
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </CardContent>
      </Card>

      {/* ------------------------------------------------- new request */}
      <Modal open={showCreate} onClose={() => setShowCreate(false)} title="New transfer request" size="lg">
        <div className="space-y-4">
          {!picked ? (
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">Student</label>
              <div className="relative">
                <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
                <input
                  className="pl-10 pr-4 py-2 w-full border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                  placeholder="Search by name or admission number..."
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  aria-label="Search students"
                />
              </div>
              <div className="mt-2 max-h-56 overflow-y-auto space-y-1">
                {search.trim().length >= 3 &&
                  (candidates ?? []).map((s) => (
                    <button
                      key={s.id}
                      type="button"
                      onClick={() => setPicked(s)}
                      className="w-full flex items-center justify-between gap-2 rounded-lg border border-gray-200 px-3 py-2 text-left text-sm hover:bg-gray-50"
                    >
                      <span>
                        <span className="font-medium">
                          {s.first_name} {s.last_name}
                        </span>
                        <span className="text-gray-500"> · {s.admission_number ?? s.student_id}</span>
                      </span>
                      <span className="text-xs text-gray-400">{s.enrollment_status}</span>
                    </button>
                  ))}
                {search.trim().length >= 3 && !(candidates ?? []).length && (
                  <p className="text-sm text-gray-400 py-2 text-center">No student matches</p>
                )}
              </div>
            </div>
          ) : (
            <>
              <div className="rounded-lg bg-gray-50 px-3 py-2 text-sm">
                <span className="font-medium">
                  {picked.first_name} {picked.last_name}
                </span>
                <span className="text-gray-500"> · {picked.admission_number ?? picked.student_id}</span>
              </div>

              <Select
                label="Transfer type"
                options={TYPES}
                value={form.transfer_type}
                onChange={(e) => setForm({ ...form, transfer_type: e.target.value, to_section_id: "" })}
              />

              {form.transfer_type === "school" && (
                <Input
                  label="Destination school *"
                  required
                  value={form.to_school_name}
                  onChange={(e) => setForm({ ...form, to_school_name: e.target.value })}
                  placeholder="Bright Future High School"
                />
              )}

              {form.transfer_type === "class" && (
                <Select
                  label="Destination class *"
                  options={(classes ?? []).map((c) => ({ value: c.id, label: c.name }))}
                  placeholder="Pick a class"
                  value={form.to_class_id}
                  onChange={(e) => setForm({ ...form, to_class_id: e.target.value, to_section_id: "" })}
                />
              )}

              {form.transfer_type !== "school" && (
                <Select
                  label="Destination section *"
                  options={(sections ?? []).map((s) => ({
                    value: s.id,
                    label: sectionsNarrowed
                      ? `Section ${s.name}`
                      : `${(classes ?? []).find((c) => c.id === s.class_id)?.name ?? "Section"} - ${s.name}`,
                  }))}
                  placeholder={
                    form.transfer_type === "class" && !form.to_class_id ? "Pick a class first" : "Pick a section"
                  }
                  disabled={form.transfer_type === "class" && !form.to_class_id}
                  value={form.to_section_id}
                  onChange={(e) => setForm({ ...form, to_section_id: e.target.value })}
                />
              )}

              <Input
                label="Effective date"
                type="date"
                value={form.effective_date}
                onChange={(e) => setForm({ ...form, effective_date: e.target.value })}
              />

              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">Reason</label>
                <textarea
                  className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                  rows={2}
                  value={form.reason}
                  onChange={(e) => setForm({ ...form, reason: e.target.value })}
                />
              </div>

              <p className="text-xs text-gray-500">
                Seat availability for the destination section is checked again when the Principal approves.
              </p>

              <div className="flex justify-end gap-2">
                <Button variant="secondary" onClick={() => setShowCreate(false)}>
                  Cancel
                </Button>
                <Button
                  loading={createMutation.isPending}
                  disabled={
                    (form.transfer_type === "school" && !form.to_school_name.trim()) ||
                    (form.transfer_type === "class" && (!form.to_class_id || !form.to_section_id)) ||
                    (form.transfer_type === "section" && !form.to_section_id)
                  }
                  onClick={() => createMutation.mutate()}
                >
                  <ArrowRightLeft className="w-4 h-4 mr-2" /> Submit request
                </Button>
              </div>
            </>
          )}
        </div>
      </Modal>

      {/* --------------------------------------------- principal decision */}
      <Modal
        open={decideFor !== null}
        onClose={() => setDecideFor(null)}
        title={decideFor?.action === "approve" ? "Approve transfer" : "Reject transfer"}
      >
        <div className="space-y-4">
          <p className="text-sm text-gray-600">
            {decideFor?.transfer.student_name} ·{" "}
            {decideFor?.transfer.to_school_name ||
              `${decideFor?.transfer.to_class_name ?? ""} ${decideFor?.transfer.to_section_name ?? ""}`.trim()}
          </p>
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">
              {decideFor?.action === "approve" ? "Decision note (optional)" : "Rejection reason"}
            </label>
            <textarea
              className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
              rows={3}
              value={note}
              onChange={(e) => setNote(e.target.value)}
            />
          </div>
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={() => setDecideFor(null)}>
              Cancel
            </Button>
            <Button
              variant={decideFor?.action === "reject" ? "danger" : "primary"}
              loading={decideMutation.isPending}
              onClick={() =>
                decideFor &&
                decideMutation.mutate({
                  id: decideFor.transfer.id,
                  action: decideFor.action,
                  note: note || undefined,
                })
              }
            >
              {decideFor?.action === "approve" ? "Approve" : "Reject"}
            </Button>
          </div>
        </div>
      </Modal>
    </div>
  )
}

export default function TransfersPage() {
  return (
    <PermissionGate codename="view_studenttransfer">
      <TransfersPageInner />
    </PermissionGate>
  )
}
