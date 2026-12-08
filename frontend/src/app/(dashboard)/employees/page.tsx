"use client"

import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query"
import { useState, useRef } from "react"
import { employeeApi, teachersApi, teacherAttendanceApi } from "@/lib/api"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import Select from "@/components/ui/select"
import { Modal } from "@/components/ui/modal"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { VoiceInput } from "@/components/ui/voice-input"
import { apiErrorMessage, formatDate } from "@/lib/utils"
import type { EmployeeLeave, EmployeeSalary, Teacher, TeacherAttendance, AllowanceDeductionItem } from "@/lib/types"
import { Settings, Users, Calendar, Banknote, Plus, Check, X, Clock, Trash2, Percent, DollarSign, Search, Pencil } from "lucide-react"
import { toast } from "sonner"
import { PermissionGate } from "@/components/permission-gate"

type Tab = "employees" | "attendance" | "leaves" | "salary" | "policy"

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

function EmployeesPageInner() {
  const [tab, setTab] = useState<Tab>("employees")

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold">Employee Management</h1>
        <p className="text-sm text-gray-500 mt-1">Manage attendance, leaves, salary, and policies for teachers and staff</p>
      </div>

      <div className="flex gap-1 border-b overflow-x-auto">
        {([
          { key: "employees", label: "Employees", icon: Users },
          { key: "attendance", label: "Attendance", icon: Calendar },
          { key: "leaves", label: "Leaves", icon: Clock },
          { key: "salary", label: "Salary", icon: Banknote },
          { key: "policy", label: "Policy & Allowances", icon: Settings },
        ] as const).map(({ key, label, icon: Icon }) => (
          <button
            key={key}
            onClick={() => setTab(key)}
            className={`flex items-center gap-2 px-4 py-2.5 text-sm font-medium border-b-2 transition-colors whitespace-nowrap cursor-pointer ${
              tab === key ? "border-blue-600 text-blue-600" : "border-transparent text-gray-500 hover:text-gray-700"
            }`}
          >
            <Icon className="w-4 h-4" />
            {label}
          </button>
        ))}
      </div>

      {tab === "employees" && <EmployeesTab />}
      {tab === "attendance" && <AttendanceTab />}
      {tab === "leaves" && <LeavesTab />}
      {tab === "salary" && <SalaryTab />}
      {tab === "policy" && <PolicyTab />}
    </div>
  )
}

