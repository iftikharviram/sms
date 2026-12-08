"use client"

import { useQuery } from "@tanstack/react-query"
import { useState } from "react"
import { financialApi } from "@/lib/api"
import { usePermission } from "@/lib/auth"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Input from "@/components/ui/input"
import Select from "@/components/ui/select"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { formatCurrency, formatDate, formatDateTime } from "@/lib/utils"
import type { AccountantTransaction, AuditLogRow, FinancialAccount } from "@/lib/types"
import { ArrowLeftRight, History, Search } from "lucide-react"
import { PermissionGate } from "@/components/permission-gate"

const SOURCE_TYPES = [
  { value: "", label: "All Sources" },
  { value: "fee_payment", label: "Fee Collection" },
  { value: "income", label: "Other Income" },
  { value: "expense", label: "Expense" },
  { value: "salary_payment", label: "Salary Payment" },
  { value: "transfer", label: "Transfer" },
]

const STATUSES = [
  { value: "", label: "Any Status" },
  { value: "posted", label: "Posted" },
  { value: "reversed", label: "Reversed" },
]

/**
 * The double-entry ledger itself: one row per account movement, with the
 * source that created it, who entered it and whether it still stands. The
 * Audit Log tab shows who changed what - available only to roles holding
 * `view_audit_log`.
 */
