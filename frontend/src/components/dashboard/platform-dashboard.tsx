"use client"

import Link from "next/link"
import { useQuery } from "@tanstack/react-query"
import { platformApi } from "@/lib/api"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { formatCurrency } from "@/lib/utils"
import type { PlatformDashboard as PlatformDashboardData } from "@/lib/types"
import {
  AlertTriangle,
  BadgeCheck,
  Banknote,
  Building2,
  CheckCircle2,
  Megaphone,
  Receipt,
  TrendingUp,
  UserCog,
} from "lucide-react"

/** The jobs the platform starts from the dashboard. */
const QUICK_ACTIONS = [
  { key: "tenants", label: "Manage tenants", href: "/schools", icon: Building2 },
  { key: "subs", label: "Plans & subscriptions", href: "/platform/subscriptions", icon: BadgeCheck },
  { key: "billing", label: "Generate this month's invoices", href: "/platform/billing", icon: Receipt },
  { key: "payments", label: "Record a payment", href: "/platform/payments", icon: Banknote },
  { key: "users", label: "Platform users", href: "/platform/users", icon: UserCog },
  { key: "support", label: "Support tickets", href: "/platform/support", icon: Megaphone },
]

const SUB_VARIANT: Record<string, "success" | "warning" | "danger" | "info" | "neutral"> = {
  active: "success",
  trial: "info",
  past_due: "warning",
  cancelled: "neutral",
}

const INV_VARIANT: Record<string, "success" | "warning" | "danger" | "info" | "neutral"> = {
  paid: "success",
  pending: "info",
  overdue: "danger",
  waived: "neutral",
}

/**
 * The Platform Super Admin's landing page: the whole business at a glance -
 * tenants and their suspension state, MRR, money owed and money received,
 * open tickets and the platform's own staff.
 *
 * Everything here is read-only - each number links to the page that does the
 * actual work. No school-owned academic data appears on this screen at all.
 */