function EmployeesTab() {
  const queryClient = useQueryClient()
  const [search, setSearch] = useState("")
  const [showModal, setShowModal] = useState(false)
  const [editId, setEditId] = useState<number | null>(null)
  const [form, setForm] = useState({
    employee_id: "", first_name: "", last_name: "", gender: "",
    date_of_birth: "", joining_date: "", phone: "", email: "",
    address: "", employment_status: "active", base_salary: "",
  })

  const { data: employees, isLoading } = useQuery({
    queryKey: ["employees"],
    queryFn: () => employeeApi.employees.list({ limit: 200 }).then(r => r.data as Teacher[]),
  })

  const createMutation = useMutation({
    mutationFn: (data: unknown) => employeeApi.employees.create(data),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ["employees"] }); setShowModal(false); resetForm(); toast.success("Employee created") },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to create employee")),
  })

  const updateMutation = useMutation({
    mutationFn: ({ id, data }: { id: number; data: unknown }) => employeeApi.employees.update(id, data),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ["employees"] }); setShowModal(false); resetForm(); toast.success("Employee updated") },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to update employee")),
  })

  const deleteMutation = useMutation({
    mutationFn: (id: number) => employeeApi.employees.delete(id),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ["employees"] }); toast.success("Employee deleted") },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to delete employee")),
  })

  const resetForm = () => {
    setForm({ employee_id: "", first_name: "", last_name: "", gender: "", date_of_birth: "", joining_date: "", phone: "", email: "", address: "", employment_status: "active", base_salary: "" })
    setEditId(null)
  }

  const openEdit = (t: Teacher) => {
    setEditId(t.id)
    setForm({
      employee_id: t.employee_id, first_name: t.first_name, last_name: t.last_name,
      gender: t.gender || "", date_of_birth: t.date_of_birth?.split("T")[0] || "",
      joining_date: t.joining_date?.split("T")[0] || "", phone: t.phone || "",
      email: t.email || "", address: t.address || "", employment_status: t.employment_status,
      base_salary: String(t.base_salary || ""),
    })
    setShowModal(true)
  }

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    const payload = { ...form, base_salary: Number(form.base_salary || 0) }
    if (editId) updateMutation.mutate({ id: editId, data: payload })
    else createMutation.mutate(payload)
  }

  const filtered = employees?.filter(t =>
    !search || t.first_name.toLowerCase().includes(search.toLowerCase()) || t.last_name.toLowerCase().includes(search.toLowerCase()) || t.employee_id.toLowerCase().includes(search.toLowerCase())
  )

  if (isLoading) return <Spinner />

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <h2 className="text-lg font-semibold">Employee Directory</h2>
        <Button onClick={() => { resetForm(); setShowModal(true) }}><Plus className="w-4 h-4 mr-2" /> Add Employee</Button>
      </div>

      <div className="relative max-w-sm">
        <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
        <input className="pl-10 pr-4 py-2 w-full border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500" placeholder="Search employees..." value={search} onChange={e => setSearch(e.target.value)} />
      </div>

      <Card>
        <CardContent className="p-0">
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-gray-50 border-b">
                <tr>
                  <th className="text-left px-4 py-3 font-medium text-gray-500 uppercase text-xs">ID</th>
                  <th className="text-left px-4 py-3 font-medium text-gray-500 uppercase text-xs">Name</th>
                  <th className="text-left px-4 py-3 font-medium text-gray-500 uppercase text-xs">Gender</th>
                  <th className="text-left px-4 py-3 font-medium text-gray-500 uppercase text-xs">Phone</th>
                  <th className="text-left px-4 py-3 font-medium text-gray-500 uppercase text-xs">Status</th>
                  <th className="text-left px-4 py-3 font-medium text-gray-500 uppercase text-xs">Joined</th>
                  <th className="text-right px-4 py-3 font-medium text-gray-500 uppercase text-xs">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {filtered?.map(t => (
                  <tr key={t.id} className="hover:bg-gray-50">
                    <td className="px-4 py-3 font-mono text-xs">{t.employee_id}</td>
                    <td className="px-4 py-3 font-medium">{t.first_name} {t.last_name}</td>
                    <td className="px-4 py-3 capitalize">{t.gender || "-"}</td>
                    <td className="px-4 py-3">{t.phone || "-"}</td>
                    <td className="px-4 py-3"><Badge variant={t.employment_status === "active" ? "success" : "warning"}>{t.employment_status}</Badge></td>
                    <td className="px-4 py-3">{formatDate(t.joining_date)}</td>
                    <td className="px-4 py-3 text-right">
                      <div className="flex justify-end gap-1">
                        <Button variant="ghost" size="sm" onClick={() => openEdit(t)}><Pencil className="w-4 h-4" /></Button>
                        <Button variant="ghost" size="sm" onClick={() => { if (confirm("Delete this employee?")) deleteMutation.mutate(t.id) }}><Trash2 className="w-4 h-4 text-red-500" /></Button>
                      </div>
                    </td>
                  </tr>
                ))}
                {(!filtered || filtered.length === 0) && (
                  <tr><td colSpan={7} className="px-4 py-8 text-center text-gray-400">No employees found</td></tr>
                )}
              </tbody>
            </table>
          </div>
        </CardContent>
      </Card>

      <Modal open={showModal} onClose={() => { setShowModal(false); resetForm() }} title={editId ? "Edit Employee" : "Add Employee"}>
        <form onSubmit={handleSubmit} className="space-y-4">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <Input label="Employee ID" value={form.employee_id} onChange={e => setForm(p => ({ ...p, employee_id: e.target.value }))} required />
            <Input label="First Name" value={form.first_name} onChange={e => setForm(p => ({ ...p, first_name: e.target.value }))} required />
            <Input label="Last Name" value={form.last_name} onChange={e => setForm(p => ({ ...p, last_name: e.target.value }))} required />
            <Select label="Gender" options={[{ value: "male", label: "Male" }, { value: "female", label: "Female" }]} placeholder="Select" value={form.gender} onChange={e => setForm(p => ({ ...p, gender: e.target.value }))} />
            <Input label="Date of Birth" type="date" value={form.date_of_birth} onChange={e => setForm(p => ({ ...p, date_of_birth: e.target.value }))} />
            <Input label="Joining Date" type="date" value={form.joining_date} onChange={e => setForm(p => ({ ...p, joining_date: e.target.value }))} />
            <Input label="Phone" value={form.phone} onChange={e => setForm(p => ({ ...p, phone: e.target.value }))} />
            <Input label="Email" type="email" value={form.email} onChange={e => setForm(p => ({ ...p, email: e.target.value }))} />
            <Select label="Status" options={[{ value: "active", label: "Active" }, { value: "inactive", label: "Inactive" }, { value: "on_leave", label: "On Leave" }]} value={form.employment_status} onChange={e => setForm(p => ({ ...p, employment_status: e.target.value }))} />
            <Input label="Base Salary" type="number" value={form.base_salary} onChange={e => setForm(p => ({ ...p, base_salary: e.target.value }))} min="0" />
          </div>
          <Input label="Address" value={form.address} onChange={e => setForm(p => ({ ...p, address: e.target.value }))} />
          <div className="flex justify-end gap-3 pt-2">
            <Button variant="secondary" type="button" onClick={() => { setShowModal(false); resetForm() }}>Cancel</Button>
            <Button type="submit" loading={createMutation.isPending || updateMutation.isPending}>{editId ? "Update" : "Create"}</Button>
          </div>
        </form>
      </Modal>
    </div>
  )
}

