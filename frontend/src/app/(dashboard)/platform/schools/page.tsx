"use client"

import { useMemo, useState } from "react"
import { useQuery } from "@tanstack/react-query"
import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts"
import { platformApi } from "@/lib/api"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import Input from "@/components/ui/input"
import Select from "@/components/ui/select"
import { Spinner } from "@/components/ui/spinner"
import { PermissionGate } from "@/components/permission-gate"
import { formatCurrency, formatDate } from "@/lib/utils"
import type { SubscribedSchool, SubscribedSchoolsResponse } from "@/lib/types"
import { Building2, GraduationCap, Search, TrendingUp, Wallet } from "lucide-react"

/** Statuses that still intend to pay - the same set the MRR line uses. */
const MRR_STATUSES = new Set(["trial", "active", "past_due"])

const STATUS_VARIANT: Record<string, "success" | "warning" | "danger" | "info" | "neutral"> = {
  active: "success",
  trial: "info",
  past_due: "warning",
  cancelled: "neutral",
}

const STATUS_OPTIONS = [
  { value: "", label: "All schools" },
  { value: "subscribed", label: "Subscribed only" },
  { value: "trial", label: "Trial" },
  { value: "active", label: "Active" },
  { value: "past_due", label: "Past due" },
  { value: "cancelled", label: "Cancelled" },
]

/** Chart body height in px - shared by loading, empty and drawn states. */
const CHART_H = 240

/** Bars are literal hex: Tailwind cannot see class names built at runtime. */
const SUBSCRIBED_BAR = "#2563eb"
const UNSUBSCRIBED_BAR = "#94a3b8"

/**
 * The platform's roster: every school, how many active students it runs,
 * and the date it subscribed.
 *
 * Filtering happens client-side rather than per keystroke against the API -
 * the roster is one row per school, so a search should feel instant and a
 * status flip should not cost a round trip. The summary cards are derived
 * from the same filtered rows as the table, so a card can never disagree
 * with what is on screen.
 */
