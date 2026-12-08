"use client"

import { useMemo, useState } from "react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  History,
  MapPin,
  Sparkles,
  TrendingUp,
  UserCheck,
  Users,
} from "lucide-react"
import { academicYearsApi, promotionsApi, registrarApi } from "@/lib/api"
import { usePermission } from "@/lib/auth"
import { apiErrorMessage, formatDateTime } from "@/lib/utils"
import type {
  AcademicYear,
  PromotionCandidate,
  PromotionDecision,
  PromotionHistoryRow,
  PromotionMappingRow,
  PromotionMappingResponse,
  PromotionPreviewResponse,
  PromotionRequestRow,
  PromotionSuggestion,
} from "@/lib/types"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import Select from "@/components/ui/select"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { Modal } from "@/components/ui/modal"
import { VoiceInput } from "@/components/ui/voice-input"
import { toast } from "sonner"
import { PermissionGate } from "@/components/permission-gate"

const DECISIONS: { value: PromotionDecision; label: string }[] = [
  { value: "promoted", label: "Promote" },
  { value: "repeated", label: "Repeat" },
  { value: "graduated", label: "Graduate" },
  { value: "withdrawn", label: "Withdraw" },
]

function suggestionBadge(suggestion: PromotionSuggestion) {
  switch (suggestion) {
    case "promoted":
      return <Badge variant="success">Promote</Badge>
    case "repeated":
      return <Badge variant="danger">Repeat</Badge>
    case "graduated":
      return <Badge variant="info">Graduate</Badge>
    default:
      return <Badge variant="warning">Review</Badge>
  }
}

function decisionBadge(decision: string) {
  switch (decision) {
    case "promoted":
      return <Badge variant="success">Promoted</Badge>
    case "repeated":
      return <Badge variant="danger">Repeated</Badge>
    case "graduated":
      return <Badge variant="info">Graduated</Badge>
    case "withdrawn":
      return <Badge variant="neutral">Withdrawn</Badge>
    default:
      return <Badge variant="neutral">{decision}</Badge>
  }
}

/** One editable line of the preview table. */
interface RowEdit {
  decision: PromotionDecision | null
  to_class_id: number | null
  to_section_id: number | null
  remarks: string
}

/** Day after the source year ends, used to prefill the new year form. */
function shiftDate(iso: string, days: number): string {
  const d = new Date(`${iso}T00:00:00Z`)
  d.setUTCDate(d.getUTCDate() + days)
  return d.toISOString().slice(0, 10)
}

function addYear(iso: string): string {
  const d = new Date(`${iso}T00:00:00Z`)
  d.setUTCFullYear(d.getUTCFullYear() + 1)
  return d.toISOString().slice(0, 10)
}

/** The year that logically follows the source year (later start date). */
function autoToYearId(years: AcademicYear[] | undefined, fromId: number | null): number | null {
  if (!years?.length || !fromId) return null
  const from = years.find((y) => y.id === fromId)
  const others = years
    .filter((y) => y.id !== fromId)
    .sort((a, b) => a.start_date.localeCompare(b.start_date))
  if (others.length === 0) return null
  return (from ? others.find((y) => y.start_date >= from.start_date) : others[0])?.id ?? others[0].id
}

