"use client"

import { useState } from "react"
import { useQuery } from "@tanstack/react-query"
import { FileDown, FileSpreadsheet, GraduationCap, Printer, Search } from "lucide-react"
import { examsApi, examinerApi } from "@/lib/api"
import { apiErrorMessage, downloadBlob, formatDate } from "@/lib/utils"
import type { Exam, ReportCard } from "@/lib/types"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Select from "@/components/ui/select"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { PermissionGate } from "@/components/permission-gate"
import { SearchableSelect } from "@/components/ui/searchable-select"
import { toast } from "sonner"

/**
 * Report cards: pick an exam and a student, read the card on screen (per
 * subject marks, grade, position, pass status, who approved it) and take it
 * away as Excel or PDF. Both downloads go through the authenticated client,
 * so a card can never be fetched without this school's login.
 */
function ReportCardsPageInner() {
  const [examId, setExamId] = useState("")
  const [studentId, setStudentId] = useState("")
  const [search, setSearch] = useState("")

  const { data: exams, isLoading: loadingExams } = useQuery({
    queryKey: ["exams"],
    queryFn: () => examsApi.list({ limit: 200 }).then((r) => r.data as Exam[]),
  })

  const { data: results, isLoading: loadingResults } = useQuery({
    queryKey: ["exam-results", examId],
    queryFn: () => examsApi.results(Number(examId)).then((r) => r.data),
    enabled: !!examId,
  })

  const { data: card, isLoading: loadingCard, isError } = useQuery({
    queryKey: ["report-card", examId, studentId],
    queryFn: () => examinerApi.reportCard(Number(examId), Number(studentId)).then((r) => r.data as ReportCard),
    enabled: !!examId && !!studentId,
  })

  const download = (format: "excel" | "pdf") => {
    examinerApi
      .reportCardFile(Number(examId), Number(studentId), format)
      .then((res) => downloadBlob(res.data, `report-card-${studentId}-${examId}.${format === "excel" ? "xlsx" : "pdf"}`))
      .catch((err) => toast.error(apiErrorMessage(err, "Download failed")))
  }

  if (loadingExams) return <Spinner />

  const compiled = (exams ?? []).filter((e) => e.is_published || e.subjects?.length)
  const roster = (results?.results ?? []) as {
    student_id: number
    student_name: string
    section_name?: string | null
    grade?: string | null
    pass_status?: string
  }[]
  const term = search.trim().toLowerCase()
  const visibleRoster = roster.filter(
    (row) => !term || row.student_name.toLowerCase().includes(term) || String(row.student_id).includes(term)
  )

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">Report Cards</h1>
          <p className="text-sm text-gray-500 mt-1">
            One student&apos;s result for one exam - on screen, as Excel or as PDF
          </p>
        </div>
        {card && (
          <div className="flex flex-wrap gap-2">
            <Button variant="outline" onClick={() => download("excel")}>
              <FileSpreadsheet className="w-4 h-4 mr-2" /> Excel
            </Button>
            <Button onClick={() => download("pdf")}>
              <FileDown className="w-4 h-4 mr-2" /> PDF
            </Button>
          </div>
        )}
      </div>

      <Card>
        <CardContent className="flex flex-wrap items-end gap-4 py-4">
          <Select
            label="Exam"
            options={compiled.map((e) => ({
              value: e.id,
              label: `${e.name} - ${e.class_name || "Class?"}${e.is_published ? " (published)" : ""}`,
            }))}
            placeholder="Choose an exam"
            value={examId}
            onChange={(e) => {
              setExamId(e.target.value)
              setStudentId("")
            }}
            className="w-full sm:w-80"
          />
          <SearchableSelect
            label="Student"
            options={visibleRoster.map((row) => ({
              value: row.student_id,
              label: `${row.student_name} (${row.section_name || "-"})`,
            }))}
            placeholder={examId ? "Search by name..." : "Pick an exam first"}
            emptyText="No student in this roster matches"
            value={studentId}
            onChange={setStudentId}
            disabled={!examId}
            className="w-full sm:w-72"
          />
          {examId && roster.length > 6 && (
            <div className="relative flex-1 min-w-[180px]">
              <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
              <input
                className="pl-10 pr-4 py-2 w-full border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                placeholder="Search students..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                aria-label="Search students"
              />
            </div>
          )}
        </CardContent>
      </Card>

      {examId && loadingResults && <Spinner />}

      {examId && !loadingResults && !roster.length && (
        <Card>
          <CardContent className="py-12 text-center text-sm text-gray-400">
            No results for this exam yet - compile them on the Result Compilation screen
          </CardContent>
        </Card>
      )}

      {studentId && loadingCard && <Spinner />}

      {studentId && isError && !loadingCard && (
        <Card>
          <CardContent className="py-10 text-center text-sm text-gray-500">
            That report card could not be built - the results may not be calculated yet.
          </CardContent>
        </Card>
      )}

      {card && !loadingCard && (
        <>
          <Card>
            <CardHeader>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <GraduationCap className="w-5 h-5 text-blue-600" />
                  <h2 className="font-semibold">{card.school.name}</h2>
                  {card.school.code && <Badge variant="neutral">{card.school.code}</Badge>}
                </div>
                <Badge variant={card.exam.is_published ? "success" : "warning"}>
                  {card.exam.is_published ? "published" : "not published yet"}
                </Badge>
              </div>
              <p className="text-xs text-gray-500 mt-1">
                {card.exam.name} · {formatDate(card.exam.start_date)} - {formatDate(card.exam.end_date)}
                {card.exam.approved_by ? ` · approved by ${card.exam.approved_by}` : " · awaiting approval"}
              </p>
            </CardHeader>
            <CardContent>
              <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-4 text-sm">
                <div>
                  <p className="text-xs text-gray-500">Student</p>
                  <p className="font-medium">{card.student.name}</p>
                  <p className="text-xs text-gray-500">
                    {card.student.admission_number || card.student.student_no}
                    {card.student.roll_number != null ? ` · roll ${card.student.roll_number}` : ""}
                  </p>
                </div>
                <div>
                  <p className="text-xs text-gray-500">Class</p>
                  <p className="font-medium">
                    {card.student.class_name || "-"}
                    {card.student.section_name ? ` - ${card.student.section_name}` : ""}
                  </p>
                </div>
                <div>
                  <p className="text-xs text-gray-500">Total</p>
                  <p className="font-medium">
                    {card.summary.marks_obtained} / {card.summary.total_marks} ({card.summary.percentage}%)
                  </p>
                </div>
                <div>
                  <p className="text-xs text-gray-500">Grade / Position</p>
                  <p className="font-medium">
                    {card.summary.grade || "-"}
                    {card.summary.position ? ` · #${card.summary.position}` : ""}
                    {card.summary.section_rank ? ` · section #${card.summary.section_rank}` : ""}
                  </p>
                </div>
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <Printer className="w-5 h-5 text-teal-600" />
                  <h2 className="font-semibold">Subjects</h2>
                </div>
                <Badge variant={card.summary.pass_status === "pass" ? "success" : "danger"}>
                  {card.summary.pass_status.toUpperCase()}
                </Badge>
              </div>
            </CardHeader>
            <CardContent className="p-0">
              <div className="overflow-x-auto">
                <table className="w-full min-w-[600px] text-sm">
                  <thead className="bg-gray-50 border-b text-xs text-gray-500 uppercase">
                    <tr>
                      <th className="text-left px-5 py-3">Subject</th>
                      <th className="text-right px-3 py-3">Total</th>
                      <th className="text-right px-3 py-3">Obtained</th>
                      <th className="text-left px-3 py-3">Grade</th>
                      <th className="text-left px-5 py-3">Result</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-gray-100">
                    {card.subjects.map((row) => (
                      <tr key={row.subject} className="hover:bg-gray-50">
                        <td className="px-5 py-2.5 font-medium">{row.subject}</td>
                        <td className="px-3 py-2.5 text-right">{row.total}</td>
                        <td className="px-3 py-2.5 text-right">{row.obtained}</td>
                        <td className="px-3 py-2.5">{row.grade}</td>
                        <td className="px-5 py-2.5">
                          <Badge variant={row.result === "Pass" ? "success" : "danger"}>{row.result}</Badge>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </CardContent>
          </Card>

          {card.summary.is_overridden && (
            <p className="text-xs text-purple-700">
              This result was overridden by the school admin
              {card.summary.override_remarks ? `: ${card.summary.override_remarks}` : "."}
            </p>
          )}
        </>
      )}
    </div>
  )
}

export default function ReportCardsPage() {
  return (
    <PermissionGate codename="view_reportcard">
      <ReportCardsPageInner />
    </PermissionGate>
  )
}
