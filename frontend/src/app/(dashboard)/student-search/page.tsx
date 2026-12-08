"use client"

import { useEffect, useState } from "react"
import { useQuery } from "@tanstack/react-query"
import { receptionApi } from "@/lib/api"
import { Card, CardContent } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { PermissionGate } from "@/components/permission-gate"
import type { ReceptionStudentRow } from "@/lib/types"
import { Phone, Search, User } from "lucide-react"

/**
 * The desk's lookup: type any part of a name, admission number or phone
 * number and the register answers who the child is, which class they sit in
 * and which parent to call. Read-only by design - records themselves are the
 * Registrar's to change.
 */
function StudentSearchPageInner() {
  const [term, setTerm] = useState("")
  // Debounced so a burst of keystrokes doesn't fire a request per letter.
  const [debounced, setDebounced] = useState("")

  useEffect(() => {
    const handle = setTimeout(() => setDebounced(term.trim()), 350)
    return () => clearTimeout(handle)
  }, [term])

  const { data: rows, isLoading, isFetching } = useQuery({
    queryKey: ["reception-student-search", debounced],
    queryFn: () => receptionApi.students(debounced || undefined, 50).then((r) => r.data as ReceptionStudentRow[]),
    placeholderData: (previous) => previous,
  })

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">Student Search</h1>
          <p className="text-sm text-gray-500 mt-1">
            {isLoading
              ? "Loading the register..."
              : `${rows?.length ?? 0} student${rows?.length === 1 ? "" : "s"}${debounced ? ` matching "${debounced}"` : ""}`}
          </p>
        </div>
      </div>

      <div className="relative max-w-lg">
        <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
        <input
          className="pl-10 pr-10 py-2.5 w-full border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
          placeholder="Name, admission number, father's name or phone..."
          value={term}
          onChange={(e) => setTerm(e.target.value)}
          aria-label="Search students"
          autoFocus
        />
        {isFetching && !isLoading && (
          <span className="absolute right-3 top-1/2 -translate-y-1/2">
            <span className="block w-4 h-4 border-2 border-blue-500 border-t-transparent rounded-full animate-spin" />
          </span>
        )}
      </div>

      {isLoading ? (
        <Spinner />
      ) : (
        <Card>
          <CardContent className="p-0">
            <div className="overflow-x-auto">
              <table className="w-full min-w-[860px]">
                <thead className="bg-gray-50 border-b">
                  <tr>
                    <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Student</th>
                    <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Class</th>
                    <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Roll</th>
                    <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Father</th>
                    <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Mother</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-100">
                  {(rows ?? []).map((row) => (
                    <tr key={row.id} className="hover:bg-gray-50">
                      <td className="px-6 py-3">
                        <p className="text-sm font-medium">{row.name}</p>
                        <p className="text-xs text-gray-500">
                          {row.student_no}
                          {row.admission_number ? ` · ${row.admission_number}` : ""}
                        </p>
                      </td>
                      <td className="px-6 py-3 text-sm text-gray-600">
                        {row.class_name || "-"}
                        {row.section_name ? ` - ${row.section_name}` : ""}
                      </td>
                      <td className="px-6 py-3 text-sm text-gray-600">
                        {row.roll_number ?? "-"}
                        {row.gender ? (
                          <span className="ml-2 text-xs text-gray-400 capitalize">{row.gender}</span>
                        ) : null}
                      </td>
                      <td className="px-6 py-3 text-sm text-gray-600">
                        <p>{row.father_name || "-"}</p>
                        {row.father_phone && (
                          <p className="inline-flex items-center gap-1 text-xs text-gray-500">
                            <Phone className="w-3 h-3" />
                            {row.father_phone}
                          </p>
                        )}
                      </td>
                      <td className="px-6 py-3 text-sm text-gray-600">
                        <p>{row.mother_name || "-"}</p>
                        {row.mother_phone && (
                          <p className="inline-flex items-center gap-1 text-xs text-gray-500">
                            <Phone className="w-3 h-3" />
                            {row.mother_phone}
                          </p>
                        )}
                      </td>
                    </tr>
                  ))}
                  {!rows?.length && (
                    <tr>
                      <td colSpan={5} className="px-6 py-12 text-center text-sm text-gray-400">
                        <User className="w-6 h-6 mx-auto mb-2 text-gray-300" />
                        No student matches &quot;{debounced}&quot;
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </CardContent>
        </Card>
      )}

      <Card>
        <CardContent className="py-4 flex flex-wrap items-center justify-between gap-3 text-sm text-gray-500">
          <span>
            Search reaches names, admission numbers, father&apos;s name and phone numbers - good for &quot;the
            father called from 0300...&quot;
          </span>
          <Badge variant="neutral">Read-only lookup</Badge>
        </CardContent>
      </Card>
    </div>
  )
}

export default function StudentSearchPage() {
  return (
    <PermissionGate codename="view_student">
      <StudentSearchPageInner />
    </PermissionGate>
  )
}
