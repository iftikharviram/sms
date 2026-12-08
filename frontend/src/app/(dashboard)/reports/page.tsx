"use client"

import { useQuery } from "@tanstack/react-query"
import { useState } from "react"
import { reportsApi, classesApi, examsApi } from "@/lib/api"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import Select from "@/components/ui/select"
import { Spinner } from "@/components/ui/spinner"
import { Badge } from "@/components/ui/badge"
import { formatCurrency } from "@/lib/utils"
import type {
  AttendanceReport, FeeReport, StudentReport, TeacherReport, ExamReport,
  SchoolClass, Exam,
} from "@/lib/types"
import {
  ClipboardCheck, Banknote, Users, GraduationCap, FileSpreadsheet,
} from "lucide-react"

export default function ReportsPage() {
  const [activeReport, setActiveReport] = useState<string>("attendance")

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold">Reports</h1>
        <p className="text-gray-500 mt-1">View and analyze school data</p>
      </div>

      <div className="flex flex-wrap gap-2">
        {[
          { id: "attendance", label: "Attendance", icon: ClipboardCheck },
          { id: "fee", label: "Fee Report", icon: Banknote },
          { id: "students", label: "Student Report", icon: Users },
          { id: "teachers", label: "Teacher Report", icon: GraduationCap },
          { id: "exams", label: "Exam Report", icon: FileSpreadsheet },
        ].map((r) => (
          <Button
            key={r.id}
            variant={activeReport === r.id ? "primary" : "outline"}
            size="sm"
            onClick={() => setActiveReport(r.id)}
          >
            <r.icon className="w-4 h-4 mr-2" />
            {r.label}
          </Button>
        ))}
      </div>

      {activeReport === "attendance" && <AttendanceReport />}
      {activeReport === "fee" && <FeeReport />}
      {activeReport === "students" && <StudentReport />}
      {activeReport === "teachers" && <TeacherReport />}
      {activeReport === "exams" && <ExamReportSelector />}
    </div>
  )
}

