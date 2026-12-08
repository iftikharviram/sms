"use client"

import type { ReactNode } from "react"
import { useQuery } from "@tanstack/react-query"
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts"
import { dashboardApi } from "@/lib/api"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import { Spinner } from "@/components/ui/spinner"
import { formatCurrency } from "@/lib/utils"
import { Banknote, ClipboardCheck, TrendingUp, Users } from "lucide-react"
import type { AttendanceTrend, DashboardData, EnrollmentBreakdown, FeeTrend } from "@/lib/types"

/**
 * The dashboard's interactive charts (recharts).
 *
 * Every chart keeps the SAME height whether it is loading, empty or drawn,
 * so a card never jumps as its data lands. Series colours are literal hex
 * values, matching the finance page's convention - Tailwind cannot see class
 * names built at runtime, and SVG fills do not read `--pane-*` reliably.
 *
 * The attendance donut reuses the exact green/red/yellow/purple already used
 * by the text rows it replaces, so nobody has to relearn the legend.
 */

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

/** Chart body height in px - shared by loading, empty and drawn states. */
const H = 240

/** "2026-09-11" -> "11/09/2026", parsed by hand so no timezone shifts it. */
function dayLabel(iso: string): string {
  const [y, m, d] = iso.split("-").map(Number)
  if (!y || !m || !d) return iso
  return `${String(d).padStart(2, "0")}/${String(m).padStart(2, "0")}/${y}`
}

/** "2026-09" -> "Sep" */
function monthShort(month: string): string {
  const m = Number(month.split("-")[1])
  return MONTHS[m - 1] ?? month
}

/** "2026-09" -> "Sep 2026" */
function monthLong(month: string): string {
  const [y, m] = month.split("-").map(Number)
  if (!y || !m) return month
  return `${MONTHS[m - 1]} ${y}`
}

/** Axis-friendly money: 944000 -> "944K". The tooltip shows the full amount. */
function compactMoney(value: number): string {
  const abs = Math.abs(value)
  if (abs >= 1_000_000) return `${(value / 1_000_000).toFixed(1)}M`
  if (abs >= 1_000) return `${Math.round(value / 1_000)}K`
  return String(value)
}

function ChartBody({ children }: { children: ReactNode }) {
  return <div style={{ height: H }}>{children}</div>
}

function ChartLoading() {
  return (
    <div className="flex items-center justify-center" style={{ height: H }}>
      <Spinner />
    </div>
  )
}

function ChartEmpty({ children }: { children: ReactNode }) {
  return (
    <div
      className="flex items-center justify-center px-4 text-center text-sm text-gray-400"
      style={{ height: H }}
    >
      {children}
    </div>
  )
}

/* ------------------------------------------------------------------ */
/* 1. Today's attendance - data already in the dashboard response.     */
/* ------------------------------------------------------------------ */

type TodayAttendance = DashboardData["today_attendance"]

/** Same four colours the old text rows used as dots. */
const STATUS_SERIES = [
  { key: "present", name: "Present", color: "#22c55e" },
  { key: "absent", name: "Absent", color: "#ef4444" },
  { key: "late", name: "Late", color: "#eab308" },
  { key: "leave", name: "Leave", color: "#a855f7" },
] as const

export function AttendanceDonutCard({ summary }: { summary: TodayAttendance | undefined }) {
  const total = summary?.total ?? 0
  const data = STATUS_SERIES.map((s) => ({ name: s.name, value: summary?.[s.key] ?? 0 }))
  const presentRate = total > 0 ? Math.round(((summary?.present ?? 0) / total) * 100) : 0

  return (
    <Card>
      <CardHeader className="flex items-center justify-between gap-3 flex-wrap">
        <div className="flex items-center gap-2">
          <ClipboardCheck className="w-5 h-5 text-blue-600" />
          <h2 className="font-semibold">Today&apos;s Attendance</h2>
        </div>
        {/* Headline in the header rather than overlaid on the donut: the
            pie shifts for its legend, so a centred label would not sit in
            the hole at every size. */}
        {total > 0 && (
          <span className="text-xs text-gray-500">
            <span className="text-sm font-bold text-gray-900">{presentRate}%</span> present ·{" "}
            {total} marked
          </span>
        )}
      </CardHeader>
      <CardContent>
        {total === 0 ? (
          <ChartEmpty>No attendance recorded today</ChartEmpty>
        ) : (
          <ChartBody>
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie
                  data={data}
                  dataKey="value"
                  nameKey="name"
                  innerRadius="62%"
                  outerRadius="92%"
                  paddingAngle={2}
                  stroke="#fff"
                  strokeWidth={2}
                  isAnimationActive={false}
                >
                  {STATUS_SERIES.map((s) => (
                    <Cell key={s.key} fill={s.color} />
                  ))}
                </Pie>
                <Tooltip />
                <Legend iconType="circle" wrapperStyle={{ fontSize: 12 }} />
              </PieChart>
            </ResponsiveContainer>
          </ChartBody>
        )}
      </CardContent>
    </Card>
  )
}

