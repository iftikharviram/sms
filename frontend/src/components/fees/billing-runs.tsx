"use client"

import { useQuery } from "@tanstack/react-query"
import { schoolSettingsApi } from "@/lib/api"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { formatDate, formatTime } from "@/lib/utils"
import type { BillingRun } from "@/lib/types"
import { CalendarClock, CircleCheck, CircleX, ShieldAlert } from "lucide-react"

/**
 * Recent monthly-billing runs for this school, straight from `fee_billing_runs`.
 *
 * This is how you confirm the scheduler actually fired on the 1st without
 * querying the database, and how a `blocked` run explains why a month has no
 * invoices (expired academic year, auto billing still off).
 */
export function BillingRuns() {
  const { data, isLoading, isError } = useQuery({
    queryKey: ["school-settings", "billing-runs"],
    queryFn: () => schoolSettingsApi.billingRuns(8).then((r) => r.data as BillingRun[]),
    // Cheap, and it should stay fresh after a Generate Monthly click.
    refetchInterval: 60_000,
  })

  if (isLoading) return <Spinner />
  if (isError) return null
  if (!data?.length) return null

  const statusMeta: Record<string, { label: string; variant: "success" | "warning" | "danger"; icon: typeof CircleCheck }> = {
    success: { label: "OK", variant: "success", icon: CircleCheck },
    blocked: { label: "Blocked", variant: "warning", icon: ShieldAlert },
    failed: { label: "Failed", variant: "danger", icon: CircleX },
  }

  return (
    <Card>
      <CardHeader>
        <div className="flex items-center gap-2">
          <CalendarClock className="w-5 h-5 text-blue-600" />
          <h2 className="font-semibold">Billing Runs</h2>
          <span className="text-xs text-gray-500">invoices &amp; challans generated each month</span>
        </div>
      </CardHeader>
      <CardContent className="p-0 overflow-x-auto">
        <table className="w-full">
          <thead className="bg-gray-50 border-b">
            <tr>
              <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Month</th>
              <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Trigger</th>
              <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Status</th>
              <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Invoices</th>
              <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Challans</th>
              <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">When</th>
              <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Note</th>
            </tr>
          </thead>
          <tbody className="divide-y">
            {data.map((run) => {
              const meta = statusMeta[run.status] || { label: run.status, variant: "warning" as const, icon: ShieldAlert }
              const Icon = meta.icon
              return (
                <tr key={run.id} className="hover:bg-gray-50">
                  <td className="px-6 py-3 text-sm font-mono">{run.period}</td>
                  <td className="px-6 py-3 text-sm">
                    <Badge variant={run.trigger === "auto" ? "info" : "neutral"}>
                      {run.trigger === "auto" ? "automatic" : "manual"}
                    </Badge>
                  </td>
                  <td className="px-6 py-3 text-sm">
                    <span className="inline-flex items-center gap-1.5">
                      <Icon
                        className={
                          "w-4 h-4 " +
                          (meta.variant === "success"
                            ? "text-green-600"
                            : meta.variant === "warning"
                              ? "text-amber-600"
                              : "text-red-600")
                        }
                      />
                      {meta.label}
                    </span>
                  </td>
                  <td className="px-6 py-3 text-sm text-right font-mono">
                    +{run.invoices_created}
                    <span className="text-gray-400"> / {run.invoices_skipped} skip</span>
                  </td>
                  <td className="px-6 py-3 text-sm text-right font-mono">
                    +{run.challans_created}
                    <span className="text-gray-400">
                      {" "}
                      / {run.challans_updated} top-up / {run.challans_skipped} skip
                    </span>
                  </td>
                  <td className="px-6 py-3 text-sm text-gray-500">
                    {formatDate(run.ran_at)}
                    <span className="text-gray-400">
                      {" "}
                      {formatTime(run.ran_at)}
                    </span>
                  </td>
                  <td className="px-6 py-3 text-xs text-gray-500 max-w-xs truncate" title={run.message || ""}>
                    {run.message || "—"}
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </CardContent>
    </Card>
  )
}
