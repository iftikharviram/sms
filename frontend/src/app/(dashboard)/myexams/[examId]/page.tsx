"use client"

import { useQuery } from "@tanstack/react-query"
import Link from "next/link"
import { useParams, useSearchParams } from "next/navigation"
import { examsApi } from "@/lib/api"
import { formatDate } from "@/lib/utils"
import type { MyExamResultItem } from "@/lib/types"
import { Spinner } from "@/components/ui/spinner"
import { ArrowLeft, Printer } from "lucide-react"

export default function MyResultCardPage() {
  const { examId } = useParams<{ examId: string }>()
  const search = useSearchParams()
  const studentId = search.get("student_id") ? Number(search.get("student_id")) : undefined

  const { data, isLoading } = useQuery({
    queryKey: ["my-result", examId, studentId],
    queryFn: () => examsApi.myResult(Number(examId), studentId).then(r => r.data as MyExamResultItem),
  })

  if (isLoading) return <Spinner />

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between print:hidden">
        <Link href="/myexams" className="inline-flex items-center gap-1 text-sm text-gray-500 hover:text-gray-700">
          <ArrowLeft className="w-4 h-4" /> Back to My Results
        </Link>
        <button
          onClick={() => window.print()}
          className="inline-flex items-center rounded-lg bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-700 cursor-pointer"
        >
          <Printer className="w-4 h-4 mr-2" /> Print Card
        </button>
      </div>

      {data && <ResultCard data={data} />}
    </div>
  )
}

function ResultCard({ data }: { data: MyExamResultItem }) {
  const r = data.result
  if (!r) {
    return (
      <div className="rounded-xl border border-gray-200 bg-white p-10 text-center text-gray-500">
        No result available for this exam yet.
      </div>
    )
  }

  const subjectRows = r.subject_results
  const pass = r.pass_status === "pass"

  return (
    <div className="max-w-3xl mx-auto">
      <div className="rounded-xl border-2 border-blue-900 bg-white p-8 shadow-sm print:border-2 print:shadow-none">
        {/* header */}
        <div className="text-center border-b-2 border-blue-900 pb-4 mb-6">
          <h1 className="text-2xl font-bold tracking-wide text-blue-900">EXAMINATION RESULT CARD</h1>
          <p className="text-sm font-semibold mt-1">{data.exam_name}</p>
          <p className="text-xs text-gray-500 capitalize">{data.exam_type} Examination · {formatDate(data.start_date)} to {formatDate(data.end_date)}</p>
        </div>

        {/* student info */}
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4 text-sm mb-6">
          <Info label="Student Name" value={data.student_name} bold />
          <Info label="Roll No." value={data.roll_number == null ? "-" : String(data.roll_number)} />
          <Info label="Admission No." value={data.student_no || "-"} />
          <Info label="Section" value={`${data.class_name ?? ""} ${data.section_name ?? ""}`.trim() || "-"} />
        </div>

        {/* subject table */}
        <div className="overflow-x-auto">

          <table className="w-full text-sm border-collapse mb-6">

                    <thead>

                      <tr className="bg-blue-900 text-white">

                        <th className="text-left px-4 py-2 font-semibold">Subject</th>

                        <th className="text-right px-4 py-2 font-semibold">Max Marks</th>

                        <th className="text-right px-4 py-2 font-semibold">Obtained</th>

                        <th className="text-right px-4 py-2 font-semibold">Grade</th>

                        <th className="text-center px-4 py-2 font-semibold">Passed</th>

                      </tr>

                    </thead>

                    <tbody>

                      {subjectRows.length === 0 && (

                        <tr><td colSpan={5} className="px-4 py-3 text-gray-400 text-center">No subject marks recorded</td></tr>

                      )}

                      {subjectRows.map((s, i) => (

                        <tr key={i} className={i % 2 ? "bg-gray-50" : ""}>

                          <td className="px-4 py-2">{s.subject_name}</td>

                          <td className="px-4 py-2 text-right">{s.total_marks}</td>

                          <td className="px-4 py-2 text-right font-medium">{s.marks_obtained}</td>

                          <td className="px-4 py-2 text-right">{s.grade ?? "-"}</td>

                          <td className="px-4 py-2 text-center">{s.passed ? "✓" : "✗"}</td>

                        </tr>

                      ))}

                    </tbody>

                    <tfoot>

                      <tr className="border-t-2 border-blue-900 font-bold">

                        <td className="px-4 py-2">TOTAL</td>

                        <td className="px-4 py-2 text-right">{r.total_marks}</td>

                        <td className="px-4 py-2 text-right">{r.marks_obtained}</td>

                        <td className="px-4 py-2 text-right">{r.percentage}%</td>

                        <td className="px-4 py-2 text-center">{pass ? "PASS" : "FAIL"}</td>

                      </tr>

                    </tfoot>

                  </table>

        </div>

        {/* summary */}
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4 text-sm mb-6">
          <SummaryBox label="Overall Percentage" value={`${r.percentage}%`} />
          <SummaryBox label="Grade" value={r.grade ?? "-"} />
          <SummaryBox label="Class Position" value={r.position == null ? "-" : `${r.position}${ordinal(r.position)}`} />
          <SummaryBox label="Section Rank" value={r.section_rank == null ? "-" : `${r.section_rank}${ordinal(r.section_rank)}`} />
        </div>

        {r.is_overridden && (
          <div className="text-xs text-orange-700 bg-orange-50 border border-orange-200 rounded px-3 py-2 mb-6">
            Passed on special consideration{r.override_reason ? `: ${r.override_reason}` : ""}
          </div>
        )}

        {/* final verdict */}
        <div className={`rounded-lg px-4 py-3 text-center font-bold text-white mb-6 ${pass ? "bg-green-700" : "bg-red-700"}`}>
          {pass ? "RESULT: PASSED" : "RESULT: FAILED"}
        </div>

        {/* signatures */}
        <div className="grid grid-cols-2 gap-8 text-sm pt-4">
          <div className="text-center">
            <div className="border-t border-gray-400 pt-2">Class Teacher</div>
          </div>
          <div className="text-center">
            <div className="border-t border-gray-400 pt-2">Principal</div>
          </div>
        </div>
      </div>

      <p className="text-center text-xs text-gray-400 mt-4 print:hidden">
        This card is generated from the official exam record — {data.exam_name}
      </p>
    </div>
  )
}

function Info({ label, value, bold }: { label: string; value: string; bold?: boolean }) {
  return (
    <div>
      <div className="text-xs text-gray-500 uppercase tracking-wide">{label}</div>
      <div className={`${bold ? "font-bold text-gray-900" : "text-gray-800"}`}>{value}</div>
    </div>
  )
}

function SummaryBox({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-lg bg-gray-50 border border-gray-200 px-3 py-2 text-center">
      <div className="text-xs text-gray-500">{label}</div>
      <div className="font-bold text-gray-900">{value}</div>
    </div>
  )
}

function ordinal(n: number) {
  const s = ["th", "st", "nd", "rd"]
  const v = n % 100
  return s[(v - 20) % 10] || s[v] || s[0]
}
