"use client"

import { useMemo, useState } from "react"
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query"
import {
  academicYearsApi,
  classesApi,
  periodsApi,
  roomsApi,
  schoolDaysApi,
  teachersApi,
  timetableApi,
} from "@/lib/api"
import type {
  AcademicYear,
  Period,
  PreflightResult,
  Room,
  RoomAvailability,
  SchoolClass,
  SchoolDay,
  SectionAvailability,
  Teacher,
  TimetableEntry,
  TimetableGenerateResult,
  TimetableValidateResult,
  TeacherAvailability,
  TimetableConstraint,
  TimetableVersion,
} from "@/lib/types"
import { Card, CardContent } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import Select from "@/components/ui/select"
import { Modal } from "@/components/ui/modal"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { usePermission } from "@/lib/auth"
import { ReadOnlyTimetableView } from "@/components/timetable/read-only-view"
import { SetupTab } from "@/components/timetable/setup-tab"
import { AssignmentsTab } from "@/components/timetable/assignments-tab"
import { ReportsTab } from "@/components/timetable/reports-tab"
import {
  AlertTriangle,
  ArrowLeftRight,
  CalendarClock,
  ClipboardCheck,
  ListChecks,
  Lock,
  Pencil,
  Plus,
  Printer,
  RefreshCw,
  Settings,
  Shield,
  Trash2,
  Unlock,
  Users,
  Zap,
} from "lucide-react"
import { toast } from "sonner"
import { cn, apiErrorMessage, formatDate } from "@/lib/utils"
import { PermissionGate } from "@/components/permission-gate"

type View = "class" | "master" | "teacher" | "room"
type AdminTab = "timetable" | "availability" | "constraints" | "versions" | "setup" | "assignments" | "reports"
type AvailEntity = "teacher" | "room" | "section"

const SUBJECT_COLORS = [
  "bg-blue-50 border-blue-200",
  "bg-emerald-50 border-emerald-200",
  "bg-amber-50 border-amber-200",
  "bg-purple-50 border-purple-200",
  "bg-rose-50 border-rose-200",
  "bg-teal-50 border-teal-200",
  "bg-indigo-50 border-indigo-200",
  "bg-orange-50 border-orange-200",
  "bg-cyan-50 border-cyan-200",
  "bg-lime-50 border-lime-200",
]

function colorForSubject(id: number) {
  return SUBJECT_COLORS[id % SUBJECT_COLORS.length]
}

const timeLabel = (t?: string | null) => (t ? t.slice(0, 5) : "")

const EMPTY_FORM = {
  day_id: "",
  period_id: "",
  subject_id: "",
  teacher_id: "",
  room_id: "",
}

const CONSTRAINT_TYPES = [
  { value: "teacher_max_periods_day", label: "Max Periods/Day (Teacher)" },
  { value: "teacher_max_periods_week", label: "Max Periods/Week (Teacher)" },
  { value: "teacher_max_consecutive", label: "Max Consecutive Periods" },
  { value: "subject_max_per_day", label: "Max Same Subject/Day" },
  { value: "avoid_same_subject_day", label: "Avoid Same Subject/Day" },
  { value: "teacher_preferred_period", label: "Teacher Preferred Periods" },
  { value: "subject_preferred_period", label: "Subject Preferred (morning/afternoon)" },
  { value: "room_required_type", label: "Required Room Type" },
]

