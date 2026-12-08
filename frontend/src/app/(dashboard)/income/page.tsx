"use client"

import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query"
import { useRef, useState } from "react"
import { incomeApi } from "@/lib/api"
import { usePermission } from "@/lib/auth"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import Select from "@/components/ui/select"
import { Modal } from "@/components/ui/modal"
import { Spinner } from "@/components/ui/spinner"
import { formatCurrency, formatDate, apiErrorMessage } from "@/lib/utils"
import { fileUrl } from "@/lib/api"
import type { IncomeCategory, IncomeTransaction } from "@/lib/types"
import { AlertTriangle, Paperclip, Pencil, Plus, Trash2, TrendingUp } from "lucide-react"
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
  income_category_id: "",
  income_date: new Date().toISOString().split("T")[0],
  description: "",
  amount: "",
  payment_method: "cash",
  reference: "",
}

/**
 * Other Income: money that is NOT a student fee (donations, rentals, events,
 * certificate charges...). Fee collection lives under Fee Management, and the
 * backend auto-posts every entry here to the ledger - one payment is only ever
 * recorded once.
 */
function IncomePageInner() {
  const queryClient = useQueryClient()
  const { can } = usePermission()
  const [fromDate, setFromDate] = useState("")
  const [toDate, setToDate] = useState("")
  const [categoryFilter, setCategoryFilter] = useState("")
  const [methodFilter, setMethodFilter] = useState("")
  const [showModal, setShowModal] = useState(false)
  const [editId, setEditId] = useState<number | null>(null)
  const [form, setForm] = useState(emptyForm)
  const fileRef = useRef<HTMLInputElement>(null)
  const [attachFor, setAttachFor] = useState<number | null>(null)

  const { data: categories } = useQuery({
    queryKey: ["income-categories"],
    queryFn: () => incomeApi.categories.list().then((r) => r.data as IncomeCategory[]),
  })

  const { data: rows, isLoading } = useQuery({
    queryKey: ["income-transactions", fromDate, toDate, categoryFilter, methodFilter],
    queryFn: () =>
      incomeApi.transactions
        .list({
          from_date: fromDate || undefined,
          to_date: toDate || undefined,
          category_id: categoryFilter ? Number(categoryFilter) : undefined,
          payment_method: methodFilter || undefined,
          limit: 300,
        })
        .then((r) => r.data as IncomeTransaction[]),
  })

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ["income-transactions"] })
    queryClient.invalidateQueries({ queryKey: ["income-categories"] })
    queryClient.invalidateQueries({ queryKey: ["accountant-dashboard"] })
    queryClient.invalidateQueries({ queryKey: ["financial-balances"] })
  }
  const err = (e: unknown) => toast.error(apiErrorMessage(e, "Failed"))

  const save = useMutation({
    mutationFn: (data: unknown) =>
      editId ? incomeApi.transactions.update(editId, data) : incomeApi.transactions.create(data),
    onSuccess: () => {
      invalidate()
      setShowModal(false)
      setEditId(null)
      setForm(emptyForm)
      toast.success(editId ? "Income updated" : "Income recorded")
    },
    onError: err,
  })

  const remove = useMutation({
    mutationFn: (id: number) => incomeApi.transactions.delete(id),
    onSuccess: () => { invalidate(); toast.success("Income deleted") },
    onError: err,
  })

  const upload = useMutation({
    mutationFn: ({ id, file }: { id: number; file: File }) => incomeApi.transactions.uploadAttachment(id, file),
    onSuccess: () => { invalidate(); setAttachFor(null); toast.success("Attachment uploaded") },
    onError: err,
  })

  const total = (rows || []).reduce((sum, row) => sum + Number(row.amount), 0)

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">Income Management</h1>
          <p className="text-sm text-gray-500 mt-1">
            Other income received by the school - each entry posts to the ledger automatically
          </p>
        </div>
        {can("create_income") && (
          <Button onClick={() => { setEditId(null); setForm(emptyForm); setShowModal(true) }}>
            <Plus className="w-4 h-4 mr-2" /> Record Income
          </Button>
        )}
      </div>

      <div className="flex items-start gap-3 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">
        <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
        <span>
          Student fee payments belong to <strong>Fee Management</strong>. Never record the same payment
          in both places - fee collections create their own financial transaction on their own.
        </span>
      </div>

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <Card>
          <CardContent className="py-4">
            <p className="text-xs text-gray-500">Filtered income</p>
            <p className="text-xl font-bold text-green-600">{formatCurrency(total)}</p>
          </CardContent>
        </Card>
        {(categories || []).slice(0, 3).map((cat) => (
          <Card key={cat.id}>
            <CardContent className="py-4">
              <p className="text-xs text-gray-500 truncate">{cat.name}</p>
              <p className="text-xl font-bold">{formatCurrency(cat.total_amount)}</p>
              <p className="text-xs text-gray-400">{cat.transaction_count} transaction(s)</p>
            </CardContent>
          </Card>
        ))}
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
          <Select
            label="Method"
            options={[{ value: "", label: "All Methods" }, ...METHODS]}
            value={methodFilter}
            onChange={(e) => setMethodFilter(e.target.value)}
            className="w-full sm:w-44"
          />
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <TrendingUp className="w-5 h-5 text-green-600" />
            <h2 className="font-semibold">Other Income</h2>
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
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Method</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Reference</th>
                  <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Amount</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Received by</th>
                  <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {rows?.length ? (
                  rows.map((row) => (
                    <tr key={row.id} className="hover:bg-gray-50">
                      <td className="px-6 py-3 text-sm text-gray-500">{formatDate(row.income_date)}</td>
                      <td className="px-6 py-3 text-sm">{row.category_name || "-"}</td>
                      <td className="px-6 py-3 text-sm">{row.description}</td>
                      <td className="px-6 py-3 text-sm capitalize">{row.payment_method}</td>
                      <td className="px-6 py-3 text-sm font-mono text-gray-500">{row.reference || "-"}</td>
                      <td className="px-6 py-3 text-sm text-right font-medium text-green-600">{formatCurrency(row.amount)}</td>
                      <td className="px-6 py-3 text-sm text-gray-500">{row.received_by_name || "-"}</td>
                      <td className="px-6 py-3 text-right">
                        <div className="flex justify-end gap-1">
                          <Button
                            variant="ghost"
                            size="sm"
                            title={row.attachment ? "View attachment" : "Attach receipt"}
                            onClick={() => {
                              if (row.attachment) window.open(fileUrl(row.attachment) || "", "_blank")
                              else setAttachFor(row.id)
                            }}
                          >
                            <Paperclip className={`w-4 h-4 ${row.attachment ? "text-blue-600" : "text-gray-400"}`} />
                          </Button>
                          {can("update_income") && (
                            <Button
                              variant="ghost"
                              size="sm"
                              title="Edit"
                              onClick={() => {
                                setEditId(row.id)
                                setForm({
                                  income_category_id: String(row.income_category_id),
                                  income_date: row.income_date,
                                  description: row.description,
                                  amount: String(row.amount),
                                  payment_method: row.payment_method,
                                  reference: row.reference || "",
                                })
                                setShowModal(true)
                              }}
                            >
                              <Pencil className="w-4 h-4" />
                            </Button>
                          )}
                          {can("delete_income") && (
                            <Button
                              variant="ghost"
                              size="sm"
                              title="Delete"
                              onClick={() => {
                                if (confirm("Delete this income entry? The ledger keeps a reversal for audit.")) remove.mutate(row.id)
                              }}
                            >
                              <Trash2 className="w-4 h-4 text-red-500" />
                            </Button>
                          )}
                        </div>
                      </td>
                    </tr>
                  ))
                ) : (
                  <tr>
                    <td colSpan={8} className="px-6 py-10 text-center text-sm text-gray-500">
                      No other income recorded for this filter
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          )}
        </CardContent>
      </Card>

      <Modal open={showModal} onClose={() => setShowModal(false)} title={editId ? "Edit Income" : "Record Other Income"}>
        <form
          onSubmit={(e) => {
            e.preventDefault()
            save.mutate({
              income_category_id: Number(form.income_category_id),
              income_date: form.income_date,
              description: form.description,
              amount: Number(form.amount),
              payment_method: form.payment_method,
              reference: form.reference || null,
            })
          }}
          className="space-y-4"
        >
          <Select
            label="Category"
            options={(categories || []).map((c) => ({ value: c.id, label: c.name }))}
            placeholder="Select category"
            value={form.income_category_id}
            onChange={(e) => setForm((p) => ({ ...p, income_category_id: e.target.value }))}
            required
          />
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <Input label="Date" type="date" value={form.income_date} onChange={(e) => setForm((p) => ({ ...p, income_date: e.target.value }))} required />
            <Input label="Amount" type="number" min="0.01" step="0.01" value={form.amount} onChange={(e) => setForm((p) => ({ ...p, amount: e.target.value }))} required />
          </div>
          <Input label="Description" value={form.description} onChange={(e) => setForm((p) => ({ ...p, description: e.target.value }))} required />
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <Select label="Method" options={METHODS} value={form.payment_method} onChange={(e) => setForm((p) => ({ ...p, payment_method: e.target.value }))} />
            <Input label="Reference" value={form.reference} onChange={(e) => setForm((p) => ({ ...p, reference: e.target.value }))} />
          </div>
          <div className="flex justify-end gap-3 pt-2">
            <Button variant="secondary" type="button" onClick={() => setShowModal(false)}>Cancel</Button>
            <Button type="submit" loading={save.isPending}>{editId ? "Save" : "Record"}</Button>
          </div>
        </form>
      </Modal>

      <Modal open={attachFor !== null} onClose={() => setAttachFor(null)} title="Attach Supporting Slip">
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

export default function IncomePage() {
  return (
    <PermissionGate codename="view_income">
      <IncomePageInner />
    </PermissionGate>
  )
}
