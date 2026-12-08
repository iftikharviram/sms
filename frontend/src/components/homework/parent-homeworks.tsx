"use client"

import { useQuery } from "@tanstack/react-query"
import { useMemo, useState } from "react"
import { Users, School, CalendarDays, Eye } from "lucide-react"
import { homeworkApi } from "@/lib/api"
import { Card, CardContent } from "@/components/ui/card"
import Button from "@/components/ui/button"
import { Spinner } from "@/components/ui/spinner"
import { HomeworkStatusBadge, dueLabel } from "@/components/homework/status"
import { HomeworkDetailModal } from "@/components/homework/homework-detail-modal"
import { formatDate } from "@/lib/utils"
import type { ChildHomework, Homework } from "@/lib/types"

const EMPTY_CHILDREN: ChildHomework[] = []

export function ParentHomeworks() {
  const [selectedChildId, setSelectedChildId] = useState<number | null>(null)
  const [detail, setDetail] = useState<Homework | null>(null)

  const childrenQuery = useQuery({
    queryKey: ["children-homeworks"],
    queryFn: () => homeworkApi.myChildren().then((r) => r.data as ChildHomework[]),
  })

  const children = childrenQuery.data ?? EMPTY_CHILDREN
  const selectedChild = useMemo(
    () => children.find((c) => c.student_id === selectedChildId) || children[0] || null,
    [children, selectedChildId]
  )

  if (childrenQuery.isLoading) return <Spinner />

  if (!children.length) {
    return (
      <Card>
        <CardContent className="py-10 text-center">
          <Users className="w-10 h-10 text-gray-300 mx-auto mb-3" />
          <p className="text-gray-500">No children linked to this account</p>
        </CardContent>
      </Card>
    )
  }

  const homeworkRows = selectedChild?.items || []

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-gray-900">Children Homework</h1>
        <p className="text-gray-500 mt-1">View homework assigned to your children</p>
      </div>

      <div className="flex flex-wrap gap-2">
        {children.map((c) => (
          <Button
            key={c.student_id}
            variant={selectedChild?.student_id === c.student_id ? "primary" : "outline"}
            size="sm"
            onClick={() => setSelectedChildId(c.student_id)}
          >
            <School className="w-4 h-4 mr-1" /> {c.student_name}
          </Button>
        ))}
      </div>

      {selectedChild && (
        <Card>
          <CardContent className="py-5 space-y-4">
            <div>
              <h2 className="font-semibold text-gray-900">{selectedChild.student_name}</h2>
              <p className="text-sm text-gray-500">
                {selectedChild.student_no} • {selectedChild.class_name} - Section {selectedChild.section_name} •{" "}
                {homeworkRows.length} homework{homeworkRows.length === 1 ? "" : "s"}
              </p>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-left text-gray-500 border-b">
                    <th className="px-4 py-2 font-medium">Subject</th>
                    <th className="px-4 py-2 font-medium">Homework</th>
                    <th className="px-4 py-2 font-medium">Assigned</th>
                    <th className="px-4 py-2 font-medium">Due</th>
                    <th className="px-4 py-2 font-medium">Status</th>
                    <th className="px-4 py-2 font-medium text-right">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {homeworkRows.map((hw) => {
                    const due = dueLabel(hw.due_date)
                    return (
                      <tr key={hw.id} className="border-b last:border-0 hover:bg-gray-50">
                        <td className="px-4 py-3 font-medium">{hw.subject_name}</td>
                        <td className="px-4 py-3 text-gray-700">{hw.title}</td>
                        <td className="px-4 py-3 text-gray-600">{formatDate(hw.assigned_date)}</td>
                        <td className="px-4 py-3">
                          <span className={due.tone === "danger" ? "text-red-600 font-medium" : "text-gray-600"}>
                            {formatDate(hw.due_date)}
                          </span>
                          <span className="block text-xs text-gray-400">{due.text}</span>
                        </td>
                        <td className="px-4 py-3"><HomeworkStatusBadge status={hw.status} /></td>
                        <td className="px-4 py-3">
                          <div className="flex justify-end">
                            <Button variant="ghost" size="sm" onClick={() => setDetail(hw)}><Eye className="w-4 h-4" /></Button>
                          </div>
                        </td>
                      </tr>
                    )
                  })}
                  {!homeworkRows.length && (
                    <tr><td colSpan={6} className="text-center text-gray-400 py-6">No homework for this child</td></tr>
                  )}
                </tbody>
              </table>
            </div>
          </CardContent>
        </Card>
      )}

      {detail && (
        <HomeworkDetailModal homework={detail} onClose={() => setDetail(null)}>
          <div className="flex items-center gap-2 text-xs text-gray-500">
            <CalendarDays className="w-3.5 h-3.5" />
            Due {formatDate(detail.due_date)}
          </div>
        </HomeworkDetailModal>
      )}
    </div>
  )
}