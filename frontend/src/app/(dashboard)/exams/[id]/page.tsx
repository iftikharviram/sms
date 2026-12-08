"use client"

import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { useParams } from "next/navigation"
import { examsApi, studentsApi } from "@/lib/api"
import { usePermission } from "@/lib/auth"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { formatDate, apiErrorMessage } from "@/lib/utils"
import type { Exam, ExamResult, Student } from "@/lib/types"
import { ArrowLeft, Lock, Save, Award } from "lucide-react"
import Link from "next/link"
import { toast } from "sonner"

export default function ExamDetailPage() {
  const { id } = useParams<{ id: string }>()
  const queryClient = useQueryClient()
  const { can } = usePermission()
  // Direct marks entry is a write: without `create_examresult` (the
  // Examination Controller, students, families) the roster below is read-only
  // and the award-sheet workflow is the way marks get in.
  const canEnterMarks = can("create_examresult")
  const [activeSubject, setActiveSubject] = useState<number | null>(null)
  const [marks, setMarks] = useState<Record<string, Record<number, string>>>({})

  const { data: exam, isLoading } = useQuery({
    queryKey: ["exam", id],
    queryFn: () => examsApi.get(Number(id)).then(r => r.data as Exam),
  })

  const { data: students } = useQuery({
    queryKey: ["students-exam", exam?.class_id],
    queryFn: () => studentsApi.list({ class_id: exam?.class_id, limit: 500 }).then(r => r.data as Student[]),
    enabled: !!exam?.class_id,
  })

  const { data: existingMarks } = useQuery({
    queryKey: ["exam-marks", id, activeSubject],
    queryFn: () => examsApi.getMarks(Number(id), activeSubject!).then(r => r.data as ExamResult[]),
    enabled: !!activeSubject,
  })

  const marksMutation = useMutation({
    mutationFn: ({ examSubjectId, data }: { examSubjectId: number; data: unknown }) => examsApi.enterMarks(Number(id), examSubjectId, data),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ["exam-marks"] }); toast.success("Marks saved") },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed")),
  })

  if (isLoading) return <Spinner />
  if (!exam) return <p className="text-gray-500">Exam not found</p>

  const handleSubjectClick = (subjectId: number) => {
    setActiveSubject(subjectId)
    const existingMarksData = existingMarks || []
    const marksRec: Record<number, string> = {}
    existingMarksData.forEach(m => { marksRec[m.student_id] = m.marks_obtained.toString() })
    if (students) {
      students.forEach(s => {
        if (!marksRec[s.id]) marksRec[s.id] = ""
      })
    }
    setMarks(prev => ({ ...prev, [subjectId]: marksRec }))
  }

  const handleSaveMarks = () => {
    if (!activeSubject) return
    const data = Object.entries(marks[activeSubject] || {}).map(([studentId, marksObtained]) => ({
      student_id: Number(studentId),
      marks_obtained: Number(marksObtained) || 0,
    }))
    marksMutation.mutate({ examSubjectId: activeSubject, data })
  }

  return (
    <div className="space-y-6">
      <Link href="/exams" className="inline-flex items-center gap-1 text-sm text-gray-500 hover:text-gray-700">
        <ArrowLeft className="w-4 h-4" /> Back to Exams
      </Link>

      <Card>
        <CardHeader>
          <div className="flex items-start justify-between gap-3 flex-wrap">
            <div>
              <h1 className="text-2xl font-bold">{exam.name}</h1>
              <p className="text-gray-500 capitalize">{exam.exam_type} - {exam.class_name}</p>
            </div>
            <div className="flex items-center gap-3">
              <Badge variant={exam.is_published ? "success" : "warning"}>
                {exam.is_published ? "Published" : "Draft"}
              </Badge>
              {!exam.is_published && (
                <Link href={`/exams/${exam.id}/award`}>
                  <Button>
                    <Award className="w-4 h-4 mr-2" /> Award Sheets
                  </Button>
                </Link>
              )}
            </div>
          </div>
        </CardHeader>
        <CardContent>
          <div className="flex flex-wrap gap-6 text-sm">
            <div><span className="text-gray-500">Start:</span> {formatDate(exam.start_date)}</div>
            <div><span className="text-gray-500">End:</span> {formatDate(exam.end_date)}</div>
          </div>
        </CardContent>
      </Card>

      <div className="flex flex-wrap gap-2">
        {exam.subjects?.map(es => (
          <Button
            key={es.id}
            variant={activeSubject === es.id ? "primary" : "outline"}
            size="sm"
            onClick={() => handleSubjectClick(es.id)}
          >
            {es.subject_name} ({es.total_marks})
          </Button>
        ))}
      </div>

      {activeSubject && (
        <Card>
          <CardHeader>
            <div className="flex items-center justify-between gap-3 flex-wrap">
              <h2 className="font-semibold">
                {exam.subjects?.find(es => es.id === activeSubject)?.subject_name} - Marks Entry
              </h2>
              {!exam.is_published && canEnterMarks && (
                <Button onClick={handleSaveMarks} loading={marksMutation.isPending} size="sm">
                  <Save className="w-4 h-4 mr-2" /> Save Marks
                </Button>
              )}
              {!exam.is_published && !canEnterMarks && (
                <span className="inline-flex items-center gap-1.5 text-xs text-gray-500">
                  <Lock className="w-3.5 h-3.5" /> Marks are entered through the award sheets
                </span>
              )}
            </div>
          </CardHeader>
          <CardContent className="p-0">
            <div className="overflow-x-auto">
            <table className="w-full min-w-[560px]">
              <thead className="bg-gray-50 border-b">
                <tr>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Student</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">ID</th>
                  <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Marks</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {(students || []).map(s => (
                  <tr key={s.id} className="hover:bg-gray-50">
                    <td className="px-6 py-3 text-sm">{s.first_name} {s.last_name}</td>
                    <td className="px-6 py-3 text-sm font-mono">{s.student_id}</td>
                    <td className="px-6 py-3 text-right">
                      <Input
                        type="number"
                        className="w-24 text-right ml-auto"
                        value={marks[activeSubject]?.[s.id] || ""}
                        onChange={e => setMarks(prev => ({
                          ...prev,
                          [activeSubject]: { ...prev[activeSubject], [s.id]: e.target.value },
                        }))}
                        disabled={exam.is_published || !canEnterMarks}
                      />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            </div>
          </CardContent>
        </Card>
      )}

      {exam.is_published && (
        <Card>
          <CardHeader><h2 className="font-semibold">Results</h2></CardHeader>
          <CardContent>
            <Link href={`/reports`}>
              <Button variant="outline">View Exam Reports</Button>
            </Link>
          </CardContent>
        </Card>
      )}
    </div>
  )
}
