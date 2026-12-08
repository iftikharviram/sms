"use client"

import { useState } from "react"
import { useQuery } from "@tanstack/react-query"
import { registrarApi, classesApi, sectionsApi } from "@/lib/api"
import { Card, CardContent } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import Select from "@/components/ui/select"
import { Spinner } from "@/components/ui/spinner"
import { PermissionGate } from "@/components/permission-gate"
import { apiErrorMessage, downloadBlob, formatDate } from "@/lib/utils"
import type { RegistrarReportData, SchoolClass, Section } from "@/lib/types"
import { BarChart3, FileDown, FileSpreadsheet, Printer, Search } from "lucide-react"
import { toast } from "sonner"

/** The ten admission reports, in the order the spec lists them. */
const REPORTS = [
  { id: "new-admissions", label: "New Admissions" },
  { id: "class-list", label: "Class-wise Students" },
  { id: "section-strength", label: "Section Strength" },
  { id: "gender", label: "Gender Ratio" },
  { id: "age", label: "Age Profile" },
  { id: "pending-applications", label: "Pending Applications" },
  { id: "incomplete-documents", label: "Incomplete Documents" },
  { id: "withdrawn", label: "Withdrawn Students" },
  { id: "promotions", label: "Promotions" },
  { id: "parent-contacts", label: "Parent Contacts" },
] as const

type ReportId = (typeof REPORTS)[number]["id"]

const isNumeric = (value: unknown) => typeof value === "number"

/**
 * The ten admission reports with the same export contract as the financial
 * ones: filter by session, class, section, date range, status or a search
 * term, see the rows on screen, then print to PDF or download Excel - the
 * file is fetched through the authenticated client, so no report ever
 * leaks outside this school's login.
 */
