"use client"

import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query"
import { useRef, useState } from "react"
import { expensesApi, expenseCategoriesApi, financialApi } from "@/lib/api"
import { usePermission } from "@/lib/auth"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import Select from "@/components/ui/select"
import { Modal } from "@/components/ui/modal"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { formatCurrency, formatDate, apiErrorMessage } from "@/lib/utils"
import { fileUrl } from "@/lib/api"
import type { Expense, ExpenseCategory, FinanceSettings } from "@/lib/types"
import { AlertTriangle, BadgeCheck, Paperclip, Pencil, Plus, ShieldCheck } from "lucide-react"
import { toast } from "sonner"
import { PermissionGate } from "@/components/permission-gate"

const METHODS = [
  { value: "cash", label: "Cash" },
  { value: "bank", label: "Bank" },
  { value: "bank_transfer", label: "Bank Transfer" },
  { value: "cheque", label: "Cheque" },
  { value: "online", label: "Online" },
  { value: "card", label: "Card" },
  { value: "mobile", label: "Mobile" },
  { value: "other", label: "Other" },
]

const emptyForm = {
  expense_date: new Date().toISOString().split("T")[0],
  expense_category_id: "",
  description: "",
  amount: "",
  payment_method: "cash",
  vendor_name: "",
  reference: "",
  notes: "",
}

const approvalVariant = (status: string): "success" | "warning" | "danger" | "neutral" =>
  status === "approved" ? "success" : status === "pending" ? "warning" : status === "rejected" ? "danger" : "neutral"

/**
 * Expense Management: every school outgoing with its category, method, payee,
 * receipt and approval trail. Anything at or above the school's threshold is
 * held as "pending" until the Principal approves - and never touches the
 * ledger before that.
 */
