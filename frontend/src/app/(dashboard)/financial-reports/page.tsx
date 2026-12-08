"use client"

import { useQuery } from "@tanstack/react-query"
import { useState } from "react"
import { FINANCIAL_REPORTS, financialReportsApi, type FinancialReportId } from "@/lib/api"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import Select from "@/components/ui/select"
import { Spinner } from "@/components/ui/spinner"
import { formatCurrency, formatDate, formatDateTime, downloadBlob, apiErrorMessage } from "@/lib/utils"
import type { FinancialReportData } from "@/lib/types"
import { BarChart3, FileDown, FileSpreadsheet, Printer } from "lucide-react"
import { toast } from "sonner"
import { PermissionGate } from "@/components/permission-gate"

const PERIODS = [
  { value: "today", label: "Today" },
  { value: "yesterday", label: "Yesterday" },
  { value: "this_week", label: "This Week" },
  { value: "last_week", label: "Last Week" },
  { value: "this_month", label: "This Month" },
  { value: "last_month", label: "Last Month" },
  { value: "this_year", label: "This Year" },
  { value: "custom", label: "Custom Range" },
]

const isNumeric = (value: unknown) => typeof value === "number"

/**
 * The ten financial reports, filterable by any period (including a custom
 * range), each printable as PDF or downloadable as Excel - the same rows on
 * screen, straight from the ledger.
 */
function FinancialReportsPageInner() {
  const [report, setReport] = useState<FinancialReportId>("daily-collection")
  const [period, setPeriod] = useState("this_month")
  const [fromDate, setFromDate] = useState("")
  const [toDate, setToDate] = useState("")
  const [year, setYear] = useState(String(new Date().getFullYear()))

  const custom = period === "custom"
  const isAnnual = report === "annual"
  const params = {
    period: isAnnual ? undefined : period,
    from_date: custom ? fromDate : undefined,
    to_date: custom ? toDate : undefined,
    year: isAnnual ? Number(year) : undefined,
  }
  const ready = !custom || (!!fromDate && !!toDate)

  const { data, isLoading, isError } = useQuery({
    queryKey: ["financial-report", report, period, fromDate, toDate, year],
    queryFn: () => financialReportsApi.get(report, params).then((r) => r.data as FinancialReportData),
    enabled: ready,
  })

  const download = (format: "excel" | "pdf") => {
    financialReportsApi
      .file(report, { ...params, format })
      .then((res) =>
        downloadBlob(res.data, `${report}-${isAnnual ? year : period}.${format === "excel" ? "xlsx" : "pdf"}`)
      )
      .catch((e) => toast.error(apiErrorMessage(e, "Download failed")))
  }

  const summaryEntries = data ? Object.entries(data.summary || {}) : []

  return (
    <div className="space-y-6 print:space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3 print:hidden">
        <div>
          <h1 className="text-2xl font-bold">Financial Reports</h1>
          <p className="text-sm text-gray-500 mt-1">
            Ten reports over any period - print to PDF or download Excel
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button variant="outline" onClick={() => window.print()}>
            <Printer className="w-4 h-4 mr-2" /> Print / PDF
          </Button>
          <Button variant="outline" onClick={() => download("excel")} disabled={!data}>
            <FileSpreadsheet className="w-4 h-4 mr-2" /> Excel
          </Button>
          <Button onClick={() => download("pdf")} disabled={!data}>
            <FileDown className="w-4 h-4 mr-2" /> PDF
          </Button>
        </div>
      </div>

      <div className="flex flex-wrap gap-2 print:hidden">
        {FINANCIAL_REPORTS.map((r) => (
          <button
            key={r.id}
            onClick={() => setReport(r.id)}
            className={`rounded-lg px-3 py-2 text-sm font-medium ${
              report === r.id ? "bg-blue-600 text-white" : "bg-gray-100 text-gray-700 hover:bg-gray-200"
            }`}
          >
            {r.label}
          </button>
        ))}
      </div>

      <Card className="print:hidden">
        <CardContent className="flex flex-wrap items-end gap-4 py-4">
          {isAnnual ? (
            <Input
              label="Year"
              type="number"
              value={year}
              onChange={(e) => setYear(e.target.value)}
              className="w-32"
            />
          ) : (
            <>
              <Select
                label="Period"
                options={PERIODS}
                value={period}
                onChange={(e) => setPeriod(e.target.value)}
                className="w-48"
              />
              {custom && (
                <>
                  <Input
                    label="From"
                    type="date"
                    value={fromDate}
                    onChange={(e) => setFromDate(e.target.value)}
                    className="w-44"
                  />
                  <Input
                    label="To"
                    type="date"
                    value={toDate}
                    onChange={(e) => setToDate(e.target.value)}
                    className="w-44"
                  />
                </>
              )}
            </>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <BarChart3 className="w-5 h-5 text-blue-600" />
            <div>
              <h2 className="font-semibold">{data?.title || "Report"}</h2>
              <p className="text-xs text-gray-500">
                {data ? `${data.school} · ${data.subtitle}` : "Loading..."}
              </p>
            </div>
          </div>
        </CardHeader>
        <CardContent className="p-0 overflow-x-auto">
          {isLoading ? (
            <div className="py-10">
              <Spinner />
            </div>
          ) : isError || !data ? (
            <div className="py-10 text-center text-sm text-gray-500">
              This report could not be loaded - try another period.
            </div>
          ) : (
            <>
              <table className="w-full">
                <thead className="bg-gray-50 border-b">
                  <tr>
                    {data.columns.map((col) => (
                      <th
                        key={col.key}
                        className={`px-6 py-3 text-xs font-medium text-gray-500 uppercase ${
                          col.numeric ? "text-right" : "text-left"
                        }`}
                      >
                        {col.label}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {data.rows.length ? (
                    data.rows.map((row, i) => (
                      <tr key={i} className="hover:bg-gray-50">
                        {data.columns.map((col) => {
                          const value = row[col.key]
                          return (
                            <td
                              key={col.key}
                              className={`px-6 py-3 text-sm ${
                                col.numeric ? "text-right font-medium" : "text-left"
                              } ${col.numeric && isNumeric(value) && value < 0 ? "text-red-600" : ""}`}
                            >
                              {col.numeric && isNumeric(value)
                                ? formatCurrency(value)
                                : value === null || value === undefined || value === ""
                                  ? "-"
                                  : String(value)}
                            </td>
                          )
                        })}
                      </tr>
                    ))
                  ) : (
                    <tr>
                      <td colSpan={data.columns.length} className="px-6 py-10 text-center text-sm text-gray-500">
                        No rows for this period
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>

              {summaryEntries.length > 0 && (
                <div className="border-t bg-blue-50/60 px-6 py-4">
                  <div className="flex flex-wrap gap-x-10 gap-y-3">
                    {summaryEntries.map(([key, value]) => (
                      <div key={key}>
                        <p className="text-xs uppercase tracking-wide text-gray-500">
                          {key.replace(/_/g, " ")}
                        </p>
                        <p className="text-sm font-semibold">
                          {isNumeric(value) ? formatCurrency(value) : String(value)}
                        </p>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              <p className="px-6 py-3 text-xs text-gray-400">
                {data.from_date ? `${formatDate(data.from_date)} to ${formatDate(data.to_date)}` : ""} ·{" "}
                generated {formatDateTime(new Date())}
              </p>
            </>
          )}
        </CardContent>
      </Card>
    </div>
  )
}

export default function FinancialReportsPage() {
  return (
    <PermissionGate codename="view_report">
      <FinancialReportsPageInner />
    </PermissionGate>
  )
}