function PromotionsInner() {
  const queryClient = useQueryClient()
  const { can } = usePermission()
  const canManage = can("manage_promotion")
  // The Registrar prepares a batch but may only send it for approval - the
  // Principal (or School Admin) is who actually applies promotions.
  const canSubmit = can("submit_promotion")

  const [tab, setTab] = useState<"promote" | "history">("promote")
  // Empty pick = "follow the data": the current year closes, the next one opens.
  const [fromYearPick, setFromYearPick] = useState("")
  const [toYearPick, setToYearPick] = useState("")

  // Step 1 - create the destination year when it does not exist yet.
  const [setupNameInput, setSetupNameInput] = useState("")
  const [setupStartInput, setSetupStartInput] = useState("")
  const [setupEndInput, setSetupEndInput] = useState("")
  const [setupCurrent, setSetupCurrent] = useState(false)

  // Step 2 - class mapping (from class -> next class in the new year).
  const [mapEdits, setMapEdits] = useState<Record<string, number | null>>({})

  // Step 3 - per-student decisions. Keys are namespaced by year pair and batch
  // so a stale edit can never leak into another batch.
  const [decisionEdits, setDecisionEdits] = useState<Record<string, RowEdit>>({})
  const [batchKey, setBatchKey] = useState(0)
  const [classFilter, setClassFilter] = useState("")
  const [sectionFilter, setSectionFilter] = useState("")
  const [setCurrent, setSetCurrent] = useState(false)
  const [confirmOpen, setConfirmOpen] = useState(false)

  // History tab. "auto" follows the years chosen on the Promote tab.
  const [histFrom, setHistFrom] = useState("auto")
  const [histTo, setHistTo] = useState("auto")

  const { data: years } = useQuery({
    queryKey: ["academic-years"],
    queryFn: () => academicYearsApi.list({ limit: 200 }).then((r) => r.data as AcademicYear[]),
  })

  const fromYearId = useMemo(() => {
    if (fromYearPick) return Number(fromYearPick)
    if (!years?.length) return null
    return (years.find((y) => y.is_current) ?? years[0]).id
  }, [fromYearPick, years])

  const toYearId = useMemo(() => {
    // A destination that collides with the source is nonsense - fall back to auto.
    if (toYearPick && Number(toYearPick) !== fromYearId) return Number(toYearPick)
    return autoToYearId(years, fromYearId)
  }, [toYearPick, fromYearId, years])

  const setupDefaults = useMemo(() => {
    const from = years?.find((y) => y.id === fromYearId)
    if (!from) return { name: "", start: "", end: "" }
    const start = shiftDate(from.end_date, 1)
    const end = shiftDate(addYear(from.end_date), -1)
    return { name: `${start.slice(0, 4)}-${end.slice(0, 4)}`, start, end }
  }, [years, fromYearId])

  const setupName = setupNameInput || setupDefaults.name
  const setupStart = setupStartInput || setupDefaults.start
  const setupEnd = setupEndInput || setupDefaults.end

  const { data: mapping, isLoading: mappingLoading } = useQuery({
    queryKey: ["promotion-mapping", fromYearId, toYearId],
    queryFn: () =>
      promotionsApi
        .mapping(fromYearId as number, toYearId as number)
        .then((r) => r.data as PromotionMappingResponse),
    enabled: !!fromYearId && !!toYearId,
  })

  const { data: preview, isLoading: previewLoading } = useQuery({
    queryKey: ["promotion-preview", fromYearId, toYearId, classFilter, sectionFilter],
    queryFn: () =>
      promotionsApi
        .preview(fromYearId as number, toYearId as number, {
          from_class_id: classFilter ? Number(classFilter) : undefined,
          section_id: sectionFilter ? Number(sectionFilter) : undefined,
        })
        .then((r) => r.data as PromotionPreviewResponse),
    enabled: !!fromYearId && !!toYearId,
  })

  const { data: pendingRequests, isLoading: requestsLoading } = useQuery({
    queryKey: ["promotion-requests"],
    queryFn: () =>
      registrarApi.promotionRequests.list({ status: "pending" }).then((r) => r.data as PromotionRequestRow[]),
  })

  const histFromId = (histFrom === "auto" ? fromYearId : histFrom ? Number(histFrom) : undefined) ?? undefined
  const histToId = (histTo === "auto" ? toYearId : histTo ? Number(histTo) : undefined) ?? undefined

  const { data: history, isLoading: historyLoading } = useQuery({
    queryKey: ["promotion-history", histFromId, histToId],
    queryFn: () =>
      promotionsApi
        .history({
          from_academic_year_id: histFromId,
          to_academic_year_id: histToId,
          limit: 200,
        })
        .then((r) => r.data as PromotionHistoryRow[]),
    enabled: tab === "history" && !!fromYearId,
  })

  const setupMutation = useMutation({
    mutationFn: () =>
      promotionsApi.setupNextYear({
        from_academic_year_id: fromYearId as number,
        name: setupName,
        start_date: setupStart,
        end_date: setupEnd,
        set_current: setupCurrent,
      }),
    onSuccess: (res) => {
      const body = res.data as { academic_year: AcademicYear; classes_created: number; sections_created: number }
      toast.success(
        `${body.academic_year.name} created with ${body.classes_created} classes and ${body.sections_created} sections`
      )
      setToYearPick(String(body.academic_year.id))
      queryClient.invalidateQueries({ queryKey: ["academic-years"] })
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to create the next academic year")),
  })

  const mapKey = `${fromYearId}-${toYearId}`

  const mapValueFor = (row: PromotionMappingRow) => {
    const stored = mapEdits[`${mapKey}:${row.from_class_id}`]
    return stored === undefined ? (row.to_class_id ?? row.suggested_to_class_id ?? null) : stored
  }

  const saveMappingMutation = useMutation({
    mutationFn: () =>
      promotionsApi.saveMapping({
        from_academic_year_id: fromYearId as number,
        to_academic_year_id: toYearId as number,
        mappings: (mapping?.rows || []).map((row) => ({
          from_class_id: row.from_class_id,
          to_class_id: mapValueFor(row),
        })),
      }),
    onSuccess: () => {
      toast.success("Class mapping saved")
      setBatchKey((k) => k + 1)
      queryClient.invalidateQueries({ queryKey: ["promotion-mapping"] })
      queryClient.invalidateQueries({ queryKey: ["promotion-preview"] })
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to save the mapping")),
  })

  const classes = preview?.destination_classes || []
  const sectionsOf = (classId: number | null) =>
    classId ? classes.find((c) => c.id === classId)?.sections || [] : []

  const autoSection = (classId: number | null, fromSectionName: string | null) => {
    const sections = sectionsOf(classId)
    return sections.find((s) => s.name === fromSectionName)?.id ?? sections[0]?.id ?? null
  }

  const withDecision = (row: PromotionCandidate, decision: PromotionDecision, current: RowEdit): RowEdit => {
    if (decision === "graduated" || decision === "withdrawn") {
      return { decision, to_class_id: null, to_section_id: null, remarks: current.remarks }
    }
    const toClassId = decision === "promoted" ? row.next_class_id ?? row.to_class_id ?? null : row.to_class_id ?? null
    return {
      decision,
      to_class_id: toClassId,
      to_section_id: autoSection(toClassId, row.from_section_name),
      remarks: current.remarks,
    }
  }

  const editKey = (studentId: number) => `${mapKey}:${batchKey}:${studentId}`

  const editFor = (row: PromotionCandidate): RowEdit =>
    decisionEdits[editKey(row.student_id)] ?? {
      decision: row.already_processed ? ((row.existing_decision as PromotionDecision) ?? null) : row.decision,
      to_class_id: row.to_class_id,
      to_section_id: row.to_section_id,
      remarks: "",
    }

  const updateRow = (row: PromotionCandidate, patch: Partial<RowEdit>) =>
    setDecisionEdits((prev) => ({ ...prev, [editKey(row.student_id)]: { ...editFor(row), ...patch } }))

  const rows = preview?.rows || []
  const editableRows = rows.filter((r) => !r.already_processed)
  const unresolved = editableRows.filter((r) => !editFor(r).decision)

  const resolveAll = (decision: PromotionDecision) =>
    setDecisionEdits((prev) => {
      const next = { ...prev }
      for (const row of editableRows) {
        if (next[editKey(row.student_id)]?.decision) continue
        next[editKey(row.student_id)] = withDecision(row, decision, editFor(row))
      }
      return next
    })

  const pendingItems = editableRows
    .map((row) => {
      const edit = editFor(row)
      if (!edit.decision) return null
      return {
        student_id: row.student_id,
        decision: edit.decision,
        to_class_id: edit.to_class_id,
        to_section_id: edit.to_section_id,
        remarks: edit.remarks.trim() ? edit.remarks.trim() : null,
      }
    })
    .filter((item): item is NonNullable<typeof item> => item !== null)

  const missingPlacement = pendingItems.filter(
    (item) =>
      (item.decision === "promoted" || item.decision === "repeated") &&
      (!item.to_class_id || !item.to_section_id)
  )

  const confirmMutation = useMutation({
    mutationFn: () =>
      promotionsApi.confirm({
        from_academic_year_id: fromYearId as number,
        to_academic_year_id: toYearId as number,
        items: pendingItems,
        set_current_academic_year: setCurrent,
      }),
    onSuccess: (res) => {
      const body = res.data
      toast.success(
        `${body.processed} students processed: ${body.promoted} promoted, ${body.repeated} repeated, ` +
          `${body.graduated} graduated, ${body.withdrawn} withdrawn` +
          (body.current_academic_year_set ? " — new year is now current" : "")
      )
      setConfirmOpen(false)
      setSetCurrent(false)
      setBatchKey((k) => k + 1)
      queryClient.invalidateQueries({ queryKey: ["promotion-preview"] })
      queryClient.invalidateQueries({ queryKey: ["promotion-mapping"] })
      queryClient.invalidateQueries({ queryKey: ["promotion-history"] })
      queryClient.invalidateQueries({ queryKey: ["academic-years"] })
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Promotion batch failed — nothing was changed")),
  })

  // Registrar path: hand the exact same payload to an approver instead of
  // applying it. Nothing changes until the Principal approves.
  const submitMutation = useMutation({
    mutationFn: () =>
      registrarApi.promotionRequests.create({
        payload: {
          from_academic_year_id: fromYearId,
          to_academic_year_id: toYearId,
          items: pendingItems,
          set_current_academic_year: setCurrent,
        },
        note: `${fromYearName} → ${toYearName}: ${pendingItems.length} student(s)`,
      }),
    onSuccess: () => {
      toast.success("Promotion batch submitted for approval - nothing is changed until it is approved")
      setConfirmOpen(false)
      setSetCurrent(false)
      queryClient.invalidateQueries({ queryKey: ["promotion-requests"] })
      queryClient.invalidateQueries({ queryKey: ["registrar-dashboard"] })
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Could not submit the batch")),
  })

  const decideRequestMutation = useMutation({
    mutationFn: ({ id, action, note }: { id: number; action: "approve" | "reject"; note?: string }) =>
      registrarApi.promotionRequests.decide(id, action, note),
    onSuccess: (_res, vars) => {
      queryClient.invalidateQueries({ queryKey: ["promotion-requests"] })
      queryClient.invalidateQueries({ queryKey: ["promotion-preview"] })
      queryClient.invalidateQueries({ queryKey: ["promotion-history"] })
      queryClient.invalidateQueries({ queryKey: ["academic-years"] })
      toast.success(
        vars.action === "approve"
          ? "Batch approved and applied - promotions are recorded"
          : "Batch rejected - nothing was changed"
      )
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Could not decide that batch")),
  })

  const fromYearName = years?.find((y) => y.id === fromYearId)?.name || ""
  const toYearName = years?.find((y) => y.id === toYearId)?.name || ""
  const sourceSectionOptions =
    mapping?.rows.find((r) => r.from_class_id === Number(classFilter))?.sections || []
  const yearOptions = years?.map((y) => ({ value: y.id, label: y.name })) || []

  return (
    <div className="space-y-6">
      <div className="flex items-start justify-between flex-wrap gap-3">
        <div>
          <h1 className="text-2xl font-bold flex items-center gap-2">
            <TrendingUp className="w-6 h-6 text-blue-600" />
            Student Promotions
          </h1>
          <p className="text-sm text-gray-500 mt-1">
            Close the academic year: map each class to its next one, review the suggested decisions, then process every
            student in a single step. Past class, results and attendance records are never touched.
          </p>
        </div>
        <div className="flex rounded-lg border border-gray-200 p-1 bg-white">
          {(["promote", "history"] as const).map((t) => (
            <button
              key={t}
              onClick={() => setTab(t)}
              className={`px-4 py-1.5 rounded-md text-sm font-medium transition-colors cursor-pointer ${
                tab === t ? "bg-blue-600 text-white" : "text-gray-600 hover:bg-gray-50"
              }`}
            >
              <span className="flex items-center gap-1.5">
                {t === "promote" ? <UserCheck className="w-4 h-4" /> : <History className="w-4 h-4" />}
                {t === "promote" ? "Promote" : "History"}
              </span>
            </button>
          ))}
        </div>
      </div>

      {tab === "promote" && (
        <>
          {/* ------------------------------------- batches awaiting approval */}
          {!requestsLoading && (pendingRequests ?? []).length > 0 && (
            <Card>
              <CardHeader>
                <div className="flex items-center justify-between">
                  <h2 className="font-semibold flex items-center gap-2">
                    <History className="w-4 h-4 text-amber-600" />
                    Batches awaiting approval
                  </h2>
                  <Badge variant="warning">{pendingRequests!.length}</Badge>
                </div>
              </CardHeader>
              <CardContent className="space-y-2">
                {pendingRequests!.map((req) => (
                  <div
                    key={req.id}
                    className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-gray-100 px-3 py-2"
                  >
                    <div className="min-w-0 text-sm">
                      <p className="font-medium">
                        {req.note || `Batch #${req.id}`}
                        <Badge variant="warning" className="ml-2">
                          pending
                        </Badge>
                      </p>
                      <p className="text-xs text-gray-500">
                        submitted by {req.requested_by_name || `user #${req.requested_by}`} ·{" "}
                        {formatDateTime(req.created_at)}
                        {req.payload && Array.isArray((req.payload as { items?: unknown[] }).items)
                          ? ` · ${(req.payload as { items: unknown[] }).items.length} student(s)`
                          : ""}
                      </p>
                    </div>
                    {canManage ? (
                      <div className="flex gap-2">
                        <Button
                          size="sm"
                          loading={decideRequestMutation.isPending && decideRequestMutation.variables?.id === req.id}
                          onClick={() => decideRequestMutation.mutate({ id: req.id, action: "approve" })}
                        >
                          <CheckCircle2 className="w-3.5 h-3.5 mr-1" /> Approve & apply
                        </Button>
                        <Button
                          size="sm"
                          variant="danger"
                          onClick={() => decideRequestMutation.mutate({ id: req.id, action: "reject" })}
                        >
                          Reject
                        </Button>
                      </div>
                    ) : (
                      <span className="text-xs text-gray-400">waiting for the Principal / School Admin</span>
                    )}
                  </div>
                ))}
                {!canManage && (
                  <p className="text-xs text-gray-500">
                    Your role is submit-only for promotions: the decisions above were sent by the registrar desk and
                    apply only once an approver signs them off.
                  </p>
                )}
              </CardContent>
            </Card>
          )}

          {/* ---------------------------------------------------- step 1: years */}
          <Card>
            <CardHeader>
              <h2 className="font-semibold flex items-center gap-2">
                <span className="w-6 h-6 rounded-full bg-blue-100 text-blue-700 text-xs font-bold flex items-center justify-center">1</span>
                Choose the academic years
              </h2>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="flex flex-wrap items-end gap-4">
                <Select
                  label="From (closing year)"
                  className="w-56"
                  value={fromYearPick}
                  onChange={(e) => {
                    setFromYearPick(e.target.value)
                    setClassFilter("")
                    setSectionFilter("")
                  }}
                  options={yearOptions}
                  placeholder="Current year"
                />
                <ArrowRight className="w-5 h-5 text-gray-400 mb-2" />
                <Select
                  label="To (new year)"
                  className="w-56"
                  value={toYearPick}
                  onChange={(e) => setToYearPick(e.target.value)}
                  options={yearOptions.filter((y) => y.value !== fromYearId)}
                  placeholder={toYearName || "No later year exists"}
                />
              </div>

              {!toYearId && fromYearId && (
                <div className="rounded-lg border border-amber-200 bg-amber-50 p-4 space-y-3">
                  <p className="text-sm text-amber-800 flex items-center gap-2">
                    <AlertTriangle className="w-4 h-4" />
                    No destination year exists yet. Create it here - classes, sections and subject links are copied
                    over. Fees are <strong>never</strong> copied: fee groups and balances belong to the fee module.
                  </p>
                  <div className="flex flex-wrap items-end gap-3">
                    <Input
                      label="Year name"
                      className="w-44"
                      value={setupName}
                      onChange={(e) => setSetupNameInput(e.target.value)}
                      placeholder="2026-2027"
                    />
                    <Input
                      label="Start date"
                      type="date"
                      className="w-44"
                      value={setupStart}
                      onChange={(e) => setSetupStartInput(e.target.value)}
                    />
                    <Input
                      label="End date"
                      type="date"
                      className="w-44"
                      value={setupEnd}
                      onChange={(e) => setSetupEndInput(e.target.value)}
                    />
                    <label className="flex items-center gap-2 text-sm text-gray-700 mb-2 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={setupCurrent}
                        onChange={(e) => setSetupCurrent(e.target.checked)}
                        className="rounded border-gray-300"
                      />
                      Make it the current year
                    </label>
                    <Button
                      onClick={() => setupMutation.mutate()}
                      loading={setupMutation.isPending}
                      disabled={!canManage || !setupName || !setupStart || !setupEnd}
                    >
                      Create next year
                    </Button>
                  </div>
                </div>
              )}
            </CardContent>
          </Card>

          {/* --------------------------------------------------- step 2: mapping */}
          {fromYearId && toYearId && (
            <Card>
              <CardHeader>
                <div className="flex items-center justify-between flex-wrap gap-2">
                  <h2 className="font-semibold flex items-center gap-2">
                    <span className="w-6 h-6 rounded-full bg-blue-100 text-blue-700 text-xs font-bold flex items-center justify-center">2</span>
                    <span className="flex items-center gap-2">
                      <MapPin className="w-4 h-4" /> Class mapping
                    </span>
                  </h2>
                  <Button
                    size="sm"
                    onClick={() => saveMappingMutation.mutate()}
                    loading={saveMappingMutation.isPending}
                    disabled={!canManage || mappingLoading}
                  >
                    Save mapping
                  </Button>
                </div>
              </CardHeader>
              <CardContent className="space-y-3">
                {mappingLoading && <Spinner />}
                {mapping && mapping.rows.length === 0 && (
                  <p className="text-sm text-gray-500">
                    {fromYearName} has no classes yet, so there is nothing to promote.
                  </p>
                )}
                {mapping && mapping.rows.length > 0 && mapping.destination_classes.length === 0 && (
                  <p className="text-sm text-amber-700 bg-amber-50 rounded-lg px-3 py-2">
                    {toYearName} has no classes. Use &quot;Create next year&quot; above (or add classes under Classes)
                    before promoting anyone.
                  </p>
                )}
                {mapping && mapping.rows.length > 0 && (
                  <div className="overflow-x-auto">
                    <table className="w-full text-sm">
                      <thead className="bg-gray-50 border-b text-xs text-gray-500 uppercase">
                        <tr>
                          <th className="text-left px-4 py-3">Class ({fromYearName})</th>
                          <th className="text-right px-4 py-3">Students</th>
                          <th className="text-left px-4 py-3">Next class ({toYearName})</th>
                          <th className="text-left px-4 py-3">Note</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y">
                        {mapping.rows.map((row) => {
                          const value = mapValueFor(row)
                          const auto = row.suggested_to_class_id
                          return (
                            <tr key={row.from_class_id} className="hover:bg-gray-50">
                              <td className="px-4 py-3 font-medium">{row.from_class_name}</td>
                              <td className="px-4 py-3 text-right text-gray-600">{row.student_count}</td>
                              <td className="px-4 py-3">
                                <Select
                                  className="w-56"
                                  value={value === null || value === undefined ? "" : String(value)}
                                  onChange={(e) =>
                                    setMapEdits((prev) => ({
                                      ...prev,
                                      [`${mapKey}:${row.from_class_id}`]: e.target.value ? Number(e.target.value) : null,
                                    }))
                                  }
                                  placeholder="Graduating (no next class)"
                                  options={mapping.destination_classes.map((c) => ({ value: c.id, label: c.name }))}
                                />
                              </td>
                              <td className="px-4 py-3 text-xs text-gray-500">
                                {auto ? (
                                  <>
                                    <Badge variant="neutral" className="mr-1">
                                      <Sparkles className="w-3 h-3 mr-1" /> auto
                                    </Badge>
                                    students of this class are promoted to{" "}
                                    {mapping.destination_classes.find((c) => c.id === auto)?.name}
                                  </>
                                ) : (
                                  "no next class found - students will be marked for graduation"
                                )}
                              </td>
                            </tr>
                          )
                        })}
                      </tbody>
                    </table>
                  </div>
                )}
                <p className="text-xs text-gray-500">
                  Leave a class empty when it is the last one (Matric / O-Level final year): its students are suggested
                  for graduation. A student who failed is always suggested for the <em>same</em> class in the new year.
                </p>
              </CardContent>
            </Card>
          )}

          {/* ----------------------------------------------- step 3: preview */}
          {fromYearId && toYearId && (
            <Card>
              <CardHeader>
                <div className="flex items-center justify-between flex-wrap gap-3">
                  <h2 className="font-semibold flex items-center gap-2">
                    <span className="w-6 h-6 rounded-full bg-blue-100 text-blue-700 text-xs font-bold flex items-center justify-center">3</span>
                    Review decisions
                  </h2>
                  <div className="flex flex-wrap items-end gap-3">
                    <Select
                      className="w-44"
                      value={classFilter}
                      onChange={(e) => {
                        setClassFilter(e.target.value)
                        setSectionFilter("")
                      }}
                      placeholder="All classes"
                      options={mapping?.rows.map((r) => ({ value: r.from_class_id, label: r.from_class_name })) || []}
                    />
                    <Select
                      className="w-40"
                      value={sectionFilter}
                      onChange={(e) => setSectionFilter(e.target.value)}
                      placeholder="All sections"
                      options={sourceSectionOptions.map((s) => ({ value: s.id, label: s.name }))}
                    />
                  </div>
                </div>
              </CardHeader>
              <CardContent className="space-y-4">
                {previewLoading && <Spinner />}

                {!previewLoading && preview && (
                  <>
                    <div className="grid grid-cols-2 md:grid-cols-6 gap-3">
                      <div className="rounded-lg bg-gray-50 px-4 py-3">
                        <p className="text-xs text-gray-500 uppercase">Students</p>
                        <p className="text-xl font-bold mt-0.5">{preview.summary.total ?? 0}</p>
                      </div>
                      <div className="rounded-lg bg-green-50 px-4 py-3">
                        <p className="text-xs text-green-700 uppercase">Promote</p>
                        <p className="text-xl font-bold text-green-700 mt-0.5">{preview.summary.promoted ?? 0}</p>
                      </div>
                      <div className="rounded-lg bg-red-50 px-4 py-3">
                        <p className="text-xs text-red-700 uppercase">Repeat</p>
                        <p className="text-xl font-bold text-red-700 mt-0.5">{preview.summary.repeated ?? 0}</p>
                      </div>
                      <div className="rounded-lg bg-blue-50 px-4 py-3">
                        <p className="text-xs text-blue-700 uppercase">Graduate</p>
                        <p className="text-xl font-bold text-blue-700 mt-0.5">{preview.summary.graduated ?? 0}</p>
                      </div>
                      <div className="rounded-lg bg-amber-50 px-4 py-3">
                        <p className="text-xs text-amber-700 uppercase">Needs review</p>
                        <p className="text-xl font-bold text-amber-700 mt-0.5">{preview.summary.review ?? 0}</p>
                      </div>
                      <div className="rounded-lg bg-gray-50 px-4 py-3">
                        <p className="text-xs text-gray-500 uppercase">Already done</p>
                        <p className="text-xl font-bold mt-0.5">{rows.length - editableRows.length}</p>
                      </div>
                    </div>

                    {rows.length === 0 && (
                      <p className="text-sm text-gray-500 py-6 text-center">
                        No students found in {fromYearName}
                        {classFilter ? " for the selected class" : ""}.
                      </p>
                    )}

                    {rows.length > 0 && (
                      <>
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="text-xs text-gray-500">Set everyone still undecided to:</span>
                          <Button size="sm" variant="outline" onClick={() => resolveAll("promoted")} disabled={!canManage && !canSubmit}>
                            Promote
                          </Button>
                          <Button size="sm" variant="outline" onClick={() => resolveAll("repeated")} disabled={!canManage && !canSubmit}>
                            Repeat
                          </Button>
                          <Button size="sm" variant="outline" onClick={() => resolveAll("graduated")} disabled={!canManage && !canSubmit}>
                            Graduate
                          </Button>
                          <Button size="sm" variant="outline" onClick={() => resolveAll("withdrawn")} disabled={!canManage && !canSubmit}>
                            Withdraw
                          </Button>
                        </div>

                        <div className="overflow-x-auto">
                          <table className="w-full text-sm">
                            <thead className="bg-gray-50 border-b text-xs text-gray-500 uppercase">
                              <tr>
                                <th className="text-left px-3 py-3">Student</th>
                                <th className="text-left px-3 py-3">From</th>
                                <th className="text-right px-3 py-3">Average</th>
                                <th className="text-left px-3 py-3">Subject fails</th>
                                <th className="text-left px-3 py-3">Suggested</th>
                                <th className="text-left px-3 py-3">Decision</th>
                                <th className="text-left px-3 py-3">Destination class</th>
                                <th className="text-left px-3 py-3">Section</th>
                                <th className="text-left px-3 py-3">Remarks</th>
                              </tr>
                            </thead>
                            <tbody className="divide-y">
                              {rows.map((row) => {
                                const edit = editFor(row)
                                const decision = edit.decision
                                const locked = row.already_processed
                                const needsPlacement = decision === "promoted" || decision === "repeated"
                                const sections = sectionsOf(edit.to_class_id)
                                return (
                                  <tr key={row.student_id} className={`hover:bg-gray-50 ${locked ? "opacity-60" : ""}`}>
                                    <td className="px-3 py-3">
                                      <span className="font-medium">{row.student_name}</span>
                                      {row.student_no && (
                                        <span className="ml-2 text-xs text-gray-400 font-mono">#{row.student_no}</span>
                                      )}
                                      {locked && (
                                        <Badge variant="neutral" className="ml-2">
                                          done
                                        </Badge>
                                      )}
                                      {row.is_overridden && !locked && (
                                        <Badge variant="warning" className="ml-2">
                                          override
                                        </Badge>
                                      )}
                                    </td>
                                    <td className="px-3 py-3 text-gray-600">
                                      {row.from_section_name || "-"}
                                      <span className="block text-xs text-gray-400">Roll {row.roll_number ?? "-"}</span>
                                    </td>
                                    <td className="px-3 py-3 text-right">
                                      {row.average_percentage !== null ? (
                                        <>
                                          <span className="font-semibold">{row.average_percentage}%</span>
                                          <span className="block text-xs text-gray-400">
                                            {row.pass_status === "pass"
                                              ? "pass"
                                              : row.pass_status === "fail"
                                                ? "fail"
                                                : "no result"}
                                            {row.grade ? ` · ${row.grade}` : ""}
                                          </span>
                                        </>
                                      ) : (
                                        <span className="text-xs text-amber-600">no final result</span>
                                      )}
                                    </td>
                                    <td className="px-3 py-3">
                                      {row.subject_fails.length > 0 ? (
                                        <span className="flex flex-wrap gap-1">
                                          {row.subject_fails.map((s) => (
                                            <Badge key={s} variant="danger">
                                              {s}
                                            </Badge>
                                          ))}
                                        </span>
                                      ) : row.missing_subjects.length > 0 ? (
                                        <span className="flex flex-wrap gap-1">
                                          {row.missing_subjects.map((s) => (
                                            <Badge key={s} variant="warning">
                                              {s}?
                                            </Badge>
                                          ))}
                                        </span>
                                      ) : (
                                        <span className="text-xs text-gray-400">-</span>
                                      )}
                                    </td>
                                    <td className="px-3 py-3">
                                      {suggestionBadge(row.suggestion)}
                                      {!locked && row.reason && (
                                        <span className="block text-xs text-gray-500 mt-1 max-w-[16rem]">{row.reason}</span>
                                      )}
                                    </td>
                                    <td className="px-3 py-3">
                                      {locked ? (
                                        decisionBadge(row.existing_decision || "unknown")
                                      ) : (
                                        <Select
                                          className="w-32"
                                          value={decision || ""}
                                          onChange={(e) =>
                                            updateRow(row, withDecision(row, e.target.value as PromotionDecision, edit))
                                          }
                                          placeholder="Choose..."
                                          options={DECISIONS}
                                        />
                                      )}
                                    </td>
                                    <td className="px-3 py-3">
                                      {locked || !needsPlacement ? (
                                        <span className="text-xs text-gray-400">-</span>
                                      ) : (
                                        <Select
                                          className="w-40"
                                          value={edit.to_class_id ? String(edit.to_class_id) : ""}
                                          onChange={(e) => {
                                            const classId = e.target.value ? Number(e.target.value) : null
                                            updateRow(row, {
                                              to_class_id: classId,
                                              to_section_id: autoSection(classId, row.from_section_name),
                                            })
                                          }}
                                          placeholder="Select class"
                                          options={classes.map((c) => ({ value: c.id, label: c.name }))}
                                        />
                                      )}
                                    </td>
                                    <td className="px-3 py-3">
                                      {locked || !needsPlacement ? (
                                        <span className="text-xs text-gray-400">-</span>
                                      ) : (
                                        <Select
                                          className="w-36"
                                          value={edit.to_section_id ? String(edit.to_section_id) : ""}
                                          onChange={(e) =>
                                            updateRow(row, {
                                              to_section_id: e.target.value ? Number(e.target.value) : null,
                                            })
                                          }
                                          placeholder="Select section"
                                          options={sections.map((s) => ({
                                            value: s.id,
                                            label: `${s.name}${
                                              s.capacity !== null
                                                ? ` (${s.occupied}/${s.capacity}${s.is_full ? " FULL" : ""})`
                                                : ""
                                            }`,
                                          }))}
                                        />
                                      )}
                                    </td>
                                    <td className="px-3 py-3">
                                      {locked ? (
                                        <span className="text-xs text-gray-500">{row.reason || "-"}</span>
                                      ) : (
                                        <>
                                          <input
                                            className="w-36 rounded-lg border border-gray-300 px-2 py-1.5 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                                            placeholder="optional"
                                            value={edit.remarks}
                                            onChange={(e) => updateRow(row, { remarks: e.target.value })}
                                          />
                                          <VoiceInput
                                            variant="compact"
                                            value={edit.remarks}
                                            onChange={(v) => updateRow(row, { remarks: v })}
                                            label="the remark"
                                            className="ml-1.5"
                                          />
                                        </>
                                      )}
                                    </td>
                                  </tr>
                                )
                              })}
                            </tbody>
                          </table>
                        </div>

                        <div className="flex flex-wrap items-center justify-between gap-3 pt-3 border-t">
                          <label className="flex items-center gap-2 text-sm text-gray-700 cursor-pointer">
                            <input
                              type="checkbox"
                              checked={setCurrent}
                              onChange={(e) => setSetCurrent(e.target.checked)}
                              disabled={!canManage && !canSubmit}
                              className="rounded border-gray-300"
                            />
                            Make {toYearName} the current academic year after processing
                          </label>
                          <div className="flex items-center gap-3">
                            {unresolved.length > 0 && (
                              <span className="text-sm text-amber-700 flex items-center gap-1">
                                <AlertTriangle className="w-4 h-4" />
                                {unresolved.length} student(s) still need a decision
                              </span>
                            )}
                            {unresolved.length === 0 && missingPlacement.length > 0 && (
                              <span className="text-sm text-amber-700 flex items-center gap-1">
                                <AlertTriangle className="w-4 h-4" />
                                {missingPlacement.length} student(s) have no destination class/section
                              </span>
                            )}
                            <Button
                              onClick={() => setConfirmOpen(true)}
                              disabled={
                                !(canManage || canSubmit) ||
                                pendingItems.length === 0 ||
                                unresolved.length > 0 ||
                                missingPlacement.length > 0
                              }
                            >
                              {canManage ? (
                                <>
                                  <CheckCircle2 className="w-4 h-4 mr-2" />
                                  Confirm {pendingItems.length} student(s)
                                </>
                              ) : (
                                <>
                                  <ArrowRight className="w-4 h-4 mr-2" />
                                  Submit {pendingItems.length} student(s) for approval
                                </>
                              )}
                            </Button>
                          </div>
                        </div>
                      </>
                    )}
                  </>
                )}
              </CardContent>
            </Card>
          )}
        </>
      )}

      {tab === "history" && (
        <Card>
          <CardHeader>
            <div className="flex items-center justify-between flex-wrap gap-3">
              <h2 className="font-semibold flex items-center gap-2">
                <History className="w-4 h-4" /> Promotion history
              </h2>
              <div className="flex flex-wrap items-end gap-3">
                <Select
                  className="w-48"
                  label="From year"
                  value={histFrom}
                  onChange={(e) => setHistFrom(e.target.value)}
                  options={[
                    { value: "auto", label: "Selected on Promote tab" },
                    { value: "", label: "All years" },
                    ...yearOptions,
                  ]}
                />
                <Select
                  className="w-48"
                  label="To year"
                  value={histTo}
                  onChange={(e) => setHistTo(e.target.value)}
                  options={[
                    { value: "auto", label: "Selected on Promote tab" },
                    { value: "", label: "All years" },
                    ...yearOptions,
                  ]}
                />
              </div>
            </div>
          </CardHeader>
          <CardContent>
            {historyLoading && <Spinner />}
            {!historyLoading && history && history.length === 0 && (
              <p className="text-sm text-gray-500 py-6 text-center">
                No promotions recorded yet. Process a batch from the Promote tab.
              </p>
            )}
            {!historyLoading && history && history.length > 0 && (
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead className="bg-gray-50 border-b text-xs text-gray-500 uppercase">
                    <tr>
                      <th className="text-left px-4 py-3">Student</th>
                      <th className="text-left px-4 py-3">From</th>
                      <th className="text-left px-4 py-3">To</th>
                      <th className="text-left px-4 py-3">Decision</th>
                      <th className="text-right px-4 py-3">Average</th>
                      <th className="text-left px-4 py-3">Remarks</th>
                      <th className="text-left px-4 py-3">By</th>
                      <th className="text-left px-4 py-3">When</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y">
                    {history.map((row) => (
                      <tr key={row.id} className="hover:bg-gray-50">
                        <td className="px-4 py-3">
                          {row.student_name}
                          {row.student_no && (
                            <span className="ml-2 text-xs text-gray-400 font-mono">#{row.student_no}</span>
                          )}
                        </td>
                        <td className="px-4 py-3 text-gray-600">
                          {row.from_academic_year} · {row.from_class || "-"}
                          {row.from_section ? ` · ${row.from_section}` : ""}
                        </td>
                        <td className="px-4 py-3 text-gray-600">
                          {row.to_academic_year || "-"} · {row.to_class || "-"}
                          {row.to_section ? ` · ${row.to_section}` : ""}
                        </td>
                        <td className="px-4 py-3">
                          {decisionBadge(row.decision)}
                          {row.is_overridden && (
                            <Badge variant="warning" className="ml-2">
                              override
                            </Badge>
                          )}
                        </td>
                        <td className="px-4 py-3 text-right">
                          {row.average_percentage !== null ? `${row.average_percentage}%` : "-"}
                        </td>
                        <td className="px-4 py-3 text-gray-600">{row.remarks || "-"}</td>
                        <td className="px-4 py-3 text-gray-600">{row.promoted_by || "-"}</td>
                        <td className="px-4 py-3 text-gray-600">
                          {row.processed_at ? formatDateTime(row.processed_at) : "-"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </CardContent>
        </Card>
      )}

      <Modal
        open={confirmOpen}
        onClose={() => setConfirmOpen(false)}
        title={
          canManage
            ? `Process ${pendingItems.length} student(s) for ${fromYearName} → ${toYearName}`
            : `Submit ${pendingItems.length} student(s) for approval (${fromYearName} → ${toYearName})`
        }
      >
        <div className="space-y-4 text-sm">
          {canManage ? (
            <p className="text-gray-600">
              Every student below is processed in one database transaction: either all of them succeed or nothing
              changes. Each student&apos;s current class, section, roll number, results and attendance stay on record as
              history.
            </p>
          ) : (
            <p className="text-gray-600">
              This batch is sent to the Principal (or School Admin) exactly as previewed. Nothing on any student
              changes until they approve it - and if they reject it, nothing changes at all. You can still edit the
              decisions and resubmit before then.
            </p>
          )}
          <div className="rounded-lg bg-gray-50 px-4 py-3 space-y-1">
            {(["promoted", "repeated", "graduated", "withdrawn"] as const).map((d) => {
              const count = pendingItems.filter((i) => i.decision === d).length
              return (
                <div key={d} className="flex justify-between">
                  <span className="capitalize text-gray-600">{d}</span>
                  <span className="font-semibold">{count}</span>
                </div>
              )
            })}
            {setCurrent && (
              <div className="flex justify-between border-t pt-1 mt-1">
                <span className="text-gray-600">Make {toYearName} current</span>
                <CheckCircle2 className="w-4 h-4 text-green-600" />
              </div>
            )}
          </div>
          {pendingItems.some((i) => i.decision === "graduated" || i.decision === "withdrawn") && (
            <p className="text-xs text-gray-500 flex items-start gap-1">
              <Users className="w-4 h-4 shrink-0 mt-0.5" />
              Graduated and withdrawn students are marked inactive in the new year. Their fee balances stay exactly as
              they are - settle them from the Fees module.
            </p>
          )}
          <div className="flex justify-end gap-2">
            <Button variant="outline" onClick={() => setConfirmOpen(false)}>
              Cancel
            </Button>
            {canManage ? (
              <Button onClick={() => confirmMutation.mutate()} loading={confirmMutation.isPending}>
                Confirm promotions
              </Button>
            ) : (
              <Button onClick={() => submitMutation.mutate()} loading={submitMutation.isPending}>
                <ArrowRight className="w-4 h-4 mr-2" /> Submit for approval
              </Button>
            )}
          </div>
        </div>
      </Modal>
    </div>
  )
}

export default function PromotionsPage() {
  return (
    <PermissionGate codename="view_promotion">
      <PromotionsInner />
    </PermissionGate>
  )
}