function ExpensesPageInner() {
  const queryClient = useQueryClient()
  const { can } = usePermission()
  const [fromDate, setFromDate] = useState("")
  const [toDate, setToDate] = useState("")
  const [categoryFilter, setCategoryFilter] = useState("")
  const [methodFilter, setMethodFilter] = useState("")
  const [statusFilter, setStatusFilter] = useState("")
  const [showModal, setShowModal] = useState(false)
  const [editId, setEditId] = useState<number | null>(null)
  const [form, setForm] = useState(emptyForm)
  const [attachFor, setAttachFor] = useState<number | null>(null)
  const fileRef = useRef<HTMLInputElement>(null)

  const { data: categories } = useQuery({
    queryKey: ["expense-categories"],
    queryFn: () => expenseCategoriesApi.list().then((r) => r.data as ExpenseCategory[]),
  })

  const { data: settings } = useQuery({
    queryKey: ["financial-settings"],
    queryFn: () => financialApi.settings().then((r) => r.data as FinanceSettings),
    staleTime: 60_000,
  })

  const { data: rows, isLoading } = useQuery({
    queryKey: ["expenses", fromDate, toDate, categoryFilter, methodFilter],
    queryFn: () =>
      expensesApi
        .list({
          from_date: fromDate || undefined,
          to_date: toDate || undefined,
          category_id: categoryFilter ? Number(categoryFilter) : undefined,
          payment_method: methodFilter || undefined,
          limit: 300,
        })
        .then((r) => r.data as Expense[]),
  })

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ["expenses"] })
    queryClient.invalidateQueries({ queryKey: ["accountant-dashboard"] })
    queryClient.invalidateQueries({ queryKey: ["financial-balances"] })
    queryClient.invalidateQueries({ queryKey: ["financial-transactions"] })
    queryClient.invalidateQueries({ queryKey: ["financial-approvals"] })
  }
  const err = (e: unknown) => toast.error(apiErrorMessage(e, "Failed"))

  const save = useMutation({
    mutationFn: (data: unknown) =>
      editId ? expensesApi.update(editId, data) : expensesApi.create(data),
    onSuccess: () => {
      invalidate()
      setShowModal(false)
      setEditId(null)
      setForm(emptyForm)
      toast.success(editId ? "Expense updated" : "Expense recorded")
    },
    onError: err,
  })

  const upload = useMutation({
    mutationFn: ({ id, file }: { id: number; file: File }) => expensesApi.uploadAttachment(id, file),
    onSuccess: () => { invalidate(); setAttachFor(null); toast.success("Receipt attached") },
    onError: err,
  })

  const visible = (rows || []).filter((row) => !statusFilter || row.approval_status === statusFilter)
  const total = visible.reduce((sum, row) => sum + Number(row.amount), 0)
  const pending = visible.filter((row) => row.approval_status === "pending")

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">Expense Management</h1>
          <p className="text-sm text-gray-500 mt-1">
            {categories?.length || 0} expense heads · each approved entry posts to the ledger
          </p>
        </div>
        {can("create_expense") && (
          <Button onClick={() => { setEditId(null); setForm(emptyForm); setShowModal(true) }}>
            <Plus className="w-4 h-4 mr-2" /> Record Expense
          </Button>
        )}
      </div>

      {settings && (
        <div className="flex items-start gap-3 rounded-lg border border-blue-200 bg-blue-50 px-4 py-3 text-sm text-blue-800">
          <ShieldCheck className="w-4 h-4 shrink-0 mt-0.5" />
          <span>
            Approval rule: expenses of <strong>{formatCurrency(settings.expense_approval_threshold)}</strong> or more
            are submitted to the Principal for approval. You submit requests - you never approve your own.
          </span>
        </div>
      )}

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <Card><CardContent className="py-4"><p className="text-xs text-gray-500">Filtered expenses</p><p className="text-xl font-bold text-red-600">{formatCurrency(total)}</p></CardContent></Card>
        <Card><CardContent className="py-4"><p className="text-xs text-gray-500">Entries</p><p className="text-xl font-bold">{visible.length}</p></CardContent></Card>
        <Card><CardContent className="py-4"><p className="text-xs text-gray-500">Awaiting approval</p><p className="text-xl font-bold text-amber-600">{pending.length}</p></CardContent></Card>
        <Card><CardContent className="py-4"><p className="text-xs text-gray-500">Heads used</p><p className="text-xl font-bold">{new Set(visible.map((r) => r.expense_category_id)).size}</p></CardContent></Card>
      </div>

      <Card>
        <CardContent className="flex flex-wrap items-end gap-4 py-4">
          <Input label="From" type="date" value={fromDate} onChange={(e) => setFromDate(e.target.value)} className="w-full sm:w-44" />
          <Input label="To" type="date" value={toDate} onChange={(e) => setToDate(e.target.value)} className="w-full sm:w-44" />
          <Select
            label="Category"
            options={[{ value: "", label: "All Categories" }, ...(categories || []).map((c) => ({ value: c.id, label: c.name }))]}
            value={categoryFilter}
            onChange={(e) => setCategoryFilter(e.target.value)}
            className="w-full sm:w-56"
          />
          <Select label="Method" options={[{ value: "", label: "All Methods" }, ...METHODS]} value={methodFilter} onChange={(e) => setMethodFilter(e.target.value)} className="w-full sm:w-44" />
          <Select
            label="Approval"
            options={[
              { value: "", label: "Any" },
              { value: "none", label: "Not required" },
              { value: "pending", label: "Pending" },
              { value: "approved", label: "Approved" },
              { value: "rejected", label: "Rejected" },
            ]}
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="w-full sm:w-44"
          />
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <AlertTriangle className="w-5 h-5 text-red-600" />
            <h2 className="font-semibold">Expenses</h2>
          </div>
        </CardHeader>
        <CardContent className="p-0 overflow-x-auto">
          {isLoading ? (
            <div className="py-10"><Spinner /></div>
          ) : (
            <table className="w-full">
              <thead className="bg-gray-50 border-b">
                <tr>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Date</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Category</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Description</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Paid to</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Method</th>
                  <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Amount</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Entered by</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Approved by</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Status</th>
                  <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {visible.length ? (
                  visible.map((row) => (
                    <tr key={row.id} className="hover:bg-gray-50">
                      <td className="px-6 py-3 text-sm text-gray-500">{formatDate(row.expense_date)}</td>
                      <td className="px-6 py-3 text-sm">{row.category_name || "-"}</td>
                      <td className="px-6 py-3 text-sm">{row.description}</td>
                      <td className="px-6 py-3 text-sm text-gray-500">{row.vendor_name || "-"}</td>
                      <td className="px-6 py-3 text-sm capitalize">{row.payment_method}</td>
                      <td className="px-6 py-3 text-sm text-right font-medium text-red-600">{formatCurrency(row.amount)}</td>
                      <td className="px-6 py-3 text-sm text-gray-500">{row.creator_name || "-"}</td>
                      <td className="px-6 py-3 text-sm text-gray-500">{row.approved_by_name || "-"}</td>
                      <td className="px-6 py-3">
                        <Badge variant={approvalVariant(row.approval_status)}>
                          {row.approval_status === "none" ? "Posted" : row.approval_status}
                        </Badge>
                        {row.status === "reversed" && <Badge variant="danger" className="ml-1">Reversed</Badge>}
                      </td>
                      <td className="px-6 py-3 text-right">
                        <div className="flex justify-end gap-1">
                          <Button
                            variant="ghost"
                            size="sm"
                            title={row.attachment ? "View receipt" : "Attach receipt"}
                            onClick={() => {
                              if (row.attachment) window.open(fileUrl(row.attachment) || "", "_blank")
                              else setAttachFor(row.id)
                            }}
                          >
                            <Paperclip className={`w-4 h-4 ${row.attachment ? "text-blue-600" : "text-gray-400"}`} />
                          </Button>
                          {can("update_expense") && row.status !== "reversed" && (
                            <Button
                              variant="ghost"
                              size="sm"
                              title="Edit"
                              onClick={() => {
                                setEditId(row.id)
                                setForm({
                                  expense_date: row.expense_date,
                                  expense_category_id: String(row.expense_category_id),
                                  description: row.description,
                                  amount: String(row.amount),
                                  payment_method: row.payment_method,
                                  vendor_name: row.vendor_name || "",
                                  reference: row.reference || "",
                                  notes: row.notes || "",
                                })
                                setShowModal(true)
                              }}
                            >
                              <Pencil className="w-4 h-4" />
                            </Button>
                          )}
                        </div>
                      </td>
                    </tr>
                  ))
                ) : (
                  <tr>
                    <td colSpan={10} className="px-6 py-10 text-center text-sm text-gray-500">
                      No expenses for this filter
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          )}
        </CardContent>
      </Card>

      {pending.length > 0 && can("view_financialapproval") && (
        <Card>
          <CardHeader>
            <div className="flex items-center gap-2">
              <BadgeCheck className="w-5 h-5 text-amber-600" />
              <h2 className="font-semibold">Waiting for approval</h2>
            </div>
          </CardHeader>
          <CardContent className="space-y-2">
            {pending.map((row) => (
              <div key={row.id} className="flex items-center justify-between rounded-lg border border-amber-200 bg-amber-50 px-4 py-2 text-sm">
                <span className="text-amber-900">
                  {formatDate(row.expense_date)} · {row.description} · {formatCurrency(row.amount)}
                </span>
                <span className="text-xs text-amber-700">submitted by {row.creator_name || "staff"}</span>
              </div>
            ))}
            <a href="/approvals" className="inline-block text-sm font-medium text-blue-600 hover:underline">
              Open Financial Approvals →
            </a>
          </CardContent>
        </Card>
      )}

      <Modal open={showModal} onClose={() => setShowModal(false)} title={editId ? "Edit Expense" : "Record Expense"}>
        <form
          onSubmit={(e) => {
            e.preventDefault()
            save.mutate({
              expense_date: form.expense_date,
              expense_category_id: Number(form.expense_category_id),
              description: form.description,
              amount: Number(form.amount),
              payment_method: form.payment_method,
              vendor_name: form.vendor_name || null,
              reference: form.reference || null,
              notes: form.notes || null,
            })
          }}
          className="space-y-4"
        >
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <Input label="Date" type="date" value={form.expense_date} onChange={(e) => setForm((p) => ({ ...p, expense_date: e.target.value }))} required />
            <Input label="Amount" type="number" min="0.01" step="0.01" value={form.amount} onChange={(e) => setForm((p) => ({ ...p, amount: e.target.value }))} required />
          </div>
          <Select
            label="Category"
            options={(categories || []).map((c) => ({ value: c.id, label: c.name }))}
            placeholder="Select category"
            value={form.expense_category_id}
            onChange={(e) => setForm((p) => ({ ...p, expense_category_id: e.target.value }))}
            required
          />
          <Input label="Description" value={form.description} onChange={(e) => setForm((p) => ({ ...p, description: e.target.value }))} required />
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <Input label="Paid to" value={form.vendor_name} onChange={(e) => setForm((p) => ({ ...p, vendor_name: e.target.value }))} placeholder="Vendor / payee" />
            <Select label="Method" options={METHODS} value={form.payment_method} onChange={(e) => setForm((p) => ({ ...p, payment_method: e.target.value }))} />
          </div>
          <Input label="Reference (cheque / txid)" value={form.reference} onChange={(e) => setForm((p) => ({ ...p, reference: e.target.value }))} />
          <Input label="Notes" value={form.notes} onChange={(e) => setForm((p) => ({ ...p, notes: e.target.value }))} />
          <div className="flex justify-end gap-3 pt-2">
            <Button variant="secondary" type="button" onClick={() => setShowModal(false)}>Cancel</Button>
            <Button type="submit" loading={save.isPending}>{editId ? "Save" : "Record"}</Button>
          </div>
        </form>
      </Modal>

      <Modal open={attachFor !== null} onClose={() => setAttachFor(null)} title="Attach Receipt">
        <div className="space-y-4">
          <p className="text-sm text-gray-500">PDF, image or spreadsheet up to 10MB.</p>
          <input
            ref={fileRef}
            type="file"
            className="block w-full text-sm"
            onChange={(e) => {
              const file = e.target.files?.[0]
              if (file && attachFor) upload.mutate({ id: attachFor, file })
            }}
          />
          <div className="flex justify-end gap-3">
            <Button variant="secondary" onClick={() => setAttachFor(null)}>Close</Button>
          </div>
        </div>
      </Modal>
    </div>
  )
}

export default function ExpensesPage() {
  return (
    <PermissionGate codename="view_expense">
      <ExpensesPageInner />
    </PermissionGate>
  )
}