function SubscribedSchoolsInner() {
  const [search, setSearch] = useState("")
  const [statusFilter, setStatusFilter] = useState("")

  const rosterQuery = useQuery({
    queryKey: ["platform-subscribed-schools"],
    queryFn: () => platformApi.subscribedSchools().then((r) => r.data as SubscribedSchoolsResponse),
  })

  // `?? []` would mint a fresh array on every render, which would in turn
  // invalidate both memos below each time - so the fallback is memoised too.
  const all = useMemo(() => rosterQuery.data?.schools ?? [], [rosterQuery.data])

  const rows = useMemo(() => {
    const needle = search.trim().toLowerCase()
    return all.filter((school) => {
      if (statusFilter === "subscribed" && !school.subscription_status) return false
      if (statusFilter && statusFilter !== "subscribed" && school.subscription_status !== statusFilter) return false
      if (!needle) return true
      return school.name.toLowerCase().includes(needle) || school.code.toLowerCase().includes(needle)
    })
  }, [all, search, statusFilter])

  const totals = useMemo(() => {
    let subscribed = 0
    let active = 0
    let mrr = 0
    for (const school of rows) {
      if (school.subscription_status) subscribed += 1
      active += school.active_students
      if (school.subscription_status && MRR_STATUSES.has(school.subscription_status)) {
        mrr += school.monthly_fee ?? 0
      }
    }
    return { subscribed, active, mrr }
  }, [rows])

  // Biggest first: the chart answers "which school is largest" at a glance.
  const chartData = useMemo(
    () =>
      [...rows]
        .sort((a, b) => b.active_students - a.active_students || a.name.localeCompare(b.name))
        .map((school) => ({
          name: school.code,
          fullName: school.name,
          students: school.active_students,
          subscribed: !!school.subscription_status,
        })),
    [rows]
  )

  if (rosterQuery.isLoading) return <Spinner />

  const onPlatform = rosterQuery.data?.total_schools ?? 0

  const stats = [
    { label: "Schools shown", value: String(rows.length), sub: `${onPlatform} on the platform`, icon: Building2, color: "bg-blue-500" },
    { label: "Subscribed", value: String(totals.subscribed), sub: "hold a subscription", icon: Wallet, color: "bg-emerald-500" },
    { label: "Active students", value: String(totals.active), sub: "across the schools shown", icon: GraduationCap, color: "bg-violet-500" },
    { label: "MRR", value: formatCurrency(totals.mrr), sub: "trial, active & past due", icon: TrendingUp, color: "bg-purple-500" },
  ]

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold">Subscribed Schools</h1>
        <p className="text-sm text-gray-500 mt-1">
          Every school on the platform with its active-student headcount and the date it subscribed. A
          school that has never been signed up to a plan still appears - with no date - because an
          unbilled tenant is the row worth noticing, not hiding.
        </p>
      </div>

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        {stats.map((s) => (
          <Card key={s.label} className="h-full">
            <CardContent className="flex items-center gap-3 py-4">
              <div className={`${s.color} p-2.5 rounded-lg shrink-0`}>
                <s.icon className="w-4 h-4 text-white" />
              </div>
              <div className="min-w-0">
                <p className="text-lg font-bold leading-tight truncate">{s.value}</p>
                <p className="text-xs text-gray-500">{s.label}</p>
                <p className="text-[11px] text-gray-400 truncate">{s.sub}</p>
              </div>
            </CardContent>
          </Card>
        ))}
      </div>

      {/* ------------------------- headcount chart ------------------------- */}
      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <GraduationCap className="w-5 h-5 text-violet-600" />
            <h2 className="font-semibold">Active Students by School</h2>
          </div>
        </CardHeader>
        <CardContent>
          {chartData.length === 0 ? (
            <div style={{ height: CHART_H }} className="flex items-center justify-center text-sm text-gray-400">
              No schools match the current filter
            </div>
          ) : (
            <div style={{ height: CHART_H }}>
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={chartData} layout="vertical" margin={{ top: 8, right: 24, left: 8, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" horizontal={false} />
                  <XAxis type="number" allowDecimals={false} tick={{ fontSize: 11 }} />
                  <YAxis type="category" dataKey="name" tick={{ fontSize: 11 }} width={84} />
                  {/* The code alone is terse on the axis, so the hover names
                      the school in full alongside the count. */}
                  <Tooltip
                    formatter={(value) => [`${value}`, "Active students"]}
                    labelFormatter={(_, payload) => payload?.[0]?.payload?.fullName ?? ""}
                  />
                  <Bar dataKey="students" name="Active students" radius={[0, 4, 4, 0]} isAnimationActive={false}>
                    {chartData.map((bar) => (
                      <Cell key={bar.name} fill={bar.subscribed ? SUBSCRIBED_BAR : UNSUBSCRIBED_BAR} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
          <p className="text-xs text-gray-400 mt-2">
            <span className="inline-block w-2 h-2 rounded-sm align-middle mr-1" style={{ background: SUBSCRIBED_BAR }} />
            subscribed
            <span className="inline-block w-2 h-2 rounded-sm align-middle ml-3 mr-1" style={{ background: UNSUBSCRIBED_BAR }} />
            no subscription yet
          </p>
        </CardContent>
      </Card>

      {/* --------------------------- the roster --------------------------- */}
      <Card>
        <CardHeader className="flex flex-row items-center justify-between gap-3 flex-wrap">
          <div className="flex items-center gap-2">
            <Building2 className="w-5 h-5 text-blue-600" />
            <h2 className="font-semibold">Schools</h2>
            <span className="text-xs text-gray-400">
              {rows.length} of {onPlatform}
            </span>
          </div>
          <div className="flex items-center gap-2 w-full sm:w-auto">
            <div className="relative flex-1 sm:flex-none sm:w-56">
              <Search className="w-4 h-4 text-gray-400 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
              <Input
                aria-label="Search schools"
                placeholder="Search name or code"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                className="pl-9"
              />
            </div>
            <Select
              aria-label="Filter by subscription status"
              options={STATUS_OPTIONS}
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="w-44"
            />
          </div>
        </CardHeader>
        <CardContent className="p-0">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[820px]">
              <thead className="bg-gray-50 border-b">
                <tr>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">School</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Plan</th>
                  <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Active Students</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Subscribed On</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Status</th>
                  <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Monthly Fee</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {rows.map((school) => (
                  <RosterRow key={school.school_id} school={school} />
                ))}
                {rows.length === 0 && (
                  <tr>
                    <td colSpan={6} className="px-6 py-10 text-center text-sm text-gray-400">
                      {all.length === 0
                        ? "No schools on the platform yet."
                        : "No schools match your search or filter."}
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </CardContent>
      </Card>
    </div>
  )
}

function RosterRow({ school }: { school: SubscribedSchool }) {
  const subscribed = !!school.subscription_status
  return (
    <tr className="hover:bg-gray-50">
      <td className="px-6 py-3">
        <p className="text-sm font-medium">
          {school.name}
          {!school.is_active && (
            <Badge variant="danger">
              <span className="ml-1">Suspended</span>
            </Badge>
          )}
        </p>
        <p className="text-xs text-gray-500 font-mono">{school.code}</p>
      </td>
      <td className="px-6 py-3 text-sm text-gray-600">{school.plan_name ?? <span className="text-gray-400">-</span>}</td>
      <td className="px-6 py-3 text-sm text-right font-medium">
        {school.active_students}
        {school.total_students !== school.active_students && (
          <span className="text-gray-400 font-normal"> / {school.total_students}</span>
        )}
      </td>
      <td className="px-6 py-3 text-sm text-gray-600">
        {subscribed ? (
          formatDate(school.start_date)
        ) : (
          <span className="text-gray-400">Not subscribed</span>
        )}
      </td>
      <td className="px-6 py-3">
        {subscribed ? (
          <Badge variant={STATUS_VARIANT[school.subscription_status ?? ""] ?? "neutral"}>
            {school.subscription_status_label}
          </Badge>
        ) : (
          <Badge variant="neutral">No subscription</Badge>
        )}
      </td>
      <td className="px-6 py-3 text-sm text-gray-600 text-right font-medium">
        {subscribed ? formatCurrency(school.monthly_fee) : <span className="text-gray-400">-</span>}
      </td>
    </tr>
  )
}

export default function SubscribedSchoolsPage() {
  return (
    <PermissionGate superOnly>
      <SubscribedSchoolsInner />
    </PermissionGate>
  )
}
