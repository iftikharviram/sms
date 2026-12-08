"use client"

import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { libraryApi } from "@/lib/api"
import { usePermission } from "@/lib/auth"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import Select from "@/components/ui/select"
import { Modal } from "@/components/ui/modal"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { apiErrorMessage, formatCurrency, formatDate } from "@/lib/utils"
import type { BookFine, BookIssue } from "@/lib/types"
import { Banknote, CheckCircle2, Pencil, Plus, XCircle } from "lucide-react"
import { toast } from "sonner"
import { PermissionGate } from "@/components/permission-gate"

const STATUS_FILTER_OPTIONS = [
  { value: "", label: "All fines" },
  { value: "pending", label: "Pending" },
  { value: "paid", label: "Paid" },
  { value: "waived", label: "Waived" },
]

const STATUS_OPTIONS = [
  { value: "pending", label: "Pending" },
  { value: "paid", label: "Paid" },
  { value: "waived", label: "Waived" },
]

const statusBadge = (status: string) =>
  status === "paid" ? "success" : status === "waived" ? "neutral" : "warning"

function FinesPageInner() {
  const queryClient = useQueryClient()
  const { can } = usePermission()

  const [statusFilter, setStatusFilter] = useState("")
  const [showForm, setShowForm] = useState(false)
  const [editId, setEditId] = useState<number | null>(null)
  const [form, setForm] = useState({ issue_id: "", amount: "", reason: "", status: "pending" })

  const { data: fines, isLoading } = useQuery({
    queryKey: ["library-fines", { statusFilter }],
    queryFn: () =>
      libraryApi.fines.list(statusFilter ? { status: statusFilter } : undefined).then((r) => r.data as BookFine[]),
  })
  // Every loan may carry a fine - a damage found at return, a loss later.
  const { data: issues } = useQuery({
    queryKey: ["library-issues", "all"],
    queryFn: () => libraryApi.issues.list().then((r) => r.data as BookIssue[]),
  })
  const { data: pendingFines } = useQuery({
    queryKey: ["library-fines", { statusFilter: "pending" }],
    queryFn: () => libraryApi.fines.list({ status: "pending" }).then((r) => r.data as BookFine[]),
  })
  const pendingTotal = (pendingFines || []).reduce((sum, f) => sum + f.amount, 0)

  const invalidate = () => {
    ["library-fines", "library-dashboard"].forEach((k) => queryClient.invalidateQueries({ queryKey: [k] }))
  }
  const err = (e: unknown) => toast.error(apiErrorMessage(e, "Failed"))

  const createFine = useMutation({
    mutationFn: (d: unknown) => libraryApi.fines.create(d),
    onSuccess: () => {
      invalidate()
      closeModal()
      toast.success("Fine recorded")
    },
    onError: err,
  })
  const updateFine = useMutation({
    mutationFn: ({ id, d }: { id: number; d: unknown }) => libraryApi.fines.update(id, d),
    onSuccess: () => {
      invalidate()
      closeModal()
      toast.success("Fine updated")
    },
    onError: err,
  })

  function closeModal() {
    setShowForm(false)
    setEditId(null)
    setForm({ issue_id: "", amount: "", reason: "", status: "pending" })
  }

  if (isLoading) return <Spinner />

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <h1 className="text-2xl font-bold flex items-center gap-2">
          <Banknote className="w-6 h-6 text-amber-600" /> Fines
        </h1>
        {can("create_bookfine") && (
          <Button
            onClick={() => {
              closeModal()
              setShowForm(true)
            }}
          >
            <Plus className="w-4 h-4 mr-2" /> Record a Fine
          </Button>
        )}
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
        <Card>
          <CardContent className="flex items-center gap-4 py-5">
            <div className="bg-amber-500 p-3 rounded-lg">
              <Banknote className="w-5 h-5 text-white" />
            </div>
            <div>
              <p className="text-2xl font-bold">{formatCurrency(pendingTotal)}</p>
              <p className="text-sm text-gray-500">Pending - waiting to be collected or waived</p>
            </div>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="flex items-center gap-4 py-5">
            <div className="bg-blue-500 p-3 rounded-lg">
              <CheckCircle2 className="w-5 h-5 text-white" />
            </div>
            <div>
              <p className="text-2xl font-bold">{fines?.length || 0}</p>
              <p className="text-sm text-gray-500">Fines in this view - settled fines are kept, never deleted</p>
            </div>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <div className="flex flex-wrap items-center gap-3 justify-between">
            <div className="flex items-center gap-2">
              <Banknote className="w-5 h-5 text-amber-600" />
              <h2 className="font-semibold">The Fine Book</h2>
            </div>
            <select
              className="text-sm border border-gray-300 rounded-lg px-3 py-2 focus:outline-none focus:ring-2 focus:ring-blue-200"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
            >
              {STATUS_FILTER_OPTIONS.map((o) => (
                <option key={o.value} value={o.value}>
                  {o.label}
                </option>
              ))}
            </select>
          </div>
        </CardHeader>
        <CardContent className="p-0 overflow-x-auto">
          <table className="w-full">
            <thead className="bg-gray-50 border-b">
              <tr>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Book</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Borrower</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Amount</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Reason</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Status</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Recorded By</th>
                <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {fines?.map((f) => (
                <tr key={f.id} className="hover:bg-gray-50">
                  <td className="px-6 py-4 text-sm font-medium">{f.book_title || "-"}</td>
                  <td className="px-6 py-4 text-sm">{f.borrower_name || "-"}</td>
                  <td className="px-6 py-4 text-sm font-semibold">{formatCurrency(f.amount)}</td>
                  <td className="px-6 py-4 text-sm text-gray-500">{f.reason}</td>
                  <td className="px-6 py-4">
                    <Badge variant={statusBadge(f.status)}>{f.status}</Badge>
                  </td>
                  <td className="px-6 py-4 text-sm text-gray-500">{f.recorded_by_name || "-"}</td>
                  <td className="px-6 py-4 text-right">
                    <div className="flex justify-end gap-2">
                      {f.status === "pending" && can("update_bookfine") && (
                        <>
                          <Button
                            variant="ghost"
                            size="sm"
                            title="Mark paid"
                            onClick={() => updateFine.mutate({ id: f.id, d: { status: "paid" } })}
                          >
                            <CheckCircle2 className="w-4 h-4 text-green-600" />
                          </Button>
                          <Button
                            variant="ghost"
                            size="sm"
                            title="Waive the fine"
                            onClick={() => updateFine.mutate({ id: f.id, d: { status: "waived" } })}
                          >
                            <XCircle className="w-4 h-4 text-gray-500" />
                          </Button>
                        </>
                      )}
                      {can("update_bookfine") && (
                        <Button
                          variant="ghost"
                          size="sm"
                          title="Edit the fine"
                          onClick={() => {
                            setEditId(f.id)
                            setForm({
                              issue_id: String(f.issue_id),
                              amount: String(f.amount),
                              reason: f.reason,
                              status: f.status,
                            })
                            setShowForm(true)
                          }}
                        >
                          <Pencil className="w-4 h-4" />
                        </Button>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
              {fines?.length === 0 && (
                <tr>
                  <td colSpan={7} className="px-6 py-10 text-center text-gray-400">
                    No fines in this view - late returns raise theirs automatically when the book comes back.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </CardContent>
      </Card>

      <Modal
        open={showForm}
        onClose={closeModal}
        title={editId ? "Edit Fine" : "Record a Fine"}
      >
        <form
          onSubmit={(e) => {
            e.preventDefault()
            const payload = {
              issue_id: Number(form.issue_id),
              amount: Number(form.amount),
              reason: form.reason,
              status: form.status,
            }
            if (editId) updateFine.mutate({ id: editId, d: payload })
            else createFine.mutate(payload)
          }}
          className="space-y-4"
        >
          <Select
            label="Loan"
            options={(issues || []).map((i) => ({
              value: String(i.id),
              label: `${i.book_title} - ${i.borrower_name || "unknown"} (${formatDate(i.issue_date)})`,
            }))}
            value={form.issue_id}
            onChange={(e) => setForm((p) => ({ ...p, issue_id: e.target.value }))}
            disabled={!!editId}
          />
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <Input
              label="Amount"
              type="number"
              min={0}
              step="0.01"
              value={form.amount}
              onChange={(e) => setForm((p) => ({ ...p, amount: e.target.value }))}
              required
            />
            <Select
              label="Status"
              options={STATUS_OPTIONS}
              value={form.status}
              onChange={(e) => setForm((p) => ({ ...p, status: e.target.value }))}
            />
          </div>
          <Input
            label="Reason"
            placeholder="e.g. Overdue: 6 day(s) late / Damaged cover"
            value={form.reason}
            onChange={(e) => setForm((p) => ({ ...p, reason: e.target.value }))}
            required
          />
          <div className="rounded-lg bg-blue-50 border border-blue-200 px-4 py-3 text-sm text-blue-800">
            Fines are never deleted - a settled fine is marked paid or waived so the record stays complete.
          </div>
          <div className="flex justify-end gap-3 pt-2">
            <Button variant="secondary" type="button" onClick={closeModal}>
              Cancel
            </Button>
            <Button type="submit" loading={createFine.isPending || updateFine.isPending}>
              {editId ? "Update" : "Record"}
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  )
}

export default function FinesPage() {
  return (
    <PermissionGate codename="view_bookfine">
      <FinesPageInner />
    </PermissionGate>
  )
}