/* ------------------------------------------------------------------ */
/* 2. Attendance trend - own endpoint, window ends on latest marked day */
/* ------------------------------------------------------------------ */

export function AttendanceTrendCard() {
  const { data, isLoading, error } = useQuery({
    queryKey: ["dashboard-attendance-trend"],
    queryFn: () => dashboardApi.attendanceTrend(30).then((r) => r.data as AttendanceTrend),
  })

  const subtitle = data
    ? `${dayLabel(data.window_start)} – ${dayLabel(data.window_end)}`
    : "Last 30 days"

  return (
    <Card>
      <CardHeader className="flex items-center justify-between gap-3 flex-wrap">
        <div className="flex items-center gap-2">
          <TrendingUp className="w-5 h-5 text-blue-600" />
          <h2 className="font-semibold">Attendance Trend</h2>
        </div>
        <span className="text-xs text-gray-500">
          {subtitle}
          {data && data.marked_days > 0 && (
            <> · {data.marked_days} of {data.points.length} days marked</>
          )}
        </span>
      </CardHeader>
      <CardContent>
        {isLoading ? (
          <ChartLoading />
        ) : error || !data || data.marked_days === 0 ? (
          <ChartEmpty>
            No attendance was marked in this window. The chart ends on the most
            recent day attendance was taken.
          </ChartEmpty>
        ) : (
          <ChartBody>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.points} margin={{ top: 8, right: 16, left: 0, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} />
                <XAxis
                  dataKey="date"
                  tick={{ fontSize: 11 }}
                  tickFormatter={(v: string) => {
                    const [, m, d] = v.split("-")
                    return `${d}/${m}`
                  }}
                  minTickGap={24}
                />
                <YAxis tick={{ fontSize: 11 }} width={44} />
                {/* No custom formatter: a stacked bar already reports every
                    segment (present / late / leave / absent) on hover, which
                    is the detail this card promises. */}
                <Tooltip labelFormatter={(v) => dayLabel(String(v))} />
                <Legend wrapperStyle={{ fontSize: 12 }} />
                <Bar dataKey="present" name="Present" fill="#22c55e" stackId="a" />
                <Bar dataKey="late" name="Late" fill="#eab308" stackId="a" />
                <Bar dataKey="leave" name="Leave" fill="#a855f7" stackId="a" />
                <Bar dataKey="absent" name="Absent" fill="#ef4444" stackId="a" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </ChartBody>
        )}
      </CardContent>
    </Card>
  )
}

/* ------------------------------------------------------------------ */
/* 3. Fee collection - billed vs collected per month                   */
/* ------------------------------------------------------------------ */