function AttendanceTab() {
  const queryClient = useQueryClient()
  const today = new Date().toISOString().split("T")[0]
  const [selectedDate, setSelectedDate] = useState(today)
  const [showMarkModal, setShowMarkModal] = useState(false)
  const [selectedTeacher, setSelectedTeacher] = useState<number | null>(null)
  const [markStatus, setMarkStatus] = useState("present")
  const [remarks, setRemarks] = useState("")

  const { data: teachers } = useQuery({
    queryKey: ["teachers"],
    queryFn: () => teachersApi.list({ limit: 200 }).then(r => r.data as Teacher[]),
  })

  const { data: attendance, isLoading } = useQuery({
    queryKey: ["teacher-attendance", selectedDate],
    queryFn: () => teacherAttendanceApi.list({ from_date: selectedDate, to_date: selectedDate }).then(r => r.data as TeacherAttendance[]),
  })

  const markAttendance = useMutation({
    mutationFn: (data: unknown) => teacherAttendanceApi.create(data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["teacher-attendance"] })
      setShowMarkModal(false)
      setSelectedTeacher(null)
      setMarkStatus("present")
      setRemarks("")
      toast.success("Attendance marked")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed")),
  })

  const attendanceMap = new Map((attendance || []).map(a => [a.teacher_id, a]))

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <Input type="date" value={selectedDate} onChange={e => setSelectedDate(e.target.value)} className="w-full sm:w-48" />
        <Button onClick={() => setShowMarkModal(true)}><Plus className="w-4 h-4 mr-2" /> Mark Attendance</Button>
      </div>

      {isLoading ? <Spinner /> : (
        <div className="grid md:grid-cols-2 lg:grid-cols-3 gap-4">
          {teachers?.map(teacher => {
            const record = attendanceMap.get(teacher.id)
            const status = record?.status
            return (
              <Card key={teacher.id}>
                <CardContent className="py-4">
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-3">
                      <div className="w-10 h-10 rounded-full bg-blue-100 flex items-center justify-center">
                        <Users className="w-5 h-5 text-blue-600" />
                      </div>
                      <div>
                        <p className="font-medium text-sm">{teacher.first_name} {teacher.last_name}</p>
                        <p className="text-xs text-gray-500">{teacher.employee_id}</p>
                      </div>
                    </div>
                    <span className={`px-2.5 py-1 rounded-full text-xs font-medium ${
                      status === "present" ? "bg-green-100 text-green-700" :
                      status === "absent" ? "bg-red-100 text-red-700" :
                      status === "late" ? "bg-yellow-100 text-yellow-700" :
                      status === "leave" ? "bg-purple-100 text-purple-700" :
                      "bg-gray-100 text-gray-500"
                    }`}>
                      {status || "Not marked"}
                    </span>
                  </div>
                </CardContent>
              </Card>
            )
          })}
        </div>
      )}

      <Modal open={showMarkModal} onClose={() => setShowMarkModal(false)} title="Mark Attendance">
        <form onSubmit={e => {
          e.preventDefault()
          if (!selectedTeacher) { toast.error("Select a teacher"); return }
          markAttendance.mutate({ teacher_id: selectedTeacher, date: selectedDate, status: markStatus, remarks: remarks || null })
        }} className="space-y-4">
          <div className="w-full">
            <label className="block text-sm font-medium text-gray-700 mb-1">Teacher</label>
            <select value={selectedTeacher || ""} onChange={e => setSelectedTeacher(Number(e.target.value))} className="block w-full rounded-lg border border-gray-300 px-3 py-2 text-sm" required>
              <option value="">Select teacher</option>
              {teachers?.map(t => <option key={t.id} value={t.id}>{t.first_name} {t.last_name} ({t.employee_id})</option>)}
            </select>
          </div>
          <div className="w-full">
            <label className="block text-sm font-medium text-gray-700 mb-1">Status</label>
            <div className="grid grid-cols-2 md:grid-cols-4 gap-2">
              {["present", "absent", "late", "leave"].map(s => (
                <button key={s} type="button" onClick={() => setMarkStatus(s)}
                  className={`px-3 py-2 rounded-lg text-sm font-medium border transition-colors cursor-pointer ${
                    markStatus === s ? "bg-blue-100 border-blue-300 text-blue-700" : "border-gray-200 text-gray-600 hover:bg-gray-50"
                  }`}>
                  {s.charAt(0).toUpperCase() + s.slice(1)}
                </button>
              ))}
            </div>
          </div>
          <Input label="Remarks" value={remarks} onChange={e => setRemarks(e.target.value)} placeholder="Optional" />
          <VoiceInput
            variant="compact"
            value={remarks}
            onChange={setRemarks}
            label="the remark"
            className="mt-1"
          />
          <div className="flex justify-end gap-3 pt-2">
            <Button variant="secondary" type="button" onClick={() => setShowMarkModal(false)}>Cancel</Button>
            <Button type="submit" loading={markAttendance.isPending}>Save</Button>
          </div>
        </form>
      </Modal>
    </div>
  )
}

