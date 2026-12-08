"use client"

import { useState } from "react"
import { useQuery, useMutation } from "@tanstack/react-query"
import {
  academicYearsApi,
  periodsApi,
  schoolDaysApi,
  subjectsApi,
  timetableApi,
} from "@/lib/api"
import type {
  AcademicYear,
  FreeRoom,
  FreeTeacher,
  Period,
  SchoolDay,
  Subject,
  TimetableValidateResult,
} from "@/lib/types"
import { Card, CardContent } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Select from "@/components/ui/select"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { AlertTriangle, CheckCircle2, Search } from "lucide-react"
import { toast } from "sonner"
import { apiErrorMessage, cn } from "@/lib/utils"

export function ReportsTab() {
  const [ayId, setAyId] = useState<number | "">("")
  const [dayId, setDayId] = useState<number | "">("")
  const [periodId, setPeriodId] = useState<number | "">("")
  const [validateResult, setValidateResult] = useState<TimetableValidateResult | null>(null)
  const [codeFilter, setCodeFilter] = useState("")
  const [showWarnings, setShowWarnings] = useState(true)

  const yearsQ = useQuery({
    queryKey: ["academic-years"],
    queryFn: () => academicYearsApi.list({ limit: 200 }).then(r => r.data as AcademicYear[]),
    retry: false,
  })
  const daysQ = useQuery({
    queryKey: ["school-days"],
    queryFn: () => schoolDaysApi.list().then(r => r.data as SchoolDay[]),
  })
  const periodsQ = useQuery({
    queryKey: ["periods"],
    queryFn: () => periodsApi.list().then(r => r.data as Period[]),
  })
  const subjectsQ = useQuery({
    queryKey: ["subjects"],
    queryFn: () => subjectsApi.list({ limit: 200 }).then(r => r.data as Subject[]),
  })

  const DEFAULT_YEAR_FALLBACK: AcademicYear = {
    id: 1,
    name: "2025-2026",
    start_date: "2025-04-01",
    end_date: "2026-03-31",
    is_current: true,
    school_id: 1,
  }
  const years = yearsQ.data?.length ? yearsQ.data : yearsQ.isError ? [DEFAULT_YEAR_FALLBACK] : []
  const fallbackAyId: number | "" = years.length
    ? (years.find(y => y.is_current) ?? years[0]).id
    : ""

  const effectiveAyId: number | "" = ayId !== "" ? ayId : fallbackAyId

  const workingDays = (daysQ.data || [])
    .filter(d => d.is_working)
    .sort((a, b) => a.order - b.order)
  const teachingPeriods = (periodsQ.data || [])
    .filter(p => !p.is_break)
    .sort((a, b) => a.order - b.order)

  const validateMutation = useMutation({
    mutationFn: () =>
      timetableApi
        .validate({ academic_year_id: effectiveAyId === "" ? undefined : effectiveAyId })
        .then(r => r.data as TimetableValidateResult),
    onSuccess: res => {
      setValidateResult(res)
      toast.success(
        res.is_valid
          ? `Validated ${res.checked} entries — no hard conflicts`
          : `${res.conflicts.length} conflict(s) found`
      )
    },
    onError: err => toast.error(apiErrorMessage(err, "Validation failed")),
  })

  const freeRoomsQ = useQuery({
    queryKey: ["free-rooms", dayId, periodId, effectiveAyId],
    queryFn: () =>
      timetableApi
        .freeRooms({
          day_id: dayId as number,
          period_id: periodId as number,
          academic_year_id: effectiveAyId === "" ? undefined : effectiveAyId,
        })
        .then(r => r.data as FreeRoom[]),
    enabled: dayId !== "" && periodId !== "",
  })

  const freeTeachersQ = useQuery({
    queryKey: ["free-teachers", dayId, periodId, effectiveAyId],
    queryFn: () =>
      timetableApi
        .freeTeachers({
          day_id: dayId as number,
          period_id: periodId as number,
          academic_year_id: effectiveAyId === "" ? undefined : effectiveAyId,
        })
        .then(r => r.data as FreeTeacher[]),
    enabled: dayId !== "" && periodId !== "",
  })

  if (daysQ.isError || periodsQ.isError) {
    return <div className="py-10 text-center text-sm text-red-500">Failed to load reports data.</div>
  }
  if (daysQ.isPending || periodsQ.isPending) return <Spinner />

  const dayOptions = workingDays.map(d => ({ value: d.id, label: d.day_name }))
  const periodOptions = teachingPeriods.map(p => ({
    value: p.id,
    label: `${p.name} (${p.start_time.slice(0, 5)}-${p.end_time.slice(0, 5)})`,
  }))
  const yearOptions = (years.length ? years : (yearsQ.data || [])).map(y => ({
    value: y.id,
    label: `${y.name}${y.is_current ? " (Current)" : ""}`,
  }))

  const subjectName = (name: string | null) => {
    if (!name) return ""
    const s = (subjectsQ.data || []).find(x => x.name === name)
    return s && s.code ? `${s.name} (${s.code})` : name
  }

  const issues = [
    ...(validateResult?.conflicts || []).map(i => ({ ...i, kind: "conflict" as const })),
    ...(showWarnings ? (validateResult?.warnings || []).map(i => ({ ...i, kind: "warning" as const })) : []),
  ].filter(i => !codeFilter || i.code.toLowerCase().includes(codeFilter.toLowerCase()))

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-3">
        <div className="w-56">
          <Select
            label="Academic Year"
            value={effectiveAyId}
            options={yearOptions}
            onChange={e => setAyId(e.target.value ? Number(e.target.value) : "")}
          />
        </div>
        <div className="w-44">
          <Select
            label="Day"
            value={dayId}
            options={dayOptions}
            onChange={e => setDayId(e.target.value ? Number(e.target.value) : "")}
            placeholder="Select day"
          />
        </div>
        <div className="w-56">
          <Select
            label="Period"
            value={periodId}
            options={periodOptions}
            onChange={e => setPeriodId(e.target.value ? Number(e.target.value) : "")}
            placeholder="Select period"
          />
        </div>
        <Button
          loading={validateMutation.isPending}
          onClick={() => validateMutation.mutate()}
        >
          <CheckCircle2 className="w-4 h-4 mr-1" /> Validate
        </Button>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <Card>
          <CardContent className="p-4">
            <div className="flex items-center justify-between mb-3">
              <h2 className="font-semibold">Validation</h2>
              {validateResult && (
                <Badge variant={validateResult.is_valid ? "success" : "danger"}>
                  {validateResult.is_valid ? "Valid" : `${validateResult.conflicts.length} conflicts`}
                </Badge>
              )}
            </div>
            {!validateResult && (
              <p className="text-sm text-gray-500 py-6 text-center">
                Run Validate to check hard conflicts and soft warnings before publishing.
              </p>
            )}
            {validateResult && (
              <div className="space-y-3 text-sm">
                <div className="flex flex-wrap gap-3">
                  <span>Checked: <b>{validateResult.checked}</b></span>
                  <span className="text-red-700">Conflicts: <b>{validateResult.conflicts.length}</b></span>
                  <span className="text-amber-700">Warnings: <b>{validateResult.warnings.length}</b></span>
                  <span className="text-gray-500">Version: {validateResult.version_id ?? "—"}</span>
                </div>

                <div className="flex items-center gap-3">
                  <div className="relative flex-1">
                    <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
                    <input
                      value={codeFilter}
                      onChange={e => setCodeFilter(e.target.value)}
                      placeholder="Filter by code (e.g. teacher_max_day)"
                      className="block w-full rounded-lg border border-gray-300 pl-9 pr-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                    />
                  </div>
                  <label className="flex items-center gap-1.5 text-xs text-gray-600 whitespace-nowrap">
                    <input
                      type="checkbox"
                      checked={showWarnings}
                      onChange={e => setShowWarnings(e.target.checked)}
                    />
                    Warnings
                  </label>
                </div>

                <div className="max-h-[360px] overflow-y-auto space-y-2">
                  {issues.length === 0 && (
                    <p className="text-center text-gray-400 py-6">No matching issues.</p>
                  )}
                  {issues.map((i, idx) => (
                    <div
                      key={`${i.kind}-${i.code}-${i.entry_id ?? idx}-${idx}`}
                      className={cn(
                        "p-3 rounded-lg border text-xs",
                        i.kind === "conflict" ? "bg-red-50 border-red-200" : "bg-amber-50 border-amber-200"
                      )}
                    >
                      <div className="flex items-center gap-2 mb-1">
                        <AlertTriangle className={cn("w-3.5 h-3.5", i.kind === "conflict" ? "text-red-600" : "text-amber-600")} />
                        <Badge variant={i.kind === "conflict" ? "danger" : "warning"}>{i.code}</Badge>
                        <span className="text-gray-600">{i.message}</span>
                      </div>
                      <div className="text-gray-600">
                        {[i.day_name, i.period_name, i.section_name, i.teacher_name, subjectName(i.subject_name), i.room_name]
                          .filter(Boolean)
                          .join(" · ")}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardContent className="p-4">
            <div className="flex items-center justify-between mb-3">
              <h2 className="font-semibold">Free Rooms & Teachers</h2>
              <span className="text-xs text-gray-500">
                {dayId !== "" && periodId !== ""
                  ? "for selected slot"
                  : "pick day + period"}
              </span>
            </div>
            {dayId === "" || periodId === "" ? (
              <p className="text-sm text-gray-500 py-6 text-center">
                Select a day and period to list free rooms and available teachers.
              </p>
            ) : freeRoomsQ.isLoading || freeTeachersQ.isLoading ? (
              <Spinner />
            ) : (
              <div className="grid grid-cols-2 gap-4">
                <div>
                  <div className="text-xs font-semibold text-gray-500 uppercase mb-2">
                    Free Rooms ({freeRoomsQ.data?.length ?? 0})
                  </div>
                  <div className="space-y-1.5 max-h-[360px] overflow-y-auto">
                    {(freeRoomsQ.data || []).map(r => (
                      <div key={r.room_id} className="flex items-center justify-between px-2.5 py-2 bg-green-50 border border-green-100 rounded text-sm">
                        <span className="font-medium truncate">{r.room_name}</span>
                        <span className="text-xs text-gray-500 shrink-0 ml-2">
                          {r.room_type}{r.capacity != null ? ` · ${r.capacity}` : ""}
                        </span>
                      </div>
                    ))}
                    {(freeRoomsQ.data || []).length === 0 && (
                      <p className="text-xs text-gray-400 text-center py-4">No free rooms.</p>
                    )}
                  </div>
                </div>
                <div>
                  <div className="text-xs font-semibold text-gray-500 uppercase mb-2">
                    Free Teachers ({freeTeachersQ.data?.filter(t => t.available).length ?? 0})
                  </div>
                  <div className="space-y-1.5 max-h-[360px] overflow-y-auto">
                    {(freeTeachersQ.data || []).map(t => (
                      <div
                        key={t.teacher_id}
                        className={cn(
                          "flex items-center justify-between px-2.5 py-2 border rounded text-sm",
                          t.available ? "bg-green-50 border-green-100" : "bg-gray-50 border-gray-100"
                        )}
                      >
                        <span className={cn("font-medium truncate", !t.available && "text-gray-400")}>
                          {t.teacher_name}
                        </span>
                        <Badge variant={t.available ? "success" : "neutral"}>
                          {t.available ? "Free" : "Busy"}
                        </Badge>
                      </div>
                    ))}
                    {(freeTeachersQ.data || []).length === 0 && (
                      <p className="text-xs text-gray-400 text-center py-4">No teachers.</p>
                    )}
                  </div>
                </div>
              </div>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