function RegistrarReportsPageInner() {
  const [report, setReport] = useState<ReportId>("new-admissions")
  const [classFilter, setClassFilter] = useState("")
  const [sectionFilter, setSectionFilter] = useState("")
  const [fromDate, setFromDate] = useState("")
  const [toDate, setToDate] = useState("")
  const [status, setStatus] = useState("")
  const [search, setSearch] = useState("")

  const params = {
    class_id: classFilter ? Number(classFilter) : undefined,
    section_id: sectionFilter ? Number(sectionFilter) : undefined,
    from_date: fromDate || undefined,
    to_date: toDate || undefined,
    status: status || undefined,
    q: search.trim() || undefined,
  }

  const { data, isLoading, isError } = useQuery({
    queryKey: ["registrar-report", report, params.class_id, params.section_id, fromDate, toDate, status, search],
    queryFn: () => registrarApi.reports.run(report, params).then((r) => r.data as RegistrarReportData),
  })

  const { data: classes } = useQuery({
    queryKey: ["classes"],
    queryFn: () => classesApi.list().then((r) => r.data as SchoolClass[]),
  })

  const { data: sections } = useQuery({
    queryKey: ["sections", classFilter],
    queryFn: () =>
      sectionsApi.list(classFilter ? Number(classFilter) : undefined).then((r) => r.data as Section[]),
  })

  const download = (format: "excel" | "pdf") => {
    registrarApi.reports
      .download(report, format, params)
      .then((res) => downloadBlob(res.data, `${report}.${format === "excel" ? "xlsx" : "pdf"}`))
      .catch((e) => toast.error(apiErrorMessage(e, "Download failed")))
  }

  const summaryEntries = data ? Object.entries(data.summary || {}) : []

  return (
    <div className="space-y-6 print:space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3 print:hidden">
        <div>
          <h1 className="text-2xl font-bold">Admission Reports</h1>
          <p className="text-sm text-gray-500 mt-1">Ten reports with filters - print to PDF or download Excel</p>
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
        {REPORTS.map((r) => (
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
          <Select
            label="Class"
            options={[{ value: "", label: "All classes" }, ...(classes ?? []).map((c) => ({ value: c.id, label: c.name }))]}
            value={classFilter}
            onChange={(e) => {
              setClassFilter(e.target.value)
              setSectionFilter("")
            }}
            className="w-44"
          />
          <Select
            label="Section"
            options={[{ value: "", label: "All sections" }, ...(sections ?? []).map((s) => ({ value: s.id, label: s.name }))]}
            value={sectionFilter}
            onChange={(e) => setSectionFilter(e.target.value)}
            className="w-40"
          />
          <Input label="From" type="date" value={fromDate} onChange={(e) => setFromDate(e.target.value)} className="w-44" />
          <Input label="To" type="date" value={toDate} onChange={(e) => setToDate(e.target.value)} className="w-44" />
          <Select
            label="Status"
            className="w-44"
            options={[
              { value: "", label: "Any status" },
              { value: "active", label: "Active" },
              { value: "withdrawn", label: "Withdrawn" },
              { value: "pending", label: "Pending" },
              { value: "submitted", label: "Submitted" },
              { value: "approved", label: "Approved" },
            ]}
            value={status}
            onChange={(e) => setStatus(e.target.value)}
          />
          <div className="relative flex-1 min-w-[180px]">
            <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
            <input
              className="pl-10 pr-4 py-2 w-full border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
              placeholder="Search..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              aria-label="Search report rows"
            />
          </div>
        </CardContent>
      </Card>

      {/* ------------------------------------------------------ the data */}
      {isLoading && <Spinner />}

      {isError && (
        <Card>
          <CardContent className="py-10 text-center text-sm text-gray-500">
            That report could not be run - try clearing the filters.
          </CardContent>
        </Card>
      )}

      {data && !isLoading && (
        <>
          <div className="flex flex-wrap items-end justify-between gap-3">
            <div>
              <h2 className="text-lg font-semibold flex items-center gap-2">
                <BarChart3 className="w-5 h-5 text-blue-600" />
                {data.title}
              </h2>
              <p className="text-xs text-gray-500 mt-0.5">
                {data.school} · {data.subtitle}
                {(fromDate || toDate) && ` · ${formatDate(fromDate) || "start"} to ${formatDate(toDate) || "today"}`}
              </p>
            </div>
            <span className="text-sm text-gray-500">{data.rows.length} row{data.rows.length === 1 ? "" : "s"}</span>
          </div>

          {summaryEntries.length > 0 && (
            <div className="flex flex-wrap gap-3">
              {summaryEntries.map(([key, value]) => (
                <div key={key} className="rounded-lg border border-gray-200 bg-white px-4 py-2">
                  <p className="text-xs text-gray-500">{key}</p>
                  <p className="text-sm font-semibold">
                    {isNumeric(value) && key.toLowerCase().includes("amount")
                      ? Number(value).toLocaleString("en-IN")
                      : String(value)}
                  </p>
                </div>
              ))}
            </div>
          )}

          <Card className="print:border-0 print:shadow-none">
            <CardContent className="p-0">
              <div className="overflow-x-auto">
                <table className="w-full min-w-[720px]">
                  <thead className="bg-gray-50 border-b print:table-header-group">
                    <tr>
                      {data.columns.map((col) => (
                        <th
                          key={col.key}
                          className={`px-5 py-3 text-xs font-medium text-gray-500 uppercase ${
                            col.numeric ? "text-right" : "text-left"
                          }`}
                        >
                          {col.label}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-gray-100">
                    {data.rows.map((row, i) => (
                      <tr key={i} className="hover:bg-gray-50">
                        {data.columns.map((col) => (
                          <td
                            key={col.key}
                            className={`px-5 py-2.5 text-sm ${
                              col.numeric ? "text-right text-gray-800" : "text-gray-600"
                            }`}
                          >
                            {row[col.key] == null ? "-" : String(row[col.key])}
                          </td>
                        ))}
                      </tr>
                    ))}
                    {!data.rows.length && (
                      <tr>
                        <td colSpan={data.columns.length || 1} className="px-6 py-12 text-center text-sm text-gray-400">
                          No rows for these filters
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            </CardContent>
          </Card>
        </>
      )}
    </div>
  )
}

export default function RegistrarReportsPage() {
  return (
    <PermissionGate codename="view_report">
      <RegistrarReportsPageInner />
    </PermissionGate>
  )
}
