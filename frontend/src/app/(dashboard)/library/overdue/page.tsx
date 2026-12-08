"use client"

import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { libraryApi } from "@/lib/api"
import { usePermission } from "@/lib/auth"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Button from "@/components/ui/button"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { apiErrorMessage, formatDate, todayIso } from "@/lib/utils"
import type { BookIssue } from "@/lib/types"
import { AlertTriangle, History, Undo2 } from "lucide-react"
import { toast } from "sonner"
import { PermissionGate } from "@/components/permission-gate"
import { BorrowerHistoryModal } from "@/components/library/borrower-history-modal"

interface HistoryTarget {
  type: "student" | "staff"
  id: number
  name: string
}

function OverduePageInner() {
  const queryClient = useQueryClient()
  const { can } = usePermission()
  const [history, setHistory] = useState<HistoryTarget | null>(null)

  const { data: overdue, isLoading } = useQuery({
    queryKey: ["library-overdue"],
    queryFn: () => libraryApi.issues.overdue().then((r) => r.data as BookIssue[]),
  })

  const invalidate = () => {
    ["library-overdue", "library-issues", "library-books", "library-dashboard", "library-fines"].forEach((k) =>
      queryClient.invalidateQueries({ queryKey: [k] })
    )
  }
  const takeReturn = useMutation({
    mutationFn: ({ id, d }: { id: number; d: unknown }) => libraryApi.issues.update(id, d),
    onSuccess: () => {
      invalidate()
      toast.success("Return recorded - the overdue fine was raised automatically")
    },
    onError: (e: unknown) => toast.error(apiErrorMessage(e, "Failed")),
  })

  if (isLoading) return <Spinner />

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <h1 className="text-2xl font-bold flex items-center gap-2">
          <AlertTriangle className="w-6 h-6 text-rose-600" /> Overdue Books
        </h1>
        <Badge variant="danger">{overdue?.length || 0} late</Badge>
      </div>

      <div className="rounded-lg bg-amber-50 border border-amber-200 px-4 py-3 text-sm text-amber-800">
        Taking a return here stamps today&apos;s date and charges <strong>10 per day late</strong> automatically -
        the fine lands in the fine book as pending, ready to collect or waive.
      </div>

      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <AlertTriangle className="w-5 h-5 text-rose-600" />
            <h2 className="font-semibold">Past Due, Worst First</h2>
          </div>
        </CardHeader>
        <CardContent className="p-0 overflow-x-auto">
          <table className="w-full">
            <thead className="bg-gray-50 border-b">
              <tr>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Book</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Borrower</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Issued</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Due</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Late By</th>
                <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {overdue?.map((i) => {
                const borrowerId = i.student_id ?? i.teacher_id
                const borrowerType = i.student_id != null ? "student" : "staff"
                return (
                  <tr key={i.id} className="hover:bg-gray-50">
                    <td className="px-6 py-4 text-sm font-medium">
                      {i.book_title}
                      {i.book_isbn ? <p className="text-xs text-gray-500 font-mono">{i.book_isbn}</p> : null}
                    </td>
                    <td className="px-6 py-4 text-sm">
                      {i.borrower_name || "-"}
                      <p className="text-xs text-gray-500">{i.student_no || (i.teacher_id ? "Staff" : "")}</p>
                    </td>
                    <td className="px-6 py-4 text-sm">{formatDate(i.issue_date)}</td>
                    <td className="px-6 py-4 text-sm">{formatDate(i.due_date)}</td>
                    <td className="px-6 py-4">
                      <Badge variant="danger">{i.days_overdue} day{i.days_overdue === 1 ? "" : "s"}</Badge>
                      <p className="text-xs text-gray-500 mt-1">fine {i.days_overdue * 10}</p>
                    </td>
                    <td className="px-6 py-4 text-right">
                      <div className="flex justify-end gap-2">
                        {can("update_bookissue") && (
                          <Button
                            variant="ghost"
                            size="sm"
                            title="Take a return"
                            onClick={() => takeReturn.mutate({ id: i.id, d: { return_date: todayIso() } })}
                          >
                            <Undo2 className="w-4 h-4 text-green-600" />
                          </Button>
                        )}
                        {borrowerId != null && (
                          <Button
                            variant="ghost"
                            size="sm"
                            title="Borrowing history"
                            onClick={() =>
                              setHistory({
                                type: borrowerType,
                                id: borrowerId,
                                name: i.borrower_name || "Borrower",
                              })
                            }
                          >
                            <History className="w-4 h-4 text-blue-600" />
                          </Button>
                        )}
                      </div>
                    </td>
                  </tr>
                )
              })}
              {overdue?.length === 0 && (
                <tr>
                  <td colSpan={6} className="px-6 py-10 text-center text-gray-400">
                    Nothing is overdue - every copy is either on the shelf or still within its loan window.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </CardContent>
      </Card>

      {history && (
        <BorrowerHistoryModal
          borrowerType={history.type}
          borrowerId={history.id}
          borrowerName={history.name}
          onClose={() => setHistory(null)}
        />
      )}
    </div>
  )
}

export default function OverduePage() {
  return (
    <PermissionGate codename="view_bookissue">
      <OverduePageInner />
    </PermissionGate>
  )
}
