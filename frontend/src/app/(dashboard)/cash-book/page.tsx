"use client"

import { useQuery } from "@tanstack/react-query"
import { useState } from "react"
import { financialApi } from "@/lib/api"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Input from "@/components/ui/input"
import Select from "@/components/ui/select"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { formatCurrency, formatDate } from "@/lib/utils"
import type { CashBook } from "@/lib/types"
import { BookOpen, ArrowLeftRight } from "lucide-react"
import { PermissionGate } from "@/components/permission-gate"

const PERIODS = [
  { value: "today", label: "Today" },
  { value: "yesterday", label: "Yesterday" },
  { value: "this_week", label: "This Week" },
  { value: "this_month", label: "This Month" },
  { value: "this_year", label: "This Year" },
  { value: "custom", label: "Custom Range" },
]

/**
 * The cash book: opening balance, every rupee in, every rupee out and the
 * running close - straight off the double-entry ledger, so it can never drift
 * from what was actually recorded.
 */
function CashBookPageInner() {
  const [period, setPeriod] = useState("this_month")
  const [fromDate, setFromDate] = useState("")
  const [toDate, setToDate] = useState("")
  const custom = period === "custom"

  const { data: book, isLoading } = useQuery({
    queryKey: ["cash-book", period, fromDate, toDate],
    queryFn: () =>
      financialApi
        .cashBook({
          period,
          from_date: custom ? fromDate : undefined,
          to_date: custom ? toDate : undefined,
        })
        .then((r) => r.data as CashBook),
    enabled: !custom || (!!fromDate && !!toDate),
  })

  let running = book ? Number(book.opening_balance) : 0

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">Cash Book</h1>
          <p className="text-sm text-gray-500 mt-1">
            {book ? `${formatDate(book.from_date)} to ${formatDate(book.to_date)}` : "Cash in hand, movement by movement"}
          </p>
        </div>
        <div className="flex flex-wrap items-end gap-3">
          <Select label="Period" options={PERIODS} value={period} onChange={(e) => setPeriod(e.target.value)} className="w-44" />
          {custom && (
            <>
              <Input label="From" type="date" value={fromDate} onChange={(e) => setFromDate(e.target.value)} className="w-40" />
              <Input label="To" type="date" value={toDate} onChange={(e) => setToDate(e.target.value)} className="w-40" />
            </>
          )}
        </div>
      </div>

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <Card><CardContent className="py-4"><p className="text-xs text-gray-500">Opening balance</p><p className="text-xl font-bold">{formatCurrency(book?.opening_balance)}</p></CardContent></Card>
        <Card><CardContent className="py-4"><p className="text-xs text-gray-500">Receipts (in)</p><p className="text-xl font-bold text-green-600">{formatCurrency(book?.receipts)}</p></CardContent></Card>
        <Card><CardContent className="py-4"><p className="text-xs text-gray-500">Payments (out)</p><p className="text-xl font-bold text-red-600">{formatCurrency(book?.payments)}</p></CardContent></Card>
        <Card><CardContent className="py-4"><p className="text-xs text-gray-500">Closing balance</p><p className="text-xl font-bold text-blue-700">{formatCurrency(book?.closing_balance)}</p></CardContent></Card>
      </div>

      <div className="flex items-start gap-3 rounded-lg border border-gray-200 bg-gray-50 px-4 py-3 text-sm text-gray-600">
        <ArrowLeftRight className="w-4 h-4 shrink-0 mt-0.5" />
        <span>
          A cash deposit into the bank appears here as money OUT and in the bank book as money IN -
          a transfer, never income.
        </span>
      </div>

      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <BookOpen className="w-5 h-5 text-blue-600" />
            <h2 className="font-semibold">Entries</h2>
          </div>
        </CardHeader>
        <CardContent className="p-0 overflow-x-auto">
          {isLoading ? (
            <div className="py-10"><Spinner /></div>
          ) : (
            <table className="w-full">
              <thead className="bg-gray-50 border-b">
                <tr>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Date</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Description</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Category</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Method</th>
                  <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">In</th>
                  <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Out</th>
                  <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Balance</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                <tr className="bg-gray-50/60">
                  <td colSpan={6} className="px-6 py-2 text-sm font-medium text-gray-600">Opening balance</td>
                  <td className="px-6 py-2 text-sm text-right font-medium">{formatCurrency(book?.opening_balance)}</td>
                </tr>
                {book?.rows.length ? (
                  book.rows.map((row) => {
                    running += row.direction === "debit" ? Number(row.amount) : -Number(row.amount)
                    return (
                      <tr key={row.id} className="hover:bg-gray-50">
                        <td className="px-6 py-3 text-sm text-gray-500">{formatDate(row.txn_date)}</td>
                        <td className="px-6 py-3 text-sm">{row.description || "-"}</td>
                        <td className="px-6 py-3 text-sm text-gray-500">{row.category || "-"}</td>
                        <td className="px-6 py-3 text-sm capitalize">{row.payment_method || "-"}</td>
                        <td className="px-6 py-3 text-sm text-right text-green-600">
                          {row.direction === "debit" ? formatCurrency(row.amount) : "-"}
                        </td>
                        <td className="px-6 py-3 text-sm text-right text-red-600">
                          {row.direction === "credit" ? formatCurrency(row.amount) : "-"}
                        </td>
                        <td className="px-6 py-3 text-sm text-right font-medium">{formatCurrency(running)}</td>
                      </tr>
                    )
                  })
                ) : (
                  <tr>
                    <td colSpan={7} className="px-6 py-10 text-center text-sm text-gray-500">
                      No cash movement in this period
                    </td>
                  </tr>
                )}
                <tr className="bg-blue-50">
                  <td colSpan={6} className="px-6 py-3 text-sm font-semibold text-blue-900">Closing balance</td>
                  <td className="px-6 py-3 text-sm text-right font-semibold text-blue-900">{formatCurrency(book?.closing_balance)}</td>
                </tr>
              </tbody>
            </table>
          )}
        </CardContent>
      </Card>

      {book && Math.abs(Number(book.closing_balance) - (Number(book.opening_balance) + Number(book.receipts) - Number(book.payments))) > 0.01 && (
        <div className="flex items-center gap-2 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          <Badge variant="danger">Check</Badge>
          Opening + receipts − payments does not equal the closing balance.
        </div>
      )}
    </div>
  )
}

export default function CashBookPage() {
  return (
    <PermissionGate codename="view_finance">
      <CashBookPageInner />
    </PermissionGate>
  )
}
