"use client"

import { useState } from "react"
import { useQuery } from "@tanstack/react-query"
import { CalendarDays, Download, Ticket } from "lucide-react"
import { examRollsApi, examSchedulesApi } from "@/lib/api"
import { apiErrorMessage, downloadBlob, formatDate } from "@/lib/utils"
import type { ExamSchedule } from "@/lib/types"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import Button from "@/components/ui/button"
import { Spinner } from "@/components/ui/spinner"
import { toast } from "sonner"

interface PublishedExam {
  exam_id: number
  exam_name: string
  start_date: string | null
  end_date: string | null
  class_name: string | null
  entries: ExamSchedule[]
}

const clock = (value: string | null) => {
  if (!value) return "-"
  const [h, m] = value.split(":")
  const hour = Number(h)
  if (Number.isNaN(hour)) return value
  return `${String(hour % 12 || 12).padStart(2, "0")}:${m} ${hour < 12 ? "AM" : "PM"}`
}

/**
 * The student's (and parent's) side of the examination desk: every published
 * date sheet for their class, and the roll number slip they carry into the
 * hall. Draft dates never appear here - only papers the controller has
 * signed off - and the slip is their own, issued for that exam alone.
 */
export default function MyDateSheetPage() {
  const [busy, setBusy] = useState<number | null>(null)

  const { data, isLoading, isError } = useQuery({
    queryKey: ["my-date-sheet"],
    queryFn: () => examSchedulesApi.student().then((r) => r.data as { published: PublishedExam[] }),
  })

  const downloadSlip = async (examId: number) => {
    setBusy(examId)
    try {
      const res = await examRollsApi.mySlipPdf(examId)
      downloadBlob(res.data, `roll-slip-${examId}.pdf`)
    } catch (err) {
      // A missing roll number is the normal case before the controller has
      // issued them, so surface the server's own words rather than a code.
      let message = apiErrorMessage(err, "Could not download the slip")
      try {
        const body = (err as { response?: { data?: Blob } })?.response?.data
        if (body && typeof body.text === "function") {
          const parsed = JSON.parse(await body.text())
          if (typeof parsed?.detail === "string") message = parsed.detail
        }
      } catch {
        // not JSON - keep the generic message
      }
      toast.error(message)
    } finally {
      setBusy(null)
    }
  }

  if (isLoading) return <Spinner />

  const exams = data?.published ?? []

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold">Date Sheet &amp; Roll Slip</h1>
          <p className="text-sm text-gray-500 mt-1">
            Published papers only - download your slip before the examination begins
          </p>
        </div>
        <Badge variant="info">
          {exams.length} published exam{exams.length === 1 ? "" : "s"}
        </Badge>
      </div>

      {isError && (
        <Card>
          <CardContent className="py-8 text-center text-red-600">Could not load your date sheet.</CardContent>
        </Card>
      )}

      {!isError && exams.length === 0 && (
        <Card>
          <CardContent className="py-12 text-center text-gray-500">
            <CalendarDays className="w-10 h-10 mx-auto mb-3 text-gray-300" />
            No date sheet has been published for your class yet.
          </CardContent>
        </Card>
      )}

      {exams.map((exam) => (
        <Card key={exam.exam_id}>
          <CardHeader>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="font-semibold">{exam.exam_name}</h2>
                <p className="text-xs text-gray-500">
                  {exam.class_name ? `${exam.class_name} · ` : ""}
                  {exam.start_date ? formatDate(exam.start_date) : ""}
                  {exam.end_date ? ` to ${formatDate(exam.end_date)}` : ""}
                </p>
              </div>
              <Button
                variant="outline"
                size="sm"
                onClick={() => downloadSlip(exam.exam_id)}
                loading={busy === exam.exam_id}
              >
                <Ticket className="w-4 h-4 mr-2" /> Roll slip (PDF)
              </Button>
            </div>
          </CardHeader>
          <CardContent className="p-0">
            <div className="overflow-x-auto">
              <table className="w-full min-w-[520px] text-sm">
                <thead className="bg-gray-50 border-b text-xs text-gray-500 uppercase">
                  <tr>
                    <th className="text-left px-5 py-3">Date</th>
                    <th className="text-left px-3 py-3">Day</th>
                    <th className="text-left px-3 py-3">Subject</th>
                    <th className="text-left px-3 py-3">Time</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-100">
                  {exam.entries.map((entry) => {
                    const day = new Date(`${entry.exam_date.slice(0, 10)}T00:00:00`)
                    return (
                      <tr key={entry.id} className="hover:bg-gray-50">
                        <td className="px-5 py-2.5 whitespace-nowrap">{formatDate(entry.exam_date)}</td>
                        <td className="px-3 py-2.5 text-gray-600">
                          {day.toLocaleDateString("en-GB", { weekday: "long" })}
                        </td>
                        <td className="px-3 py-2.5 font-medium">{entry.subject_name || "-"}</td>
                        <td className="px-3 py-2.5 text-gray-600 whitespace-nowrap">
                          {clock(entry.start_time)}
                          {entry.end_time ? ` - ${clock(entry.end_time)}` : ""}
                        </td>
                      </tr>
                    )
                  })}
                  {!exam.entries.length && (
                    <tr>
                      <td colSpan={4} className="px-6 py-8 text-center text-sm text-gray-400">
                        No papers listed yet
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </CardContent>
        </Card>
      ))}

      <p className="flex items-center gap-2 text-xs text-gray-400">
        <Download className="w-3.5 h-3.5" />
        Your slip shows your roll number, the full subject-wise schedule and the hall instructions.
      </p>
    </div>
  )
}
