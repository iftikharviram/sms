"use client"

import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query"
import { useMemo, useState } from "react"
import Link from "next/link"
import { attendanceApi, classesApi, sectionsApi, homeworkApi } from "@/lib/api"
import { useAuth, usePermission } from "@/lib/auth"
import { SelfAttendancePortal } from "@/components/attendance/self-attendance-portal"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Select from "@/components/ui/select"
import Input from "@/components/ui/input"
import { Badge } from "@/components/ui/badge"
import { VoiceInput } from "@/components/ui/voice-input"
import { formatDate, apiErrorMessage } from "@/lib/utils"
import type { AttendanceMarkSheet, AttendanceMarkRow, SchoolClass, Section } from "@/lib/types"
import { ClipboardCheck, Save, CalendarCheck2, FileText } from "lucide-react"
import { toast } from "sonner"
import { PermissionGate } from "@/components/permission-gate"

const STATUSES = ["present", "absent", "leave", "late", "excused"] as const

const statusStyles: Record<string, string> = {
  present: "bg-green-100 text-green-800",
  absent: "bg-red-100 text-red-800",
  late: "bg-yellow-100 text-yellow-800",
  leave: "bg-purple-100 text-purple-800",
  excused: "bg-blue-100 text-blue-800",
}

function MarkAttendancePage() {
  const queryClient = useQueryClient()
  const { user } = useAuth()
  const today = new Date().toISOString().split("T")[0]
  const [date, setDate] = useState(today)
  const [classId, setClassId] = useState("")
  const [sectionId, setSectionId] = useState("")
  const [records, setRecords] = useState<Record<number, string>>({})
  const [remarkInput, setRemarkInput] = useState<Record<number, string>>({})

  const isTeacher = user?.role?.name === "Teacher"
  const isStaff = user?.role?.name === "Admin" || isTeacher

  const { data: classes } = useQuery({ queryKey: ["classes"], queryFn: () => classesApi.list().then(r => r.data as SchoolClass[]) })

  const { data: teacherSections } = useQuery({
    queryKey: ["teacher-assigned-sections"],
    queryFn: async () => {
      const res = await homeworkApi.assigned()
      const combos = res.data as { section_id: number }[]
      return new Set(combos.map((c) => c.section_id))
    },
    enabled: isTeacher,
  })

  const visibleClasses = useMemo(() => {
    if (!isTeacher || !classes || !teacherSections) return classes
    return classes.filter((c) => c.sections?.some((s) => teacherSections.has(s.id)))
  }, [classes, isTeacher, teacherSections])

  const { data: sections } = useQuery({
    queryKey: ["sections", classId],
    queryFn: () => sectionsApi.list(classId ? Number(classId) : undefined).then((r) => r.data as Section[]),
    enabled: !!classId,
  })

  const visibleSections = useMemo(() => {
    if (!sections) return sections
    if (!teacherSections) return sections
    return sections.filter((s) => teacherSections.has(s.id))
  }, [sections, teacherSections])

  const sheetQuery = useQuery({
    queryKey: ["attendance-marksheet", sectionId, date],
    queryFn: () => attendanceApi.markSheet(Number(sectionId), date).then((r) => r.data as AttendanceMarkSheet),
    enabled: !!sectionId && !!date,
  })

  const mergedRecords = useMemo(() => {
    if (!sheetQuery.data) return null
    const map: Record<number, string> = {}
    sheetQuery.data.rows.forEach((row) => { map[row.student_id] = row.status })
    return map
  }, [sheetQuery.data])

  const activeRows: AttendanceMarkRow[] = useMemo(() => sheetQuery.data?.rows || [], [sheetQuery.data])

  const summaries = useMemo(() => {
    const cur = Object.keys(records).length ? records : mergedRecords || {}
    const counts: Record<string, number> = {}
    activeRows.forEach((r) => {
      const st = cur[r.student_id] || "present"
      counts[st] = (counts[st] || 0) + 1
    })
    return counts
  }, [records, mergedRecords, activeRows])

  const saveMutation = useMutation({
    mutationFn: (data: unknown) => attendanceApi.mark(data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["attendance-marksheet"] })
      toast.success(sheetQuery.data?.already_marked ? "Attendance updated" : "Attendance saved")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to save attendance")),
  })

  const loadHandler = () => {
    if (!mergedRecords) return
    const map: Record<number, string> = {}
    sheetQuery.data?.rows.forEach((r) => {
      map[r.student_id] = r.status
      if (r.remarks) setRemarkInput((p) => ({ ...p, [r.student_id]: r.remarks || "" }))
    })
    setRecords(map)
  }

  const setAll = (status: string) => {
    if (!activeRows.length) return
    setRecords((p) => {
      const next = { ...p }
      activeRows.forEach((r) => { next[r.student_id] = status })
      return next
    })
  }

  const handleSave = () => {
    if (!activeRows.length) return
    const data = {
      date,
      section_id: Number(sectionId),
      records: activeRows.map((row) => ({
        student_id: row.student_id,
        status: records[row.student_id] || "present",
        remarks: remarkInput[row.student_id] || null,
      })),
    }
    saveMutation.mutate(data)
  }

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between flex-wrap gap-3">
        <div>
          <h1 className="text-2xl font-bold">Daily Attendance</h1>
          <p className="text-sm text-gray-500 mt-1">
            All students are present by default. Only mark students who are absent, late, or on leave.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Link href="/attendance/leave">
            <Button variant="outline"><FileText className="w-4 h-4 mr-2" /> Leave Applications</Button>
          </Link>
          {isStaff && (
            <Link href="/attendance/penalties">
              <Button variant="outline"><CalendarCheck2 className="w-4 h-4 mr-2" /> Penalties</Button>
            </Link>
          )}
        </div>
      </div>

      <Card>
        <CardContent className="flex flex-wrap items-end gap-4 py-4">
          <Input label="Date" type="date" value={date} onChange={(e) => setDate(e.target.value)} className="w-full sm:w-48" />
          <Select
            label="Class"
            options={visibleClasses?.map((c) => ({ value: c.id, label: c.name })) || []}
            placeholder="Select Class"
            value={classId}
            onChange={(e) => { setClassId(e.target.value); setSectionId(""); setRecords({}); }}
            className="w-full sm:w-48"
          />
          <Select
            label="Section"
            options={visibleSections?.map((s) => ({ value: s.id, label: s.name })) || []}
            placeholder={sections ? "Select Section" : "Select class first"}
            value={sectionId}
            onChange={(e) => { setSectionId(e.target.value); setRecords({}); }}
            className="w-full sm:w-48"
            disabled={!classId}
          />
          <Button onClick={loadHandler} disabled={!sectionId || !sheetQuery.data}>
            <ClipboardCheck className="w-4 h-4 mr-2" /> Load / Refresh
          </Button>
        </CardContent>
      </Card>

      {sheetQuery.isLoading && <p className="text-sm text-gray-500">Loading students...</p>}
      {sheetQuery.isError && !sheetQuery.data && <p className="text-sm text-red-500">Failed to load attendance sheet</p>}

      {activeRows.length > 0 && (
        <>
          <div className="flex flex-wrap items-center gap-3">
            <span className="text-sm text-gray-500">Set all:</span>
            <Button size="sm" onClick={() => setAll("present")}>Present</Button>
            <Button size="sm" variant="outline" onClick={() => setAll("absent")}>Absent</Button>
            <Button size="sm" variant="outline" onClick={() => setAll("late")}>Late</Button>
            <Button size="sm" variant="outline" onClick={() => setAll("leave")}>Leave</Button>
            <span className="ml-auto flex flex-wrap gap-2 text-xs">
              <Badge variant="success">Present: {summaries.present || 0}</Badge>
              <Badge variant="danger">Absent: {summaries.absent || 0}</Badge>
              <Badge variant="warning">Late: {summaries.late || 0}</Badge>
              <Badge variant="info">Leave: {summaries.leave || 0}</Badge>
            </span>
          </div>

          <Card>
            <CardHeader>
              <div className="flex items-center justify-between gap-3 flex-wrap">
                <h2 className="font-semibold">
                  {sheetQuery.data?.class_name} - Section {sheetQuery.data?.section_name} • {formatDate(date)}
                  {sheetQuery.data?.already_marked && <Badge className="ml-2" variant="neutral">Already marked</Badge>}
                </h2>
                <Button onClick={handleSave} loading={saveMutation.isPending}>
                  <Save className="w-4 h-4 mr-2" /> Save
                </Button>
              </div>
            </CardHeader>
            <CardContent className="p-0">
              <div className="overflow-x-auto">
              <table className="w-full min-w-[640px]">
                <thead className="bg-gray-50 border-b">
                  <tr>
                    <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Roll</th>
                    <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Student</th>
                    <th className="text-center px-6 py-3 text-xs font-medium text-gray-500 uppercase">Status</th>
                    <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase hidden md:table-cell">Remarks</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {activeRows.map((row) => {
                    const current = records[row.student_id] || row.status || "present"
                    return (
                      <tr key={row.student_id} className="hover:bg-gray-50">
                        <td className="px-6 py-3 text-sm font-mono">{row.roll_number ?? row.student_no}</td>
                        <td className="px-6 py-3 text-sm">
                          {row.student_name}
                          {row.approved_leave && (
                            <span className="ml-2"><Badge variant="info">Approved leave</Badge></span>
                          )}
                        </td>
                        <td className="px-6 py-3">
                          <div className="flex justify-center gap-2 flex-wrap">
                            {STATUSES.map((st) => (
                              <button
                                key={st}
                                onClick={() => setRecords((p) => ({ ...p, [row.student_id]: st }))}
                                className={`px-3 py-1 rounded text-xs font-medium transition-colors cursor-pointer ${
                                  current === st ? statusStyles[st] : "bg-gray-50 text-gray-400 hover:bg-gray-100"
                                }`}
                              >
                                {st.charAt(0).toUpperCase() + st.slice(1)}
                              </button>
                            ))}
                          </div>
                        </td>
                        <td className="px-6 py-3 hidden md:table-cell">
                          <input
                            value={remarkInput[row.student_id] || ""}
                            onChange={(e) => setRemarkInput((p) => ({ ...p, [row.student_id]: e.target.value }))}
                            placeholder={current === "leave" ? "e.g. approved leave" : ""}
                            className="w-full rounded-lg border border-gray-200 px-2 py-1 text-xs focus:outline-none focus:ring-1 focus:ring-blue-500"
                          />
                          <VoiceInput
                            variant="compact"
                            value={remarkInput[row.student_id] || ""}
                            onChange={(v) => setRemarkInput((p) => ({ ...p, [row.student_id]: v }))}
                            label="the remark"
                            className="mt-1"
                          />
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
              </div>
            </CardContent>
          </Card>
        </>
      )}

      {isTeacher && teacherSections && visibleClasses?.length === 0 && (
        <Card><CardContent className="py-8 text-center text-gray-500">No sections assigned to you</CardContent></Card>
      )}
    </div>
  )
}

function AttendancePageInner() {
  const { isSelfService } = usePermission()
  if (isSelfService) return <SelfAttendancePortal />
  return <MarkAttendancePage />
}

export default function AttendancePage() {
  return (
    <PermissionGate codename="view_attendance" allowSelfService>
      <AttendancePageInner />
    </PermissionGate>
  )
}
