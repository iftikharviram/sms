"use client"

import Link from "next/link"
import { useState } from "react"
import { useQuery } from "@tanstack/react-query"
import { accountantApi, financialApprovalsApi } from "@/lib/api"
import { usePermission } from "@/lib/auth"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import Select from "@/components/ui/select"
import { Spinner } from "@/components/ui/spinner"
import { formatCurrency, formatDate } from "@/lib/utils"
import type { AccountantDashboard } from "@/lib/types"
import {
  AlertTriangle,
  ArrowDownRight,
  ArrowUpRight,
  BadgeCheck,
  Banknote,
  BarChart3,
  CalendarDays,
  CreditCard,
  Landmark,
  TrendingUp,
  Wallet,
} from "lucide-react"

const PERIODS = [
  { value: "today", label: "Today" },
  { value: "yesterday", label: "Yesterday" },
  { value: "this_week", label: "This Week" },
  { value: "this_month", label: "This Month" },
  { value: "this_year", label: "This Year" },
  { value: "custom", label: "Custom Range" },
]

/**
 * The money picture an accountant (or a read-only principal) needs right after
 * login: what came in, what went out, what is still owed, what is in the cash
 * box and the bank, and what is waiting on an approval - plus the buttons that
 * start the day's work. Every action is filtered by the login's permissions,
 * so a principal sees the same page with the write controls gone.
 */