function LeavesTab() {
  const queryClient = useQueryClient()
  const [showModal, setShowModal] = useState(false)
  const [form, setForm] = useState({ teacher_id: "", from_date: "", to_date: "", reason: "" })

  const { data: teachers } = useQuery({
    queryKey: ["teachers"],
    queryFn: () => teachersApi.list({ limit: 200 }).then(r => r.data as Teacher[]),
  })

  const { data: leaves, isLoading } = useQuery({
    queryKey: ["employee-leaves"],
    queryFn: () => employeeApi.leaves.list({ limit: 200 }).then(r => r.data as EmployeeLeave[]),
  })

  const createLeave = useMutation({
    mutationFn: (data: unknown) => employeeApi.leaves.create(data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["employee-leaves"] })
      setShowModal(false)
      setForm({ teacher_id: "", from_date: "", to_date: "", reason: "" })
      toast.success("Leave application submitted")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed")),
  })

  const reviewLeave = useMutation({
    mutationFn: ({ id, data }: { id: number; data: unknown }) => employeeApi.leaves.update(id, data),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ["employee-leaves"] }); toast.success("Leave reviewed") },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed")),
  })

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <h2 className="text-lg font-semibold">Leave Applications</h2>
        <Button onClick={() => setShowModal(true)}><Plus className="w-4 h-4 mr-2" /> Apply Leave</Button>
      </div>

      {isLoading ? <Spinner /> : (
        <Card>
          <CardContent className="p-0">
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b bg-gray-50">
                    <th className="text-left px-4 py-3 font-medium">Teacher</th>
                    <th className="text-left px-4 py-3 font-medium">From</th>
                    <th className="text-left px-4 py-3 font-medium">To</th>
                    <th className="text-left px-4 py-3 font-medium">Reason</th>
                    <th className="text-left px-4 py-3 font-medium">Status</th>
                    <th className="text-left px-4 py-3 font-medium">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {leaves?.map(leave => (
                    <tr key={leave.id} className="border-b last:border-0">
                      <td className="px-4 py-3 font-medium">{leave.teacher_name}</td>
                      <td className="px-4 py-3">{formatDate(leave.from_date)}</td>
                      <td className="px-4 py-3">{formatDate(leave.to_date)}</td>
                      <td className="px-4 py-3 max-w-[200px] truncate">{leave.reason}</td>
                      <td className="px-4 py-3">
                        <span className={`px-2 py-0.5 rounded-full text-xs font-medium ${
                          leave.status === "pending" ? "bg-yellow-100 text-yellow-700" :
                          leave.status === "approved" ? "bg-green-100 text-green-700" :
                          "bg-red-100 text-red-700"
                        }`}>{leave.status}</span>
                      </td>
                      <td className="px-4 py-3">
                        {leave.status === "pending" && (
                          <div className="flex gap-1">
                            <Button size="sm" variant="ghost" onClick={() => reviewLeave.mutate({ id: leave.id, data: { status: "approved" } })}>
                              <Check className="w-4 h-4 text-green-600" />
                            </Button>
                            <Button size="sm" variant="ghost" onClick={() => reviewLeave.mutate({ id: leave.id, data: { status: "rejected", review_remarks: "Rejected" } })}>
                              <X className="w-4 h-4 text-red-600" />
                            </Button>
                          </div>
                        )}
                      </td>
                    </tr>
                  ))}
                  {(!leaves || leaves.length === 0) && <tr><td colSpan={6} className="px-4 py-8 text-center text-gray-400">No leave applications</td></tr>}
                </tbody>
              </table>
            </div>
          </CardContent>
        </Card>
      )}

      <Modal open={showModal} onClose={() => setShowModal(false)} title="Apply for Leave">
        <form onSubmit={e => {
          e.preventDefault()
          if (!form.teacher_id || !form.from_date || !form.to_date || !form.reason) { toast.error("Fill all fields"); return }
          createLeave.mutate({ teacher_id: Number(form.teacher_id), from_date: form.from_date, to_date: form.to_date, reason: form.reason })
        }} className="space-y-4">
          <div className="w-full">
            <label className="block text-sm font-medium text-gray-700 mb-1">Teacher</label>
            <select value={form.teacher_id} onChange={e => setForm(p => ({ ...p, teacher_id: e.target.value }))} className="block w-full rounded-lg border border-gray-300 px-3 py-2 text-sm" required>
              <option value="">Select teacher</option>
              {teachers?.map(t => <option key={t.id} value={t.id}>{t.first_name} {t.last_name}</option>)}
            </select>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <Input label="From Date" type="date" value={form.from_date} onChange={e => setForm(p => ({ ...p, from_date: e.target.value }))} required />
            <Input label="To Date" type="date" value={form.to_date} onChange={e => setForm(p => ({ ...p, to_date: e.target.value }))} required />
          </div>
          <div className="w-full">
            <label className="block text-sm font-medium text-gray-700 mb-1">Reason</label>
            <textarea value={form.reason} onChange={e => setForm(p => ({ ...p, reason: e.target.value }))} className="block w-full rounded-lg border border-gray-300 px-3 py-2 text-sm" rows={3} required />
            <VoiceInput
              value={form.reason}
              onChange={v => setForm(p => ({ ...p, reason: v }))}
              label="the leave reason"
              className="mt-1.5"
            />
          </div>
          <div className="flex justify-end gap-3 pt-2">
            <Button variant="secondary" type="button" onClick={() => setShowModal(false)}>Cancel</Button>
            <Button type="submit" loading={createLeave.isPending}>Submit</Button>
          </div>
        </form>
      </Modal>
    </div>
  )
}

