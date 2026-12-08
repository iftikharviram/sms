"use client"

import { useQuery } from "@tanstack/react-query"
import { transportApi } from "@/lib/api"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { formatCurrency, formatDate } from "@/lib/utils"
import type { TransportFeeAssignmentRow } from "@/lib/types"
import { Banknote, CheckCircle2, RefreshCw } from "lucide-react"
import { PermissionGate } from "@/components/permission-gate"

/**
 * The ride-and-fee ledger: every student on transport, what they pay each
 * month, and whether the scheduled `Transport Fee` line in their challan
 * agrees with the assignment. Read-only - the money desk collects it; this
 * page exists so the fleet owner can see that the schedule is right.
 */
function FeesPageInner() {
  const { data: rows, isLoading } = useQuery({
    queryKey: ["fee-assignments"],
    queryFn: () => transportApi.feeAssignments().then((r) => r.data as TransportFeeAssignmentRow[]),
  })

  if (isLoading) return <Spinner />

  const list = rows ?? []
  const active = list.filter((r) => r.is_active)
  const monthlyTotal = active.reduce((sum, r) => sum + r.monthly_fee, 0)
  const synced = list.filter((r) => r.fee_line_amount != null && r.fee_line_amount === r.monthly_fee).length
  const problems = list.length - synced

  /** The scheduled line's state relative to the effective fee. */
  const lineBadge = (r: TransportFeeAssignmentRow) => {
    if (r.fee_line_amount == null) return <Badge variant="neutral">not scheduled</Badge>
    if (r.fee_line_amount !== r.monthly_fee)
      return (
        <Badge variant="warning">
          mismatch {formatCurrency(r.fee_line_amount)}
        </Badge>
      )
    if (r.fee_line_active === false) return <Badge variant="neutral">paused</Badge>
    return <Badge variant="success">synced</Badge>
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold flex items-center gap-2">
            <Banknote className="w-6 h-6" /> Transport Fees
          </h1>
          <p className="text-sm text-gray-500 mt-1">
            {active.length} active rider{active.length === 1 ? "" : "s"} · scheduled monthly total{" "}
            {formatCurrency(monthlyTotal)}
          </p>
        </div>
        <Badge variant={problems === 0 ? "success" : "warning"}>
          {synced}/{list.length} fee lines in sync
        </Badge>
      </div>

      <div className="grid grid-cols-2 sm:grid-cols-3 gap-4">
        <Card>
          <CardContent className="py-4">
            <p className="text-lg sm:text-2xl font-bold text-blue-700">{formatCurrency(monthlyTotal)}</p>
            <p className="text-xs text-gray-500">Monthly transport charge across all riders</p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="py-4">
            <p className="text-lg sm:text-2xl font-bold">{active.length}</p>
            <p className="text-xs text-gray-500">Active assignments riding now</p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="py-4">
            <p className={`text-lg sm:text-2xl font-bold ${problems === 0 ? "text-green-600" : "text-amber-600"}`}>{problems}</p>
            <p className="text-xs text-gray-500">Rows whose scheduled line needs attention</p>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <RefreshCw className="w-5 h-5 text-blue-600" />
              <h2 className="font-semibold">Fee Assignments</h2>
            </div>
            <span className="text-xs text-gray-400">updates automatically when routes or allocations change</span>
          </div>
        </CardHeader>
        <CardContent className="p-0 overflow-x-auto">
          <table className="w-full">
            <thead className="bg-gray-50 border-b">
              <tr>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Student</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Class</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Route / Stop</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Vehicle</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Mode</th>
                <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Monthly Fee</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Scheduled Line</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Period</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {list.map((r) => (
                <tr key={r.assignment_id} className="hover:bg-gray-50">
                  <td className="px-6 py-4 text-sm font-medium">
                    {r.student_name}
                    <p className="text-xs font-mono text-gray-500">{r.student_no}</p>
                  </td>
                  <td className="px-6 py-4 text-sm text-gray-500">{r.class_name || "-"}</td>
                  <td className="px-6 py-4 text-sm">
                    {r.route_name || "-"}
                    {r.stop_name ? <p className="text-xs text-gray-500">{r.stop_name}</p> : null}
                  </td>
                  <td className="px-6 py-4 text-sm font-mono">{r.vehicle_registration || "-"}</td>
                  <td className="px-6 py-4">
                    <Badge variant={r.fee_mode === "custom" ? "warning" : "neutral"}>
                      {r.fee_mode === "custom" ? `custom ${formatCurrency(r.custom_fee ?? 0)}` : "route fee"}
                    </Badge>
                  </td>
                  <td className="px-6 py-4 text-sm text-right font-medium">{formatCurrency(r.monthly_fee)}</td>
                  <td className="px-6 py-4 text-sm">{lineBadge(r)}</td>
                  <td className="px-6 py-4 text-xs text-gray-500 font-mono">
                    {formatDate(r.start_date)} → {r.end_date ? formatDate(r.end_date) : "…"}
                  </td>
                  <td className="px-6 py-4">
                    <Badge variant={r.is_active ? "success" : "neutral"}>{r.is_active ? "active" : "ended"}</Badge>
                  </td>
                </tr>
              ))}
              {list.length === 0 && (
                <tr>
                  <td colSpan={9} className="px-6 py-10 text-center text-gray-400">
                    No students are on transport yet - assign a route and the fee schedule follows automatically.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </CardContent>
      </Card>

      <p className="flex items-center gap-2 text-xs text-gray-400">
        <CheckCircle2 className="w-3.5 h-3.5" />
        Each rider&apos;s scheduled Transport Fee is re-synced on every change (custom override &gt; stop charge &gt; route
        standard). Issued challans are never rewritten - collection stays with the Accountant.
      </p>
    </div>
  )
}

export default function FeesPage() {
  return (
    <PermissionGate codename="view_transport">
      <FeesPageInner />
    </PermissionGate>
  )
}
