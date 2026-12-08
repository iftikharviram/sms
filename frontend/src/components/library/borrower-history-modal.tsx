"use client"

import { useQuery } from "@tanstack/react-query"
import { libraryApi } from "@/lib/api"
import { Modal } from "@/components/ui/modal"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { formatDate } from "@/lib/utils"
import type { BookIssue } from "@/lib/types"

interface BorrowerHistoryModalProps {
  borrowerType: "student" | "staff"
  borrowerId: number
  borrowerName: string
  onClose: () => void
}

/**
 * A borrower's full loan history - open and returned - pulled straight from
 * the loan book. Loan rows are never deleted, so this list only ever grows.
 */
export function BorrowerHistoryModal({ borrowerType, borrowerId, borrowerName, onClose }: BorrowerHistoryModalProps) {
  const { data: loans, isLoading } = useQuery({
    queryKey: ["library-history", borrowerType, borrowerId],
    queryFn: () => libraryApi.issues.history(borrowerType, borrowerId).then((r) => r.data as BookIssue[]),
  })

  return (
    <Modal open onClose={onClose} title={`Borrowing history - ${borrowerName}`} size="lg">
      {isLoading ? (
        <Spinner />
      ) : loans?.length ? (
        <div className="space-y-2">
          {loans.map((i) => (
            <div key={i.id} className="flex items-center justify-between gap-3 p-3 rounded-lg border border-gray-100">
              <div className="min-w-0">
                <p className="text-sm font-medium truncate">{i.book_title}</p>
                <p className="text-xs text-gray-500">
                  issued {formatDate(i.issue_date)} · due {formatDate(i.due_date)}
                  {i.return_date ? ` · returned ${formatDate(i.return_date)}` : " · still out"}
                </p>
              </div>
              <Badge variant={i.status === "returned" ? "success" : i.days_overdue > 0 ? "danger" : "info"}>
                {i.status}
              </Badge>
            </div>
          ))}
        </div>
      ) : (
        <p className="text-sm text-gray-400 py-6 text-center">This borrower has never taken a book.</p>
      )}
    </Modal>
  )
}