function SalaryTab() {
  const queryClient = useQueryClient()
  const now = new Date()
  const [month, setMonth] = useState(now.getMonth() + 1)
  const [year, setYear] = useState(now.getFullYear())
  const [expandedId, setExpandedId] = useState<number | null>(null)

  const { data: salaries, isLoading } = useQuery({
    queryKey: ["employee-salaries", month, year],
    queryFn: () => employeeApi.salaries.list({ month, year }).then(r => r.data as EmployeeSalary[]),
  })

  const calculateSalaries = useMutation({
    mutationFn: (data: unknown) => employeeApi.salaries.calculate(data),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ["employee-salaries"] }); toast.success("Salaries calculated") },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed")),
  })

  const finalizeSalary = useMutation({
    mutationFn: (id: number) => employeeApi.salaries.finalize(id),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ["employee-salaries"] }); toast.success("Salary finalized") },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed")),
  })

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between flex-wrap gap-3">
        <div className="flex items-center gap-3">
          <select value={month} onChange={e => setMonth(Number(e.target.value))} className="rounded-lg border border-gray-300 px-3 py-2 text-sm">
            {MONTHS.map((m, i) => <option key={i} value={i + 1}>{m}</option>)}
          </select>
          <select value={year} onChange={e => setYear(Number(e.target.value))} className="rounded-lg border border-gray-300 px-3 py-2 text-sm">
            {[year - 1, year, year + 1].map(y => <option key={y} value={y}>{y}</option>)}
          </select>
        </div>
        <Button onClick={() => calculateSalaries.mutate({ month, year })} loading={calculateSalaries.isPending}>
          <Banknote className="w-4 h-4 mr-2" /> Calculate Salaries
        </Button>
      </div>

      {isLoading ? <Spinner /> : (
        <div className="space-y-3">
          {salaries?.map(sal => (
            <Card key={sal.id}>
              <CardContent className="py-4">
                <div className="flex items-center justify-between cursor-pointer flex-wrap gap-3" onClick={() => setExpandedId(expandedId === sal.id ? null : sal.id)}>
                  <div className="flex items-center gap-4">
                    <div className="w-10 h-10 rounded-full bg-blue-100 flex items-center justify-center">
                      <Users className="w-5 h-5 text-blue-600" />
                    </div>
                    <div>
                      <p className="font-medium">{sal.teacher_name}</p>
                      <p className="text-xs text-gray-500">{MONTHS[sal.month - 1]} {sal.year}</p>
                    </div>
                  </div>
                  <div className="flex items-center gap-6 text-sm flex-wrap">
                    <div className="text-right">
                      <p className="text-gray-500">Gross</p>
                      <p className="font-medium">Rs. {sal.gross_salary.toLocaleString()}</p>
                    </div>
                    <div className="text-right">
                      <p className="text-gray-500">Deductions</p>
                      <p className="font-medium text-red-600">-Rs. {(sal.total_deductions + sal.attendance_deduction).toLocaleString()}</p>
                    </div>
                    <div className="text-right">
                      <p className="text-gray-500">Net</p>
                      <p className="font-bold text-green-600">Rs. {sal.net_salary.toLocaleString()}</p>
                    </div>
                    <span className={`px-2 py-0.5 rounded-full text-xs font-medium ${sal.is_finalized ? "bg-green-100 text-green-700" : "bg-yellow-100 text-yellow-700"}`}>
                      {sal.is_finalized ? "Finalized" : "Draft"}
                    </span>
                  </div>
                </div>

                {expandedId === sal.id && (
                  <div className="mt-4 pt-4 border-t grid md:grid-cols-2 gap-4 text-sm">
                    <div className="space-y-2">
                      <h4 className="font-medium text-gray-700">Earnings</h4>
                      <div className="flex justify-between"><span>Base Salary</span><span>Rs. {sal.base_salary.toLocaleString()}</span></div>
                      {sal.allowances?.map((a, i) => (
                        <div key={i} className="flex justify-between text-green-700"><span>{a.name}</span><span>+Rs. {a.amount.toLocaleString()}</span></div>
                      ))}
                      {sal.increment_applied > 0 && (
                        <div className="flex justify-between text-blue-700"><span>Annual Increment</span><span>+Rs. {sal.increment_applied.toLocaleString()}</span></div>
                      )}
                      <div className="flex justify-between font-medium border-t pt-1"><span>Gross Salary</span><span>Rs. {sal.gross_salary.toLocaleString()}</span></div>
                    </div>
                    <div className="space-y-2">
                      <h4 className="font-medium text-gray-700">Deductions</h4>
                      {sal.deductions?.map((d, i) => (
                        <div key={i} className="flex justify-between text-red-600"><span>{d.name}</span><span>-Rs. {d.amount.toLocaleString()}</span></div>
                      ))}
                      {sal.attendance_deduction > 0 && (
                        <div className="flex justify-between text-red-600">
                          <span>Attendance ({sal.attendance_deducted_days} days)</span>
                          <span>-Rs. {sal.attendance_deduction.toLocaleString()}</span>
                        </div>
                      )}
                      <div className="flex justify-between font-medium border-t pt-1"><span>Total Deductions</span><span className="text-red-600">-Rs. {(sal.total_deductions + sal.attendance_deduction).toLocaleString()}</span></div>
                    </div>
                    <div className="md:col-span-2 border-t pt-2">
                      <div className="flex justify-between items-center">
                        <div className="text-sm text-gray-500">
                          Present: {sal.present_days}/{sal.total_working_days} | Absent: {sal.absent_days} | Late: {sal.late_days} | Leaves: {sal.leaves_taken}/{sal.leaves_allowed}
                        </div>
                        {!sal.is_finalized && (
                          <Button size="sm" onClick={() => finalizeSalary.mutate(sal.id)}>
                            <Check className="w-4 h-4 mr-1" /> Finalize
                          </Button>
                        )}
                      </div>
                    </div>
                  </div>
                )}
              </CardContent>
            </Card>
          ))}
          {(!salaries || salaries.length === 0) && (
            <Card><CardContent className="py-8 text-center text-gray-400">No salary records. Click &quot;Calculate Salaries&quot; to generate.</CardContent></Card>
          )}
        </div>
      )}
    </div>
  )
}

