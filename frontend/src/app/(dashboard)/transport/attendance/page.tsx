"use client"

import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { transportApi } from "@/lib/api"
import { usePermission } from "@/lib/auth"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { apiErrorMessage } from "@/lib/utils"
import type { TransportRosterRow } from "@/lib/types"
import { CalendarCheck, CheckCircle2, Save, XCircle } from "lucide-react"
import { toast } from "sonner"
import { PermissionGate } from "@/components/permission-gate"

type Mark = { status: "present" | "absent"; notes: string }

const todayIso = () => new Date().toISOString().slice(0, 10)

function AttendancePageInner() {
  const queryClient = useQueryClient()
  const { can } = usePermission()
  const [date, setDate] = useState(todayIso())
  // Unsaved edits keyed by "date:student" - switching days never loses or
  // mixes them up, and only the current date's rows are ever sent.
  const [marks, setMarks] = useState<Record<string, Mark>>({})
  const prefix = `${date}:`
  const dateKeys = Object.keys(marks).filter((k) => k.startsWith(prefix))
  const markedCount = dateKeys.length

  const { data: roster, isLoading } = useQuery({
    queryKey: ["transport-roster", date],
    queryFn: () => transportApi.attendance.roster(date).then((r) => r.data as TransportRosterRow[]),
    enabled: can("view_transportattendance"),
  })

  const saveSheet = useMutation({
    mutationFn: () =>
      transportApi.attendance.saveSheet({
        attendance_date: date,
        items: dateKeys.map((k) => ({
          student_id: Number(k.slice(prefix.length)),
          status: marks[k].status,
          notes: marks[k].notes || null,
        })),
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["transport-roster", date] })
      queryClient.invalidateQueries({ queryKey: ["transport-dashboard"] })
      setMarks((prev) => Object.fromEntries(Object.entries(prev).filter(([k]) => !k.startsWith(prefix))))
      toast.success("Attendance saved")
    },
    onError: (e) => toast.error(apiErrorMessage(e, "Failed to save attendance")),
  })

  if (isLoading) return <Spinner />

  const rows = roster ?? []
  const savedCount = rows.filter((r) => r.attendance_id != null).length

  const setMark = (studentId: number, status: "present" | "absent") => {
    const key = `${date}:${studentId}`
    setMarks((prev) => {
      const next = { ...prev }
      // Clicking the already-chosen status clears the row again.
      if (next[key]?.status === status) delete next[key]
      else next[key] = { status, notes: next[key]?.notes ?? "" }
      return next
    })
  }

  /** What the row shows: a local edit wins, otherwise the saved mark. */
  const rowStatus = (r: TransportRosterRow) => marks[`${date}:${r.student_id}`]?.status ?? r.status

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold flex items-center gap-2">
            <CalendarCheck className="w-6 h-6" /> Bus Attendance
          </h1>
          <p className="text-sm text-gray-500 mt-1">
            {rows.length} rider{rows.length === 1 ? "" : "s"} on today&apos;s roster · {savedCount} marked
            {savedCount > 0 ? " and saved" : ""}
          </p>
        </div>
        <div className="flex items-center gap-3">
          <Input type="date" value={date} onChange={(e) => setDate(e.target.value)} className="w-44" aria-label="Attendance date" />
          {can("create_transportattendance") && (
            <Button onClick={() => saveSheet.mutate()} loading={saveSheet.isPending} disabled={markedCount === 0}>
              <Save className="w-4 h-4 mr-2" /> Save sheet{markedCount ? ` (${markedCount})` : ""}
            </Button>
          )}
        </div>
      </div>

      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <CheckCircle2 className="w-5 h-5 text-green-600" />
            <h2 className="font-semibold">Roster for {date}</h2>
          </div>
        </CardHeader>
        <CardContent className="p-0 overflow-x-auto">
          <table className="w-full">
            <thead className="bg-gray-50 border-b">
              <tr>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Student</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Class</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Route / Stop</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Vehicle</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Mark</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">State</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {rows.map((r) => {
                const status = rowStatus(r)
                const edited = marks[`${date}:${r.student_id}`] != null
                return (
                  <tr key={r.student_id} className="hover:bg-gray-50">
                    <td className="px-6 py-4 text-sm font-medium">
                      {r.student_name}
                      <p className="text-xs font-mono text-gray-500">{r.student_no}</p>
                    </td>
                    <td className="px-6 py-4 text-sm text-gray-500">{r.class_name || "-"}</td>
                    <td className="px-6 py-4 text-sm">
                      {r.route_name || "-"}
                      {r.stop_name ? <p className="text-xs text-gray-500">{r.stop_name}</p> : null}
                    </td>
                    <td className="px-6 py-4 text-sm font-mono">{r.vehicle_registration || "-"}</td>
                    <td className="px-6 py-4">
                      {can("create_transportattendance") ? (
                        <div className="flex gap-2">
                          <button
                            onClick={() => setMark(r.student_id, "present")}
                            className={`px-3 py-1.5 rounded-lg text-xs font-medium cursor-pointer transition-colors ${
                              status === "present"
                                ? "bg-green-600 text-white"
                                : "bg-white border border-gray-200 text-gray-600 hover:bg-green-50"
                            }`}
                          >
                            Present
                          </button>
                          <button
                            onClick={() => setMark(r.student_id, "absent")}
                            className={`px-3 py-1.5 rounded-lg text-xs font-medium cursor-pointer transition-colors ${
                              status === "absent"
                                ? "bg-red-600 text-white"
                                : "bg-white border border-gray-200 text-gray-600 hover:bg-red-50"
                            }`}
                          >
                            Absent
                          </button>
                        </div>
                      ) : status ? (
                        <Badge variant={status === "present" ? "success" : "danger"}>{status}</Badge>
                      ) : (
                        <span className="text-sm text-gray-400">—</span>
                      )}
                    </td>
                    <td className="px-6 py-4">
                      {edited ? (
                        <span className="flex items-center gap-1 text-xs text-amber-600">
                          <XCircle className="w-3.5 h-3.5" /> unsaved
                        </span>
                      ) : r.attendance_id != null ? (
                        <Badge variant="success">saved</Badge>
                      ) : (
                        <Badge variant="neutral">not marked</Badge>
                      )}
                    </td>
                  </tr>
                )
              })}
              {rows.length === 0 && (
                <tr>
                  <td colSpan={6} className="px-6 py-10 text-center text-gray-400">
                    Nobody is assigned to transport on this date - allocate students to a route first.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </CardContent>
      </Card>

      <p className="text-xs text-gray-400">
        Saving upserts each mark for the day - re-saving the sheet corrects earlier marks without creating duplicates.
        The sheet&apos;s route and vehicle are taken from each student&apos;s current assignment.
      </p>
    </div>
  )
}

export default function AttendancePage() {
  return (
    <PermissionGate codename="view_transportattendance">
      <AttendancePageInner />
    </PermissionGate>
  )
}
