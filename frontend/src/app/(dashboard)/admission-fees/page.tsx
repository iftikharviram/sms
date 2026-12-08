"use client"

import { useMemo, useState } from "react"
import Link from "next/link"
import { useQuery } from "@tanstack/react-query"
import { registrarApi } from "@/lib/api"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Select from "@/components/ui/select"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { PermissionGate } from "@/components/permission-gate"
import { formatCurrency, formatDate } from "@/lib/utils"
import { Banknote, Lock, Search } from "lucide-react"

interface FeeRow {
  student_id: number
  name: string
  student_number: string
  admission_number: string | null
  class_name: string | null
  section_name: string | null
  admission_date: string | null
  invoices: number
  invoiced: number
  paid: number
  outstanding: number
  pending_invoices: number
  clearance: "cleared" | "pending" | "no-invoices"
}

const VARIANT: Record<string, "success" | "warning" | "neutral"> = {
  cleared: "success",
  pending: "warning",
  "no-invoices": "neutral",
}

/**
 * Admission fee status, strictly read-only: which students are financially
 * clear (relevant before a leaving certificate is issued) and which still
 * owe something. Collection, vouchers and any edit to a transaction belong
 * to the Accountant - this screen has no write endpoints at all.
 */
function AdmissionFeesPageInner() {
  const [clearanceFilter, setClearanceFilter] = useState("")
  const [search, setSearch] = useState("")

  const { data, isLoading } = useQuery({
    queryKey: ["registrar-admission-fees"],
    queryFn: () =>
      registrarApi.admissionFees().then(
        (r) => r.data as { rows: FeeRow[]; read_only: boolean }
      ),
  })

  const rows = useMemo(() => {
    let list = data?.rows ?? []
    if (clearanceFilter) list = list.filter((row) => row.clearance === clearanceFilter)
    if (search.trim()) {
      const q = search.trim().toLowerCase()
      list = list.filter((row) =>
        [row.name, row.student_number, row.admission_number, row.class_name].filter(Boolean).some((v) =>
          v!.toLowerCase().includes(q)
        )
      )
    }
    return list
  }, [data, clearanceFilter, search])

  const totals = (data?.rows ?? []).reduce(
    (acc, row) => ({
      invoiced: acc.invoiced + row.invoiced,
      paid: acc.paid + row.paid,
      outstanding: acc.outstanding + row.outstanding,
      pending: acc.pending + (row.clearance === "pending" ? 1 : 0),
    }),
    { invoiced: 0, paid: 0, outstanding: 0, pending: 0 }
  )

  if (isLoading) return <Spinner />

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">Admission Fee Status</h1>
          <p className="text-sm text-gray-500 mt-1">
            Financial clearance for {data?.rows.length ?? 0} recent admissions - read-only
          </p>
        </div>
        <Badge variant="info">
          <Lock className="w-3 h-3 mr-1" /> No changes possible here
        </Badge>
      </div>

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        {[
          { label: "Invoiced", value: formatCurrency(totals.invoiced), warn: false },
          { label: "Paid", value: formatCurrency(totals.paid), warn: false },
          { label: "Outstanding", value: formatCurrency(totals.outstanding), warn: totals.outstanding > 0 },
          { label: "Not cleared", value: `${totals.pending} students`, warn: totals.pending > 0 },
        ].map((s) => (
          <Card key={s.label}>
            <CardContent className="py-4">
              <p className={`text-lg font-bold ${s.warn ? "text-red-600" : "text-gray-900"}`}>{s.value}</p>
              <p className="text-xs text-gray-500 mt-0.5">{s.label}</p>
            </CardContent>
          </Card>
        ))}
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <div className="relative flex-1 min-w-[220px] max-w-sm">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
          <input
            className="pl-10 pr-4 py-2 w-full border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
            placeholder="Search by name or admission no..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            aria-label="Search students"
          />
        </div>
        <Select
          aria-label="Filter by clearance"
          className="w-52"
          options={[
            { value: "", label: "All clearance states" },
            { value: "cleared", label: "Cleared" },
            { value: "pending", label: "Pending" },
            { value: "no-invoices", label: "No invoices yet" },
          ]}
          value={clearanceFilter}
          onChange={(e) => setClearanceFilter(e.target.value)}
        />
      </div>

      <Card>
        <CardContent className="p-0">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[900px]">
              <thead className="bg-gray-50 border-b">
                <tr>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Student</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Class</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Admitted</th>
                  <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Invoiced</th>
                  <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Paid</th>
                  <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Outstanding</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Clearance</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {rows.map((row) => (
                  <tr key={row.student_id} className="hover:bg-gray-50">
                    <td className="px-6 py-3">
                      <Link href={`/students/${row.student_id}`} className="text-sm font-medium hover:text-blue-600">
                        {row.name}
                      </Link>
                      <p className="text-xs text-gray-500">
                        {row.admission_number ?? row.student_number}
                      </p>
                    </td>
                    <td className="px-6 py-3 text-sm text-gray-600">
                      {row.class_name ?? "-"}
                      {row.section_name ? ` - ${row.section_name}` : ""}
                    </td>
                    <td className="px-6 py-3 text-sm text-gray-600">{formatDate(row.admission_date) || "-"}</td>
                    <td className="px-6 py-3 text-sm text-gray-600 text-right">
                      {formatCurrency(row.invoiced)}
                      <span className="block text-xs text-gray-400">{row.invoices} invoice{row.invoices === 1 ? "" : "s"}</span>
                    </td>
                    <td className="px-6 py-3 text-sm text-gray-600 text-right">{formatCurrency(row.paid)}</td>
                    <td className={`px-6 py-3 text-sm text-right font-medium ${row.outstanding > 0 ? "text-red-600" : "text-gray-600"}`}>
                      {formatCurrency(row.outstanding)}
                      {row.pending_invoices > 0 && (
                        <span className="block text-xs text-gray-400">{row.pending_invoices} unpaid</span>
                      )}
                    </td>
                    <td className="px-6 py-3">
                      <Badge variant={VARIANT[row.clearance] ?? "neutral"}>{row.clearance}</Badge>
                    </td>
                  </tr>
                ))}
                {!rows.length && (
                  <tr>
                    <td colSpan={7} className="px-6 py-12 text-center text-sm text-gray-400">
                      Nothing matches these filters
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <Banknote className="w-5 h-5 text-blue-600" />
            <h2 className="font-semibold">Who does what</h2>
          </div>
        </CardHeader>
        <CardContent className="text-sm text-gray-500 space-y-1">
          <p>
            The Accountant collects fees, issues vouchers and changes any financial row. This page only reads the
            totals so the registrar can see whether a student is financially clear before a leaving certificate is
            generated.
          </p>
          <p>
            A withdrawal cannot be approved while its dues are still marked pending - clear them with the Accountant
            first, then record the clearance on the withdrawal itself.
          </p>
        </CardContent>
      </Card>
    </div>
  )
}

export default function AdmissionFeesPage() {
  return (
    <PermissionGate codename="view_feeinvoice">
      <AdmissionFeesPageInner />
    </PermissionGate>
  )
}