function AttendanceReport() {
  const [classId, setClassId] = useState("")
  const [fromDate, setFromDate] = useState("")
  const [toDate, setToDate] = useState("")
  const [fetched, setFetched] = useState(false)

  const { data: classes } = useQuery({ queryKey: ["classes"], queryFn: () => classesApi.list().then(r => r.data as SchoolClass[]) })

  const { data: report, isLoading } = useQuery({
    queryKey: ["report-attendance", classId, fromDate, toDate],
    queryFn: () => reportsApi.attendance({ class_id: classId ? Number(classId) : undefined, from_date: fromDate || undefined, to_date: toDate || undefined }).then(r => r.data as AttendanceReport),
    enabled: fetched,
  })

  return (
    <div className="space-y-4">
      <Card>
        <CardContent className="flex flex-wrap items-end gap-4 py-4">
          <Select label="Class" options={[{ value: "", label: "All Classes" }, ...(classes?.map(c => ({ value: c.id, label: c.name })) || [])]} value={classId} onChange={e => setClassId(e.target.value)} className="w-full sm:w-48" />
          <Input label="From" type="date" value={fromDate} onChange={e => setFromDate(e.target.value)} className="w-full sm:w-44" />
          <Input label="To" type="date" value={toDate} onChange={e => setToDate(e.target.value)} className="w-full sm:w-44" />
          <Button onClick={() => setFetched(true)} loading={isLoading}>Generate</Button>
        </CardContent>
      </Card>

      {report && (
        <>
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
            <Card><CardContent className="py-4 text-center"><p className="text-sm text-gray-500">Present</p><p className="text-xl font-bold text-green-600">{report.summary.present}</p></CardContent></Card>
            <Card><CardContent className="py-4 text-center"><p className="text-sm text-gray-500">Absent</p><p className="text-xl font-bold text-red-600">{report.summary.absent}</p></CardContent></Card>
            <Card><CardContent className="py-4 text-center"><p className="text-sm text-gray-500">Late</p><p className="text-xl font-bold text-yellow-600">{report.summary.late}</p></CardContent></Card>
            <Card><CardContent className="py-4 text-center"><p className="text-sm text-gray-500">Total</p><p className="text-xl font-bold">{report.summary.total}</p></CardContent></Card>
          </div>

          <Card>
            <CardHeader><h2 className="font-semibold">Student Breakdown</h2></CardHeader>
            <CardContent className="p-0 overflow-x-auto">
              <table className="w-full">
                <thead className="bg-gray-50 border-b">
                  <tr>
                    <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Student</th>
                    <th className="text-center px-6 py-3 text-xs font-medium text-gray-500 uppercase">Present</th>
                    <th className="text-center px-6 py-3 text-xs font-medium text-gray-500 uppercase">Absent</th>
                    <th className="text-center px-6 py-3 text-xs font-medium text-gray-500 uppercase">Days</th>
                    <th className="text-center px-6 py-3 text-xs font-medium text-gray-500 uppercase">%</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {report.student_breakdown?.map(s => (
                    <tr key={s.student_id} className="hover:bg-gray-50">
                      <td className="px-6 py-3 text-sm">{s.student_name}</td>
                      <td className="px-6 py-3 text-sm text-center">{s.present}</td>
                      <td className="px-6 py-3 text-sm text-center">{s.absent}</td>
                      <td className="px-6 py-3 text-sm text-center">{s.total_days}</td>
                      <td className="px-6 py-3 text-sm text-center font-medium">
                        <Badge variant={s.percentage >= 75 ? "success" : s.percentage >= 50 ? "warning" : "danger"}>
                          {s.percentage}%
                        </Badge>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </CardContent>
          </Card>
        </>
      )}
    </div>
  )
}

function FeeReport() {
  const [fromDate, setFromDate] = useState("")
  const [toDate, setToDate] = useState("")
  const [groupBy, setGroupBy] = useState("month")
  const [fetched, setFetched] = useState(false)

  const { data: report, isLoading } = useQuery({
    queryKey: ["report-fee", fromDate, toDate, groupBy],
    queryFn: () => reportsApi.fee({ from_date: fromDate || undefined, to_date: toDate || undefined, group_by: groupBy }).then(r => r.data as FeeReport),
    enabled: fetched,
  })

  return (
    <div className="space-y-4">
      <Card>
        <CardContent className="flex flex-wrap items-end gap-4 py-4">
          <Input label="From" type="date" value={fromDate} onChange={e => setFromDate(e.target.value)} className="w-full sm:w-44" />
          <Input label="To" type="date" value={toDate} onChange={e => setToDate(e.target.value)} className="w-full sm:w-44" />
          <Select label="Group By" options={[{ value: "month", label: "Month" }, { value: "status", label: "Status" }, { value: "fee_type", label: "Fee Type" }]} value={groupBy} onChange={e => setGroupBy(e.target.value)} className="w-full sm:w-48" />
          <Button onClick={() => setFetched(true)} loading={isLoading}>Generate</Button>
        </CardContent>
      </Card>

      {report && (
        <>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
            <Card><CardContent className="py-4 text-center"><p className="text-sm text-gray-500">Total</p><p className="text-xl font-bold">{formatCurrency(report.summary.total_amount)}</p></CardContent></Card>
            <Card><CardContent className="py-4 text-center"><p className="text-sm text-gray-500">Collected</p><p className="text-xl font-bold text-green-600">{formatCurrency(report.summary.collected)}</p></CardContent></Card>
            <Card><CardContent className="py-4 text-center"><p className="text-sm text-gray-500">Outstanding</p><p className="text-xl font-bold text-red-600">{formatCurrency(report.summary.outstanding)}</p></CardContent></Card>
          </div>

          <Card>
            <CardHeader><h2 className="font-semibold">Breakdown</h2></CardHeader>
            <CardContent className="p-0 overflow-x-auto">
              <table className="w-full">
                <thead className="bg-gray-50 border-b">
                  <tr>
                    <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Label</th>
                    <th className="text-center px-6 py-3 text-xs font-medium text-gray-500 uppercase">Invoices</th>
                    <th className="text-center px-6 py-3 text-xs font-medium text-gray-500 uppercase">Amount</th>
                    <th className="text-center px-6 py-3 text-xs font-medium text-gray-500 uppercase">Collected</th>
                    <th className="text-center px-6 py-3 text-xs font-medium text-gray-500 uppercase">Outstanding</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {report.breakdown?.map((b, i) => (
                    <tr key={i} className="hover:bg-gray-50">
                      <td className="px-6 py-3 text-sm font-medium">{b.label}</td>
                      <td className="px-6 py-3 text-sm text-center">{b.total_invoices}</td>
                      <td className="px-6 py-3 text-sm text-center">{formatCurrency(b.total_amount)}</td>
                      <td className="px-6 py-3 text-sm text-center text-green-600">{formatCurrency(b.collected)}</td>
                      <td className="px-6 py-3 text-sm text-center text-red-600">{formatCurrency(b.outstanding)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </CardContent>
          </Card>
        </>
      )}
    </div>
  )
}

function StudentReport() {
  const { data: report, isLoading } = useQuery({
    queryKey: ["report-students"],
    queryFn: () => reportsApi.students().then(r => r.data as StudentReport),
  })

  if (isLoading) return <Spinner />
  if (!report) return null

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
        <Card><CardContent className="py-4 text-center"><p className="text-sm text-gray-500">Active</p><p className="text-xl font-bold text-green-600">{report.total_active}</p></CardContent></Card>
        <Card><CardContent className="py-4 text-center"><p className="text-sm text-gray-500">Inactive</p><p className="text-xl font-bold text-red-600">{report.total_inactive}</p></CardContent></Card>
        <Card><CardContent className="py-4 text-center"><p className="text-sm text-gray-500">New (This Month)</p><p className="text-xl font-bold text-blue-600">{report.new_admissions}</p></CardContent></Card>
      </div>

      <div className="grid lg:grid-cols-2 gap-6">
        <Card>
          <CardHeader><h2 className="font-semibold">By Class</h2></CardHeader>
          <CardContent className="p-0 overflow-x-auto">
            <table className="w-full">
              <thead className="bg-gray-50 border-b">
                <tr><th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Class</th><th className="text-center px-6 py-3 text-xs font-medium text-gray-500 uppercase">Count</th></tr>
              </thead>
              <tbody className="divide-y">
                {report.by_class?.map((c, i) => (
                  <tr key={i} className="hover:bg-gray-50">
                    <td className="px-6 py-3 text-sm">{c.class}</td>
                    <td className="px-6 py-3 text-sm text-center font-medium">{c.count}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </CardContent>
        </Card>
        <Card>
          <CardHeader><h2 className="font-semibold">By Gender</h2></CardHeader>
          <CardContent className="p-0 overflow-x-auto">
            <table className="w-full">
              <thead className="bg-gray-50 border-b">
                <tr><th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Gender</th><th className="text-center px-6 py-3 text-xs font-medium text-gray-500 uppercase">Count</th></tr>
              </thead>
              <tbody className="divide-y">
                {report.by_gender?.map((g, i) => (
                  <tr key={i} className="hover:bg-gray-50">
                    <td className="px-6 py-3 text-sm capitalize">{g.gender}</td>
                    <td className="px-6 py-3 text-sm text-center font-medium">{g.count}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </CardContent>
        </Card>
      </div>
    </div>
  )
}

function TeacherReport() {
  const { data: report, isLoading } = useQuery({
    queryKey: ["report-teachers"],
    queryFn: () => reportsApi.teachers().then(r => r.data as TeacherReport),
  })

  if (isLoading) return <Spinner />
  if (!report) return null

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
        <Card><CardContent className="py-4 text-center"><p className="text-sm text-gray-500">Active</p><p className="text-xl font-bold text-green-600">{report.total_active}</p></CardContent></Card>
        <Card><CardContent className="py-4 text-center"><p className="text-sm text-gray-500">Inactive</p><p className="text-xl font-bold text-red-600">{report.total_inactive}</p></CardContent></Card>
      </div>

      <div className="grid lg:grid-cols-2 gap-6">
        <Card>
          <CardHeader><h2 className="font-semibold">By Status</h2></CardHeader>
          <CardContent className="p-0 overflow-x-auto">
            <table className="w-full">
              <thead className="bg-gray-50 border-b">
                <tr><th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Status</th><th className="text-center px-6 py-3 text-xs font-medium text-gray-500 uppercase">Count</th></tr>
              </thead>
              <tbody className="divide-y">
                {report.by_status?.map((s, i) => (
                  <tr key={i} className="hover:bg-gray-50">
                    <td className="px-6 py-3 text-sm capitalize">{s.status}</td>
                    <td className="px-6 py-3 text-sm text-center font-medium">{s.count}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </CardContent>
        </Card>
        <Card>
          <CardHeader><h2 className="font-semibold">Subject Distribution</h2></CardHeader>
          <CardContent className="p-0 overflow-x-auto">
            <table className="w-full">
              <thead className="bg-gray-50 border-b">
                <tr><th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Subject</th><th className="text-center px-6 py-3 text-xs font-medium text-gray-500 uppercase">Teachers</th></tr>
              </thead>
              <tbody className="divide-y">
                {report.subject_distribution?.filter(sd => sd.teacher_count > 0).map((sd, i) => (
                  <tr key={i} className="hover:bg-gray-50">
                    <td className="px-6 py-3 text-sm">{sd.subject}</td>
                    <td className="px-6 py-3 text-sm text-center font-medium">{sd.teacher_count}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </CardContent>
        </Card>
      </div>
    </div>
  )
}

function ExamReportSelector() {
  const [examId, setExamId] = useState("")
  const [fetched, setFetched] = useState(false)

  const { data: exams } = useQuery({ queryKey: ["exams-list"], queryFn: () => examsApi.list({ limit: 200 }).then(r => r.data as Exam[]) })

  const { data: report, isLoading } = useQuery({
    queryKey: ["report-exam", examId],
    queryFn: () => reportsApi.exam(Number(examId)).then(r => r.data as ExamReport),
    enabled: fetched && !!examId,
  })

  return (
    <div className="space-y-4">
      <Card>
        <CardContent className="flex flex-wrap items-end gap-4 py-4">
          <Select label="Select Exam" options={exams?.map(e => ({ value: e.id, label: `${e.name} - ${e.class_name || ""}` })) || []} placeholder="Choose exam" value={examId} onChange={e => setExamId(e.target.value)} className="w-full sm:w-72" />
          <Button onClick={() => setFetched(true)} disabled={!examId} loading={isLoading}>Generate</Button>
        </CardContent>
      </Card>

      {report && (
        <>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <Card><CardContent className="py-4"><p className="text-sm text-gray-500">Exam</p><p className="font-semibold">{report.exam_name}</p></CardContent></Card>
            <Card><CardContent className="py-4"><p className="text-sm text-gray-500">Class</p><p className="font-semibold">{report.class_name}</p></CardContent></Card>
          </div>

          <Card>
            <CardHeader><h2 className="font-semibold">Subject Breakdown</h2></CardHeader>
            <CardContent className="p-0 overflow-x-auto">
              <table className="w-full">
                <thead className="bg-gray-50 border-b">
                  <tr>
                    <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Subject</th>
                    <th className="text-center px-6 py-3 text-xs font-medium text-gray-500 uppercase">Students</th>
                    <th className="text-center px-6 py-3 text-xs font-medium text-gray-500 uppercase">Avg</th>
                    <th className="text-center px-6 py-3 text-xs font-medium text-gray-500 uppercase">Pass</th>
                    <th className="text-center px-6 py-3 text-xs font-medium text-gray-500 uppercase">Fail</th>
                    <th className="text-center px-6 py-3 text-xs font-medium text-gray-500 uppercase">Pass %</th>
                    <th className="text-center px-6 py-3 text-xs font-medium text-gray-500 uppercase">Highest</th>
                    <th className="text-center px-6 py-3 text-xs font-medium text-gray-500 uppercase">Lowest</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {report.subject_breakdown?.map((sb, i) => (
                    <tr key={i} className="hover:bg-gray-50">
                      <td className="px-6 py-3 text-sm font-medium">{sb.subject_name}</td>
                      <td className="px-6 py-3 text-sm text-center">{sb.total_students}</td>
                      <td className="px-6 py-3 text-sm text-center">{sb.average_marks}</td>
                      <td className="px-6 py-3 text-sm text-center text-green-600">{sb.pass_count}</td>
                      <td className="px-6 py-3 text-sm text-center text-red-600">{sb.fail_count}</td>
                      <td className="px-6 py-3 text-sm text-center">{sb.pass_percentage}%</td>
                      <td className="px-6 py-3 text-sm text-center font-medium">{sb.highest_marks}</td>
                      <td className="px-6 py-3 text-sm text-center">{sb.lowest_marks}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </CardContent>
          </Card>
        </>
      )}
    </div>
  )
}
