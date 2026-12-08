"use client"

import { useMemo, useState } from "react"
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query"
import {
  academicYearsApi,
  classesApi,
  periodsApi,
  roomsApi,
  schoolDaysApi,
  sectionSubjectsApi,
  subjectsApi,
  teacherSubjectsApi,
  teachersApi,
  timetableApi,
} from "@/lib/api"
import type {
  AcademicYear,
  FixedTimetableSlot,
  Period,
  Room,
  SchoolClass,
  SchoolDay,
  Section,
  SectionSubject,
  Subject,
  Teacher,
  TeacherSubjectAssignment,
} from "@/lib/types"
import { Card, CardContent } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import Select from "@/components/ui/select"
import { Modal } from "@/components/ui/modal"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { Pencil, Plus, Search, Trash2 } from "lucide-react"
import { toast } from "sonner"
import { apiErrorMessage } from "@/lib/utils"

type Form = {
  teacher_id: string
  subject_id: string
  class_id: string
  section_id: string
  periods_per_week: string
  preferred_room_id: string
  required_room_type: string
}

type SectionSubjectForm = {
  section_id: string
  subject_id: string
  periods_per_week: string
}

type FixedSlotForm = {
  academic_year_id: string
  section_id: string
  subject_id: string
  teacher_id: string
  day_id: string
  period_id: string
  room_id: string
  status: "fixed" | "preferred"
}

const EMPTY_FIXED: FixedSlotForm = {
  academic_year_id: "",
  section_id: "",
  subject_id: "",
  teacher_id: "",
  day_id: "",
  period_id: "",
  room_id: "",
  status: "fixed",
}

const EMPTY: Form = {
  teacher_id: "",
  subject_id: "",
  class_id: "",
  section_id: "",
  periods_per_week: "",
  preferred_room_id: "",
  required_room_type: "",
}

const ROOM_TYPE_OPTIONS = [
  { value: "", label: "None" },
  { value: "lab", label: "Any Lab" },
  { value: "computer_lab", label: "Computer Lab" },
  { value: "physics_lab", label: "Physics Lab" },
  { value: "chemistry_lab", label: "Chemistry Lab" },
  { value: "bio_lab", label: "Biology Lab" },
  { value: "library", label: "Library" },
  { value: "class", label: "Classroom" },
]

