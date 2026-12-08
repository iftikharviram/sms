"use client"

import { useState } from "react"
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query"
import { platformApi } from "@/lib/api"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import Button from "@/components/ui/button"
import Select from "@/components/ui/select"
import { Spinner } from "@/components/ui/spinner"
import { PermissionGate } from "@/components/permission-gate"
import { apiErrorMessage, formatCurrency, formatDate } from "@/lib/utils"
import type { PlatformInvoice } from "@/lib/types"
import { AlertTriangle, Banknote, Receipt, Sparkles } from "lucide-react"
import { toast } from "sonner"

const INV_STATUSES = [
  { value: "", label: "All statuses" },
  { value: "pending", label: "Pending" },
  { value: "overdue", label: "Overdue" },
  { value: "paid", label: "Paid" },
  { value: "waived", label: "Waived" },
]

const STATUS_VARIANT: Record<string, "success" | "warning" | "danger" | "info" | "neutral"> = {
  paid: "success",
  pending: "info",
  overdue: "danger",
  waived: "neutral",
}

/** YYYY-MM for the month <input>, i.e. the month we are looking at. */
function currentMonth(): string {
  return new Date().toISOString().slice(0, 7)
}

/**
 * Monthly billing: one button generates every live subscription's invoice
 * for a month (idempotent - re-running skips what exists), and each row is
 * settled by a payment or waived from here. `overdue` is computed from the
 * due date on read, so it can never be set by hand, and money rows have no
 * delete at all - the history stays.
 */