function TransactionsPageInner() {
  const { can } = usePermission()
  const [tab, setTab] = useState<"ledger" | "audit">("ledger")
  const [accountFilter, setAccountFilter] = useState("")
  const [sourceFilter, setSourceFilter] = useState("")
  const [statusFilter, setStatusFilter] = useState("")
  const [fromDate, setFromDate] = useState("")
  const [toDate, setToDate] = useState("")
  const [search, setSearch] = useState("")

  const { data: accounts } = useQuery({
    queryKey: ["financial-accounts"],
    queryFn: () => financialApi.accounts.list().then((r) => r.data as FinancialAccount[]),
  })

  const { data: rows, isLoading } = useQuery({
    queryKey: ["financial-transactions", accountFilter, sourceFilter, statusFilter, fromDate, toDate, search],
    queryFn: () =>
      financialApi
        .transactions({
          account_id: accountFilter ? Number(accountFilter) : undefined,
          source_type: sourceFilter || undefined,
          status: statusFilter || undefined,
          from_date: fromDate || undefined,
          to_date: toDate || undefined,
          search: search || undefined,
          limit: 300,
        })
        .then((r) => r.data as AccountantTransaction[]),
  })

  const { data: auditRows, isLoading: loadingAudit } = useQuery({
    queryKey: ["financial-audit-logs"],
    queryFn: () => financialApi.auditLogs({ limit: 200 }).then((r) => r.data as AuditLogRow[]),
    enabled: tab === "audit" && can("view_audit_log"),
  })

  const totalIn = (rows || []).filter((r) => r.direction === "debit" && r.status === "posted").reduce((s, r) => s + Number(r.amount), 0)
  const totalOut = (rows || []).filter((r) => r.direction === "credit" && r.status === "posted").reduce((s, r) => s + Number(r.amount), 0)

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold">Financial Transactions</h1>
        <p className="text-sm text-gray-500 mt-1">
          Every money movement in one ledger - fee collections, income, expenses, salaries and transfers
        </p>
      </div>

      <div className="flex gap-2">
        <button
          onClick={() => setTab("ledger")}
          className={`rounded-lg px-4 py-2 text-sm font-medium ${tab === "ledger" ? "bg-blue-600 text-white" : "bg-gray-100 text-gray-700 hover:bg-gray-200"}`}
        >
          <ArrowLeftRight className="w-4 h-4 inline mr-2" /> Ledger
        </button>
        {can("view_audit_log") && (
          <button
            onClick={() => setTab("audit")}
            className={`rounded-lg px-4 py-2 text-sm font-medium ${tab === "audit" ? "bg-blue-600 text-white" : "bg-gray-100 text-gray-700 hover:bg-gray-200"}`}
          >
            <History className="w-4 h-4 inline mr-2" /> Audit Log
          </button>
        )}
      </div>

      {tab === "ledger" ? (
        <>
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
            <Card><CardContent className="py-4"><p className="text-xs text-gray-500">Rows shown</p><p className="text-xl font-bold">{rows?.length || 0}</p></CardContent></Card>
            <Card><CardContent className="py-4"><p className="text-xs text-gray-500">Money in</p><p className="text-xl font-bold text-green-600">{formatCurrency(totalIn)}</p></CardContent></Card>
            <Card><CardContent className="py-4"><p className="text-xs text-gray-500">Money out</p><p className="text-xl font-bold text-red-600">{formatCurrency(totalOut)}</p></CardContent></Card>
            <Card><CardContent className="py-4"><p className="text-xs text-gray-500">Net</p><p className="text-xl font-bold">{formatCurrency(totalIn - totalOut)}</p></CardContent></Card>
          </div>

          <Card>
            <CardContent className="flex flex-wrap items-end gap-4 py-4">
              <div className="relative flex-1 min-w-56">
                <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
                <input
                  className="pl-10 pr-4 py-2 w-full border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                  placeholder="Search description or reference..."
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                />
              </div>
              <Select
                label="Account"
                options={[{ value: "", label: "All Accounts" }, ...(accounts || []).map((a) => ({ value: a.id, label: a.name }))]}
                value={accountFilter}
                onChange={(e) => setAccountFilter(e.target.value)}
                className="w-full sm:w-48"
              />
              <Select label="Source" options={SOURCE_TYPES} value={sourceFilter} onChange={(e) => setSourceFilter(e.target.value)} className="w-full sm:w-48" />
              <Select label="Status" options={STATUSES} value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)} className="w-full sm:w-40" />
              <Input label="From" type="date" value={fromDate} onChange={(e) => setFromDate(e.target.value)} className="w-full sm:w-40" />
              <Input label="To" type="date" value={toDate} onChange={(e) => setToDate(e.target.value)} className="w-full sm:w-40" />
            </CardContent>
          </Card>

          <Card>
            <CardContent className="p-0 overflow-x-auto">
              {isLoading ? (
                <div className="py-10"><Spinner /></div>
              ) : (
                <table className="w-full">
                  <thead className="bg-gray-50 border-b">
                    <tr>
                      <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Date</th>
                      <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Description</th>
                      <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Account</th>
                      <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Category</th>
                      <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Source</th>
                      <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">In / Out</th>
                      <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Amount</th>
                      <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Status</th>
                      <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Entered by</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y">
                    {rows?.length ? (
                      rows.map((row) => (
                        <tr key={row.id} className="hover:bg-gray-50">
                          <td className="px-6 py-3 text-sm text-gray-500">{formatDate(row.txn_date)}</td>
                          <td className="px-6 py-3 text-sm">{row.description || "-"}</td>
                          <td className="px-6 py-3 text-sm text-gray-500">{row.account_name || "-"}</td>
                          <td className="px-6 py-3 text-sm text-gray-500">{row.category || "-"}</td>
                          <td className="px-6 py-3 text-sm text-gray-500 capitalize">{(row.source_type || "-").replace("_", " ")}</td>
                          <td className="px-6 py-3">
                            <Badge variant={row.direction === "debit" ? "success" : "danger"}>
                              {row.direction === "debit" ? "In" : "Out"}
                            </Badge>
                          </td>
                          <td className={`px-6 py-3 text-sm text-right font-medium ${row.direction === "debit" ? "text-green-600" : "text-red-600"}`}>
                            {row.direction === "debit" ? "+" : "-"}{formatCurrency(row.amount)}
                          </td>
                          <td className="px-6 py-3">
                            <Badge variant={row.status === "posted" ? "neutral" : "warning"}>{row.status}</Badge>
                          </td>
                          <td className="px-6 py-3 text-sm text-gray-500">{row.entered_by_name || "-"}</td>
                        </tr>
                      ))
                    ) : (
                      <tr>
                        <td colSpan={9} className="px-6 py-10 text-center text-sm text-gray-500">
                          No transactions match these filters
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              )}
            </CardContent>
          </Card>
        </>
      ) : (
        <Card>
          <CardHeader>
            <div className="flex items-center gap-2">
              <History className="w-5 h-5 text-purple-600" />
              <h2 className="font-semibold">Audit Log</h2>
            </div>
          </CardHeader>
          <CardContent className="p-0 overflow-x-auto">
            {loadingAudit ? (
              <div className="py-10"><Spinner /></div>
            ) : (
              <table className="w-full">
                <thead className="bg-gray-50 border-b">
                  <tr>
                    <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">When</th>
                    <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Action</th>
                    <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Subject</th>
                    <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Detail</th>
                    <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Actor</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {auditRows?.length ? (
                    auditRows.map((row) => (
                      <tr key={row.id} className="hover:bg-gray-50">
                        <td className="px-6 py-3 text-sm text-gray-500 whitespace-nowrap">
                          {row.created_at ? formatDateTime(row.created_at) : "-"}
                        </td>
                        <td className="px-6 py-3 text-sm font-mono">{row.action}</td>
                        <td className="px-6 py-3 text-sm text-gray-500">
                          {row.subject_type || "-"}
                          {row.subject_id ? ` #${row.subject_id}` : ""}
                        </td>
                        <td className="px-6 py-3 text-sm">{row.detail || "-"}</td>
                        <td className="px-6 py-3 text-sm text-gray-500">{row.actor_name || "-"}</td>
                      </tr>
                    ))
                  ) : (
                    <tr>
                      <td colSpan={5} className="px-6 py-10 text-center text-sm text-gray-500">
                        Nothing recorded yet
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            )}
          </CardContent>
        </Card>
      )}
    </div>
  )
}

export default function TransactionsPage() {
  return (
    <PermissionGate codename="view_finance">
      <TransactionsPageInner />
    </PermissionGate>
  )
}