function AdminTimetablePage() {
  const queryClient = useQueryClient()

  const [adminTab, setAdminTab] = useState<AdminTab>("timetable")
  const [view, setView] = useState<View>("class")
  const [ayId, setAyId] = useState<number | "">("")
  const [classId, setClassId] = useState<number | "">("")
  const [sectionId, setSectionId] = useState<number | "">("")
  const [teacherId, setTeacherId] = useState<number | "">("")
  const [roomId, setRoomId] = useState<number | "">("")

  const [modalOpen, setModalOpen] = useState(false)
  const [editEntry, setEditEntry] = useState<TimetableEntry | null>(null)
  const [form, setForm] = useState(EMPTY_FORM)
  const [genResult, setGenResult] = useState<TimetableGenerateResult | null>(null)

  // Preflight + swap
  const [preflightResult, setPreflightResult] = useState<PreflightResult | null>(null)
  const [swapMode, setSwapMode] = useState(false)
  const [swapPick, setSwapPick] = useState<TimetableEntry | null>(null)

  // Version state (selected for editor / validate)
  const [versionId, setVersionId] = useState<number | "">("")
  const [validateResult, setValidateResult] = useState<TimetableValidateResult | null>(null)

  // Availability state
  const [availEntity, setAvailEntity] = useState<AvailEntity>("teacher")
  const [availTargetId, setAvailTargetId] = useState<number | "">("")

  // Constraint state
  const [constraintModal, setConstraintModal] = useState(false)
  const [constraintForm, setConstraintForm] = useState({ constraint_type: "teacher_max_periods_day", target_type: "global", target_id: "", value: "6", priority: "soft" })

  // Version state
  const [versionModal, setVersionModal] = useState(false)
  const [versionForm, setVersionForm] = useState({ label: "", notes: "" })

  const yearsQ = useQuery({
    queryKey: ["academic-years"],
    queryFn: () => academicYearsApi.list({ limit: 200 }).then(r => r.data as AcademicYear[]),
    retry: false,
  })
  const classesQ = useQuery({ queryKey: ["classes"], queryFn: () => classesApi.list({ limit: 200 }).then(r => r.data as SchoolClass[]) })
  const daysQ = useQuery({ queryKey: ["school-days"], queryFn: () => schoolDaysApi.list().then(r => r.data as SchoolDay[]) })
  const periodsQ = useQuery({ queryKey: ["periods"], queryFn: () => periodsApi.list().then(r => r.data as Period[]) })
  const teachersQ = useQuery({ queryKey: ["teachers"], queryFn: () => teachersApi.list({ limit: 200 }).then(r => r.data as Teacher[]) })
  const roomsQ = useQuery({ queryKey: ["rooms"], queryFn: () => roomsApi.list({ limit: 200 }).then(r => r.data as Room[]) })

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
  const effectiveClassId: number | "" = classId !== "" ? classId : classesQ.data?.[0]?.id ?? ""
  const currentClass: SchoolClass | undefined = classesQ.data?.find(c => c.id === effectiveClassId)
  const effectiveSectionId: number | "" =
    effectiveClassId === "" || !currentClass?.sections?.length
      ? ""
      : sectionId !== "" && currentClass.sections.some(s => s.id === sectionId)
        ? sectionId
        : currentClass.sections[0].id

  // Queries
  const versionsForYearQ = useQuery({
    queryKey: ["timetable-versions", effectiveAyId],
    queryFn: () => timetableApi.listVersions(effectiveAyId as number).then(r => r.data as TimetableVersion[]),
    enabled: effectiveAyId !== "",
  })

  const versionOptions = (versionsForYearQ.data || []).map(v => ({
    value: v.id,
    label: `v${v.version_number}${v.status === "published" ? " (published)" : ""} · ${v.entry_count}`,
  }))

  function pickVersionId(versions: TimetableVersion[] | undefined): number | "" {
    if (!versions?.length) return ""
    const published = versions.find(v => v.status === "published")
    return (published ?? versions[0]).id
  }

  const effectiveVersionId: number | "" =
    versionId !== "" && (versionsForYearQ.data || []).some(v => v.id === versionId)
      ? versionId
      : pickVersionId(versionsForYearQ.data)

  const entriesQuery = useQuery({
    queryKey: ["timetable", view, effectiveAyId, effectiveClassId, effectiveSectionId, teacherId, roomId, effectiveVersionId],
    queryFn: () => {
      const versionParams = effectiveVersionId === "" ? {} : { version_id: effectiveVersionId }
      if (view === "master") {
        return timetableApi.list({
          academic_year_id: effectiveAyId === "" ? undefined : effectiveAyId,
          ...versionParams,
        }).then(r => r.data as TimetableEntry[])
      }
      if (view === "class") {
        return timetableApi.list({
          academic_year_id: effectiveAyId === "" ? undefined : effectiveAyId,
          class_id: effectiveClassId === "" ? undefined : effectiveClassId,
          section_id: effectiveSectionId === "" ? undefined : effectiveSectionId,
          ...versionParams,
        }).then(r => r.data as TimetableEntry[])
      }
      if (view === "teacher" && teacherId !== "") {
        return timetableApi.byTeacher(teacherId, {
          academic_year_id: effectiveAyId === "" ? undefined : effectiveAyId,
          ...versionParams,
        }).then(r => r.data as TimetableEntry[])
      }
      if (view === "room" && roomId !== "") {
        return timetableApi.byRoom(roomId, {
          academic_year_id: effectiveAyId === "" ? undefined : effectiveAyId,
          ...versionParams,
        }).then(r => r.data as TimetableEntry[])
      }
      return Promise.resolve([] as TimetableEntry[])
    },
  })

  type AvailabilityRow = TeacherAvailability | RoomAvailability | SectionAvailability

  const availQ = useQuery<AvailabilityRow[]>({
    queryKey: ["timetable-availability", availEntity, availTargetId],
    queryFn: async () => {
      if (availEntity === "teacher") {
        const r = await timetableApi.listAvailability({
          teacher_id: availTargetId === "" ? undefined : availTargetId,
        })
        return r.data as TeacherAvailability[]
      }
      if (availEntity === "room") {
        const r = await timetableApi.listRoomAvailability({
          room_id: availTargetId === "" ? undefined : availTargetId,
        })
        return r.data as RoomAvailability[]
      }
      const r = await timetableApi.listSectionAvailability({
        section_id: availTargetId === "" ? undefined : availTargetId,
      })
      return r.data as SectionAvailability[]
    },
    enabled: adminTab === "availability" && availTargetId !== "",
  })

  const constraintsQ = useQuery({
    queryKey: ["timetable-constraints"],
    queryFn: () => timetableApi.listConstraints().then(r => r.data as TimetableConstraint[]),
    enabled: adminTab === "constraints",
  })

  const versionsQ = useQuery({
    queryKey: ["timetable-versions", effectiveAyId],
    queryFn: () => timetableApi.listVersions(effectiveAyId as number).then(r => r.data as TimetableVersion[]),
    enabled: adminTab === "versions" && effectiveAyId !== "",
  })

  const workingDays: SchoolDay[] = useMemo(
    () => (daysQ.data || []).filter(d => d.is_working).sort((a, b) => a.order - b.order),
    [daysQ.data]
  )
  const orderedPeriods: Period[] = useMemo(
    () => (periodsQ.data || []).sort((a, b) => a.order - b.order || timeLabel(a.start_time).localeCompare(timeLabel(b.start_time))),
    [periodsQ.data]
  )

  const entriesMap = useMemo(() => {
    const map = new Map<string, TimetableEntry>()
    for (const e of entriesQuery.data || []) map.set(`${e.day_id}-${e.period_id}`, e)
    return map
  }, [entriesQuery.data])

  const masterSections = useMemo(() => {
    if (view !== "master") return []
    const rows = new Map<number, { classId: number; className: string; sectionId: number; sectionName: string }>()
    for (const c of classesQ.data || []) {
      for (const s of c.sections || []) {
        rows.set(s.id, { classId: c.id, className: c.name, sectionId: s.id, sectionName: s.name })
      }
    }
    for (const e of entriesQuery.data || []) {
      if (!rows.has(e.section_id)) {
        rows.set(e.section_id, {
          classId: e.class_id,
          className: e.class_name || `Class ${e.class_id}`,
          sectionId: e.section_id,
          sectionName: e.section_name || "",
        })
      }
    }
    const bySection = new Map<number, TimetableEntry[]>()
    for (const e of entriesQuery.data || []) {
      const list = bySection.get(e.section_id) || []
      list.push(e)
      bySection.set(e.section_id, list)
    }
    return [...rows.values()]
      .map(r => {
        const entries = bySection.get(r.sectionId) || []
        const map = new Map<string, TimetableEntry>()
        for (const e of entries) map.set(`${e.day_id}-${e.period_id}`, e)
        return { ...r, entriesMap: map, entryCount: entries.length }
      })
      .sort((a, b) => a.className.localeCompare(b.className) || a.sectionName.localeCompare(b.sectionName))
  }, [view, classesQ.data, entriesQuery.data])

  const refetchEntries = () => queryClient.invalidateQueries({ queryKey: ["timetable"] })

  type EntryPayload = {
    academic_year_id?: number | ""
    class_id?: number | ""
    section_id?: number | ""
    version_id?: number | null
    day_id: number
    period_id: number
    subject_id: number
    teacher_id: number
    room_id: number
  }

  type GeneratePayload = {
    academic_year_id?: number
    class_id?: number
    section_id?: number
    version_id?: number
  }

  type ClearPayload = { section_id: number; academic_year_id?: number; version_id?: number }

  type ConstraintPayload = {
    constraint_type: string
    target_type: string
    target_id: number | null
    value: string
    priority: string
  }

  type VersionPayload = { label?: string; notes?: string }

  // Mutations
  const createMutation = useMutation({
    mutationFn: (data: EntryPayload) => timetableApi.create(data),
    onSuccess: () => { refetchEntries(); setModalOpen(false); setForm(EMPTY_FORM); toast.success("Entry added") },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed")),
  })

  const updateMutation = useMutation({
    mutationFn: ({ id, data }: { id: number; data: Partial<EntryPayload> }) => timetableApi.update(id, data),
    onSuccess: () => { refetchEntries(); setModalOpen(false); setForm(EMPTY_FORM); setEditEntry(null); toast.success("Entry updated") },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed")),
  })

  const deleteMutation = useMutation({
    mutationFn: (id: number) => timetableApi.delete(id),
    onSuccess: () => { refetchEntries(); toast.success("Entry removed") },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed")),
  })

  const unlockMutation = useMutation({
    mutationFn: (id: number) => timetableApi.unlock(id),
    onSuccess: () => {
      refetchEntries()
      toast.success("Unlocked — entry can be moved")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed")),
  })

  const generateMutation = useMutation({
    mutationFn: (data: GeneratePayload) => timetableApi.generate(data),
    onSuccess: (res) => {
      const d = res.data as TimetableGenerateResult
      setGenResult(d)
      queryClient.invalidateQueries({ queryKey: ["timetable"] })
      queryClient.invalidateQueries({ queryKey: ["timetable-versions"] })
      if (d.version_id) setVersionId(d.version_id)
      toast.success(`Generated ${d.placed}/${d.requested} periods`)
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Generation failed")),
  })

  const clearMutation = useMutation({
    mutationFn: (data: ClearPayload) =>
      timetableApi.clear(
        data.section_id,
        data.academic_year_id,
        data.version_id
      ),
    onSuccess: (res) => {
      const d = res.data as { deleted: number }
      refetchEntries()
      queryClient.invalidateQueries({ queryKey: ["timetable-versions"] })
      toast.success(`Cleared ${d.deleted} entries`)
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed")),
  })

  const validateMutation = useMutation({
    mutationFn: () =>
      timetableApi.validate({
        academic_year_id: effectiveAyId === "" ? undefined : effectiveAyId,
        version_id: effectiveVersionId === "" ? undefined : effectiveVersionId,
      }).then(r => r.data as TimetableValidateResult),
    onSuccess: (res) => {
      setValidateResult(res)
      toast.success(
        res.is_valid
          ? `Validated ${res.checked} entries — no hard conflicts`
          : `${res.conflicts.length} hard conflict(s)`
      )
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Validation failed")),
  })

  const preflightMutation = useMutation({
    mutationFn: () =>
      timetableApi
        .preflight({
          academic_year_id: effectiveAyId === "" ? undefined : effectiveAyId,
          class_id: effectiveClassId === "" ? undefined : effectiveClassId,
          section_id: effectiveSectionId === "" ? undefined : effectiveSectionId,
        })
        .then(r => r.data as PreflightResult),
    onSuccess: (res) => {
      setPreflightResult(res)
      toast.success(
        res.ready
          ? `Setup OK — ${res.sections} section(s), ${res.slots_per_section} slots each`
          : `${res.errors.length} setup error(s) block generation`
      )
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Preflight failed")),
  })

  const swapMutation = useMutation({
    mutationFn: ({ a, b }: { a: number; b: number }) =>
      timetableApi.swap(a, b).then(r => r.data as {
        ok: boolean
        conflicts: string[]
        details: string[]
      }),
    onSuccess: (res) => {
      if (res.ok) {
        toast.success("Entries swapped")
        refetchEntries()
        setSwapPick(null)
        setSwapMode(false)
      } else {
        toast.error(res.details.join("; ") || res.conflicts.join(", ") || "Swap conflicts")
      }
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Swap failed")),
  })

  const availMutation = useMutation({
    mutationFn: (data: { entity: AvailEntity; body: Record<string, unknown> }) => {
      if (data.entity === "room") return timetableApi.bulkRoomAvailability(data.body)
      if (data.entity === "section") return timetableApi.bulkSectionAvailability(data.body)
      return timetableApi.bulkAvailability(data.body)
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["timetable-availability"] })
      toast.success("Availability updated")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed")),
  })

  const deleteAvailMutation = useMutation({
    mutationFn: ({ entity, id }: { entity: AvailEntity; id: number }) => {
      if (entity === "room") return timetableApi.deleteRoomAvailability(id)
      if (entity === "section") return timetableApi.deleteSectionAvailability(id)
      return timetableApi.deleteAvailability(id)
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["timetable-availability"] })
      toast.success("Removed")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed")),
  })

  const constraintMutation = useMutation({
    mutationFn: (data: ConstraintPayload) => timetableApi.createConstraint(data),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ["timetable-constraints"] }); setConstraintModal(false); toast.success("Constraint added") },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed")),
  })

  const deleteConstraintMutation = useMutation({
    mutationFn: (id: number) => timetableApi.deleteConstraint(id),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ["timetable-constraints"] }); toast.success("Removed") },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed")),
  })

  const versionMutation = useMutation({
    mutationFn: (data: VersionPayload) => timetableApi.createVersion(effectiveAyId as number, data),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ["timetable-versions"] }); setVersionModal(false); setVersionForm({ label: "", notes: "" }); toast.success("Version created") },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed")),
  })

  const publishMutation = useMutation({
    mutationFn: (id: number) => timetableApi.publishVersion(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["timetable-versions"] })
      queryClient.invalidateQueries({ queryKey: ["timetable"] })
      toast.success("Version published")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed")),
  })

  const deleteVersionMutation = useMutation({
    mutationFn: (id: number) => timetableApi.deleteVersion(id),
    onSuccess: () => {
      if (versionId !== "" && versionId === effectiveVersionId) setVersionId("")
      queryClient.invalidateQueries({ queryKey: ["timetable-versions"] })
      toast.success("Version deleted")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed")),
  })

  const loading = classesQ.isPending || daysQ.isPending || periodsQ.isPending || teachersQ.isPending || roomsQ.isPending || (yearsQ.isPending && !yearsQ.isError)
  if (loading) {
    return <Spinner />
  }
  if (classesQ.isError || daysQ.isError || periodsQ.isError || teachersQ.isError || roomsQ.isError) {
    return (
      <div className="py-16 text-center space-y-3">
        <p className="text-sm text-red-500">Failed to load timetable data.</p>
        <Button
          variant="outline"
          onClick={() => {
            yearsQ.refetch()
            classesQ.refetch()
            daysQ.refetch()
            periodsQ.refetch()
            teachersQ.refetch()
            roomsQ.refetch()
          }}
        >
          Retry
        </Button>
      </div>
    )
  }

  const sectionOptions = currentClass?.sections?.map(s => ({ value: s.id, label: `${currentClass.name} - ${s.name}` })) || []
  const subjectOptions = currentClass?.subjects?.map(s => ({ value: s.id, label: s.code ? `${s.name} (${s.code})` : s.name })) || []
  const teacherOptions = (teachersQ.data || []).map(t => ({ value: t.id, label: `${t.first_name} ${t.last_name}` }))
  const activeRoomOptions = (roomsQ.data || []).filter(r => r.is_active).map(r => ({
    value: r.id,
    label: r.room_type === "class" ? r.room_name : `${r.room_name} (${r.room_type})`,
  }))

  const openAdd = (dayId?: number, periodId?: number) => {
    setEditEntry(null)
    setForm({ ...EMPTY_FORM, day_id: dayId ? String(dayId) : "", period_id: periodId ? String(periodId) : "" })
    setModalOpen(true)
  }

  const openEdit = (entry: TimetableEntry) => {
    setEditEntry(entry)
    setForm({
      day_id: String(entry.day_id),
      period_id: String(entry.period_id),
      subject_id: String(entry.subject_id),
      teacher_id: String(entry.teacher_id),
      room_id: String(entry.room_id),
    })
    setModalOpen(true)
  }

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    if (editEntry) {
      updateMutation.mutate({ id: editEntry.id, data: {
        day_id: Number(form.day_id), period_id: Number(form.period_id),
        subject_id: Number(form.subject_id), teacher_id: Number(form.teacher_id), room_id: Number(form.room_id),
      }})
    } else {
      createMutation.mutate({
        academic_year_id: effectiveAyId, class_id: effectiveClassId, section_id: effectiveSectionId,
        version_id: effectiveVersionId === "" ? null : effectiveVersionId,
        day_id: Number(form.day_id), period_id: Number(form.period_id),
        subject_id: Number(form.subject_id), teacher_id: Number(form.teacher_id), room_id: Number(form.room_id),
      })
    }
  }

  const canGenerate = view === "class" && (effectiveClassId !== "" || effectiveSectionId !== "" || effectiveAyId !== "")
  const canClear = view === "class" && effectiveSectionId !== ""
  const canAdd = view === "class" && effectiveClassId !== "" && effectiveSectionId !== "" && effectiveAyId !== ""

  const handleSwapPick = (entry: TimetableEntry) => {
    if (!swapMode || view !== "class") return
    if (!swapPick) {
      setSwapPick(entry)
      return
    }
    if (swapPick.id === entry.id) {
      setSwapPick(null)
      return
    }
    swapMutation.mutate({ a: swapPick.id, b: entry.id })
  }

  // --- AVAILABILITY GRID ---
  const availEntityOptions: Record<AvailEntity, { value: number; label: string }[]> = {
    teacher: teacherOptions,
    room: activeRoomOptions,
    section: sectionOptions,
  }

  const availEntityLabel: Record<AvailEntity, string> = {
    teacher: "Teacher",
    room: "Room",
    section: "Section",
  }

  const toggleAvail = (dayId: number, periodId: number, isAvail: boolean) => {
    if (availTargetId === "") return
    const targetKey =
      availEntity === "teacher" ? "teacher_id" : availEntity === "room" ? "room_id" : "section_id"
    availMutation.mutate({
      entity: availEntity,
      body: {
        [targetKey]: availTargetId,
        day_ids: [dayId],
        period_ids: [periodId],
        is_available: !isAvail,
      },
    })
  }

  const deleteAvailById = (id: number) => {
    deleteAvailMutation.mutate({ entity: availEntity, id })
  }

  const renderAvailGrid = () => {
    if (availTargetId === "")
      return (
        <p className="text-gray-500 text-center py-8">
          Select a {availEntity} to manage availability.
        </p>
      )
    type AvailRow = { day_id: number; period_id: number; is_available: boolean; id: number }
    const availMap = new Map<string, AvailRow>()
    for (const a of (availQ.data as AvailRow[] | undefined) || []) {
      availMap.set(`${a.day_id}-${a.period_id}`, a)
    }

    return (
      <div className="overflow-x-auto">
        <table className="w-full min-w-[700px] border-collapse">
          <thead>
            <tr>
              <th className="bg-gray-50 border border-gray-200 px-3 py-2 text-left text-sm font-semibold min-w-[100px]">Day</th>
              {orderedPeriods.filter(p => !p.is_break).map(p => (
                <th key={p.id} className="bg-gray-50 border border-gray-200 px-2 py-2 text-center text-xs font-semibold min-w-[100px]">
                  {p.name}<br /><span className="font-normal text-gray-500">{timeLabel(p.start_time)}</span>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {workingDays.map(day => (
              <tr key={day.id}>
                <td className="border border-gray-200 px-3 py-2 text-sm font-semibold">{day.day_name}</td>
                {orderedPeriods.filter(p => !p.is_break).map(period => {
                  const avail = availMap.get(`${day.id}-${period.id}`)
                  const isAvail = avail ? avail.is_available : true
                  return (
                    <td key={period.id} className={cn("border border-gray-200 px-2 py-2 text-center", isAvail ? "bg-green-50" : "bg-red-50")}>
                      <button
                        onClick={() => toggleAvail(day.id, period.id, isAvail)}
                        className={cn("text-xs font-medium px-2 py-1 rounded cursor-pointer", isAvail ? "text-green-700 hover:bg-green-100" : "text-red-700 hover:bg-red-100")}
                      >
                        {isAvail ? "Available" : "Unavailable"}
                      </button>
                      {avail && (
                        <button
                          onClick={() => { if (confirm("Remove override?")) deleteAvailById(avail.id) }}
                          className="block mx-auto mt-0.5 text-[10px] text-gray-400 hover:text-red-500 cursor-pointer"
                          title="Remove override"
                        >
                          reset
                        </button>
                      )}
                    </td>
                  )
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    )
  }

  const renderCell = (day: SchoolDay, period: Period) => {
    const entry = entriesMap.get(`${day.id}-${period.id}`)
    if (period.is_break) {
      return <td key={`${day.id}-${period.id}`} className="border border-gray-100 bg-gray-50 px-2 py-3 text-center"><span className="text-xs text-gray-400">Break</span></td>
    }
    if (entry && view === "class") {
      const isSelectedSwap = swapPick?.id === entry.id
      return (
        <td
          key={`${day.id}-${period.id}`}
          onClick={() => {
            if (swapMode) {
              if (entry.is_fixed) {
                toast.error("Locked entry — unlock before swapping")
                return
              }
              handleSwapPick(entry)
            } else openEdit(entry)
          }}
          className={cn(
            "border border-gray-100 px-2 py-2 align-top cursor-pointer group",
            colorForSubject(entry.subject_id),
            entry.is_fixed && "ring-1 ring-inset ring-amber-400",
            swapMode && "ring-2 ring-inset",
            swapMode && (isSelectedSwap ? "ring-blue-600" : "ring-blue-300 hover:ring-blue-500")
          )}
        >
          <div className="flex items-start justify-between gap-1">
            <div className="min-w-0">
              <div className="flex items-center gap-1">
                {entry.is_fixed && <Lock className="w-3 h-3 text-amber-600 shrink-0" />}
                <div className="text-xs font-semibold truncate">{entry.subject_name}</div>
              </div>
              <div className="text-[11px] text-gray-600 truncate">{entry.teacher_name}</div>
              <div className="text-[11px] text-gray-500 truncate">{entry.room_name}</div>
            </div>
            {!swapMode && (
              <div className="flex gap-0.5 opacity-0 group-hover:opacity-100 shrink-0">
                {entry.is_fixed ? (
                  <button
                    onClick={e => { e.stopPropagation(); unlockMutation.mutate(entry.id) }}
                    className="p-0.5 rounded hover:bg-black/5 cursor-pointer"
                    title="Unlock (required before moving)"
                    disabled={unlockMutation.isPending}
                  >
                    <Unlock className="w-3 h-3 text-amber-600" />
                  </button>
                ) : (
                  <>
                    <button onClick={e => { e.stopPropagation(); openEdit(entry) }} className="p-0.5 rounded hover:bg-black/5 cursor-pointer" title="Edit"><Pencil className="w-3 h-3 text-gray-500" /></button>
                    <button onClick={e => { e.stopPropagation(); if (confirm("Remove?")) deleteMutation.mutate(entry.id) }} className="p-0.5 rounded hover:bg-black/5 cursor-pointer" title="Delete"><Trash2 className="w-3 h-3 text-red-500" /></button>
                  </>
                )}
              </div>
            )}
          </div>
        </td>
      )
    }
    if (entry) {
      return (
        <td key={`${day.id}-${period.id}`} className={cn("border border-gray-100 px-2 py-2 align-top", colorForSubject(entry.subject_id))}>
          <div className="text-xs font-semibold truncate">{view === "teacher" ? `${entry.class_name || ""}${entry.section_name ? `-${entry.section_name}` : ""}` : entry.class_name}</div>
          <div className="text-[11px] text-gray-600 truncate">{entry.subject_name}</div>
          <div className="text-[11px] text-gray-500 truncate">{view === "teacher" ? entry.room_name : entry.teacher_name}</div>
        </td>
      )
    }
    if (view === "class" && canAdd) {
      return <td key={`${day.id}-${period.id}`} onClick={() => openAdd(day.id, period.id)} className="border border-dashed border-gray-200 px-2 py-3 text-center cursor-pointer hover:border-blue-400 hover:bg-blue-50"><Plus className="w-4 h-4 mx-auto text-gray-300 hover:text-blue-500" /></td>
    }
    return <td key={`${day.id}-${period.id}`} className="border border-dashed border-gray-200 px-2 py-3 text-center"><span className="text-xs text-gray-300">—</span></td>
  }

  const renderMasterCell = (secMap: Map<string, TimetableEntry>, day: SchoolDay, period: Period) => {
    const entry = secMap.get(`${day.id}-${period.id}`)
    if (period.is_break) {
      return <td key={`${day.id}-${period.id}`} className="border border-gray-100 bg-gray-50 px-2 py-2 text-center"><span className="text-xs text-gray-400">Break</span></td>
    }
    if (entry) {
      return (
        <td key={`${day.id}-${period.id}`} className={cn("border border-gray-100 px-2 py-1.5 align-top", colorForSubject(entry.subject_id), entry.is_fixed && "ring-1 ring-inset ring-amber-400")}>
          <div className="flex items-center gap-1">
            {entry.is_fixed && <Lock className="w-3 h-3 text-amber-600 shrink-0" />}
            <div className="text-xs font-semibold truncate">{entry.subject_name}</div>
          </div>
          <div className="text-[11px] text-gray-600 truncate">{entry.teacher_name}</div>
          <div className="text-[11px] text-gray-500 truncate">{entry.room_name}</div>
        </td>
      )
    }
    return <td key={`${day.id}-${period.id}`} className="border border-dashed border-gray-100 px-2 py-2 text-center"><span className="text-xs text-gray-300">—</span></td>
  }

  const renderMasterHeader = () => (
    <thead>
      <tr>
        <th className="sticky left-0 bg-gray-50 border border-gray-200 px-3 py-2 text-left text-sm font-semibold text-gray-700 min-w-[110px] whitespace-nowrap">
          Day
        </th>
        {orderedPeriods.map(p => (
          <th key={p.id} className={cn("border border-gray-200 px-2 py-2 text-center text-xs font-semibold whitespace-nowrap min-w-[130px]", p.is_break ? "bg-gray-50 text-gray-400" : "bg-gray-50 text-gray-700")}>
            <div>{p.name}</div>
            <div className="font-normal text-gray-500">{timeLabel(p.start_time)} – {timeLabel(p.end_time)}</div>
          </th>
        ))}
      </tr>
    </thead>
  )

  const renderMasterView = () => {
    if (masterSections.length === 0) {
      return (
        <Card>
          <CardContent className="py-12 text-center text-gray-500">
            {entriesQuery.isPending ? "Loading master timetable…" : "No sections found. Set up classes and sections first."}
          </CardContent>
        </Card>
      )
    }
    const yearLabel = years.find(y => y.id === effectiveAyId)?.name || ""
    return (
      <div className="space-y-5">
        <div className="flex flex-wrap items-center gap-3 text-xs text-gray-500">
          <span className="font-medium text-gray-700">Master Timetable</span>
          {yearLabel && <span>· {yearLabel}</span>}
          {effectiveVersionId !== "" && <span>· v{versionsForYearQ.data?.find(v => v.id === effectiveVersionId)?.version_number ?? effectiveVersionId}</span>}
          <span>· {masterSections.length} sections</span>
          <span>· {entriesQuery.data?.length || 0} entries</span>
          {entriesQuery.isPending && <span className="text-blue-600">loading…</span>}
        </div>
        {masterSections.map(sec => (
          <div key={sec.sectionId}>
            <div className="flex items-center justify-between mb-1.5">
              <h3 className="text-sm font-semibold text-gray-800">
                {sec.className}
                {sec.sectionName ? ` — ${sec.sectionName}` : ""}
              </h3>
              <span className="text-xs text-gray-500">{sec.entryCount} {sec.entryCount === 1 ? "entry" : "entries"}</span>
            </div>
            <Card className="overflow-hidden">
              <CardContent className="p-0 overflow-x-auto">
                <table className="w-full min-w-[900px] border-collapse">
                  {renderMasterHeader()}
                  <tbody>
                    {workingDays.length === 0 && <tr><td colSpan={orderedPeriods.length + 1} className="py-8 text-center text-gray-400">No working days configured.</td></tr>}
                    {workingDays.map(day => (
                      <tr key={day.id}>
                        <td className="sticky left-0 bg-white border border-gray-200 px-3 py-2 text-sm font-semibold text-gray-700 whitespace-nowrap">{day.day_name}</td>
                        {orderedPeriods.map(period => renderMasterCell(sec.entriesMap, day, period))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </CardContent>
            </Card>
          </div>
        ))}
      </div>
    )
  }

  return (
    <div className="space-y-4 print:space-y-2">
      <div className="flex items-center justify-between print:hidden">
        <div className="flex items-center gap-2">
          <CalendarClock className="w-7 h-7 text-blue-600" />
          <h1 className="text-2xl font-bold">Timetable</h1>
          {genResult && (
            <span className="inline-flex items-center gap-1 text-sm px-2 py-1 rounded-lg bg-emerald-50 text-emerald-700 border border-emerald-200">
              {genResult.placed}/{genResult.requested} placed · {genResult.existing_deleted} cleared
            </span>
          )}
        </div>
        <div className="flex gap-2">
          {adminTab === "timetable" && view === "class" && canAdd && (
            <Button variant="outline" onClick={() => openAdd()}><Plus className="w-4 h-4 mr-1" /> Add Entry</Button>
          )}
          {adminTab === "timetable" && view === "class" && canClear && (
            <Button variant="outline" onClick={() => { if (confirm("Clear entire section timetable?")) clearMutation.mutate({ section_id: effectiveSectionId as number, academic_year_id: effectiveAyId === "" ? undefined : effectiveAyId as number, version_id: effectiveVersionId === "" ? undefined : effectiveVersionId as number }) }}>
              <Trash2 className="w-4 h-4 mr-1" /> Clear
            </Button>
          )}
          {adminTab === "timetable" && view === "class" && canGenerate && (
            <Button variant="outline" loading={preflightMutation.isPending} onClick={() => preflightMutation.mutate()}>
              <Shield className="w-4 h-4 mr-1" /> Check Setup
            </Button>
          )}
          {adminTab === "timetable" && view === "class" && canGenerate && (
            <Button loading={generateMutation.isPending} onClick={() => {
              if (preflightResult && !preflightResult.ready) {
                toast.error("Fix setup errors first (see Check Setup results)")
                return
              }
              if (!confirm("Regenerate timetable? Existing entries in target scope will be replaced.")) return
              const base: { academic_year_id?: number; version_id?: number; section_id?: number; class_id?: number } = {
                academic_year_id: effectiveAyId === "" ? undefined : effectiveAyId as number,
                version_id: effectiveVersionId === "" ? undefined : effectiveVersionId as number,
              }
              if (effectiveSectionId !== "") base.section_id = effectiveSectionId as number
              else if (effectiveClassId !== "") base.class_id = effectiveClassId as number
              generateMutation.mutate(base)
            }}>
              <RefreshCw className="w-4 h-4 mr-1" /> Generate
            </Button>
          )}
          {adminTab === "timetable" && view === "class" && canAdd && (
            <Button
              variant={swapMode ? "primary" : "outline"}
              onClick={() => { setSwapMode(m => !m); setSwapPick(null) }}
              title="Pick two entries to swap their time slots"
            >
              <ArrowLeftRight className="w-4 h-4 mr-1" /> {swapMode ? (swapPick ? "Pick 2nd…" : "Pick 1st…") : "Swap"}
            </Button>
          )}
          {adminTab === "timetable" && (
            <Button variant="outline" loading={validateMutation.isPending} onClick={() => validateMutation.mutate()}>
              <ClipboardCheck className="w-4 h-4 mr-1" /> Validate
            </Button>
          )}
          {adminTab === "versions" && (
            <Button onClick={() => setVersionModal(true)}><Plus className="w-4 h-4 mr-1" /> New Version</Button>
          )}
          <Button variant="outline" onClick={() => window.print()}><Printer className="w-4 h-4 mr-1" /> Print</Button>
        </div>
      </div>

      {/* Admin Tabs */}
      <div className="flex flex-wrap gap-1 rounded-lg p-1 bg-gray-100 print:hidden">
        {([
          { key: "timetable" as AdminTab, label: "Timetable", icon: CalendarClock },
          { key: "availability" as AdminTab, label: "Availability", icon: Users },
          { key: "constraints" as AdminTab, label: "Constraints", icon: Shield },
          { key: "assignments" as AdminTab, label: "Assignments", icon: ListChecks },
          { key: "reports" as AdminTab, label: "Reports", icon: ClipboardCheck },
          { key: "setup" as AdminTab, label: "Setup", icon: Settings },
          { key: "versions" as AdminTab, label: "Versions", icon: Zap },
        ]).map(tab => (
          <button key={tab.key} onClick={() => setAdminTab(tab.key)} className={cn("flex items-center gap-1.5 px-3 py-1.5 text-sm rounded-md font-medium cursor-pointer transition-colors", adminTab === tab.key ? "bg-white shadow-sm text-blue-700" : "text-gray-500 hover:text-gray-800")}>
            <tab.icon className="w-4 h-4" /> {tab.label}
          </button>
        ))}
      </div>

      {/* Main Content */}
      {adminTab === "timetable" && (
        <>
          <div className="flex flex-wrap items-end gap-3 print:hidden">
            <div>
              <p className="text-sm font-medium text-gray-700 mb-1">View</p>
              <div className="flex gap-1 rounded-lg p-1 bg-gray-100">
                {(["class", "master", "teacher", "room"] as View[]).map(v => (
                  <button key={v} onClick={() => setView(v)} className={cn("px-3 py-1.5 text-sm rounded-md font-medium cursor-pointer capitalize transition-colors", view === v ? "bg-white shadow-sm text-blue-700" : "text-gray-500 hover:text-gray-800")}>
                    {v === "class" ? "Class / Section" : v === "master" ? "Master (All)" : v}
                  </button>
                ))}
              </div>
            </div>
            <div className="w-56">
              <Select label="Academic Year" value={effectiveAyId} options={(years.length ? years : (yearsQ.data || [])).map(y => ({ value: y.id, label: `${y.name}${y.is_current ? " (Current)" : ""}` }))} onChange={e => { setAyId(e.target.value ? Number(e.target.value) : ""); setGenResult(null); setVersionId(""); setValidateResult(null) }} />
            </div>
            {versionOptions.length > 0 && (
              <div className="w-64">
                <Select
                  label="Version"
                  value={effectiveVersionId}
                  options={versionOptions}
                  onChange={e => { setVersionId(e.target.value ? Number(e.target.value) : ""); setValidateResult(null) }}
                  placeholder="Auto (latest)"
                />
              </div>
            )}
            {view === "class" && (
              <>
                <div className="w-64">
                  <Select label="Class" value={effectiveClassId} options={(classesQ.data || []).map(c => ({ value: c.id, label: c.name }))} onChange={e => { setClassId(e.target.value ? Number(e.target.value) : ""); setGenResult(null) }} />
                </div>
                {sectionOptions.length > 0 && (
                  <div className="w-64">
                    <Select label="Section" value={effectiveSectionId} options={sectionOptions} onChange={e => { setSectionId(e.target.value ? Number(e.target.value) : ""); setGenResult(null) }} />
                  </div>
                )}
              </>
            )}
            {view === "teacher" && <div className="w-64"><Select label="Teacher" value={teacherId} options={teacherOptions} onChange={e => setTeacherId(e.target.value ? Number(e.target.value) : "")} placeholder="Select teacher" /></div>}
            {view === "room" && <div className="w-64"><Select label="Room" value={roomId} options={activeRoomOptions} onChange={e => setRoomId(e.target.value ? Number(e.target.value) : "")} placeholder="Select room" /></div>}
          </div>

          {view === "master" ? (
            renderMasterView()
          ) : (view === "teacher" && teacherId === "") || (view === "room" && roomId === "") ? (
            <Card><CardContent className="py-12 text-center text-gray-500">Select a {view === "teacher" ? "teacher" : "room"} to view the timetable.</CardContent></Card>
          ) : (
            <Card className="overflow-hidden">
              <CardContent className="p-0 overflow-x-auto">
                <table className="w-full min-w-[900px] border-collapse">
                  <thead>
                    <tr>
                      <th className="sticky left-0 bg-gray-50 border border-gray-200 px-3 py-2 text-left text-sm font-semibold text-gray-700 min-w-[110px] whitespace-nowrap">
                        {view === "class" ? "Class Timetable" : view === "teacher" ? "Teacher Timetable" : "Room Timetable"}
                      </th>
                      {orderedPeriods.map(p => (
                        <th key={p.id} className={cn("border border-gray-200 px-2 py-2 text-center text-xs font-semibold whitespace-nowrap min-w-[130px]", p.is_break ? "bg-gray-50 text-gray-400" : "bg-gray-50 text-gray-700")}>
                          <div>{p.name}</div>
                          <div className="font-normal text-gray-500">{timeLabel(p.start_time)} – {timeLabel(p.end_time)}</div>
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {workingDays.length === 0 && <tr><td colSpan={orderedPeriods.length + 1} className="py-10 text-center text-gray-400">No working days configured.</td></tr>}
                    {workingDays.map(day => (
                      <tr key={day.id}>
                        <td className="sticky left-0 bg-white border border-gray-200 px-3 py-2 text-sm font-semibold text-gray-700 whitespace-nowrap">{day.day_name}</td>
                        {orderedPeriods.map(period => renderCell(day, period))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </CardContent>
            </Card>
          )}

          {genResult && (
            <Card className="print:hidden">
              <CardContent className="py-3 flex flex-wrap items-center gap-3">
                <AlertTriangle className="w-5 h-5 text-amber-500" />
                <span className="text-sm">
                  <b>{genResult.placed}</b> of <b>{genResult.requested}</b> periods placed · <b>{genResult.skipped}</b> skipped · erased <b>{genResult.existing_deleted}</b> previous entries.
                </span>
                {genResult.unplaced_subjects.length > 0 && <span className="text-sm text-amber-700">Could not place: {genResult.unplaced_subjects.join(", ")}</span>}
                {genResult.version_id && <span className="text-sm text-blue-600">Version #{genResult.version_id}</span>}
                <Button variant="ghost" size="sm" className="ml-auto" onClick={() => setGenResult(null)}>Dismiss</Button>
              </CardContent>
            </Card>
          )}

          {preflightResult && (
            <Card>
              <CardContent className="p-3 space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2 text-sm font-medium">
                    <Badge variant={preflightResult.ready ? "success" : "danger"}>
                      {preflightResult.ready ? "Ready" : "Blocked"}
                    </Badge>
                    <span>
                      {preflightResult.sections} section(s) · {preflightResult.slots_per_section} slots/section · demand {preflightResult.demand}/{preflightResult.capacity}
                    </span>
                  </div>
                  <Button variant="ghost" size="sm" onClick={() => setPreflightResult(null)}>Dismiss</Button>
                </div>
                <div className="max-h-40 overflow-y-auto space-y-1.5">
                  {preflightResult.errors.map((i, idx) => (
                    <div key={`pe-${idx}`} className="text-xs p-2 bg-red-50 border border-red-200 rounded text-red-800">
                      <b>{i.code}</b> — {i.message}
                    </div>
                  ))}
                  {preflightResult.warnings.slice(0, 30).map((i, idx) => (
                    <div key={`pw-${idx}`} className="text-xs p-2 bg-amber-50 border border-amber-200 rounded text-amber-800">
                      <b>{i.code}</b> — {i.message}
                    </div>
                  ))}
                </div>
              </CardContent>
            </Card>
          )}
          {validateResult && (
            <Card className="print:hidden">
              <CardContent className="py-3 space-y-2">
                <div className="flex flex-wrap items-center gap-3 text-sm">
                  <Badge variant={validateResult.is_valid ? "success" : "danger"}>
                    {validateResult.is_valid ? "Valid" : `${validateResult.conflicts.length} conflicts`}
                  </Badge>
                  <span>Checked <b>{validateResult.checked}</b> entries</span>
                  <span className="text-red-700">Conflicts: <b>{validateResult.conflicts.length}</b></span>
                  <span className="text-amber-700">Warnings: <b>{validateResult.warnings.length}</b></span>
                  <Button variant="ghost" size="sm" className="ml-auto" onClick={() => setValidateResult(null)}>Dismiss</Button>
                </div>
                <div className="max-h-48 overflow-y-auto space-y-1.5">
                  {validateResult.conflicts.map((i, idx) => (
                    <div key={`c-${idx}`} className="text-xs p-2 bg-red-50 border border-red-200 rounded text-red-800">
                      <b>{i.code}</b> — {i.message}
                      <span className="text-red-600/80">
                        {" · "}
                        {[i.day_name, i.period_name, i.section_name, i.teacher_name, i.subject_name, i.room_name].filter(Boolean).join(" · ")}
                      </span>
                    </div>
                  ))}
                  {validateResult.warnings.slice(0, 40).map((i, idx) => (
                    <div key={`w-${idx}`} className="text-xs p-2 bg-amber-50 border border-amber-200 rounded text-amber-800">
                      <b>{i.code}</b> — {i.message}
                      <span className="text-amber-700/80">
                        {" · "}
                        {[i.day_name, i.period_name, i.section_name, i.teacher_name, i.subject_name, i.room_name].filter(Boolean).join(" · ")}
                      </span>
                    </div>
                  ))}
                  {validateResult.warnings.length > 40 && (
                    <p className="text-xs text-gray-500 text-center py-1">
                      Showing first 40 warnings — see Reports tab for full list.
                    </p>
                  )}
                </div>
              </CardContent>
            </Card>
          )}
        </>
      )}

      {/* AVAILABILITY TAB */}
      {adminTab === "availability" && (
        <Card>
          <CardContent className="p-4">
            <div className="flex flex-wrap items-end justify-between gap-3 mb-4">
              <div>
                <h2 className="text-lg font-semibold">Availability</h2>
                <p className="text-xs text-gray-500">Unavailable slots are hard constraints for the generator.</p>
              </div>
              <div className="flex flex-wrap items-end gap-3">
                <div>
                  <p className="text-sm font-medium text-gray-700 mb-1">Entity</p>
                  <div className="flex gap-1 rounded-lg p-1 bg-gray-100">
                    {(["teacher", "room", "section"] as AvailEntity[]).map(ent => (
                      <button
                        key={ent}
                        onClick={() => { setAvailEntity(ent); setAvailTargetId("") }}
                        className={cn(
                          "px-3 py-1.5 text-sm rounded-md font-medium capitalize cursor-pointer transition-colors",
                          availEntity === ent ? "bg-white shadow-sm text-blue-700" : "text-gray-500 hover:text-gray-800"
                        )}
                      >
                        {ent}
                      </button>
                    ))}
                  </div>
                </div>
                <div className="w-64">
                  <Select
                    label={`Select ${availEntityLabel[availEntity]}`}
                    value={availTargetId}
                    options={availEntityOptions[availEntity]}
                    onChange={e => setAvailTargetId(e.target.value ? Number(e.target.value) : "")}
                    placeholder={`Choose ${availEntity}`}
                  />
                </div>
              </div>
            </div>
            {renderAvailGrid()}
            <p className="text-xs text-gray-500 mt-3">
              Click cells to toggle availability. Red = unavailable (cannot be scheduled). Green = available. Use <b>reset</b> to drop an override.
            </p>
          </CardContent>
        </Card>
      )}

      {/* SETUP TAB */}
      {adminTab === "setup" && <SetupTab />}

      {/* ASSIGNMENTS TAB */}
      {adminTab === "assignments" && <AssignmentsTab />}

      {/* REPORTS TAB */}
      {adminTab === "reports" && <ReportsTab />}

      {/* CONSTRAINTS TAB */}
      {adminTab === "constraints" && (
        <Card>
          <CardContent className="p-4">
            <div className="flex items-center justify-between mb-4">
              <h2 className="text-lg font-semibold">Scheduling Constraints</h2>
              <Button onClick={() => setConstraintModal(true)}><Plus className="w-4 h-4 mr-1" /> Add Constraint</Button>
            </div>
            <div className="space-y-2">
              {constraintsQ.data?.length === 0 && <p className="text-gray-500 text-center py-8">No constraints configured. The system uses defaults.</p>}
              {constraintsQ.data?.map(c => (
                <div key={c.id} className="flex items-center justify-between p-3 bg-gray-50 rounded-lg border">
                  <div>
                    <span className="text-sm font-medium">{CONSTRAINT_TYPES.find(t => t.value === c.constraint_type)?.label || c.constraint_type}</span>
                    <span className="text-xs text-gray-500 ml-2">({c.target_type}{c.target_id ? ` #${c.target_id}` : ""})</span>
                    <span className="text-xs ml-2 font-mono">{c.value}</span>
                  </div>
                  <div className="flex items-center gap-2">
                    <Badge variant={c.priority === "hard" ? "danger" : c.priority === "soft" ? "warning" : "neutral"}>{c.priority}</Badge>
                    {!c.is_active && <Badge variant="neutral">inactive</Badge>}
                    <Button variant="ghost" size="sm" onClick={() => { if (confirm("Delete constraint?")) deleteConstraintMutation.mutate(c.id) }}><Trash2 className="w-4 h-4 text-red-500" /></Button>
                  </div>
                </div>
              ))}
            </div>
            <div className="mt-4 p-3 bg-blue-50 rounded-lg border border-blue-200">
              <h3 className="text-sm font-semibold text-blue-800 mb-1">Constraint Types</h3>
              <ul className="text-xs text-blue-700 space-y-0.5">
                <li><b>HARD</b> — Never violated (teacher/section/room double-booking, teacher/room/section unavailable, room type/size)</li>
                <li><b>SOFT</b> — System tries to satisfy (max periods/day/week, consecutive, subject spread, preferred periods)</li>
                <li><b>OPTIONAL</b> — Admin can enable/disable (subject morning/afternoon preference, preferred rooms)</li>
                <li>Values: numbers for max counts; comma-separated period ids for preferred; <span className="font-mono">morning</span>/<span className="font-mono">afternoon</span> for subject preference</li>
              </ul>
            </div>
          </CardContent>
        </Card>
      )}

      {/* VERSIONS TAB */}
      {adminTab === "versions" && (
        <Card>
          <CardContent className="p-4">
            <h2 className="text-lg font-semibold mb-4">Timetable Versions</h2>
            {versionsQ.data?.length === 0 && <p className="text-gray-500 text-center py-8">No versions yet. Generate a timetable to create the first version.</p>}
            <div className="space-y-2">
              {versionsQ.data?.map(v => (
                <div key={v.id} className={cn("flex items-center justify-between p-4 rounded-lg border", v.status === "published" ? "bg-green-50 border-green-200" : "bg-gray-50")}>
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="font-medium">Version {v.version_number}</span>
                      <Badge variant={v.status === "published" ? "success" : v.status === "archived" ? "neutral" : "warning"}>{v.status}</Badge>
                      {v.label && <span className="text-sm text-gray-500">— {v.label}</span>}
                    </div>
                    <div className="text-xs text-gray-500 mt-1">
                      {v.entry_count} entries · Created {formatDate(v.created_at)}
                      {v.published_at && ` · Published ${formatDate(v.published_at)}`}
                    </div>
                  </div>
                  <div className="flex gap-2">
                    {v.status !== "published" && (
                      <Button variant="outline" size="sm" onClick={() => { if (confirm("Publish this version? It will become the active timetable.")) publishMutation.mutate(v.id) }}>
                        Publish
                      </Button>
                    )}
                    {v.status !== "published" && (
                      <Button variant="ghost" size="sm" onClick={() => { if (confirm("Delete this version?")) deleteVersionMutation.mutate(v.id) }}>
                        <Trash2 className="w-4 h-4 text-red-500" />
                      </Button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </CardContent>
        </Card>
      )}

      {/* Modals */}
      <Modal open={modalOpen} onClose={() => setModalOpen(false)} title={editEntry ? "Edit Timetable Entry" : "Add Timetable Entry"} size="lg">
        <form onSubmit={handleSubmit} className="space-y-4">
          {editEntry?.is_fixed && (
            <div className="flex items-center gap-2 p-2 rounded bg-amber-50 border border-amber-200 text-sm text-amber-800">
              <Lock className="w-4 h-4 shrink-0" />
              <span>
                This entry is <b>locked</b>. Unlock it on the grid before changing day/period.
              </span>
            </div>
          )}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <Select
              label="Day"
              value={form.day_id}
              options={workingDays.map(d => ({ value: d.id, label: d.day_name }))}
              onChange={e => setForm(p => ({ ...p, day_id: e.target.value }))}
              placeholder="Select day"
              required
              disabled={Boolean(editEntry?.is_fixed)}
            />
            <Select
              label="Period"
              value={form.period_id}
              options={orderedPeriods.filter(p => !p.is_break).map(p => ({ value: p.id, label: `${p.name} (${timeLabel(p.start_time)}-${timeLabel(p.end_time)})` }))}
              onChange={e => setForm(p => ({ ...p, period_id: e.target.value }))}
              placeholder="Select period"
              required
              disabled={Boolean(editEntry?.is_fixed)}
            />
            <Select label="Subject" value={form.subject_id} options={subjectOptions} onChange={e => setForm(p => ({ ...p, subject_id: e.target.value }))} placeholder="Select subject" required />
            <Select label="Teacher" value={form.teacher_id} options={teacherOptions} onChange={e => setForm(p => ({ ...p, teacher_id: e.target.value }))} placeholder="Select teacher" required />
            <div className="col-span-2">
              <Select label="Room" value={form.room_id} options={activeRoomOptions} onChange={e => setForm(p => ({ ...p, room_id: e.target.value }))} placeholder="Select room" required />
            </div>
          </div>
          <div className="flex justify-end gap-3 pt-2">
            <Button variant="secondary" type="button" onClick={() => setModalOpen(false)}>Cancel</Button>
            <Button type="submit" loading={createMutation.isPending || updateMutation.isPending}>{editEntry ? "Update" : "Add"}</Button>
          </div>
        </form>
      </Modal>

      <Modal open={constraintModal} onClose={() => setConstraintModal(false)} title="Add Constraint">
        <form onSubmit={e => { e.preventDefault(); constraintMutation.mutate({ ...constraintForm, target_id: constraintForm.target_id ? Number(constraintForm.target_id) : null }) }} className="space-y-4">
          <Select label="Constraint Type" value={constraintForm.constraint_type} options={CONSTRAINT_TYPES} onChange={e => setConstraintForm(p => ({ ...p, constraint_type: e.target.value }))} required />
          <Select label="Priority" value={constraintForm.priority} options={[{ value: "hard", label: "Hard (Must not violate)" }, { value: "soft", label: "Soft (Try to satisfy)" }, { value: "optional", label: "Optional (Admin toggle)" }]} onChange={e => setConstraintForm(p => ({ ...p, priority: e.target.value }))} required />
          <Input label="Value" value={constraintForm.value} onChange={e => setConstraintForm(p => ({ ...p, value: e.target.value }))} placeholder="e.g., 6" required />
          <div className="flex justify-end gap-3 pt-2">
            <Button variant="secondary" type="button" onClick={() => setConstraintModal(false)}>Cancel</Button>
            <Button type="submit" loading={constraintMutation.isPending}>Add</Button>
          </div>
        </form>
      </Modal>

      <Modal open={versionModal} onClose={() => setVersionModal(false)} title="New Timetable Version">
        <form onSubmit={e => { e.preventDefault(); versionMutation.mutate(versionForm) }} className="space-y-4">
          <Input label="Label" value={versionForm.label} onChange={e => setVersionForm(p => ({ ...p, label: e.target.value }))} placeholder="e.g., Fall 2026 Schedule" />
          <Input label="Notes" value={versionForm.notes} onChange={e => setVersionForm(p => ({ ...p, notes: e.target.value }))} placeholder="Optional notes" />
          <div className="flex justify-end gap-3 pt-2">
            <Button variant="secondary" type="button" onClick={() => setVersionModal(false)}>Cancel</Button>
            <Button type="submit" loading={versionMutation.isPending}>Create</Button>
          </div>
        </form>
      </Modal>
    </div>
  )
}

function TimetablePageInner() {
  const { isSelfService, roleName } = usePermission()
  if (isSelfService || roleName === "Teacher") return <ReadOnlyTimetableView />
  return <AdminTimetablePage />
}

export default function TimetablePage() {
  return (
    <PermissionGate codename="view_timetable" allowSelfService roles={["Teacher"]}>
      <TimetablePageInner />
    </PermissionGate>
  )
}
