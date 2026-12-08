"use client"

import { useState } from "react"
import { useQuery } from "@tanstack/react-query"
import { studentsApi, teachersApi, timetableApi } from "@/lib/api"
import { useAuth } from "@/lib/auth"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Select from "@/components/ui/select"
import { Spinner } from "@/components/ui/spinner"
import type { MyChild, Teacher, TimetableEntry } from "@/lib/types"
import { CalendarClock, RefreshCw } from "lucide-react"

interface DayColumn {
  day_id: number
  day_name: string
}

interface PeriodRow {
  period_id: number
  period_name: string
  period_start: string | null
  period_end: string | null
  is_break: boolean
}

function buildGrid(entries: TimetableEntry[]) {
  const days = new Map<number, DayColumn>()
  const periods = new Map<number, PeriodRow>()
  const cells = new Map<string, TimetableEntry>()

  for (const e of entries) {
    if (e.day_id) {
      days.set(e.day_id, { day_id: e.day_id, day_name: e.day_name || `Day ${e.day_id}` })
    }
    if (e.period_id) {
      periods.set(e.period_id, {
        period_id: e.period_id,
        period_name: e.period_name || `Period ${e.period_id}`,
        period_start: e.period_start,
        period_end: e.period_end,
        is_break: !!e.is_break,
      })
    }
    if (e.day_id && e.period_id) cells.set(`${e.day_id}:${e.period_id}`, e)
  }

  const dayList = [...days.values()].sort((a, b) => a.day_id - b.day_id)
  const periodList = [...periods.values()].sort((a, b) => {
    if (a.period_start && b.period_start) return a.period_start.localeCompare(b.period_start)
    return a.period_id - b.period_id
  })

  return { dayList, periodList, cells }
}

/**
 * Read-only timetable for students, parents and teachers.
 * Students/parents see their own (or child's) schedule; teachers see their own load.
 */
export function ReadOnlyTimetableView() {
  const { user, loading: authLoading } = useAuth()
  const roleName = user?.role?.name ?? ""
  const [childId, setChildId] = useState("")

  const isTeacher = roleName === "Teacher"
  const isParent = roleName === "Parent"

  const childrenQ = useQuery({
    queryKey: ["my-children"],
    queryFn: () => studentsApi.myChildren().then((r) => r.data as MyChild[]),
    enabled: !isTeacher && isParent,
  })

  const meQ = useQuery({
    queryKey: ["my-student-profile"],
    queryFn: () => studentsApi.me().then((r) => r.data as MyChild),
    enabled: !isTeacher && !isParent,
  })

  const teachersQ = useQuery({
    queryKey: ["teachers", "for-timetable"],
    queryFn: () => teachersApi.list({ limit: 200 }).then((r) => r.data as Teacher[]),
    enabled: isTeacher,
  })

  const children: MyChild[] = isTeacher ? [] : isParent ? childrenQ.data ?? [] : meQ.data ? [meQ.data] : []
  const selectedChild = children.find((c) => String(c.id) === childId) ?? children[0]
  const myTeacher = (teachersQ.data ?? []).find((t) => t.user_id === user?.id)

  const studentId = isTeacher ? undefined : selectedChild?.id
  const teacherId = isTeacher ? myTeacher?.id : undefined

  const entriesQ = useQuery({
    queryKey: ["my-timetable", studentId, teacherId],
    queryFn: () =>
      (studentId
        ? timetableApi.byStudent(studentId)
        : timetableApi.byTeacher(teacherId as number)
      ).then((r) => r.data as TimetableEntry[]),
    enabled: !!studentId || !!teacherId,
  })

  const loading =
    authLoading ||
    (isTeacher ? teachersQ.isLoading : isParent ? childrenQ.isLoading : meQ.isLoading)

  if (loading) return <Spinner />

  if (isTeacher && !myTeacher) {
    return (
      <Card>
        <CardContent className="py-10 text-center text-gray-500">No teacher profile linked</CardContent>
      </Card>
    )
  }

  if (!isTeacher && !studentId) {
    return (
      <Card>
        <CardContent className="py-10 text-center text-gray-500">No student profile linked</CardContent>
      </Card>
    )
  }

  const { dayList, periodList, cells } = buildGrid(entriesQ.data ?? [])

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">My Timetable</h1>
          <p className="text-sm text-gray-500 mt-1">
            {isTeacher
              ? `${myTeacher?.first_name} ${myTeacher?.last_name} • ${myTeacher?.employee_id}`
              : `${selectedChild?.first_name} ${selectedChild?.last_name}${
                  selectedChild?.class_name ? ` • ${selectedChild.class_name} - ${selectedChild.section_name}` : ""
                }`}
          </p>
        </div>
        <Button variant="secondary" size="sm" onClick={() => entriesQ.refetch()}>
          <RefreshCw className="w-4 h-4 mr-2" /> Refresh
        </Button>
      </div>

      {!isTeacher && children.length > 1 && (
        <Select
          label="Select Child"
          value={String(selectedChild?.id ?? "")}
          onChange={(e) => setChildId(e.target.value)}
          options={children.map((c) => ({
            value: String(c.id),
            label: `${c.first_name} ${c.last_name}${c.class_name ? ` — ${c.class_name} ${c.section_name}` : ""}`,
          }))}
        />
      )}

      <Card>
        <CardHeader>
          <h2 className="font-semibold">
            <CalendarClock className="w-4 h-4 inline mr-2" />Weekly Schedule
          </h2>
        </CardHeader>
        <CardContent className="p-0">
          {entriesQ.isLoading ? (
            <div className="py-10"><Spinner /></div>
          ) : periodList.length === 0 || dayList.length === 0 ? (
            <p className="text-center text-gray-400 py-10 text-sm">
              No published timetable yet. Check back once your school publishes the schedule.
            </p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm border-collapse">
                <thead>
                  <tr className="text-left text-gray-500 border-b bg-gray-50">
                    <th className="px-4 py-3 font-medium sticky left-0 bg-gray-50">Time</th>
                    {dayList.map((d) => (
                      <th key={d.day_id} className="px-4 py-3 font-medium whitespace-nowrap">
                        {d.day_name}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {periodList.map((p) => (
                    <tr key={p.period_id} className="border-b last:border-0 align-top">
                      <td className={`px-4 py-3 sticky left-0 bg-white whitespace-nowrap ${p.is_break ? "text-gray-400" : ""}`}>
                        <div className="font-medium">{p.period_name}</div>
                        <div className="text-xs text-gray-400">
                          {p.period_start && p.period_end ? `${p.period_start} – ${p.period_end}` : ""}
                        </div>
                      </td>
                      {dayList.map((d) => {
                        const entry = cells.get(`${d.day_id}:${p.period_id}`)
                        return (
                          <td key={d.day_id} className="px-3 py-2 min-w-[9rem]">
                            {entry ? (
                              <div className="rounded-lg border border-blue-100 bg-blue-50 px-3 py-2">
                                <div className="font-semibold text-blue-900">
                                  {entry.subject_name || "Class"}
                                </div>
                                <div className="text-xs text-blue-700 mt-0.5">
                                  {entry.class_name}
                                  {entry.section_name ? ` — ${entry.section_name}` : ""}
                                </div>
                                {!isTeacher && entry.teacher_name && (
                                  <div className="text-xs text-gray-600">{entry.teacher_name}</div>
                                )}
                                {entry.room_name && (
                                  <div className="text-xs text-gray-500">{entry.room_name}</div>
                                )}
                              </div>
                            ) : (
                              <span className="text-xs text-gray-300">—</span>
                            )}
                          </td>
                        )
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
