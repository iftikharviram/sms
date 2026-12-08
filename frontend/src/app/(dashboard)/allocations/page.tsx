"use client"

import { useState } from "react"
import Link from "next/link"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { registrarApi } from "@/lib/api"
import { usePermission } from "@/lib/auth"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Select from "@/components/ui/select"
import { Modal } from "@/components/ui/modal"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { PermissionGate } from "@/components/permission-gate"
import { apiErrorMessage, formatDate } from "@/lib/utils"
import { toast } from "sonner"
import type { AllocationOverview, Student } from "@/lib/types"
import { AlertTriangle, ArrowRightLeft, CheckCircle2, LayoutGrid, UserPlus, Users } from "lucide-react"
import { studentsApi } from "@/lib/api"

/**
 * Class and section allocation: the capacity board (how full every section
 * is), the queue of students with no section yet, and the move dialog that
 * places a student - always respecting capacity.
 *
 * A move never erases where the student was: the previous placement is kept
 * as enrollment history for the session, and the move itself is written to
 * the transfer log.
 */
function AllocatonsPageInner() {
  const queryClient = useQueryClient()
  const { can } = usePermission()

  const [target, setTarget] = useState<{ student: Student; label: string } | null>(null)
  const [sectionChoice, setSectionChoice] = useState("")
  const [assignSearch, setAssignSearch] = useState("")

  const { data: overview, isLoading } = useQuery({
    queryKey: ["registrar-allocations"],
    queryFn: () => registrarApi.allocations.overview().then((r) => r.data as AllocationOverview),
  })

  // For the manual "assign any student" dialog (search by name/admission no).
  const { data: candidates } = useQuery({
    queryKey: ["students-for-alloc", assignSearch],
    queryFn: () => studentsApi.list({ q: assignSearch, limit: 40 }).then((r) => r.data as Student[]),
    enabled: assignSearch.trim().length >= 3,
  })

  const assign = useMutation({
    mutationFn: ({ student_id, section_id }: { student_id: number; section_id: number }) =>
      registrarApi.allocations.assign({ student_id, section_id }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["registrar-allocations"] })
      queryClient.invalidateQueries({ queryKey: ["registrar-dashboard"] })
      queryClient.invalidateQueries({ queryKey: ["students"] })
      setTarget(null)
      setSectionChoice("")
      setAssignSearch("")
      toast.success("Student allocated - the previous placement stays in the enrollment history")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Could not allocate that section")),
  })

  if (isLoading) return <Spinner />
  if (!overview) {
    return (
      <Card>
        <CardContent className="py-10 text-center text-sm text-gray-500">
          The allocation board could not be loaded yet - try refreshing.
        </CardContent>
      </Card>
    )
  }

  const allSections = overview.classes.flatMap((c) => c.sections.map((s) => ({ ...s, class_name: c.name })))
  const totalSeats = allSections.reduce((sum, s) => sum + (s.capacity ?? 0), 0)
  const totalTaken = allSections.reduce((sum, s) => sum + s.occupied, 0)
  const fullSections = allSections.filter((s) => s.is_full)

  const openDialog = (student: Student, label: string) => {
    setTarget({ student, label })
    setSectionChoice(student.section_id ? String(student.section_id) : "")
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">Class & Section Allocation</h1>
          <p className="text-sm text-gray-500 mt-1">
            {overview.academic_year?.name ?? "No active session"} · {totalTaken} of {totalSeats} seats filled
            {fullSections.length > 0 && ` · ${fullSections.length} section${fullSections.length === 1 ? "" : "s"} full`}
          </p>
        </div>
        {can("manage_studentallocation") && (
          <Button
            onClick={() => {
              setAssignSearch("")
              setTarget({ student: null as unknown as Student, label: "Assign a student" })
            }}
          >
            <UserPlus className="w-4 h-4 mr-2" /> Assign student
          </Button>
        )}
      </div>

      {/* -------------------------------------------------- capacity board */}
      <div className="grid md:grid-cols-2 xl:grid-cols-3 gap-4">
        {overview.classes.map((cls) => (
          <Card key={cls.id} className="h-full">
            <CardHeader>
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <LayoutGrid className="w-4 h-4 text-blue-600" />
                  <h2 className="font-semibold">{cls.name}</h2>
                </div>
                <span className="text-xs text-gray-400">{cls.code}</span>
              </div>
            </CardHeader>
            <CardContent className="space-y-3">
              {cls.sections.map((sec) => {
                const pct = sec.capacity ? Math.min(100, Math.round((sec.occupied / sec.capacity) * 100)) : 0
                return (
                  <div key={sec.id} className="rounded-lg border border-gray-100 p-3">
                    <div className="flex items-center justify-between text-sm">
                      <span className="font-medium">
                        Section {sec.name}
                        {sec.is_full && (
                          <Badge variant="danger" className="ml-2">
                            full
                          </Badge>
                        )}
                      </span>
                      <span className="text-gray-500">
                        {sec.occupied}/{sec.capacity ?? "?"} · {sec.free ?? 0} free
                      </span>
                    </div>
                    <div className="mt-2 h-2 rounded-full bg-gray-100 overflow-hidden">
                      <div
                        className={`h-full rounded-full ${sec.is_full ? "bg-red-500" : pct > 75 ? "bg-amber-500" : "bg-green-500"}`}
                        style={{ width: `${sec.capacity ? pct : 0}%` }}
                      />
                    </div>
                  </div>
                )
              })}
              {!cls.sections.length && <p className="text-sm text-gray-400">No sections defined</p>}
            </CardContent>
          </Card>
        ))}
      </div>

      {/* ------------------------------------------------------- awaiting */}
      <Card>
        <CardHeader>
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Users className="w-5 h-5 text-amber-600" />
              <h2 className="font-semibold">Awaiting a section</h2>
            </div>
            <Badge variant={overview.awaiting.length ? "warning" : "success"}>
              {overview.awaiting.length}
            </Badge>
          </div>
        </CardHeader>
        <CardContent>
          {overview.awaiting.length ? (
            <div className="space-y-2">
              {overview.awaiting.map((row) => (
                <div
                  key={row.id}
                  className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-gray-100 px-3 py-2"
                >
                  <div className="min-w-0">
                    <Link href={`/students/${row.id}`} className="text-sm font-medium hover:text-blue-600">
                      {row.name}
                    </Link>
                    <p className="text-xs text-gray-500">
                      {row.admission_number || row.student_id}
                      {row.class_name ? ` · ${row.class_name}` : ""}
                      {row.admission_date ? ` · admitted ${formatDate(row.admission_date)}` : ""}
                    </p>
                  </div>
                  {can("manage_studentallocation") && (
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() =>
                        openDialog(
                          { id: row.id, first_name: row.name, last_name: "" } as unknown as Student,
                          "Allocate a section"
                        )
                      }
                    >
                      <ArrowRightLeft className="w-3.5 h-3.5 mr-1" /> Allocate
                    </Button>
                  )}
                </div>
              ))}
            </div>
          ) : (
            <p className="flex items-center justify-center gap-2 py-6 text-sm text-green-700">
              <CheckCircle2 className="w-4 h-4" /> Every active student has a section
            </p>
          )}
        </CardContent>
      </Card>

      <p className="flex items-start gap-2 text-xs text-gray-400">
        <AlertTriangle className="w-3.5 h-3.5 mt-0.5 shrink-0" />
        Moving a student between sections adds a &quot;Class/section allocation&quot; row to the transfer log and keeps
        the old placement as enrollment history for this session - nothing is overwritten.
      </p>

      {/* ---------------------------------------------------- assign modal */}
      <Modal
        open={target !== null}
        onClose={() => setTarget(null)}
        title={target?.label ?? "Assign a section"}
        size="lg"
      >
        <div className="space-y-4">
          {!target?.student?.id && (
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">Find the student</label>
              <input
                className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                placeholder="Name or admission number (3+ characters)"
                value={assignSearch}
                onChange={(e) => setAssignSearch(e.target.value)}
                aria-label="Search students"
              />
              <div className="mt-2 max-h-48 overflow-y-auto space-y-1">
                {assignSearch.trim().length >= 3 &&
                  (candidates ?? []).map((s) => (
                    <button
                      key={s.id}
                      type="button"
                      onClick={() => openDialog(s, `Allocate ${s.first_name} ${s.last_name}`)}
                      className="w-full flex items-center justify-between gap-2 rounded-lg border border-gray-200 px-3 py-2 text-left text-sm hover:bg-gray-50"
                    >
                      <span>
                        <span className="font-medium">
                          {s.first_name} {s.last_name}
                        </span>
                        <span className="text-gray-500"> · {s.admission_number ?? s.student_id}</span>
                      </span>
                      <span className="text-xs text-gray-400">
                        {s.section_id ? "already placed" : "no section"}
                      </span>
                    </button>
                  ))}
                {assignSearch.trim().length >= 3 && !(candidates ?? []).length && (
                  <p className="text-sm text-gray-400 py-2 text-center">No student matches</p>
                )}
              </div>
            </div>
          )}

          {target?.student?.id && (
            <>
              <div className="rounded-lg bg-gray-50 px-3 py-2 text-sm">
                {target.student.last_name
                  ? `${target.student.first_name} ${target.student.last_name}`
                  : target.student.first_name || `Student #${target.student.id}`}
                {target.student.section_id && (
                  <span className="text-gray-500"> · currently in section {target.student.section_id}</span>
                )}
              </div>

              <Select
                label="Destination section (free seats only)"
                options={allSections
                  .filter((s) => !s.is_full)
                  .map((s) => ({
                    value: s.id,
                    label: `${s.class_name} - ${s.name} · ${s.free ?? 0} free of ${s.capacity ?? "?"}`,
                  }))}
                placeholder="Pick a section"
                value={sectionChoice}
                onChange={(e) => setSectionChoice(e.target.value)}
              />

              <p className="text-xs text-gray-500">
                Full sections are not offered. The previous class/section stays in the student&apos;s enrollment
                history for this session.
              </p>

              <div className="flex justify-end gap-2">
                <Button variant="secondary" onClick={() => setTarget(null)}>
                  Cancel
                </Button>
                <Button
                  disabled={!sectionChoice}
                  loading={assign.isPending}
                  onClick={() =>
                    target?.student?.id &&
                    assign.mutate({ student_id: target.student.id, section_id: Number(sectionChoice) })
                  }
                >
                  <CheckCircle2 className="w-4 h-4 mr-2" /> Allocate
                </Button>
              </div>
            </>
          )}
        </div>
      </Modal>
    </div>
  )
}

export default function AllocationsPage() {
  return (
    <PermissionGate codename="view_class">
      <AllocatonsPageInner />
    </PermissionGate>
  )
}
