"use client"

import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { financialApprovalsApi, financialApi } from "@/lib/api"
import { usePermission } from "@/lib/auth"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import Select from "@/components/ui/select"
import { Modal } from "@/components/ui/modal"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { formatCurrency, formatDate, apiErrorMessage } from "@/lib/utils"
import type { FinancialApproval, FinanceSettings } from "@/lib/types"
import { BadgeCheck, Check, Settings, ShieldCheck, X } from "lucide-react"
import { toast } from "sonner"
import { PermissionGate } from "@/components/permission-gate"

const STATUS_TABS = [
  { value: "pending", label: "Pending" },
  { value: "approved", label: "Approved" },
  { value: "rejected", label: "Rejected" },
  { value: "", label: "All" },
]

const subjectLabel = (row: FinancialApproval) =>
  row.title || `${row.subject_type} #${row.subject_id}`

/**
 * Financial Approvals: the queue where the Principal signs off on what the
 * Accountant submitted (large expenses, big concessions, payroll runs), plus
 * the thresholds the school configured. The approver can never be the person
 * who requested it - the backend enforces that; this page just shows it.
 */
function ApprovalsPageInner() {
  const queryClient = useQueryClient()
  const { can } = usePermission()
  const canApprove = can("approve_financialapproval")
  const canEditSettings = can("update_school")
  const [statusFilter, setStatusFilter] = useState("pending")
  const [subjectFilter, setSubjectFilter] = useState("")
  const [noteFor, setNoteFor] = useState<{ id: number; action: "approve" | "reject" } | null>(null)
  const [note, setNote] = useState("")
  const [editingSettings, setEditingSettings] = useState(false)
  const [settingsForm, setSettingsForm] = useState({
    expense_approval_threshold: "",
    concession_approval_threshold: "",
    payroll_requires_approval: true,
  })

  const { data: rows, isLoading } = useQuery({
    queryKey: ["financial-approvals", statusFilter, subjectFilter],
    queryFn: () =>
      financialApprovalsApi
        .list({
          status: statusFilter || undefined,
          subject_type: subjectFilter || undefined,
          limit: 300,
        })
        .then((r) => r.data as FinancialApproval[]),
  })

  const { data: settings } = useQuery({
    queryKey: ["financial-settings"],
    queryFn: () => financialApi.settings().then((r) => r.data as FinanceSettings),
  })

  const { data: pendingCount } = useQuery({
    queryKey: ["financial-approvals", "pending-count"],
    queryFn: () => financialApprovalsApi.pendingCount().then((r) => r.data as { pending: number }),
  })

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ["financial-approvals"] })
    queryClient.invalidateQueries({ queryKey: ["financial-settings"] })
    queryClient.invalidateQueries({ queryKey: ["accountant-dashboard"] })
    queryClient.invalidateQueries({ queryKey: ["expenses"] })
    queryClient.invalidateQueries({ queryKey: ["payroll-runs"] })
  }
  const err = (e: unknown) => toast.error(apiErrorMessage(e, "Action failed"))

  const decide = useMutation({
    mutationFn: ({ id, action, note }: { id: number; action: "approve" | "reject"; note?: string }) =>
      action === "approve"
        ? financialApprovalsApi.approve(id, note)
        : financialApprovalsApi.reject(id, note),
    onSuccess: (_res, variables) => {
      invalidate()
      setNoteFor(null)
      setNote("")
      toast.success(variables.action === "approve" ? "Request approved" : "Request rejected")
    },
    onError: err,
  })

  const saveSettings = useMutation({
    mutationFn: (data: unknown) => financialApi.updateSettings(data),
    onSuccess: () => {
      invalidate()
      setEditingSettings(false)
      toast.success("Approval thresholds updated")
    },
    onError: err,
  })

  const openDecision = (id: number, action: "approve" | "reject") => {
    setNote("")
    setNoteFor({ id, action })
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">Financial Approvals</h1>
          <p className="text-sm text-gray-500 mt-1">
            {pendingCount?.pending ?? 0} request(s) waiting · you approve only what you did not submit
          </p>
        </div>
        <div className="flex gap-2">
          {STATUS_TABS.map((tab) => (
            <button
              key={tab.label}
              onClick={() => setStatusFilter(tab.value)}
              className={`rounded-lg px-4 py-2 text-sm font-medium ${
                statusFilter === tab.value
                  ? "bg-blue-600 text-white"
                  : "bg-gray-100 text-gray-700 hover:bg-gray-200"
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>
      </div>

      <Card>
        <CardHeader>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <ShieldCheck className="w-5 h-5 text-blue-600" />
              <h2 className="font-semibold">Approval Thresholds</h2>
            </div>
            {canEditSettings && !editingSettings && settings && (
              <Button
                variant="outline"
                size="sm"
                onClick={() => {
                  setSettingsForm({
                    expense_approval_threshold: String(settings.expense_approval_threshold),
                    concession_approval_threshold: String(settings.concession_approval_threshold),
                    payroll_requires_approval: settings.payroll_requires_approval,
                  })
                  setEditingSettings(true)
                }}
              >
                <Settings className="w-4 h-4 mr-2" /> Edit
              </Button>
            )}
          </div>
        </CardHeader>
        <CardContent>
          {editingSettings ? (
            <form
              onSubmit={(e) => {
                e.preventDefault()
                saveSettings.mutate({
                  expense_approval_threshold: Number(settingsForm.expense_approval_threshold),
                  concession_approval_threshold: Number(settingsForm.concession_approval_threshold),
                  payroll_requires_approval: settingsForm.payroll_requires_approval,
                })
              }}
              className="flex flex-wrap items-end gap-4"
            >
              <Input
                label="Expense approval threshold"
                type="number"
                min="0"
                value={settingsForm.expense_approval_threshold}
                onChange={(e) =>
                  setSettingsForm((p) => ({ ...p, expense_approval_threshold: e.target.value }))
                }
                className="w-56"
              />
              <Input
                label="Concession approval threshold"
                type="number"
                min="0"
                value={settingsForm.concession_approval_threshold}
                onChange={(e) =>
                  setSettingsForm((p) => ({ ...p, concession_approval_threshold: e.target.value }))
                }
                className="w-56"
              />
              <Select
                label="Payroll needs approval"
                options={[
                  { value: "true", label: "Yes" },
                  { value: "false", label: "No" },
                ]}
                value={String(settingsForm.payroll_requires_approval)}
                onChange={(e) =>
                  setSettingsForm((p) => ({
                    ...p,
                    payroll_requires_approval: e.target.value === "true",
                  }))
                }
                className="w-48"
              />
              <div className="flex gap-2">
                <Button variant="secondary" type="button" onClick={() => setEditingSettings(false)}>
                  Cancel
                </Button>
                <Button type="submit" loading={saveSettings.isPending}>
                  Save
                </Button>
              </div>
            </form>
          ) : settings ? (
            <div className="flex flex-wrap gap-6 text-sm">
              <div>
                <p className="text-gray-500">Expenses at or above</p>
                <p className="text-lg font-bold">{formatCurrency(settings.expense_approval_threshold)}</p>
              </div>
              <div>
                <p className="text-gray-500">Concessions at or above</p>
                <p className="text-lg font-bold">
                  {formatCurrency(settings.concession_approval_threshold)}
                </p>
              </div>
              <div>
                <p className="text-gray-500">Payroll approval</p>
                <p className="text-lg font-bold">
                  {settings.payroll_requires_approval ? "Required" : "Not required"}
                </p>
              </div>
              {!canEditSettings && (
                <p className="text-xs text-gray-400 self-end">
                  Only the School Admin can change these thresholds.
                </p>
              )}
            </div>
          ) : (
            <Spinner />
          )}
        </CardContent>
      </Card>

      <Card>
        <CardContent className="flex flex-wrap items-end gap-4 py-4">
          <Select
            label="Type"
            options={[
              { value: "", label: "All Types" },
              { value: "expense", label: "Expense" },
              { value: "concession", label: "Fee Concession" },
              { value: "payroll", label: "Payroll" },
            ]}
            value={subjectFilter}
            onChange={(e) => setSubjectFilter(e.target.value)}
            className="w-full sm:w-56"
          />
          {!canApprove && (
            <p className="text-xs text-gray-500 pb-2">
              You are viewing only - approving needs the approve permission.
            </p>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <BadgeCheck className="w-5 h-5 text-amber-600" />
            <h2 className="font-semibold">Requests</h2>
          </div>
        </CardHeader>
        <CardContent className="p-0 overflow-x-auto">
          {isLoading ? (
            <div className="py-10">
              <Spinner />
            </div>
          ) : (
            <table className="w-full">
              <thead className="bg-gray-50 border-b">
                <tr>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Submitted</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Request</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Type</th>
                  <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Amount</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Requested by</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Status</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Decided by</th>
                  <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {rows?.length ? (
                  rows.map((row) => (
                    <tr key={row.id} className="hover:bg-gray-50">
                      <td className="px-6 py-3 text-sm text-gray-500">{formatDate(row.created_at)}</td>
                      <td className="px-6 py-3 text-sm font-medium">{subjectLabel(row)}</td>
                      <td className="px-6 py-3 text-sm capitalize text-gray-500">{row.subject_type}</td>
                      <td className="px-6 py-3 text-sm text-right font-medium">
                        {formatCurrency(row.requested_amount)}
                        {row.threshold != null && (
                          <span className="block text-xs text-gray-400">
                            threshold {formatCurrency(row.threshold)}
                          </span>
                        )}
                      </td>
                      <td className="px-6 py-3 text-sm text-gray-500">{row.requested_by_name || "-"}</td>
                      <td className="px-6 py-3">
                        <Badge
                          variant={
                            row.status === "approved"
                              ? "success"
                              : row.status === "pending"
                                ? "warning"
                                : "danger"
                          }
                        >
                          {row.status}
                        </Badge>
                      </td>
                      <td className="px-6 py-3 text-sm text-gray-500">
                        {row.decided_by_name || "-"}
                        {row.note && (
                          <span className="block text-xs text-gray-400">“{row.note}”</span>
                        )}
                      </td>
                      <td className="px-6 py-3 text-right">
                        {row.status === "pending" && canApprove && (
                          <div className="flex justify-end gap-2">
                            <Button size="sm" onClick={() => openDecision(row.id, "approve")}>
                              <Check className="w-4 h-4 mr-1" /> Approve
                            </Button>
                            <Button
                              variant="danger"
                              size="sm"
                              onClick={() => openDecision(row.id, "reject")}
                            >
                              <X className="w-4 h-4 mr-1" /> Reject
                            </Button>
                          </div>
                        )}
                      </td>
                    </tr>
                  ))
                ) : (
                  <tr>
                    <td colSpan={8} className="px-6 py-10 text-center text-sm text-gray-500">
                      No {statusFilter || ""} approval requests
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          )}
        </CardContent>
      </Card>

      <Modal
        open={noteFor !== null}
        onClose={() => setNoteFor(null)}
        title={noteFor?.action === "approve" ? "Approve request" : "Reject request"}
      >
        <form
          onSubmit={(e) => {
            e.preventDefault()
            if (noteFor) decide.mutate({ id: noteFor.id, action: noteFor.action, note: note || undefined })
          }}
          className="space-y-4"
        >
          <p className="text-sm text-gray-600">
            {noteFor?.action === "approve"
              ? "The record is released - it will post to the ledger and show in reports."
              : "The request is refused and stays out of the ledger."}
          </p>
          <Input
            label="Note (optional)"
            value={note}
            onChange={(e) => setNote(e.target.value)}
            placeholder="Reason for the decision"
          />
          <div className="flex justify-end gap-3 pt-2">
            <Button variant="secondary" type="button" onClick={() => setNoteFor(null)}>
              Cancel
            </Button>
            <Button
              type="submit"
              variant={noteFor?.action === "reject" ? "danger" : "primary"}
              loading={decide.isPending}
            >
              {noteFor?.action === "approve" ? "Approve" : "Reject"}
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  )
}

export default function ApprovalsPage() {
  return (
    <PermissionGate codename="view_financialapproval">
      <ApprovalsPageInner />
    </PermissionGate>
  )
}