function PolicyTab() {
  const queryClient = useQueryClient()
  const [allowances, setAllowances] = useState<{ name: string; type: "fixed" | "percentage"; amount: string; percentage: string }[]>([])
  const [deductions, setDeductions] = useState<{ name: string; type: "fixed" | "percentage"; amount: string; percentage: string }[]>([])
  const [form, setForm] = useState({
    allowed_leaves: "1", lates_per_leave: "3", working_days_per_month: "26",
    annual_increment_enabled: false, annual_increment_percentage: "",
    increment_effective_month: "1", increment_effective_day: "1",
  })

  const hydrated = useRef(false)
  const { isLoading } = useQuery({
    queryKey: ["employee-policy"],
    queryFn: async () => {
      const res = await employeeApi.policy.get()
      const p = res.data
      if (!hydrated.current) {
        hydrated.current = true
        setForm({
          allowed_leaves: String(p.allowed_leaves || 1),
          lates_per_leave: String(p.lates_per_leave || 3),
          working_days_per_month: String(p.working_days_per_month || 26),
          annual_increment_enabled: p.annual_increment_enabled || false,
          annual_increment_percentage: String(p.annual_increment_percentage || ""),
          increment_effective_month: String(p.increment_effective_month || 1),
          increment_effective_day: String(p.increment_effective_day || 1),
        })
        setAllowances((p.allowances || []).map((a: AllowanceDeductionItem) => ({
          name: a.name, type: a.type, amount: String(a.amount || ""), percentage: String(a.percentage || ""),
        })))
        setDeductions((p.deductions || []).map((d: AllowanceDeductionItem) => ({
          name: d.name, type: d.type, amount: String(d.amount || ""), percentage: String(d.percentage || ""),
        })))
      }
      return p
    },
  })

  const updatePolicy = useMutation({
    mutationFn: (data: unknown) => employeeApi.policy.update(data),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ["employee-policy"] }); toast.success("Policy updated") },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed")),
  })

  const addAllowance = () => setAllowances(p => [...p, { name: "", type: "fixed", amount: "", percentage: "" }])
  const addDeduction = () => setDeductions(p => [...p, { name: "", type: "fixed", amount: "", percentage: "" }])
  const removeAllowance = (i: number) => setAllowances(p => p.filter((_, idx) => idx !== i))
  const removeDeduction = (i: number) => setDeductions(p => p.filter((_, idx) => idx !== i))

  if (isLoading) return <Spinner />

  return (
    <div className="max-w-3xl space-y-6">
      <Card>
        <CardHeader>
          <div className="flex items-center gap-2"><Settings className="w-5 h-5 text-blue-600" /><h2 className="font-semibold">Attendance & Leave Policy</h2></div>
        </CardHeader>
        <CardContent className="grid grid-cols-1 sm:grid-cols-3 gap-4">
          <Input label="Allowed Leaves/Month" type="number" value={form.allowed_leaves} onChange={e => setForm(p => ({ ...p, allowed_leaves: e.target.value }))} min="0" />
          <Input label="Lates = 1 Leave" type="number" value={form.lates_per_leave} onChange={e => setForm(p => ({ ...p, lates_per_leave: e.target.value }))} min="1" />
          <Input label="Working Days/Month" type="number" value={form.working_days_per_month} onChange={e => setForm(p => ({ ...p, working_days_per_month: e.target.value }))} min="1" max="31" />
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <div className="flex items-center gap-2"><Percent className="w-5 h-5 text-blue-600" /><h2 className="font-semibold">Annual Increment</h2></div>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="flex items-center gap-2">
            <input type="checkbox" checked={form.annual_increment_enabled} onChange={e => setForm(p => ({ ...p, annual_increment_enabled: e.target.checked }))} className="rounded" />
            <label className="text-sm font-medium">Enable Annual Increment</label>
          </div>
          {form.annual_increment_enabled && (
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
              <Input label="Increment %" type="number" value={form.annual_increment_percentage} onChange={e => setForm(p => ({ ...p, annual_increment_percentage: e.target.value }))} min="0" max="100" />
              <div className="w-full">
                <label className="block text-sm font-medium text-gray-700 mb-1">Effective Month</label>
                <select value={form.increment_effective_month} onChange={e => setForm(p => ({ ...p, increment_effective_month: e.target.value }))} className="block w-full rounded-lg border border-gray-300 px-3 py-2 text-sm">
                  {MONTHS.map((m, i) => <option key={i} value={i + 1}>{m}</option>)}
                </select>
              </div>
              <Input label="Effective Day" type="number" value={form.increment_effective_day} onChange={e => setForm(p => ({ ...p, increment_effective_day: e.target.value }))} min="1" max="31" />
            </div>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2"><DollarSign className="w-5 h-5 text-green-600" /><h2 className="font-semibold">Allowances</h2></div>
            <Button size="sm" variant="ghost" onClick={addAllowance}><Plus className="w-4 h-4" /> Add</Button>
          </div>
        </CardHeader>
        <CardContent className="space-y-3">
          {allowances.length === 0 && <p className="text-sm text-gray-400">No allowances configured</p>}
          {allowances.map((a, i) => (
            <div key={i} className="flex items-center gap-2">
              <Input placeholder="Name" value={a.name} onChange={e => { const n = [...allowances]; n[i].name = e.target.value; setAllowances(n) }} className="flex-1" />
              <select value={a.type} onChange={e => { const n = [...allowances]; n[i].type = e.target.value as "fixed" | "percentage"; setAllowances(n) }} className="rounded-lg border px-2 py-2 text-sm w-28">
                <option value="fixed">Fixed</option>
                <option value="percentage">Percentage</option>
              </select>
              <Input type="number" placeholder={a.type === "fixed" ? "Amount" : "%"} value={a.type === "fixed" ? a.amount : a.percentage} onChange={e => { const n = [...allowances]; if (a.type === "fixed") n[i].amount = e.target.value; else n[i].percentage = e.target.value; setAllowances(n) }} className="w-28" />
              <button onClick={() => removeAllowance(i)} className="text-red-400 hover:text-red-600 cursor-pointer"><Trash2 className="w-4 h-4" /></button>
            </div>
          ))}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2"><DollarSign className="w-5 h-5 text-red-600" /><h2 className="font-semibold">Deductions</h2></div>
            <Button size="sm" variant="ghost" onClick={addDeduction}><Plus className="w-4 h-4" /> Add</Button>
          </div>
        </CardHeader>
        <CardContent className="space-y-3">
          {deductions.length === 0 && <p className="text-sm text-gray-400">No deductions configured</p>}
          {deductions.map((d, i) => (
            <div key={i} className="flex items-center gap-2">
              <Input placeholder="Name" value={d.name} onChange={e => { const n = [...deductions]; n[i].name = e.target.value; setDeductions(n) }} className="flex-1" />
              <select value={d.type} onChange={e => { const n = [...deductions]; n[i].type = e.target.value as "fixed" | "percentage"; setDeductions(n) }} className="rounded-lg border px-2 py-2 text-sm w-28">
                <option value="fixed">Fixed</option>
                <option value="percentage">Percentage</option>
              </select>
              <Input type="number" placeholder={d.type === "fixed" ? "Amount" : "%"} value={d.type === "fixed" ? d.amount : d.percentage} onChange={e => { const n = [...deductions]; if (d.type === "fixed") n[i].amount = e.target.value; else n[i].percentage = e.target.value; setDeductions(n) }} className="w-28" />
              <button onClick={() => removeDeduction(i)} className="text-red-400 hover:text-red-600 cursor-pointer"><Trash2 className="w-4 h-4" /></button>
            </div>
          ))}
        </CardContent>
      </Card>

      <div className="bg-blue-50 border border-blue-200 rounded-lg p-4 text-sm text-blue-800">
        <p className="font-medium mb-1">How salary is calculated:</p>
        <ul className="list-disc list-inside space-y-1 text-blue-700">
          <li><strong>Gross</strong> = Base Salary + All Allowances</li>
          <li><strong>Deductions</strong> = Fixed/percentage deductions from policy</li>
          <li><strong>Attendance Deduction</strong> = (Extra leaves beyond free limit + Late days / Lates-per-leave) x (Gross / Working Days)</li>
          <li><strong>Net Salary</strong> = Gross - Policy Deductions - Attendance Deduction</li>
          <li>Annual increment increases base salary before calculation</li>
        </ul>
      </div>

      <div className="flex justify-end">
        <Button onClick={() => updatePolicy.mutate({
          allowed_leaves: Number(form.allowed_leaves),
          lates_per_leave: Number(form.lates_per_leave),
          working_days_per_month: Number(form.working_days_per_month),
          annual_increment_enabled: form.annual_increment_enabled,
          annual_increment_percentage: Number(form.annual_increment_percentage || 0),
          increment_effective_month: Number(form.increment_effective_month),
          increment_effective_day: Number(form.increment_effective_day),
          allowances: allowances.map(a => ({ name: a.name, type: a.type, amount: a.type === "fixed" ? Number(a.amount || 0) : undefined, percentage: a.type === "percentage" ? Number(a.percentage || 0) : undefined })),
          deductions: deductions.map(d => ({ name: d.name, type: d.type, amount: d.type === "fixed" ? Number(d.amount || 0) : undefined, percentage: d.type === "percentage" ? Number(d.percentage || 0) : undefined })),
        })} loading={updatePolicy.isPending}>Save All Settings</Button>
      </div>
    </div>
  )
}

export default function EmployeesPage() {
  return (
    <PermissionGate codename="view_employee">
      <EmployeesPageInner />
    </PermissionGate>
  )
}
