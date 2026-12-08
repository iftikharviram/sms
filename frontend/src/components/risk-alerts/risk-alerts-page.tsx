"use client"

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { AlertTriangle, Sparkles } from "lucide-react"
import { riskAlertsApi } from "@/lib/api"
import { usePermission } from "@/lib/auth"
import { apiErrorMessage, formatDate } from "@/lib/utils"
import type { RiskAlert, RiskScanResponse, RiskSummary } from "@/lib/types"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Select from "@/components/ui/select"
import { Badge } from "@/components/ui/badge"
import { toast } from "sonner"
import { AccessDenied } from "@/components/permission-gate"
import { RiskAlertDetailModal } from "./risk-alert-detail"
import { tr } from "./i18n"

function levelBadge(level: string) {
  return level === "high" ? "danger" : "warning"
}

function AlertTable({ alerts, onOpen }: { alerts: RiskAlert[]; onOpen: (id: number) => void }) {
  if (alerts.length === 0) {
    return (
      <CardContent className="py-12 text-center text-gray-500 text-sm">{tr("noAlerts")}</CardContent>
    )
  }
  return (
    <CardContent className="p-0 overflow-x-auto">
      <table className="w-full">
        <thead className="bg-gray-50 border-b">
          <tr>
            <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">{tr("student")}</th>
            <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">{tr("classSection")}</th>
            <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">{tr("level")}</th>
            <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">{tr("score")}</th>
            <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase hidden md:table-cell">{tr("reasons")}</th>
            <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase hidden lg:table-cell">{tr("lastScanCol")}</th>
            <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">{tr("status")}</th>
            <th className="px-6 py-3" />
          </tr>
        </thead>
        <tbody className="divide-y">
          {alerts.map((alert) => (
            <tr key={alert.id} className="hover:bg-gray-50">
              <td className="px-6 py-3 text-sm">
                {alert.student_name}
                {alert.student_no && <span className="ml-2 text-xs text-gray-400 font-mono">#{alert.student_no}</span>}
              </td>
              <td className="px-6 py-3 text-sm text-gray-600">
                {alert.class_name || "-"}
                {alert.section_name ? ` - ${alert.section_name}` : ""}
              </td>
              <td className="px-6 py-3">
                <Badge variant={levelBadge(alert.risk_level)}>{tr(alert.risk_level === "high" ? "high" : "medium")}</Badge>
              </td>
              <td className="px-6 py-3 text-sm font-semibold">{Math.round(alert.risk_score)}</td>
              <td className="px-6 py-3 text-xs text-gray-600 hidden md:table-cell max-w-xs truncate">
                {alert.factors.map((f) => f.label).join("; ")}
              </td>
              <td className="px-6 py-3 text-xs text-gray-500 hidden lg:table-cell">
                {alert.last_scan_at ? formatDate(alert.last_scan_at) : "-"}
              </td>
              <td className="px-6 py-3">
                <Badge variant={alert.status === "open" ? "info" : alert.status === "dismissed" ? "neutral" : "success"}>
                  {alert.status}
                </Badge>
              </td>
              <td className="px-6 py-3 text-right">
                <Button size="sm" variant="outline" onClick={() => onOpen(alert.id)}>
                  {tr("view")}
                </Button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </CardContent>
  )
}

export default function RiskAlertsPage() {
  const { can, isParent, isSelfService } = usePermission()
  const queryClient = useQueryClient()
  const [levelFilter, setLevelFilter] = useState("")
  const [statusFilter, setStatusFilter] = useState("")
  const [selectedId, setSelectedId] = useState<number | null>(null)

  const isStaffViewer = can("view_riskalert")
  const isParentViewer = isSelfService && isParent && can("view_ownriskalert")
  const canScan = can("create_riskalert")
  const canReview = can("update_riskalert")

  const summaryQuery = useQuery({
    queryKey: ["risk-alert-summary"],
    queryFn: () => riskAlertsApi.summary().then((r) => r.data as RiskSummary),
    enabled: isStaffViewer,
  })

  const alertsQuery = useQuery({
    queryKey: ["risk-alerts", levelFilter, statusFilter],
    queryFn: () =>
      riskAlertsApi
        .list({
          risk_level: (levelFilter || undefined) as "medium" | "high" | undefined,
          status: (statusFilter || undefined) as "open" | "acknowledged" | "resolved" | "dismissed" | undefined,
          limit: 200,
        })
        .then((r) => r.data as RiskAlert[]),
    enabled: isStaffViewer,
  })

  const myChildrenQuery = useQuery({
    queryKey: ["risk-alerts-my-children"],
    queryFn: () => riskAlertsApi.myChildren().then((r) => r.data as RiskAlert[]),
    enabled: isParentViewer,
  })

  const scanMutation = useMutation({
    mutationFn: () => riskAlertsApi.scan().then((r) => r.data as RiskScanResponse),
    onSuccess: (data) => {
      toast.success(
        `${tr("scanDone")}: ${data.flagged} flagged (${data.created} new, ${data.escalated} escalated)`
      )
      queryClient.invalidateQueries({ queryKey: ["risk-alerts"] })
      queryClient.invalidateQueries({ queryKey: ["risk-alert-summary"] })
      queryClient.invalidateQueries({ queryKey: ["notifications"] })
    },
    onError: (err) => toast.error(apiErrorMessage(err, tr("scanFailed"))),
  })

  if (!isStaffViewer && !isParentViewer) return <AccessDenied />

  const summary = summaryQuery.data
  const alerts = isParentViewer ? myChildrenQuery.data || [] : alertsQuery.data || []
  const tiles = isStaffViewer && summary

  return (
    <div className="space-y-6">
      <div className="flex items-start justify-between flex-wrap gap-3">
        <div>
          <h1 className="text-2xl font-bold flex items-center gap-2">
            <AlertTriangle className="w-6 h-6 text-amber-500" />
            {tr("title")}
          </h1>
          <p className="text-sm text-gray-500 mt-1">
            {isParentViewer ? tr("subtitleParent") : tr("subtitleStaff")}
          </p>
        </div>
        <div className="flex items-center gap-2">
          {canScan && (
            <Button onClick={() => scanMutation.mutate()} loading={scanMutation.isPending}>
              <Sparkles className="w-4 h-4 mr-2" />
              {scanMutation.isPending ? tr("scanning") : tr("runScan")}
            </Button>
          )}
        </div>
      </div>

      <div className="rounded-lg bg-amber-50 border border-amber-200 px-4 py-3 text-sm text-amber-900 flex gap-2">
        <AlertTriangle className="w-4 h-4 mt-0.5 shrink-0" />
        <span>{tr("disclaimer")}</span>
      </div>

      {tiles && (
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
          <Card>
            <CardContent className="py-4">
              <p className="text-xs text-gray-500 uppercase">{tr("high")}</p>
              <p className="text-2xl font-bold text-red-600 mt-1">{summary.high}</p>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="py-4">
              <p className="text-xs text-gray-500 uppercase">{tr("medium")}</p>
              <p className="text-2xl font-bold text-amber-600 mt-1">{summary.medium}</p>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="py-4">
              <p className="text-xs text-gray-500 uppercase">{tr("open")}</p>
              <p className="text-2xl font-bold text-blue-600 mt-1">{summary.open}</p>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="py-4">
              <p className="text-xs text-gray-500 uppercase">{tr("lastScan")}</p>
              <p className="text-sm font-semibold text-gray-700 mt-2">
                {summary.last_scan_at ? formatDate(summary.last_scan_at) : "-"}
              </p>
            </CardContent>
          </Card>
        </div>
      )}

      {isStaffViewer && (
        <div className="flex flex-wrap items-end gap-4">
          <Select
            label={tr("level")}
            className="w-44"
            value={levelFilter}
            onChange={(e) => setLevelFilter(e.target.value)}
            placeholder={tr("allLevels")}
            options={[
              { value: "high", label: tr("high") },
              { value: "medium", label: tr("medium") },
            ]}
          />
          <Select
            label={tr("status")}
            className="w-44"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            placeholder={tr("allStatuses")}
            options={[
              { value: "open", label: "open" },
              { value: "acknowledged", label: "acknowledged" },
              { value: "resolved", label: "resolved" },
              { value: "dismissed", label: "dismissed" },
            ]}
          />
        </div>
      )}

      <Card>
        <CardHeader>
          <h2 className="font-semibold">{tr("title")}</h2>
        </CardHeader>
        {(alertsQuery.isLoading || myChildrenQuery.isLoading) && (
          <CardContent className="py-8 text-center text-sm text-gray-500">{tr("loading")}</CardContent>
        )}
        {!alertsQuery.isLoading && !myChildrenQuery.isLoading && (
          <AlertTable alerts={alerts} onOpen={setSelectedId} />
        )}
      </Card>

      <RiskAlertDetailModal
        alertId={selectedId}
        canReview={canReview}
        onClose={() => setSelectedId(null)}
      />
    </div>
  )
}