export function AssignmentsTab() {
  const queryClient = useQueryClient()

  const [modalOpen, setModalOpen] = useState(false)
  const [editId, setEditId] = useState<number | null>(null)
  const [form, setForm] = useState<Form>(EMPTY)
  const [filterTeacher, setFilterTeacher] = useState<number | "">("")
  const [filterSubject, setFilterSubject] = useState<number | "">("")
  const [filterClass, setFilterClass] = useState<number | "">("")
  const [search, setSearch] = useState("")

  // Section curriculum (step: subjects for sections)
  const [ssModal, setSsModal] = useState(false)
  const [ssEditId, setSsEditId] = useState<number | null>(null)
  const [ssForm, setSsForm] = useState<SectionSubjectForm>({ section_id: "", subject_id: "", periods_per_week: "" })
  const [ssFilterSection, setSsFilterSection] = useState<number | "">("")
  const [ssFilterClass, setSsFilterClass] = useState<number | "">("")

  // Fixed / preferred period locks
  const [fixedModal, setFixedModal] = useState(false)
  const [fixedEditId, setFixedEditId] = useState<number | null>(null)
  const [fixedForm, setFixedForm] = useState<FixedSlotForm>(EMPTY_FIXED)

  const assignmentsQ = useQuery({
    queryKey: ["teacher-subjects", filterTeacher, filterSubject, filterClass],
    queryFn: () =>
      teacherSubjectsApi
        .list({
          teacher_id: filterTeacher === "" ? undefined : filterTeacher,
          subject_id: filterSubject === "" ? undefined : filterSubject,
          class_id: filterClass === "" ? undefined : filterClass,
        })
        .then(r => r.data as TeacherSubjectAssignment[]),
  })
  const sectionSubjectsQ = useQuery({
    queryKey: ["section-subjects", ssFilterSection],
    queryFn: () =>
      sectionSubjectsApi
        .list({ section_id: ssFilterSection === "" ? undefined : ssFilterSection })
        .then(r => r.data as SectionSubject[]),
  })
  const teachersQ = useQuery({
    queryKey: ["teachers"],
    queryFn: () => teachersApi.list({ limit: 200 }).then(r => r.data as Teacher[]),
  })
  const subjectsQ = useQuery({
    queryKey: ["subjects"],
    queryFn: () => subjectsApi.list({ limit: 200 }).then(r => r.data as Subject[]),
  })
  const classesQ = useQuery({
    queryKey: ["classes"],
    queryFn: () => classesApi.list({ limit: 200 }).then(r => r.data as SchoolClass[]),
  })
  const roomsQ = useQuery({
    queryKey: ["rooms"],
    queryFn: () => roomsApi.list({ limit: 200 }).then(r => r.data as Room[]),
  })
  const daysQ = useQuery({
    queryKey: ["school-days"],
    queryFn: () => schoolDaysApi.list().then(r => r.data as SchoolDay[]),
  })
  const periodsQ = useQuery({
    queryKey: ["periods"],
    queryFn: () => periodsApi.list().then(r => r.data as Period[]),
  })
  const yearsQ = useQuery({
    queryKey: ["academic-years"],
    queryFn: () => academicYearsApi.list({ limit: 200 }).then(r => r.data as AcademicYear[]),
    retry: false,
  })
  const fixedSlotsQ = useQuery({
    queryKey: ["fixed-slots"],
    queryFn: () => timetableApi.listFixedSlots().then(r => r.data as FixedTimetableSlot[]),
    retry: false,
  })

  const DEFAULT_YEAR_FALLBACK: AcademicYear = {
    id: 1,
    name: "2025-2026",
    start_date: "2025-04-01",
    end_date: "2026-03-31",
    is_current: true,
    school_id: 1,
  }
  const yearOptions = yearsQ.data?.length ? yearsQ.data : yearsQ.isError ? [DEFAULT_YEAR_FALLBACK] : []

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ["teacher-subjects"] })
    queryClient.invalidateQueries({ queryKey: ["section-subjects"] })
    queryClient.invalidateQueries({ queryKey: ["fixed-slots"] })
  }

  const save = useMutation({
    mutationFn: (data: { id: number | null; body: unknown }) =>
      data.id ? teacherSubjectsApi.update(data.id, data.body) : teacherSubjectsApi.create(data.body),
    onSuccess: () => {
      invalidate()
      setModalOpen(false)
      setEditId(null)
      setForm(EMPTY)
      toast.success("Assignment saved")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed")),
  })

  const remove = useMutation({
    mutationFn: (id: number) => teacherSubjectsApi.delete(id),
    onSuccess: () => { invalidate(); toast.success("Assignment removed") },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed")),
  })

  const saveSectionSubject = useMutation({
    mutationFn: (data: { id: number | null; body: unknown }) =>
      data.id ? sectionSubjectsApi.update(data.id, data.body) : sectionSubjectsApi.create(data.body),
    onSuccess: () => {
      invalidate()
      setSsModal(false)
      setSsEditId(null)
      setSsForm({ section_id: "", subject_id: "", periods_per_week: "" })
      toast.success("Section subject saved")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed")),
  })

  const removeSectionSubject = useMutation({
    mutationFn: (id: number) => sectionSubjectsApi.delete(id),
    onSuccess: () => { invalidate(); toast.success("Removed") },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed")),
  })

  const saveFixedSlot = useMutation({
    mutationFn: (data: { id: number | null; body: unknown }) =>
      data.id ? timetableApi.updateFixedSlot(data.id, data.body) : timetableApi.createFixedSlot(data.body),
    onSuccess: () => {
      invalidate()
      setFixedModal(false)
      setFixedEditId(null)
      setFixedForm(EMPTY_FIXED)
      toast.success("Period lock saved")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed")),
  })

  const removeFixedSlot = useMutation({
    mutationFn: (id: number) => timetableApi.deleteFixedSlot(id),
    onSuccess: () => { invalidate(); toast.success("Lock removed") },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed")),
  })

  const selectedClass = classesQ.data?.find(c => String(c.id) === form.class_id)
  const sectionOptions = (selectedClass?.sections || []).map(s => ({
    value: s.id,
    label: s.name,
  }))

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase()
    const rows = assignmentsQ.data || []
    if (!q) return rows
    return rows.filter(a =>
      [a.teacher_name, a.subject_name, a.class_name, a.section_name, a.preferred_room_name]
        .filter(Boolean)
        .some(v => String(v).toLowerCase().includes(q))
    )
  }, [assignmentsQ.data, search])

  if (assignmentsQ.isError || teachersQ.isError || subjectsQ.isError) {
    return (
      <div className="py-10 text-center text-sm text-red-500">
        Failed to load assignments.
        <button
          type="button"
          className="ml-2 underline"
          onClick={() => { assignmentsQ.refetch(); teachersQ.refetch(); subjectsQ.refetch() }}
        >
          Retry
        </button>
      </div>
    )
  }
  if (assignmentsQ.isPending || teachersQ.isPending || subjectsQ.isPending) return <Spinner />

  const openAdd = () => {
    setEditId(null)
    setForm(EMPTY)
    setModalOpen(true)
  }

  const openEdit = (a: TeacherSubjectAssignment) => {
    setEditId(a.id)
    setForm({
      teacher_id: String(a.teacher_id),
      subject_id: String(a.subject_id),
      class_id: a.class_id != null ? String(a.class_id) : "",
      section_id: a.section_id != null ? String(a.section_id) : "",
      periods_per_week: a.periods_per_week != null ? String(a.periods_per_week) : "",
      preferred_room_id: a.preferred_room_id != null ? String(a.preferred_room_id) : "",
      required_room_type: a.required_room_type || "",
    })
    setModalOpen(true)
  }

  const openSsAdd = () => {
    setSsEditId(null)
    setSsForm({ section_id: "", subject_id: "", periods_per_week: "" })
    setSsModal(true)
  }

  const openSsEdit = (row: SectionSubject) => {
    setSsEditId(row.id)
    setSsForm({
      section_id: String(row.section_id),
      subject_id: String(row.subject_id),
      periods_per_week: row.periods_per_week != null ? String(row.periods_per_week) : "",
    })
    setSsModal(true)
  }

  const openFixedAdd = () => {
    const ay = yearOptions.find(y => y.is_current) ?? yearOptions[0]
    setFixedEditId(null)
    setFixedForm({ ...EMPTY_FIXED, academic_year_id: ay ? String(ay.id) : "" })
    setFixedModal(true)
  }

  const openFixedEdit = (row: FixedTimetableSlot) => {
    setFixedEditId(row.id)
    setFixedForm({
      academic_year_id: String(row.academic_year_id),
      section_id: String(row.section_id),
      subject_id: String(row.subject_id),
      teacher_id: String(row.teacher_id),
      day_id: String(row.day_id),
      period_id: String(row.period_id),
      room_id: row.room_id != null ? String(row.room_id) : "",
      status: row.status,
    })
    setFixedModal(true)
  }

  const allSections: Section[] = (classesQ.data || []).flatMap(c => c.sections || [])
  const ssClassOptions = (classesQ.data || []).map(c => ({ value: c.id, label: c.name }))
  const ssSectionOptions = (
    ssFilterClass === ""
      ? allSections
      : (classesQ.data?.find(c => c.id === ssFilterClass)?.sections || [])
  ).map(s => {
    const cls = classesQ.data?.find(c => c.id === s.class_id)
    return { value: s.id, label: cls ? `${cls.name} - ${s.name}` : s.name }
  })
  const ssSubjectOptions = (subjectsQ.data || []).map(s => ({
    value: s.id,
    label: s.code ? `${s.name} (${s.code})` : s.name,
  }))

  const filteredSectionSubjects = (sectionSubjectsQ.data || []).filter(row => {
    if (ssFilterClass === "") return true
    const cls = classesQ.data?.find(c => c.id === ssFilterClass)
    return (cls?.sections || []).some(s => s.id === row.section_id)
  })

  const teacherOptions = (teachersQ.data || []).map(t => ({
    value: t.id,
    label: `${t.first_name} ${t.last_name}`,
  }))
  const subjectOptions = (subjectsQ.data || []).map(s => ({
    value: s.id,
    label: s.code ? `${s.name} (${s.code})` : s.name,
  }))
  const classOptions = (classesQ.data || []).map(c => ({ value: c.id, label: c.name }))
  const roomOptions = (roomsQ.data || [])
    .filter(r => r.is_active)
    .map(r => ({ value: r.id, label: r.room_name }))

  return (
    <div className="space-y-4">
      <Card>
      <CardContent className="p-4 space-y-4">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <h2 className="text-lg font-semibold">Teaching Assignments</h2>
            <p className="text-xs text-gray-500">Step 4 — teacher × subject × section with periods/week.</p>
          </div>
          <Button onClick={openAdd}><Plus className="w-4 h-4 mr-1" /> Add Assignment</Button>
        </div>
        <div className="flex flex-wrap items-end gap-3">
            <div className="w-56">
              <Select
                label="Teacher"
                value={filterTeacher}
                options={teacherOptions}
                onChange={e => setFilterTeacher(e.target.value ? Number(e.target.value) : "")}
                placeholder="All teachers"
              />
            </div>
            <div className="w-52">
              <Select
                label="Subject"
                value={filterSubject}
                options={subjectOptions}
                onChange={e => setFilterSubject(e.target.value ? Number(e.target.value) : "")}
                placeholder="All subjects"
              />
            </div>
            <div className="w-44">
              <Select
                label="Class"
                value={filterClass}
                options={classOptions}
                onChange={e => setFilterClass(e.target.value ? Number(e.target.value) : "")}
                placeholder="All classes"
              />
            </div>
            <div className="w-56">
              <label className="block text-sm font-medium text-gray-700 mb-1">Search</label>
              <div className="relative">
                <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4" />
                <input
                  value={search}
                  onChange={e => setSearch(e.target.value)}
                  placeholder="Filter rows…"
                  className="block w-full rounded-lg border border-gray-300 pl-9 pr-3 py-2 text-sm shadow-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                />
              </div>
            </div>
          </div>

        <div className="overflow-x-auto">
          <table className="w-full min-w-[900px] border-collapse text-sm">
            <thead>
              <tr className="text-left text-xs text-gray-500 uppercase">
                <th className="px-3 py-2 border-b">Teacher</th>
                <th className="px-3 py-2 border-b">Subject</th>
                <th className="px-3 py-2 border-b">Class / Section</th>
                <th className="px-3 py-2 border-b">Periods/Week</th>
                <th className="px-3 py-2 border-b">Preferred Room</th>
                <th className="px-3 py-2 border-b">Room Type</th>
                <th className="px-3 py-2 border-b text-right">Actions</th>
              </tr>
            </thead>
            <tbody>
              {filtered.length === 0 && (
                <tr>
                  <td colSpan={7} className="py-10 text-center text-gray-400">No assignments found.</td>
                </tr>
              )}
              {filtered.map(a => (
                <tr key={a.id} className="hover:bg-gray-50">
                  <td className="px-3 py-2 border-b font-medium">{a.teacher_name || `#${a.teacher_id}`}</td>
                  <td className="px-3 py-2 border-b">{a.subject_name || `#${a.subject_id}`}</td>
                  <td className="px-3 py-2 border-b">
                    {a.class_name || "—"}
                    {a.section_name ? ` - ${a.section_name}` : ""}
                  </td>
                  <td className="px-3 py-2 border-b">
                    {a.periods_per_week != null ? (
                      <Badge variant="info">{a.periods_per_week}</Badge>
                    ) : (
                      <span className="text-gray-400">—</span>
                    )}
                  </td>
                  <td className="px-3 py-2 border-b">{a.preferred_room_name || "—"}</td>
                  <td className="px-3 py-2 border-b">
                    {a.required_room_type ? (
                      <Badge variant="warning">{a.required_room_type}</Badge>
                    ) : (
                      <span className="text-gray-400">—</span>
                    )}
                  </td>
                  <td className="px-3 py-2 border-b text-right">
                    <div className="inline-flex gap-1">
                      <Button variant="ghost" size="sm" onClick={() => openEdit(a)} title="Edit">
                        <Pencil className="w-3.5 h-3.5" />
                      </Button>
                      <Button
                        variant="ghost"
                        size="sm"
                        title="Delete"
                        onClick={() => { if (confirm("Delete assignment?")) remove.mutate(a.id) }}
                      >
                        <Trash2 className="w-3.5 h-3.5 text-red-500" />
                      </Button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="text-xs text-gray-500">
          Periods/week, preferred room, and required room type feed the timetable generator as soft/hard constraints.
        </p>
      </CardContent>
      </Card>

      <Card>
        <CardContent className="p-4 space-y-4">
          <div className="flex flex-wrap items-end justify-between gap-3">
            <div>
              <h2 className="text-lg font-semibold">Section Subjects</h2>
              <p className="text-xs text-gray-500">Step 3 — curriculum per section with periods/week.</p>
            </div>
            <Button onClick={openSsAdd}><Plus className="w-4 h-4 mr-1" /> Add Section Subject</Button>
          </div>
          <div className="flex flex-wrap items-end gap-3">
            <div className="w-44">
              <Select
                label="Class"
                value={ssFilterClass}
                options={ssClassOptions}
                onChange={e => setSsFilterClass(e.target.value ? Number(e.target.value) : "")}
                placeholder="All classes"
              />
            </div>
            <div className="w-56">
              <Select
                label="Section"
                value={ssFilterSection}
                options={ssSectionOptions}
                onChange={e => setSsFilterSection(e.target.value ? Number(e.target.value) : "")}
                placeholder="All sections"
              />
            </div>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[700px] border-collapse text-sm">
              <thead>
                <tr className="text-left text-xs text-gray-500 uppercase">
                  <th className="px-3 py-2 border-b">Section</th>
                  <th className="px-3 py-2 border-b">Subject</th>
                  <th className="px-3 py-2 border-b">Periods/Week</th>
                  <th className="px-3 py-2 border-b">Lab</th>
                  <th className="px-3 py-2 border-b text-right">Actions</th>
                </tr>
              </thead>
              <tbody>
                {filteredSectionSubjects.length === 0 && (
                  <tr>
                    <td colSpan={5} className="py-8 text-center text-gray-400">No section subjects yet.</td>
                  </tr>
                )}
                {filteredSectionSubjects.map(row => (
                  <tr key={row.id} className="hover:bg-gray-50">
                    <td className="px-3 py-2 border-b">
                      {row.class_name || ""}{row.section_name ? `${row.class_name ? "-" : ""}${row.section_name}` : `#${row.section_id}`}
                    </td>
                    <td className="px-3 py-2 border-b">{row.subject_name || `#${row.subject_id}`}</td>
                    <td className="px-3 py-2 border-b">
                      {row.periods_per_week != null ? (
                        <Badge variant="info">{row.periods_per_week}</Badge>
                      ) : (
                        <span className="text-gray-400">{row.subject_weekly_periods ?? "—"}</span>
                      )}
                    </td>
                    <td className="px-3 py-2 border-b">{row.requires_lab ? <Badge variant="warning">lab</Badge> : "—"}</td>
                    <td className="px-3 py-2 border-b text-right">
                      <div className="inline-flex gap-1">
                        <Button variant="ghost" size="sm" onClick={() => openSsEdit(row)} title="Edit">
                          <Pencil className="w-3.5 h-3.5" />
                        </Button>
                        <Button
                          variant="ghost"
                          size="sm"
                          title="Delete"
                          onClick={() => { if (confirm("Remove subject from section?")) removeSectionSubject.mutate(row.id) }}
                        >
                          <Trash2 className="w-3.5 h-3.5 text-red-500" />
                        </Button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardContent className="p-4 space-y-4">
          <div className="flex flex-wrap items-end justify-between gap-3">
            <div>
              <h2 className="text-lg font-semibold">Fixed Periods</h2>
              <p className="text-xs text-gray-500">
                Lock a teacher&apos;s day/period before GENERATE. Fixed = hard lock (build around it);
                Preferred = strong soft preference. Unavailable slots live under Availability.
              </p>
            </div>
            <Button onClick={openFixedAdd}><Plus className="w-4 h-4 mr-1" /> Add Lock</Button>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[900px] border-collapse text-sm">
              <thead>
                <tr className="text-left text-xs text-gray-500 uppercase">
                  <th className="px-3 py-2 border-b">Level</th>
                  <th className="px-3 py-2 border-b">Section</th>
                  <th className="px-3 py-2 border-b">Subject</th>
                  <th className="px-3 py-2 border-b">Teacher</th>
                  <th className="px-3 py-2 border-b">Day</th>
                  <th className="px-3 py-2 border-b">Period</th>
                  <th className="px-3 py-2 border-b">Room</th>
                  <th className="px-3 py-2 border-b text-right">Actions</th>
                </tr>
              </thead>
              <tbody>
                {(fixedSlotsQ.data || []).length === 0 && (
                  <tr>
                    <td colSpan={8} className="py-8 text-center text-gray-400">
                      No fixed locks yet. Generation is unconstrained by period locks.
                    </td>
                  </tr>
                )}
                {(fixedSlotsQ.data || []).map(row => (
                  <tr key={row.id} className="hover:bg-gray-50">
                    <td className="px-3 py-2 border-b">
                      <Badge variant={row.status === "fixed" ? "danger" : "info"}>
                        {row.status === "fixed" ? "Fixed" : "Preferred"}
                      </Badge>
                    </td>
                    <td className="px-3 py-2 border-b">
                      {row.class_name || ""}{row.section_name ? `${row.class_name ? "-" : ""}${row.section_name}` : `#${row.section_id}`}
                    </td>
                    <td className="px-3 py-2 border-b">{row.subject_name || `#${row.subject_id}`}</td>
                    <td className="px-3 py-2 border-b">{row.teacher_name || `#${row.teacher_id}`}</td>
                    <td className="px-3 py-2 border-b">{row.day_name || `#${row.day_id}`}</td>
                    <td className="px-3 py-2 border-b">{row.period_name || `#${row.period_id}`}</td>
                    <td className="px-3 py-2 border-b">{row.room_name || <span className="text-gray-400">Auto</span>}</td>
                    <td className="px-3 py-2 border-b text-right">
                      <div className="inline-flex gap-1">
                        <Button variant="ghost" size="sm" onClick={() => openFixedEdit(row)} title="Edit">
                          <Pencil className="w-3.5 h-3.5" />
                        </Button>
                        <Button
                          variant="ghost"
                          size="sm"
                          title="Delete lock"
                          onClick={() => { if (confirm("Remove this period lock?")) removeFixedSlot.mutate(row.id) }}
                        >
                          <Trash2 className="w-3.5 h-3.5 text-red-500" />
                        </Button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </CardContent>
      </Card>

      <Modal
        open={ssModal}
        onClose={() => setSsModal(false)}
        title={ssEditId != null ? "Edit Section Subject" : "Add Section Subject"}
      >
        <form
          onSubmit={e => {
            e.preventDefault()
            saveSectionSubject.mutate({
              id: ssEditId,
              body: {
                section_id: Number(ssForm.section_id),
                subject_id: Number(ssForm.subject_id),
                periods_per_week: ssForm.periods_per_week ? Number(ssForm.periods_per_week) : null,
              },
            })
          }}
          className="space-y-4"
        >
          <Select
            label="Section"
            value={ssForm.section_id}
            options={(classesQ.data || []).flatMap(c =>
              (c.sections || []).map(s => ({ value: s.id, label: `${c.name} - ${s.name}` }))
            )}
            onChange={e => setSsForm(p => ({ ...p, section_id: e.target.value }))}
            placeholder="Select section"
            required
            disabled={ssEditId != null}
          />
          <Select
            label="Subject"
            value={ssForm.subject_id}
            options={ssSubjectOptions}
            onChange={e => setSsForm(p => ({ ...p, subject_id: e.target.value }))}
            placeholder="Select subject"
            required
            disabled={ssEditId != null}
          />
          <Input
            label="Periods / Week"
            type="number"
            min={0}
            value={ssForm.periods_per_week}
            onChange={e => setSsForm(p => ({ ...p, periods_per_week: e.target.value }))}
            placeholder="Leave empty to use subject default"
          />
          <div className="flex justify-end gap-3 pt-2">
            <Button variant="secondary" type="button" onClick={() => setSsModal(false)}>Cancel</Button>
            <Button type="submit" loading={saveSectionSubject.isPending}>
              {ssEditId != null ? "Update" : "Create"}
            </Button>
          </div>
        </form>
      </Modal>

      <Modal
        open={fixedModal}
        onClose={() => setFixedModal(false)}
        title={fixedEditId != null ? "Edit Period Lock" : "Add Period Lock"}
        size="lg"
      >
        <form
          onSubmit={e => {
            e.preventDefault()
            saveFixedSlot.mutate({
              id: fixedEditId,
              body: {
                academic_year_id: Number(fixedForm.academic_year_id),
                section_id: Number(fixedForm.section_id),
                subject_id: Number(fixedForm.subject_id),
                teacher_id: Number(fixedForm.teacher_id),
                day_id: Number(fixedForm.day_id),
                period_id: Number(fixedForm.period_id),
                room_id: fixedForm.room_id ? Number(fixedForm.room_id) : null,
                status: fixedForm.status,
              },
            })
          }}
          className="space-y-4"
        >
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <Select
              label="Academic Year"
              value={fixedForm.academic_year_id}
              options={yearOptions.map(y => ({ value: y.id, label: y.name }))}
              onChange={e => setFixedForm(p => ({ ...p, academic_year_id: e.target.value }))}
              placeholder="Select year"
              required
              disabled={fixedEditId != null}
            />
            <Select
              label="Level"
              value={fixedForm.status}
              options={[
                { value: "fixed", label: "Fixed (hard lock)" },
                { value: "preferred", label: "Preferred (soft)" },
              ]}
              onChange={e => setFixedForm(p => ({ ...p, status: e.target.value as FixedSlotForm["status"] }))}
              required
            />
            <Select
              label="Section"
              value={fixedForm.section_id}
              options={(classesQ.data || []).flatMap(c =>
                (c.sections || []).map(s => ({ value: s.id, label: `${c.name} - ${s.name}` }))
              )}
              onChange={e => setFixedForm(p => ({ ...p, section_id: e.target.value }))}
              placeholder="Select section"
              required
              disabled={fixedEditId != null}
            />
            <Select
              label="Subject"
              value={fixedForm.subject_id}
              options={subjectsQ.data?.map(s => ({ value: s.id, label: s.code ? `${s.name} (${s.code})` : s.name })) || []}
              onChange={e => setFixedForm(p => ({ ...p, subject_id: e.target.value }))}
              placeholder="Select subject"
              required
              disabled={fixedEditId != null}
            />
            <Select
              label="Teacher"
              value={fixedForm.teacher_id}
              options={(teachersQ.data || []).map(t => ({ value: t.id, label: `${t.first_name} ${t.last_name}` }))}
              onChange={e => setFixedForm(p => ({ ...p, teacher_id: e.target.value }))}
              placeholder="Select teacher"
              required
            />
            <Select
              label="Day"
              value={fixedForm.day_id}
              options={(daysQ.data || []).filter(d => d.is_working).map(d => ({ value: d.id, label: d.day_name }))}
              onChange={e => setFixedForm(p => ({ ...p, day_id: e.target.value }))}
              placeholder="Select day"
              required
            />
            <Select
              label="Period"
              value={fixedForm.period_id}
              options={(periodsQ.data || []).filter(p => !p.is_break).map(p => ({
                value: p.id,
                label: `${p.name} (${p.start_time.slice(0, 5)}-${p.end_time.slice(0, 5)})`,
              }))}
              onChange={e => setFixedForm(p => ({ ...p, period_id: e.target.value }))}
              placeholder="Select period"
              required
            />
            <Select
              label="Room (blank = auto)"
              value={fixedForm.room_id}
              options={(roomsQ.data || []).filter(r => r.is_active).map(r => ({ value: r.id, label: r.room_name }))}
              onChange={e => setFixedForm(p => ({ ...p, room_id: e.target.value }))}
              placeholder="Auto-pick free room"
            />
          </div>
          <p className="text-xs text-gray-500">
            Fixed locks are validated before GENERATE — teacher/room/section double-booking blocks generation.
            On the grid, locked cells show 🔒 until you Unlock them.
          </p>
          <div className="flex justify-end gap-3 pt-2">
            <Button variant="secondary" type="button" onClick={() => setFixedModal(false)}>Cancel</Button>
            <Button type="submit" loading={saveFixedSlot.isPending}>
              {fixedEditId != null ? "Update" : "Create"}
            </Button>
          </div>
        </form>
      </Modal>

      <Modal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        title={editId != null ? "Edit Teaching Assignment" : "Add Teaching Assignment"}
        size="lg"
      >
        <form
          onSubmit={e => {
            e.preventDefault()
            save.mutate({
              id: editId,
              body: {
                teacher_id: Number(form.teacher_id),
                subject_id: Number(form.subject_id),
                class_id: form.class_id ? Number(form.class_id) : null,
                section_id: form.section_id ? Number(form.section_id) : null,
                periods_per_week: form.periods_per_week ? Number(form.periods_per_week) : null,
                preferred_room_id: form.preferred_room_id ? Number(form.preferred_room_id) : null,
                required_room_type: form.required_room_type || null,
              },
            })
          }}
          className="space-y-4"
        >
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <Select
              label="Teacher"
              value={form.teacher_id}
              options={teacherOptions}
              onChange={e => setForm(p => ({ ...p, teacher_id: e.target.value }))}
              placeholder="Select teacher"
              required
            />
            <Select
              label="Subject"
              value={form.subject_id}
              options={subjectOptions}
              onChange={e => setForm(p => ({ ...p, subject_id: e.target.value }))}
              placeholder="Select subject"
              required
            />
            <Select
              label="Class (optional)"
              value={form.class_id}
              options={classOptions}
              onChange={e => setForm(p => ({ ...p, class_id: e.target.value, section_id: "" }))}
              placeholder="School-wide"
            />
            <Select
              label="Section (optional)"
              value={form.section_id}
              options={sectionOptions}
              onChange={e => setForm(p => ({ ...p, section_id: e.target.value }))}
              placeholder={form.class_id ? "Select section" : "Pick class first"}
              disabled={!form.class_id}
            />
            <Input
              label="Periods / Week"
              type="number"
              min={1}
              value={form.periods_per_week}
              onChange={e => setForm(p => ({ ...p, periods_per_week: e.target.value }))}
              placeholder="Optional"
            />
            <Select
              label="Preferred Room"
              value={form.preferred_room_id}
              options={roomOptions}
              onChange={e => setForm(p => ({ ...p, preferred_room_id: e.target.value }))}
              placeholder="None"
            />
            <div className="col-span-2">
              <Select
                label="Required Room Type"
                value={form.required_room_type}
                options={ROOM_TYPE_OPTIONS}
                onChange={e => setForm(p => ({ ...p, required_room_type: e.target.value }))}
              />
            </div>
          </div>
          <div className="flex justify-end gap-3 pt-2">
            <Button variant="secondary" type="button" onClick={() => setModalOpen(false)}>Cancel</Button>
            <Button type="submit" loading={save.isPending}>{editId != null ? "Update" : "Create"}</Button>
          </div>
        </form>
      </Modal>
    </div>
  )
}
