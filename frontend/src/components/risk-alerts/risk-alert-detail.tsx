"use client"

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts"
import { AlertTriangle, Sparkles } from "lucide-react"
import { riskAlertsApi } from "@/lib/api"
import { apiErrorMessage, formatDate } from "@/lib/utils"
import type { RiskAlertDetail } from "@/lib/types"
import { Modal } from "@/components/ui/modal"
import { Badge } from "@/components/ui/badge"
import Button from "@/components/ui/button"
import { toast } from "sonner"
import { tr } from "./i18n"

interface RiskAlertDetailModalProps {
  alertId: number | null
  canReview: boolean
  onClose: () => void
}

export function RiskAlertDetailModal({ alertId, canReview, onClose }: RiskAlertDetailModalProps) {
  const queryClient = useQueryClient()
  const [note, setNote] = useState("")
  const [notifyParents, setNotifyParents] = useState(false)

  const detailQuery = useQuery({
    queryKey: ["risk-alert", alertId],
    queryFn: () => riskAlertsApi.get(alertId!).then((r) => r.data as RiskAlertDetail),
    enabled: alertId !== null,
  })

  const reviewMutation = useMutation({
    mutationFn: (data: { status: "acknowledged" | "resolved" | "dismissed" }) =>
      riskAlertsApi.review(alertId!, { ...data, note: note || null, notify_parents: notifyParents }),
    onSuccess: () => {
      toast.success(tr("reviewSaved"))
      queryClient.invalidateQueries({ queryKey: ["risk-alerts"] })
      queryClient.invalidateQueries({ queryKey: ["risk-alert-summary"] })
      queryClient.invalidateQueries({ queryKey: ["risk-alert", alertId] })
      setNote("")
      setNotifyParents(false)
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to save review")),
  })

  const alert = detailQuery.data
  const summary = alert?.ai_summary

  const gradeData = (alert?.grade_history || []).map((g) => ({
    name: g.exam.length > 12 ? `${g.exam.slice(0, 12)}…` : g.exam,
    percentage: g.percentage,
  }))

  return (
    <Modal
      open={alertId !== null}
      onClose={onClose}
      size="lg"
      title={`${alert?.student_name ?? ""}${alert ? ` - ${tr("level")}: ${tr(alert.risk_level === "high" ? "high" : "medium")} (${Math.round(alert.risk_score)})` : ""}`}
    >
      {detailQuery.isLoading && <p className="text-sm text-gray-500 py-6">{tr("loading")}</p>}
      {alert && (
        <div className="space-y-5">
          <div className="rounded-lg bg-amber-50 border border-amber-200 px-4 py-3 text-sm text-amber-900 flex gap-2">
            <AlertTriangle className="w-4 h-4 mt-0.5 shrink-0" />
            <span>{alert.disclaimer}</span>
          </div>

          <div className="flex flex-wrap items-center gap-2 text-sm text-gray-600">
            <Badge variant={alert.risk_level === "high" ? "danger" : "warning"}>
              {tr(alert.risk_level === "high" ? "high" : "medium")}
            </Badge>
            <Badge variant="neutral">{tr("status")}: {alert.status}</Badge>
            {alert.class_name && (
              <span>
                {alert.class_name}
                {alert.section_name ? ` - ${alert.section_name}` : ""}
              </span>
            )}
            {alert.student_no && <span className="font-mono">#{alert.student_no}</span>}
            {alert.attendance_percentage !== null && (
              <span>
                {tr("attendanceInWindow")}: <strong>{alert.attendance_percentage}%</strong>
              </span>
            )}
            {alert.window_from && alert.window_to && (
              <span className="text-xs text-gray-400">
                {tr("window")}: {formatDate(alert.window_from)} - {formatDate(alert.window_to)}
              </span>
            )}
          </div>

          {summary && (
            <div className="rounded-xl bg-blue-50 border border-blue-100 px-4 py-3">
              <p className="text-xs font-semibold text-blue-700 flex items-center gap-1 mb-1">
                <Sparkles className="w-3.5 h-3.5" /> {tr("aiSummary")}
              </p>
              <p className="text-sm text-blue-950 leading-relaxed">{summary}</p>
              <p className="text-[11px] text-blue-700/70 mt-2">{tr("aiSummaryNote")}</p>
            </div>
          )}

          <div>
            <h3 className="text-sm font-semibold text-gray-800 mb-2">{tr("factorsTitle")}</h3>
            <div className="space-y-3">
              {alert.factors.map((factor) => (
                <div key={factor.code} className="rounded-lg border border-gray-200 p-3">
                  <div className="flex items-center justify-between gap-2">
                    <p className="text-sm font-medium text-gray-900">{factor.label}</p>
                    <Badge variant="neutral">+{factor.score}</Badge>
                  </div>
                  <p className="text-xs text-gray-600 mt-1">{factor.detail}</p>
                  {factor.evidence.length > 0 && (
                    <div className="flex flex-wrap gap-1.5 mt-2">
                      {factor.evidence.map((ev, idx) => (
                        <span
                          key={idx}
                          className="inline-flex items-center rounded-md bg-gray-50 border border-gray-200 px-2 py-0.5 text-[11px] text-gray-700"
                        >
                          {ev.label}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              ))}
            </div>
          </div>

          {gradeData.length >= 2 && (
            <div>
              <h3 className="text-sm font-semibold text-gray-800 mb-2">{tr("gradeTrend")}</h3>
              <div className="h-48">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={gradeData}>
                    <CartesianGrid strokeDasharray="3 3" vertical={false} />
                    <XAxis dataKey="name" tick={{ fontSize: 11 }} />
                    <YAxis domain={[0, 100]} tick={{ fontSize: 11 }} width={32} />
                    <Tooltip />
                    <Bar dataKey="percentage" fill="#3b82f6" radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>
          )}

          {canReview && (
            <div className="rounded-xl border border-gray-200 p-4 space-y-3">
              <h3 className="text-sm font-semibold text-gray-800">{tr("staffReview")}</h3>
              {alert.review_note && (
                <p className="text-xs text-gray-500">
                  {tr("reviewNote")}: {alert.review_note}
                  {alert.reviewed_at ? ` (${formatDate(alert.reviewed_at)})` : ""}
                </p>
              )}
              <textarea
                value={note}
                onChange={(e) => setNote(e.target.value)}
                placeholder={tr("reviewNote")}
                rows={2}
                className="w-full rounded-lg border border-gray-200 px-3 py-2 text-sm focus:outline-none focus:ring-1 focus:ring-blue-500"
              />
              <label className="flex items-center gap-2 text-sm text-gray-700 cursor-pointer">
                <input
                  type="checkbox"
                  checked={notifyParents}
                  onChange={(e) => setNotifyParents(e.target.checked)}
                  className="rounded border-gray-300"
                />
                {tr("notifyParents")}
              </label>
              {alert.parents_notified_at && (
                <p className="text-xs text-green-700">
                  {tr("parentsNotified")} ({formatDate(alert.parents_notified_at)})
                </p>
              )}
              <div className="flex flex-wrap gap-2">
                <Button
                  size="sm"
                  loading={reviewMutation.isPending}
                  onClick={() => reviewMutation.mutate({ status: "acknowledged" })}
                >
                  {tr("acknowledge")}
                </Button>
                <Button
                  size="sm"
                  variant="secondary"
                  loading={reviewMutation.isPending}
                  onClick={() => reviewMutation.mutate({ status: "resolved" })}
                >
                  {tr("resolve")}
                </Button>
                <Button
                  size="sm"
                  variant="outline"
                  loading={reviewMutation.isPending}
                  onClick={() => reviewMutation.mutate({ status: "dismissed" })}
                >
                  {tr("dismiss")}
                </Button>
              </div>
            </div>
          )}
        </div>
      )}
    </Modal>
  )
}