export function AccountantDashboard() {
  const { can, isPrincipal } = usePermission()
  const [period, setPeriod] = useState("this_month")
  const [fromDate, setFromDate] = useState("")
  const [toDate, setToDate] = useState("")

  const custom = period === "custom"
  const { data, isLoading, isError } = useQuery({
    queryKey: ["accountant-dashboard", period, fromDate, toDate],
    queryFn: () =>
      accountantApi
        .dashboard({
          period,
          from_date: custom ? fromDate : undefined,
          to_date: custom ? toDate : undefined,
        })
        .then((r) => r.data as AccountantDashboard),
    refetchOnWindowFocus: false,
    enabled: !custom || (!!fromDate && !!toDate),
  })

  const { data: pending } = useQuery({
    queryKey: ["financial-approvals", "pending-count"],
    queryFn: () => financialApprovalsApi.pendingCount().then((r) => r.data as { pending: number }),
  })

  if (isLoading && !data) return <Spinner />
  if (isError || !data) {
    return (
      <Card>
        <CardContent className="py-10 text-center text-sm text-gray-500">
          The financial dashboard could not be loaded yet - try refreshing.
        </CardContent>
      </Card>
    )
  }

  const stats = [
    { label: "Today's Collection", value: formatCurrency(data.today_fee_collection), icon: Banknote, color: "bg-green-500", href: "/fees" },
    { label: "Monthly Collection", value: formatCurrency(data.monthly_fee_collection), icon: Wallet, color: "bg-emerald-500", href: "/fees" },
    { label: "Outstanding Fees", value: formatCurrency(data.outstanding_fees), icon: AlertTriangle, color: "bg-red-500", href: "/fee-defaulters" },
    { label: "Today's Expenses", value: formatCurrency(data.today_expenses), icon: CreditCard, color: "bg-orange-500", href: "/expenses" },
    { label: "Monthly Expenses", value: formatCurrency(data.monthly_expenses), icon: TrendingUp, color: "bg-amber-500", href: "/expenses" },
    { label: "Salary Payable", value: formatCurrency(data.salary_payable), icon: Banknote, color: "bg-purple-500", href: "/payroll" },
    { label: "Cash in Hand", value: formatCurrency(data.cash_in_hand), icon: Wallet, color: "bg-blue-500", href: "/cash-book" },
    { label: "Bank Balance", value: formatCurrency(data.bank_balance), icon: Landmark, color: "bg-indigo-500", href: "/bank" },
  ]

  const quickActions = data.quick_actions.filter((a) => can(a.perm))

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-gray-900">
            {isPrincipal ? "Financial Overview" : "Accountant Dashboard"}
          </h1>
          <p className="text-sm text-gray-500 mt-1">
            {data.period.label} · Income {formatCurrency(data.period.income)} · Expenses{" "}
            {formatCurrency(data.period.expenses)}
          </p>
        </div>
        <div className="flex flex-wrap items-end gap-3">
          <Select
            label="Period"
            options={PERIODS}
            value={period}
            onChange={(e) => setPeriod(e.target.value)}
            className="w-44"
            aria-label="Dashboard period"
          />
          {custom && (
            <>
              <input
                type="date"
                aria-label="From date"
                value={fromDate}
                onChange={(e) => setFromDate(e.target.value)}
                className="rounded-lg border border-gray-300 px-3 py-2 text-sm shadow-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
              />
              <input
                type="date"
                aria-label="To date"
                value={toDate}
                onChange={(e) => setToDate(e.target.value)}
                className="rounded-lg border border-gray-300 px-3 py-2 text-sm shadow-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
              />
            </>
          )}
        </div>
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
                  <p className="text-xs text-gray-500 truncate">{s.label}</p>
                </div>
              </CardContent>
            </Card>
          </Link>
        ))}
      </div>

      {/* Single column below lg: the first card is a `lg:col-span-2` feature
          panel with its own inner 2-up figures - halving it on a phone would
          squeeze both. */}
      <div className="grid lg:grid-cols-3 gap-6">
        <Card className="lg:col-span-2">
          <CardHeader>
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <CalendarDays className="w-5 h-5 text-blue-600" />
                <h2 className="font-semibold">{data.period.label}</h2>
              </div>
              <Badge variant={data.period.net >= 0 ? "success" : "danger"}>
                Net {formatCurrency(data.period.net)}
              </Badge>
            </div>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="grid grid-cols-2 gap-4">
              <div className="rounded-lg bg-green-50 p-3">
                <p className="text-xs text-green-700 flex items-center gap-1">
                  <ArrowUpRight className="w-3.5 h-3.5" /> Income
                </p>
                <p className="text-xl font-bold text-green-700">{formatCurrency(data.period.income)}</p>
              </div>
              <div className="rounded-lg bg-red-50 p-3">
                <p className="text-xs text-red-700 flex items-center gap-1">
                  <ArrowDownRight className="w-3.5 h-3.5" /> Expenses
                </p>
                <p className="text-xl font-bold text-red-700">{formatCurrency(data.period.expenses)}</p>
              </div>
            </div>

            <div>
              <p className="text-xs font-medium text-gray-500 uppercase mb-2">Where income came from</p>
              <div className="space-y-1.5">
                {data.income_breakdown.map((row) => (
                  <div key={row.label} className="flex items-center justify-between text-sm">
                    <span className="text-gray-600">{row.label}</span>
                    <span className="font-medium">{formatCurrency(row.amount)}</span>
                  </div>
                ))}
              </div>
            </div>

            <div>
              <p className="text-xs font-medium text-gray-500 uppercase mb-2">Where money went</p>
              <div className="space-y-1.5">
                {data.expense_breakdown.length ? (
                  data.expense_breakdown.map((row) => (
                    <div key={`${row.label}-${row.kind ?? ""}`} className="flex items-center justify-between text-sm">
                      <span className="text-gray-600">{row.label}</span>
                      <span className="font-medium">{formatCurrency(row.amount)}</span>
                    </div>
                  ))
                ) : (
                  <p className="text-sm text-gray-400">No expenses in this period</p>
                )}
              </div>
            </div>
          </CardContent>
        </Card>

        <div className="space-y-6">
          <Card>
            <CardHeader>
              <div className="flex items-center gap-2">
                <BarChart3 className="w-5 h-5 text-purple-600" />
                <h2 className="font-semibold">Quick Actions</h2>
              </div>
            </CardHeader>
            <CardContent className="flex flex-col gap-2">
              {quickActions.length ? (
                quickActions.map((a) => (
                  <Link
                    key={a.key}
                    href={a.href}
                    className="rounded-lg border border-gray-300 bg-white px-3 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50 transition-colors"
                  >
                    {a.label}
                  </Link>
                ))
              ) : (
                <p className="text-sm text-gray-400">No actions available for your role</p>
              )}
              {(pending?.pending ?? data.pending_approvals) > 0 && (
                <Link
                  href="/approvals"
                  className="inline-flex items-center justify-center gap-2 rounded-lg bg-amber-50 border border-amber-200 px-3 py-2 text-sm font-medium text-amber-800 hover:bg-amber-100 transition-colors"
                >
                  <BadgeCheck className="w-4 h-4" />
                  {pending?.pending ?? data.pending_approvals} awaiting approval
                </Link>
              )}
            </CardContent>
          </Card>
        </div>
      </div>

      <Card>
        <CardHeader>
          <div className="flex items-center justify-between">
            <h2 className="font-semibold">Recent Transactions</h2>
            <Link href="/transactions" className="text-sm text-blue-600 hover:underline">
              View all
            </Link>
          </div>
        </CardHeader>
        <CardContent className="p-0 overflow-x-auto">
          <table className="w-full">
            <thead className="bg-gray-50 border-b">
              <tr>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Date</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Description</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Account</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Type</th>
                <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Amount</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {data.recent_transactions.length ? (
                data.recent_transactions.map((row) => (
                  <tr key={row.id} className="hover:bg-gray-50">
                    <td className="px-6 py-3 text-sm text-gray-500">{formatDate(row.txn_date)}</td>
                    <td className="px-6 py-3 text-sm">{row.description || row.category || "-"}</td>
                    <td className="px-6 py-3 text-sm text-gray-500">{row.account_name || "-"}</td>
                    <td className="px-6 py-3 text-sm">
                      <Badge variant={row.direction === "debit" ? "success" : "danger"}>
                        {row.direction === "debit" ? "In" : "Out"}
                      </Badge>
                    </td>
                    <td
                      className={`px-6 py-3 text-sm text-right font-medium ${
                        row.direction === "debit" ? "text-green-600" : "text-red-600"
                      }`}
                    >
                      {row.direction === "debit" ? "+" : "-"}
                      {formatCurrency(row.amount)}
                    </td>
                  </tr>
                ))
              ) : (
                <tr>
                  <td colSpan={5} className="px-6 py-8 text-center text-sm text-gray-500">
                    No ledger entries yet
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </CardContent>
      </Card>

      <div className="flex items-center gap-2 text-xs text-gray-400">
        <AlertTriangle className="w-3.5 h-3.5" />
        Every fee collection and expense recorded here posts to the double-entry ledger automatically.
      </div>
    </div>
  )
}