function BillingPageInner() {
  const queryClient = useQueryClient()
  const [month, setMonth] = useState(currentMonth())
  const [statusFilter, setStatusFilter] = useState("")

  const invoicesQuery = useQuery({
    queryKey: ["platform-invoices", month, statusFilter],
    queryFn: () =>
      platformApi.invoices
        .list({
          month: `${month}-01`,
          ...(statusFilter ? { status: statusFilter } : {}),
        })
        .then((r) => r.data as PlatformInvoice[]),
  })

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ["platform-invoices"] })
    queryClient.invalidateQueries({ queryKey: ["platform-payments"] })
    queryClient.invalidateQueries({ queryKey: ["platform-dashboard"] })
  }

  const generate = useMutation({
    mutationFn: () => platformApi.invoices.generate(`${month}-01`),
    onSuccess: (res) => {
      invalidate()
      const { created, skipped } = res.data as { created: number; skipped: number }
      toast.success(
        created === 0
          ? `Nothing to generate - ${skipped} invoice${skipped === 1 ? "" : "s"} already exist for this month`
          : `Generated ${created} invoice${created === 1 ? "" : "s"} (${skipped} already existed)`
      )
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to generate invoices")),
  })

  const patchInvoice = useMutation({
    mutationFn: ({ id, data }: { id: number; data: Record<string, unknown> }) =>
      platformApi.invoices.update(id, data),
    onSuccess: () => {
      invalidate()
      toast.success("Invoice updated")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to update invoice")),
  })

  const invoices = invoicesQuery.data ?? []
  const unpaid = invoices.filter((i) => i.effective_status === "pending" || i.effective_status === "overdue")
  const overdue = invoices.filter((i) => i.effective_status === "overdue")
  const unpaidTotal = unpaid.reduce((sum, i) => sum + i.amount, 0)
  const overdueTotal = overdue.reduce((sum, i) => sum + i.amount, 0)

  if (invoicesQuery.isLoading) return <Spinner />

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold">Billing</h1>
        <p className="text-sm text-gray-500 mt-1">
          One invoice per school per month, generated in bulk. Overdue is computed from the due date (month
          end) the moment it passes - no status ever needs setting by hand.
        </p>
      </div>

      <div className="grid grid-cols-2 sm:grid-cols-3 gap-4">
        <Card>
          <CardContent className="flex items-center gap-3 py-4">
            <div className="bg-amber-500 p-2.5 rounded-lg shrink-0">
              <Receipt className="w-4 h-4 text-white" />
            </div>
            <div>
              <p className="text-lg font-bold leading-tight">{invoices.length}</p>
              <p className="text-xs text-gray-500">Invoices this month</p>
            </div>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="flex items-center gap-3 py-4">
            <div className="bg-blue-500 p-2.5 rounded-lg shrink-0">
              <Banknote className="w-4 h-4 text-white" />
            </div>
            <div>
              <p className="text-lg font-bold leading-tight">{formatCurrency(unpaidTotal)}</p>
              <p className="text-xs text-gray-500">
                Unpaid ({unpaid.length}) - click any pending row to waive it
              </p>
            </div>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="flex items-center gap-3 py-4">
            <div className="bg-rose-500 p-2.5 rounded-lg shrink-0">
              <AlertTriangle className="w-4 h-4 text-white" />
            </div>
            <div>
              <p className="text-lg font-bold leading-tight">{formatCurrency(overdueTotal)}</p>
              <p className="text-xs text-gray-500">Overdue ({overdue.length}) - past due date</p>
            </div>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader className="flex flex-row items-center justify-between gap-3 flex-wrap">
          <div className="flex items-center gap-2">
            <Receipt className="w-5 h-5 text-amber-600" />
            <h2 className="font-semibold">Invoices</h2>
          </div>
          <div className="flex items-center gap-2 flex-wrap">
            <input
              type="month"
              aria-label="Billing month"
              value={month}
              onChange={(e) => setMonth(e.target.value || currentMonth())}
              className="rounded-lg border border-gray-300 px-3 py-1.5 text-sm shadow-sm focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500"
            />
            <Select
              aria-label="Filter by status"
              options={INV_STATUSES}
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="w-40"
            />
            <Button size="sm" onClick={() => generate.mutate()} loading={generate.isPending}>
              <Sparkles className="w-4 h-4 mr-1.5" /> Generate {month}
            </Button>
          </div>
        </CardHeader>
        <CardContent className="p-0">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[860px]">
              <thead className="bg-gray-50 border-b">
                <tr>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Period</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">School</th>
                  <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Amount</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Due</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Status</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Paid</th>
                  <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {invoices.map((inv) => (
                  <tr key={inv.id} className="hover:bg-gray-50">
                    <td className="px-6 py-3 text-sm text-gray-600">{inv.period_label}</td>
                    <td className="px-6 py-3">
                      <p className="text-sm font-medium">{inv.school_name}</p>
                      <p className="text-xs text-gray-500 font-mono">{inv.school_code}</p>
                    </td>
                    <td className="px-6 py-3 text-sm font-medium text-right">{formatCurrency(inv.amount)}</td>
                    <td className="px-6 py-3 text-sm text-gray-600">{formatDate(inv.due_date)}</td>
                    <td className="px-6 py-3">
                      <Badge variant={STATUS_VARIANT[inv.effective_status] ?? "neutral"}>
                        {inv.status_label}
                      </Badge>
                    </td>
                    <td className="px-6 py-3 text-sm text-gray-600">
                      {inv.paid_at ? formatDate(inv.paid_at) : <span className="text-gray-400">-</span>}
                    </td>
                    <td className="px-6 py-3">
                      <div className="flex items-center justify-end gap-2">
                        {inv.effective_status === "waived" ? (
                          <Button
                            variant="ghost"
                            size="sm"
                            disabled={patchInvoice.isPending}
                            onClick={() =>
                              patchInvoice.mutate({ id: inv.id, data: { status: "pending" } })
                            }
                          >
                            Reinstate
                          </Button>
                        ) : inv.effective_status === "pending" || inv.effective_status === "overdue" ? (
                          <Button
                            variant="ghost"
                            size="sm"
                            disabled={patchInvoice.isPending}
                            onClick={() => {
                              if (confirm(`Waive ${inv.school_name}'s ${formatCurrency(inv.amount)} invoice?`))
                                patchInvoice.mutate({ id: inv.id, data: { status: "waived" } })
                            }}
                          >
                            Waive
                          </Button>
                        ) : (
                          <span className="text-xs text-gray-400">settled</span>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
                {invoices.length === 0 && (
                  <tr>
                    <td colSpan={7} className="px-6 py-12 text-center text-sm text-gray-400">
                      <Receipt className="w-8 h-8 mx-auto mb-2 text-gray-300" />
                      No invoices for {month} - press Generate to bill every live subscription.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </CardContent>
      </Card>

      <p className="flex items-center gap-2 text-xs text-gray-400">
        <AlertTriangle className="w-3.5 h-3.5" />
        Invoices and payments cannot be deleted - a bill is settled by a payment or waived, and waiving can be
        undone with Reinstate. Record payments on the Payments page.
      </p>
    </div>
  )
}

export default function BillingPage() {
  return (
    <PermissionGate superOnly>
      <BillingPageInner />
    </PermissionGate>
  )
}