export function FeeCollectionCard() {
  const { data, isLoading, error } = useQuery({
    queryKey: ["dashboard-fee-collection"],
    queryFn: () => dashboardApi.feeCollection(12).then((r) => r.data as FeeTrend),
  })

  const hasData = (data?.points ?? []).some((p) => p.billed > 0 || p.collected > 0)
  const subtitle = data
    ? `${monthLong(data.points[0]?.month ?? "")} – ${monthLong(data.points[data.points.length - 1]?.month ?? "")}`
    : "Last 12 months"

  return (
    <Card>
      <CardHeader className="flex items-center justify-between gap-3 flex-wrap">
        <div className="flex items-center gap-2">
          <Banknote className="w-5 h-5 text-green-600" />
          <h2 className="font-semibold">Billed vs Collected</h2>
        </div>
        <span className="text-xs text-gray-500">{subtitle}</span>
      </CardHeader>
      <CardContent>
        {isLoading ? (
          <ChartLoading />
        ) : error || !data || !hasData ? (
          <ChartEmpty>No invoices or payments recorded in the last 12 months.</ChartEmpty>
        ) : (
          <ChartBody>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.points} margin={{ top: 8, right: 16, left: 0, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="month" tick={{ fontSize: 11 }} tickFormatter={monthShort} />
                <YAxis tick={{ fontSize: 11 }} tickFormatter={compactMoney} width={56} />
                <Tooltip
                  formatter={(value, name) => [
                    formatCurrency(Number(value)),
                    name === "Billed" ? "Billed (invoices due)" : "Collected (payments)",
                  ]}
                  labelFormatter={(v) => monthLong(String(v))}
                />
                <Legend wrapperStyle={{ fontSize: 12 }} />
                <Bar dataKey="billed" name="Billed" fill="#94a3b8" radius={[4, 4, 0, 0]} />
                <Bar dataKey="collected" name="Collected" fill="#16a34a" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </ChartBody>
        )}
      </CardContent>
    </Card>
  )
}

/* ------------------------------------------------------------------ */
/* 4. Enrollment - by class and by gender                              */
/* ------------------------------------------------------------------ */

const GENDER_COLORS = ["#0284c7", "#8b5cf6", "#94a3b8"]

export function EnrollmentCard() {
  const { data, isLoading, error } = useQuery({
    queryKey: ["dashboard-enrollment"],
    queryFn: () => dashboardApi.enrollment().then((r) => r.data as EnrollmentBreakdown),
  })

  return (
    <Card>
      <CardHeader className="flex items-center justify-between gap-3 flex-wrap">
        <div className="flex items-center gap-2">
          <Users className="w-5 h-5 text-blue-600" />
          <h2 className="font-semibold">Enrollment</h2>
        </div>
        <span className="text-xs text-gray-500">
          {data ? `${data.total_active} active students` : "Active students"}
        </span>
      </CardHeader>
      <CardContent>
        {isLoading ? (
          <ChartLoading />
        ) : error || !data || data.total_active === 0 ? (
          <ChartEmpty>No active students to chart yet.</ChartEmpty>
        ) : (
          <div className="grid grid-cols-1 gap-6 md:grid-cols-2">
            <div>
              <p className="mb-2 text-xs font-medium uppercase tracking-wide text-gray-500">
                By class
              </p>
              <ChartBody>
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart
                    data={data.by_class}
                    layout="vertical"
                    margin={{ top: 0, right: 24, left: 8, bottom: 0 }}
                  >
                    <CartesianGrid strokeDasharray="3 3" horizontal={false} />
                    <XAxis type="number" allowDecimals={false} tick={{ fontSize: 11 }} />
                    <YAxis
                      type="category"
                      dataKey="label"
                      tick={{ fontSize: 11 }}
                      width={88}
                    />
                    <Tooltip formatter={(value) => `${value} students`} />
                    <Bar dataKey="count" name="Students" fill="#0284c7" radius={[0, 4, 4, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </ChartBody>
            </div>

            <div>
              <p className="mb-2 text-xs font-medium uppercase tracking-wide text-gray-500">
                By gender
              </p>
              <ChartBody>
                <ResponsiveContainer width="100%" height="100%">
                  <PieChart>
                    <Pie
                      data={data.by_gender}
                      dataKey="count"
                      nameKey="label"
                      innerRadius="58%"
                      outerRadius="88%"
                      paddingAngle={2}
                      stroke="#fff"
                      strokeWidth={2}
                      isAnimationActive={false}
                    >
                      {data.by_gender.map((_, i) => (
                        <Cell key={i} fill={GENDER_COLORS[i % GENDER_COLORS.length]} />
                      ))}
                    </Pie>
                    <Tooltip formatter={(value, name) => [`${value} students`, String(name)]} />
                    <Legend iconType="circle" wrapperStyle={{ fontSize: 12 }} />
                  </PieChart>
                </ResponsiveContainer>
              </ChartBody>
            </div>
          </div>
        )}
      </CardContent>
    </Card>
  )
}
