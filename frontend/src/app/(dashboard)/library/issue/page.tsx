"use client"

import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { libraryApi, studentsApi, teachersApi } from "@/lib/api"
import { usePermission } from "@/lib/auth"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import Select from "@/components/ui/select"
import { Modal } from "@/components/ui/modal"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { apiErrorMessage, formatDate, todayIso } from "@/lib/utils"
import type { Book, BookIssue, Student, Teacher } from "@/lib/types"
import { ArrowLeftRight, BookOpen, History, Pencil, Plus, Undo2 } from "lucide-react"
import { toast } from "sonner"
import { PermissionGate } from "@/components/permission-gate"
import { SearchableSelect } from "@/components/ui/searchable-select"
import { BorrowerHistoryModal } from "@/components/library/borrower-history-modal"

const STATUS_OPTIONS = [
  { value: "", label: "All loans" },
  { value: "issued", label: "Still out" },
  { value: "overdue", label: "Overdue" },
  { value: "returned", label: "Returned" },
]

const statusBadge = (status: string) => (status === "returned" ? "success" : "warning")

interface HistoryTarget {
  type: "student" | "staff"
  id: number
  name: string
}

function IssuePageInner() {
  const queryClient = useQueryClient()
  const { can } = usePermission()

  const [statusFilter, setStatusFilter] = useState("")
  const [showIssue, setShowIssue] = useState(false)
  const [issueForm, setIssueForm] = useState({
    book_id: "",
    borrower_type: "student",
    borrower_id: "",
    issue_date: todayIso(),
    due_date: todayIso(14),
    notes: "",
  })
  const [reschedule, setReschedule] = useState<{ id: number; due: string } | null>(null)
  const [history, setHistory] = useState<HistoryTarget | null>(null)

  const { data: issues, isLoading } = useQuery({
    queryKey: ["library-issues", { statusFilter }],
    queryFn: () =>
      libraryApi.issues
        .list(statusFilter ? { status: statusFilter } : undefined)
        .then((r) => r.data as BookIssue[]),
  })
  // Only free copies may be handed out.
  const { data: freeBooks } = useQuery({
    queryKey: ["library-books", "free"],
    queryFn: () => libraryApi.books.list({ available: true }).then((r) => r.data as Book[]),
  })
  const { data: students } = useQuery({
    queryKey: ["students"],
    queryFn: () => studentsApi.list({ limit: 500 }).then((r) => r.data as Student[]),
  })
  const { data: teachers } = useQuery({
    queryKey: ["teachers"],
    queryFn: () => teachersApi.list({ limit: 500 }).then((r) => r.data as Teacher[]),
  })

  const invalidate = () => {
    ["library-issues", "library-books", "library-dashboard", "library-overdue"].forEach((k) =>
      queryClient.invalidateQueries({ queryKey: [k] })
    )
  }
  const err = (e: unknown) => toast.error(apiErrorMessage(e, "Failed"))

  const createIssue = useMutation({
    mutationFn: (d: unknown) => libraryApi.issues.create(d),
    onSuccess: () => {
      invalidate()
      closeIssueModal()
      toast.success("Book issued")
    },
    onError: err,
  })
  const takeReturn = useMutation({
    mutationFn: ({ id, d }: { id: number; d: unknown }) => libraryApi.issues.update(id, d),
    onSuccess: () => {
      invalidate()
      toast.success("Return recorded - any late fine is raised automatically")
    },
    onError: err,
  })
  const rescheduleIssue = useMutation({
    mutationFn: ({ id, d }: { id: number; d: unknown }) => libraryApi.issues.update(id, d),
    onSuccess: () => {
      invalidate()
      setReschedule(null)
      toast.success("Due date moved")
    },
    onError: err,
  })

  function closeIssueModal() {
    setShowIssue(false)
    setIssueForm({
      book_id: "",
      borrower_type: "student",
      borrower_id: "",
      issue_date: todayIso(),
      due_date: todayIso(14),
      notes: "",
    })
  }

  const borrowerOptions =
    issueForm.borrower_type === "student"
      ? (students || []).map((s) => ({
          value: String(s.id),
          label: `${s.first_name} ${s.last_name} (${s.student_id})`,
        }))
      : (teachers || []).map((t) => ({
          value: String(t.id),
          label: `${t.first_name} ${t.last_name} (${t.employee_id})`,
        }))

  if (isLoading) return <Spinner />

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <h1 className="text-2xl font-bold flex items-center gap-2">
          <ArrowLeftRight className="w-6 h-6" /> Issue &amp; Returns
        </h1>
        {can("create_bookissue") && (
          <Button
            onClick={() => {
              closeIssueModal()
              setShowIssue(true)
            }}
          >
            <Plus className="w-4 h-4 mr-2" /> Issue a Book
          </Button>
        )}
      </div>

      <Card>
        <CardHeader>
          <div className="flex flex-wrap items-center gap-3 justify-between">
            <div className="flex items-center gap-2">
              <BookOpen className="w-5 h-5 text-blue-600" />
              <h2 className="font-semibold">The Loan Book</h2>
            </div>
            <select
              className="text-sm border border-gray-300 rounded-lg px-3 py-2 focus:outline-none focus:ring-2 focus:ring-blue-200"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
            >
              {STATUS_OPTIONS.map((o) => (
                <option key={o.value} value={o.value}>
                  {o.label}
                </option>
              ))}
            </select>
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
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Returned</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Status</th>
                <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {issues?.map((i) => {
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
                    <td className="px-6 py-4 text-sm">
                      {formatDate(i.due_date)}
                      {i.status !== "returned" && i.days_overdue > 0 ? (
                        <p className="text-xs text-red-600 font-medium">{i.days_overdue}d late</p>
                      ) : null}
                    </td>
                    <td className="px-6 py-4 text-sm">{i.return_date ? formatDate(i.return_date) : "-"}</td>
                    <td className="px-6 py-4">
                      <Badge variant={statusBadge(i.status)}>{i.status}</Badge>
                    </td>
                    <td className="px-6 py-4 text-right">
                      <div className="flex justify-end gap-2">
                        {i.status === "issued" && can("update_bookissue") && (
                          <Button
                            variant="ghost"
                            size="sm"
                            title="Take a return"
                            onClick={() => takeReturn.mutate({ id: i.id, d: { return_date: todayIso() } })}
                          >
                            <Undo2 className="w-4 h-4 text-green-600" />
                          </Button>
                        )}
                        {i.status === "issued" && can("update_bookissue") && (
                          <Button
                            variant="ghost"
                            size="sm"
                            title="Reschedule the due date"
                            onClick={() => setReschedule({ id: i.id, due: i.due_date })}
                          >
                            <Pencil className="w-4 h-4" />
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
              {issues?.length === 0 && (
                <tr>
                  <td colSpan={7} className="px-6 py-10 text-center text-gray-400">
                    No loans match this filter - issue a book to start the loan book.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </CardContent>
      </Card>

      <Modal open={showIssue} onClose={closeIssueModal} title="Issue a Book" size="lg">
        <form
          onSubmit={(e) => {
            e.preventDefault()
            const payload = {
              book_id: Number(issueForm.book_id),
              student_id: issueForm.borrower_type === "student" ? Number(issueForm.borrower_id) : null,
              teacher_id: issueForm.borrower_type === "staff" ? Number(issueForm.borrower_id) : null,
              issue_date: issueForm.issue_date || null,
              due_date: issueForm.due_date || null,
              notes: issueForm.notes || null,
            }
            createIssue.mutate(payload)
          }}
          className="space-y-4"
        >
          <Select
            label="Book (free copies only)"
            options={(freeBooks || []).map((b) => ({
              value: String(b.id),
              label: `${b.title} - ${b.copies_available} free`,
            }))}
            value={issueForm.book_id}
            onChange={(e) => setIssueForm((p) => ({ ...p, book_id: e.target.value }))}
          />
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <Select
              label="Borrower type"
              options={[
                { value: "student", label: "Student" },
                { value: "staff", label: "Staff member" },
              ]}
              value={issueForm.borrower_type}
              onChange={(e) => setIssueForm((p) => ({ ...p, borrower_type: e.target.value, borrower_id: "" }))}
            />
            <SearchableSelect
              label="Borrower"
              options={borrowerOptions}
              placeholder={issueForm.borrower_type === "student" ? "Search by name or student ID..." : "Search by name or employee ID..."}
              emptyText={borrowerOptions.length ? "No match for that search" : "None available"}
              value={issueForm.borrower_id}
              onChange={(v) => setIssueForm((p) => ({ ...p, borrower_id: v }))}
            />
            <Input
              label="Issue Date"
              type="date"
              value={issueForm.issue_date}
              onChange={(e) => setIssueForm((p) => ({ ...p, issue_date: e.target.value }))}
            />
            <Input
              label="Due Date (default +14 days)"
              type="date"
              value={issueForm.due_date}
              onChange={(e) => setIssueForm((p) => ({ ...p, due_date: e.target.value }))}
            />
          </div>
          <Input
            label="Notes"
            placeholder="Condition on issue, etc."
            value={issueForm.notes}
            onChange={(e) => setIssueForm((p) => ({ ...p, notes: e.target.value }))}
          />
          <div className="rounded-lg bg-blue-50 border border-blue-200 px-4 py-3 text-sm text-blue-800">
            A copy can only be out once per borrower, and only while a free copy exists. Late returns raise their fine
            automatically at 10 per day.
          </div>
          <div className="flex justify-end gap-3 pt-2">
            <Button variant="secondary" type="button" onClick={closeIssueModal}>
              Cancel
            </Button>
            <Button type="submit" loading={createIssue.isPending}>Issue</Button>
          </div>
        </form>
      </Modal>

      <Modal
        open={!!reschedule}
        onClose={() => setReschedule(null)}
        title="Reschedule Due Date"
      >
        <form
          onSubmit={(e) => {
            e.preventDefault()
            if (reschedule) rescheduleIssue.mutate({ id: reschedule.id, d: { due_date: reschedule.due } })
          }}
          className="space-y-4"
        >
          <Input
            label="New Due Date"
            type="date"
            value={reschedule?.due || ""}
            onChange={(e) => setReschedule((p) => (p ? { ...p, due: e.target.value } : p))}
          />
          <div className="flex justify-end gap-3 pt-2">
            <Button variant="secondary" type="button" onClick={() => setReschedule(null)}>
              Cancel
            </Button>
            <Button type="submit" loading={rescheduleIssue.isPending}>
              Save
            </Button>
          </div>
        </form>
      </Modal>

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

export default function IssuePage() {
  return (
    <PermissionGate codename="view_bookissue">
      <IssuePageInner />
    </PermissionGate>
  )
}
