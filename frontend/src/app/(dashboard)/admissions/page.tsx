"use client"

import { useMemo, useState } from "react"
import Link from "next/link"
import { useQuery } from "@tanstack/react-query"
import { registrarApi, classesApi } from "@/lib/api"
import { usePermission } from "@/lib/auth"
import { Card, CardContent } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Select from "@/components/ui/select"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { PermissionGate } from "@/components/permission-gate"
import { formatDate } from "@/lib/utils"
import type { AdmissionApplication, SchoolClass } from "@/lib/types"
import { FileText, Plus, Search, UserPlus } from "lucide-react"

const STATUSES = [
  { value: "", label: "All statuses" },
  { value: "draft", label: "Draft" },
  { value: "submitted", label: "Submitted" },
  { value: "under_review", label: "Under review" },
  { value: "approved", label: "Approved" },
  { value: "rejected", label: "Rejected" },
  { value: "enrolled", label: "Enrolled" },
]

const STATUS_VARIANT: Record<string, "success" | "warning" | "danger" | "info" | "neutral"> = {
  draft: "neutral",
  submitted: "warning",
  under_review: "info",
  approved: "success",
  rejected: "danger",
  enrolled: "success",
}

/** Pipeline order - drafts first, then what is waiting on a decision. */
const OPEN_STATUSES = ["draft", "submitted", "under_review"]

/**
 * Every admission application this school has opened, newest first. The
 * registrar works down this list: open one to run it through submit ->
 * review -> approve -> enroll, or start a fresh one from the wizard.
 */
function AdmissionsListPageInner() {
  const { can } = usePermission()
  const [search, setSearch] = useState("")
  const [statusFilter, setStatusFilter] = useState("")
  const [classFilter, setClassFilter] = useState("")

  const { data: admissions, isLoading } = useQuery({
    queryKey: ["admissions", statusFilter, classFilter],
    queryFn: () =>
      registrarApi.admissions
        .list({
          status: statusFilter || undefined,
          class_id: classFilter ? Number(classFilter) : undefined,
          limit: 300,
        })
        .then((r) => r.data as AdmissionApplication[]),
  })

  const { data: classes } = useQuery({
    queryKey: ["classes"],
    queryFn: () => classesApi.list().then((r) => r.data as SchoolClass[]),
  })

  const filtered = useMemo(() => {
    const rows = admissions ?? []
    if (!search.trim()) return rows
    const q = search.trim().toLowerCase()
    return rows.filter((row) =>
      [row.first_name, row.last_name, row.admission_number, row.father_name, row.father_phone]
        .filter(Boolean)
        .some((value) => value!.toLowerCase().includes(q))
    )
  }, [admissions, search])

  const openCount = (admissions ?? []).filter((row) => OPEN_STATUSES.includes(row.status)).length

  if (isLoading) return <Spinner />

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">Student Admissions</h1>
          <p className="text-sm text-gray-500 mt-1">
            {openCount} open application{openCount === 1 ? "" : "s"} waiting on a decision
          </p>
        </div>
        {can("create_admission") && (
          <Link href="/admissions/new">
            <Button>
              <Plus className="w-4 h-4 mr-2" /> New Admission
            </Button>
          </Link>
        )}
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <div className="relative flex-1 min-w-[220px] max-w-sm">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
          <input
            className="pl-10 pr-4 py-2 w-full border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
            placeholder="Search by name, admission no, father..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            aria-label="Search applications"
          />
        </div>
        <Select
          aria-label="Filter by status"
          options={STATUSES}
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="w-48"
        />
        <Select
          aria-label="Filter by class"
          options={[{ value: "", label: "All classes" }, ...(classes ?? []).map((c) => ({ value: c.id, label: c.name }))]}
          value={classFilter}
          onChange={(e) => setClassFilter(e.target.value)}
          className="w-44"
        />
      </div>

      <Card>
        <CardContent className="p-0">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[840px]">
              <thead className="bg-gray-50 border-b">
                <tr>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Applicant</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Admission No</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Father / Guardian</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Class</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Applied</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Status</th>
                  <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {filtered.map((row) => {
                  const cls = (classes ?? []).find((c) => c.id === row.class_id)
                  return (
                    <tr key={row.id} className="hover:bg-gray-50">
                      <td className="px-6 py-3">
                        <p className="text-sm font-medium">
                          {row.first_name} {row.last_name}
                        </p>
                        {row.date_of_birth && (
                          <p className="text-xs text-gray-500">born {formatDate(row.date_of_birth)}</p>
                        )}
                      </td>
                      <td className="px-6 py-3 text-sm font-mono text-gray-600">
                        {row.admission_number || <span className="text-gray-400 font-sans">not assigned yet</span>}
                      </td>
                      <td className="px-6 py-3 text-sm text-gray-600">
                        <p>{row.father_name || row.guardian_name || "-"}</p>
                        {row.father_phone && <p className="text-xs text-gray-400">{row.father_phone}</p>}
                      </td>
                      <td className="px-6 py-3 text-sm text-gray-600">{cls?.name || "-"}</td>
                      <td className="px-6 py-3 text-sm text-gray-600">
                        {formatDate(row.submitted_at ?? row.created_at)}
                      </td>
                      <td className="px-6 py-3">
                        <Badge variant={STATUS_VARIANT[row.status] ?? "neutral"}>
                          {row.status.replace(/_/g, " ")}
                        </Badge>
                      </td>
                      <td className="px-6 py-3 text-right">
                        <Link href={`/admissions/${row.id}`}>
                          <Button variant="ghost" size="sm">
                            {row.status === "draft" || row.status === "submitted" || row.status === "under_review" ? (
                              <>
                                <FileText className="w-3.5 h-3.5 mr-1" /> Work on it
                              </>
                            ) : (
                              <>
                                <FileText className="w-3.5 h-3.5 mr-1" /> Open
                              </>
                            )}
                          </Button>
                        </Link>
                      </td>
                    </tr>
                  )
                })}
                {!filtered.length && (
                  <tr>
                    <td colSpan={7} className="px-6 py-12 text-center text-sm text-gray-400">
                      No applications match
                      {can("create_admission") && (
                        <>
                          {" - "}
                          <Link href="/admissions/new" className="text-blue-600 hover:underline">
                            start a new admission
                          </Link>
                        </>
                      )}
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </CardContent>
      </Card>

      <div className="flex items-center gap-2 text-sm text-gray-500">
        <UserPlus className="w-4 h-4" />
        A student exists only after an application is approved - the admission number is minted at that moment.
      </div>
    </div>
  )
}

export default function AdmissionsListPage() {
  return (
    <PermissionGate codename="view_admission">
      <AdmissionsListPageInner />
    </PermissionGate>
  )
}