export function PlatformDashboard() {
  const { data, isLoading, isError } = useQuery({
    queryKey: ["platform-dashboard"],
    queryFn: () => platformApi.dashboard().then((r) => r.data as PlatformDashboardData),
    refetchOnWindowFocus: false,
  })

  if (isLoading && !data) return <Spinner />
  if (isError || !data) {
    return (
      <Card>
        <CardContent className="py-10 text-center text-sm text-gray-500">
          The platform dashboard could not be loaded yet - try refreshing.
        </CardContent>
      </Card>
    )
  }

  const stats = [
    { label: "Tenants", value: data.tenants_total, icon: Building2, color: "bg-blue-500", href: "/schools" },
    { label: "Active Tenants", value: data.tenants_active, icon: CheckCircle2, color: "bg-green-500", href: "/schools" },
    { label: "MRR", value: formatCurrency(data.mrr), icon: TrendingUp, color: "bg-purple-500", href: "/platform/subscriptions" },
    { label: "Overdue", value: formatCurrency(data.overdue_amount), icon: AlertTriangle, color: "bg-rose-500", href: "/platform/billing" },
    { label: "Unpaid Invoices", value: data.unpaid_count, icon: Receipt, color: "bg-amber-500", href: "/platform/billing" },
    { label: "Paid This Month", value: formatCurrency(data.paid_this_month), icon: Banknote, color: "bg-emerald-500", href: "/platform/payments" },
    { label: "Open Tickets", value: data.open_tickets, icon: Megaphone, color: "bg-indigo-500", href: "/platform/support" },
    { label: "Platform Users", value: data.platform_users, icon: UserCog, color: "bg-cyan-500", href: "/platform/users" },
  ]

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-gray-900">Platform</h1>
          <p className="text-sm text-gray-500 mt-1">
            {data.tenants_total} tenant{data.tenants_total === 1 ? "" : "s"}
            {data.tenants_suspended > 0
              ? `, ${data.tenants_suspended} suspended`
              : ", all active"}
            {data.overdue_count > 0
              ? ` · ${data.overdue_count} invoice${data.overdue_count === 1 ? "" : "s"} overdue`
              : " · nothing overdue"}
          </p>
        </div>
        <Badge variant="info">Platform Super Admin</Badge>
      </div>

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        {stats.map((s) => (
          <Link key={s.label} href={s.href}>
            <Card className="hover:shadow-sm transition-shadow h-full">
              <CardContent className="flex items-center gap-3 py-4">
                <div className={`${s.color} p-2.5 rounded-lg shrink-0`}>
                  <s.icon className="w-4 h-4 text-white" />
                </div>
                <div className="min-w-0">
                  <p className="text-lg font-bold leading-tight truncate">{s.value}</p>
                  <p className="text-xs text-gray-500">{s.label}</p>
                </div>
              </CardContent>
            </Card>
          </Link>
        ))}
      </div>

      <div className="grid lg:grid-cols-3 gap-6">
        <Card className="lg:col-span-2">
          <CardHeader>
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Building2 className="w-5 h-5 text-blue-600" />
                <h2 className="font-semibold">Tenants at a Glance</h2>
              </div>
              <Link href="/schools" className="text-sm text-blue-600 hover:underline">
                View all
              </Link>
            </div>
          </CardHeader>
          <CardContent className="p-0">
            <div className="overflow-x-auto">
              <table className="w-full min-w-[640px]">
                <thead className="bg-gray-50 border-b">
                  <tr>
                    <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">School</th>
                    <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Plan</th>
                    <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Subscription</th>
                    <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Students</th>
                    <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Last Invoice</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-100">
                  {data.schools.map((row) => (
                    <tr key={row.id} className="hover:bg-gray-50">
                      <td className="px-6 py-3">
                        <p className="text-sm font-medium">{row.name}</p>
                        <p className="text-xs text-gray-500 font-mono">
                          {row.code}
                          {!row.is_active && (
                            <span className="ml-2 text-red-500 font-sans">suspended</span>
                          )}
                        </p>
                      </td>
                      <td className="px-6 py-3 text-sm text-gray-600">
                        {row.plan_name ?? <span className="text-gray-400">no subscription</span>}
                        {row.monthly_fee != null && (
                          <p className="text-xs text-gray-400">{formatCurrency(row.monthly_fee)}/mo</p>
                        )}
                      </td>
                      <td className="px-6 py-3">
                        {row.subscription_status ? (
                          <Badge variant={SUB_VARIANT[row.subscription_status] ?? "neutral"}>
                            {row.subscription_status.replace(/_/g, " ")}
                          </Badge>
                        ) : (
                          <span className="text-xs text-gray-400">-</span>
                        )}
                      </td>
                      <td className="px-6 py-3 text-sm text-gray-600 text-right">{row.students}</td>
                      <td className="px-6 py-3 text-right">
                        {row.last_invoice_status ? (
                          <Badge variant={INV_VARIANT[row.last_invoice_status] ?? "neutral"}>
                            {row.last_invoice_status}
                          </Badge>
                        ) : (
                          <span className="text-xs text-gray-400">-</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </CardContent>
        </Card>

        <div className="space-y-6">
          <Card>
            <CardHeader>
              <div className="flex items-center gap-2">
                <Receipt className="w-5 h-5 text-amber-600" />
                <h2 className="font-semibold">Money Owed</h2>
              </div>
            </CardHeader>
            <CardContent className="space-y-1">
              <p className="text-3xl font-bold text-rose-700">{formatCurrency(data.overdue_amount)}</p>
              <p className="text-xs text-gray-500">
                {data.overdue_count} overdue of {data.unpaid_count} unpaid invoice
                {data.unpaid_count === 1 ? "" : "s"} ({formatCurrency(data.unpaid_amount)} total) - overdue
                is computed from the due date, so it never needs a cron job
              </p>
              <Link href="/platform/billing" className="inline-block text-sm text-blue-600 hover:underline pt-2">
                Open billing
              </Link>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <div className="flex items-center gap-2">
                <Megaphone className="w-5 h-5 text-purple-600" />
                <h2 className="font-semibold">Quick Actions</h2>
              </div>
            </CardHeader>
            <CardContent className="flex flex-col gap-2">
              {QUICK_ACTIONS.map((a) => (
                <Link
                  key={a.key}
                  href={a.href}
                  className="flex items-center gap-2 rounded-lg border border-gray-300 bg-white px-3 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50 transition-colors"
                >
                  <a.icon className="w-4 h-4 text-gray-500" />
                  {a.label}
                </Link>
              ))}
            </CardContent>
          </Card>
        </div>
      </div>

      <p className="flex items-center gap-2 text-xs text-gray-400">
        <CheckCircle2 className="w-3.5 h-3.5" />
        Invoices and payments are never deleted - a bill is settled or waived, a subscription is cancelled,
        and suspension (the kill switch on the Tenants page) stops a school&apos;s logins outright. This screen
        never shows a school&apos;s academic data; it belongs to each school&apos;s own portal.
      </p>
    </div>
  )
}
