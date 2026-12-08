"use client"

import { useQuery } from "@tanstack/react-query"
import Link from "next/link"
import { examsApi } from "@/lib/api"
import { formatDate } from "@/lib/utils"
import type { MyExamResultItem } from "@/lib/types"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { CalendarDays, FileSpreadsheet, Printer } from "lucide-react"

export default function MyExamsPage() {
  const { data, isLoading, isError, error } = useQuery({
    queryKey: ["my-exam-results"],
    queryFn: () => examsApi.myResults().then(r => r.data as MyExamResultItem[]),
  })

  if (isLoading) return <Spinner />

  const items = data ?? []

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold">My Results</h1>
        <Badge variant="info">{items.length} published result{items.length === 1 ? "" : "s"}</Badge>
      </div>

      {isError && (
        <Card><CardContent className="py-8 text-center text-red-600">
          Could not load results. {String((error as Error)?.message ?? "")}
        </CardContent></Card>
      )}

      {!isError && items.length === 0 && (
        <Card><CardContent className="py-10 text-center text-gray-500">
          <FileSpreadsheet className="w-10 h-10 mx-auto mb-3 text-gray-300" />
          No published results yet. Check back once your exams are finalized.
        </CardContent></Card>
      )}

      <div className="grid md:grid-cols-2 xl:grid-cols-3 gap-4">
        {items.map(item => (
          <Card key={`${item.exam_id}-${item.student_id}`} className="flex flex-col">
            <CardHeader>
              <div className="flex items-start justify-between gap-2">
                <div>
                  <h3 className="font-semibold">{item.exam_name}</h3>
                  <p className="text-xs text-gray-500 capitalize">{item.exam_type} · {item.section_name}</p>
                </div>
                {item.result ? (
                  <Badge variant={item.result.pass_status === "pass" ? "success" : "danger"}>
                    {item.result.pass_status.toUpperCase()}
                  </Badge>
                ) : (
                  <Badge variant="warning">Pending</Badge>
                )}
              </div>
            </CardHeader>
            <CardContent className="flex-1 flex flex-col gap-3">
              <div className="space-y-1 text-sm">
                <div className="flex justify-between">
                  <span className="text-gray-500">Student</span>
                  <span className="font-medium">{item.student_name}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-gray-500">Class</span>
                  <span>{item.class_name} · {item.section_name}</span>
                </div>
                {item.result && (
                  <div className="flex justify-between">
                    <span className="text-gray-500">Marks</span>
                    <span>{item.result.marks_obtained}/{item.result.total_marks} ({item.result.percentage}%)</span>
                  </div>
                )}
                {item.result && (
                  <div className="flex justify-between">
                    <span className="text-gray-500">Rank</span>
                    <span>{item.result.position ?? "-"} of class · {item.result.section_rank ?? "-"} in section</span>
                  </div>
                )}
                <div className="flex justify-between text-xs text-gray-400">
                  <span className="inline-flex items-center gap-1"><CalendarDays className="w-3 h-3" /> {formatDate(item.start_date)}</span>
                  <span>to {formatDate(item.end_date)}</span>
                </div>
              </div>
              <div className="mt-auto pt-3">
                {item.result ? (
                  <Link href={`/myexams/${item.exam_id}?student_id=${item.student_id}`} className="inline-flex">
                    <span className="inline-flex items-center rounded-lg px-3 py-1.5 text-sm font-medium bg-blue-600 text-white hover:bg-blue-700">
                      <Printer className="w-4 h-4 mr-2" /> Result Card
                    </span>
                  </Link>
                ) : (
                  <span className="inline-flex items-center rounded-lg px-3 py-1.5 text-sm font-medium bg-gray-100 text-gray-500">
                    Awaiting result
                  </span>
                )}
              </div>
            </CardContent>
          </Card>
        ))}
      </div>
    </div>
  )
}