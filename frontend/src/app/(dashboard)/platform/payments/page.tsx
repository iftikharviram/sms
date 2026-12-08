"use client"

import { useState } from "react"
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query"
import { platformApi } from "@/lib/api"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import Select from "@/components/ui/select"
import { Modal } from "@/components/ui/modal"
import { Spinner } from "@/components/ui/spinner"
import { PermissionGate } from "@/components/permission-gate"
import { apiErrorMessage, formatCurrency, formatDate } from "@/lib/utils"
import type { PlatformInvoice, PlatformPayment } from "@/lib/types"
import { Banknote, Plus, X } from "lucide-react"
import { toast } from "sonner"

const METHODS = [
  { value: "cash", label: "Cash" },
  { value: "bank", label: "Bank" },
  { value: "card", label: "Card" },
  { value: "cheque", label: "Cheque" },
]

type PaymentForm = {
  invoice_id: string
  amount: string
  method: string
  reference: string
  paid_at: string
  notes: string
}

const emptyForm: PaymentForm = {
  invoice_id: "",
  amount: "",
  method: "bank",
  reference: "",
  paid_at: new Date().toISOString().slice(0, 10),
  notes: "",
}

/**
 * Money received against invoices. One accepted payment settles its invoice
 * in full (overpaying is refused), and payments are never deleted - this
 * page is the platform's cash ledger.
 */
function PaymentsPageInner() {
  const queryClient = useQueryClient()
  const [methodFilter, setMethodFilter] = useState("")
  const [showModal, setShowModal] = useState(false)
  const [form, setForm] = useState<PaymentForm>(emptyForm)

  const paymentsQuery = useQuery({
    queryKey: ["platform-payments", methodFilter],
    queryFn: () =>
      platformApi.payments
        .list(methodFilter ? { method: methodFilter } : undefined)
        .then((r) => r.data as PlatformPayment[]),
  })

  // Unpaid invoices are the payment form's choices.
  const openInvoicesQuery = useQuery({
    queryKey: ["platform-invoices", "open-for-payment"],
    queryFn: async () => {
      const [pending, overdue] = await Promise.all([
        platformApi.invoices.list({ status: "pending" }),
        platformApi.invoices.list({ status: "overdue" }),
      ])
      const rows = [...(pending.data as PlatformInvoice[]), ...(overdue.data as PlatformInvoice[])]
      // Overdue is a subset of pending-by-status naming; dedupe by id.
      return Array.from(new Map(rows.map((i) => [i.id, i])).values())
    },
    enabled: showModal,
  })

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ["platform-payments"] })
    queryClient.invalidateQueries({ queryKey: ["platform-invoices"] })
    queryClient.invalidateQueries({ queryKey: ["platform-dashboard"] })
  }

  const createPayment = useMutation({
    mutationFn: () =>
      platformApi.payments.create({
        invoice_id: Number(form.invoice_id),
        amount: Number(form.amount),
        method: form.method,
        reference: form.reference.trim() || null,
        paid_at: form.paid_at,
        notes: form.notes.trim() || null,
      }),
    onSuccess: () => {
      invalidate()
      setShowModal(false)
      setForm(emptyForm)
      toast.success("Payment recorded - the invoice is settled")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to record payment")),
  })

  function submit(e: React.FormEvent) {
    e.preventDefault()
    if (!form.invoice_id) {
      toast.error("Pick the invoice this payment settles")
      return
    }
    const amount = Number(form.amount)
    if (!Number.isFinite(amount) || amount <= 0) {
      toast.error("Amount must be more than 0")
      return
    }
    createPayment.mutate()
  }

  const payments = paymentsQuery.data ?? []
  const openInvoices = openInvoicesQuery.data ?? []
  const total = payments.reduce((sum, p) => sum + p.amount, 0)

  if (paymentsQuery.isLoading) return <Spinner />

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <div>
          <h1 className="text-2xl font-bold">Payments</h1>
          <p className="text-sm text-gray-500 mt-1">
            Money received against invoices - one payment settles its invoice. Payments are history: they are
            never edited or deleted, so the ledger stays trustworthy.
          </p>
        </div>
        <Button
          onClick={() => {
            setForm(emptyForm)
            setShowModal(true)
          }}
        >
          <Plus className="w-4 h-4 mr-2" /> Record Payment
        </Button>
      </div>

      <Card>
        <CardHeader className="flex flex-row items-center justify-between gap-3 flex-wrap">
          <div className="flex items-center gap-2">
            <Banknote className="w-5 h-5 text-emerald-600" />
            <h2 className="font-semibold">Cash Ledger</h2>
            <Badge variant="success">{formatCurrency(total)} received</Badge>
          </div>
          <Select
            aria-label="Filter by method"
            options={[{ value: "", label: "All methods" }, ...METHODS]}
            value={methodFilter}
            onChange={(e) => setMethodFilter(e.target.value)}
            className="w-44"
          />
        </CardHeader>
        <CardContent className="p-0">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[820px]">
              <thead className="bg-gray-50 border-b">
                <tr>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Paid On</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">School</th>
                  <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Amount</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Method</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Reference</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Recorded By</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {payments.map((p) => (
                  <tr key={p.id} className="hover:bg-gray-50">
                    <td className="px-6 py-3 text-sm text-gray-600">{formatDate(p.paid_at)}</td>
                    <td className="px-6 py-3">
                      <p className="text-sm font-medium">{p.school_name}</p>
                      <p className="text-xs text-gray-500">invoice #{p.invoice_id}</p>
                    </td>
                    <td className="px-6 py-3 text-sm font-medium text-right">{formatCurrency(p.amount)}</td>
                    <td className="px-6 py-3">
                      <Badge variant="info">{p.method_label}</Badge>
                    </td>
                    <td className="px-6 py-3 text-sm text-gray-600 font-mono">{p.reference || "-"}</td>
                    <td className="px-6 py-3 text-sm text-gray-600">{p.recorded_by_name ?? "-"}</td>
                  </tr>
                ))}
                {payments.length === 0 && (
                  <tr>
                    <td colSpan={6} className="px-6 py-12 text-center text-sm text-gray-400">
                      <Banknote className="w-8 h-8 mx-auto mb-2 text-gray-300" />
                      No payments yet - record the first one against an unpaid invoice.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </CardContent>
      </Card>

      <Modal open={showModal} onClose={() => setShowModal(false)} title="Record Payment">
        <form onSubmit={submit} className="space-y-4">
          <Select
            label="Invoice to settle"
            options={openInvoices.map((i) => ({
              value: i.id,
              label: `${i.school_name} - ${i.period_label} - ${formatCurrency(i.amount)} (${i.status_label})`,
            }))}
            placeholder={openInvoicesQuery.isLoading ? "Loading unpaid invoices..." : "Pick an invoice"}
            value={form.invoice_id}
            onChange={(e) => {
              const inv = openInvoices.find((i) => i.id === Number(e.target.value))
              setForm((p) => ({
                ...p,
                invoice_id: e.target.value,
                // Pre-fill the full amount; typing over it stays (but the
                // API refuses anything above the invoice total).
                amount: inv ? String(inv.amount) : p.amount,
              }))
            }}
            required
          />
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <Input
              label="Amount"
              type="number"
              min={0}
              step="0.01"
              value={form.amount}
              onChange={(e) => setForm((p) => ({ ...p, amount: e.target.value }))}
              placeholder="0.00"
              required
            />
            <Select
              label="Method"
              options={METHODS}
              value={form.method}
              onChange={(e) => setForm((p) => ({ ...p, method: e.target.value }))}
            />
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <Input
              label="Paid On"
              type="date"
              value={form.paid_at}
              onChange={(e) => setForm((p) => ({ ...p, paid_at: e.target.value }))}
              required
            />
            <Input
              label="Reference"
              value={form.reference}
              onChange={(e) => setForm((p) => ({ ...p, reference: e.target.value }))}
              placeholder="e.g. bank txn ID"
            />
          </div>
          <div>
            <label htmlFor="pay-notes" className="block text-sm font-medium text-gray-700 mb-1">
              Notes
            </label>
            <textarea
              id="pay-notes"
              rows={2}
              value={form.notes}
              onChange={(e) => setForm((p) => ({ ...p, notes: e.target.value }))}
              className="block w-full rounded-lg border border-gray-300 px-3 py-2 text-sm shadow-sm focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500"
            />
          </div>
          <p className="text-xs text-gray-500 -mt-2">
            One payment settles the invoice in full; paying more than the invoice owes is refused.
          </p>
          <div className="flex justify-end gap-3 pt-2">
            <Button variant="secondary" type="button" onClick={() => setShowModal(false)}>
              <X className="w-3 h-3 mr-1" /> Cancel
            </Button>
            <Button type="submit" loading={createPayment.isPending}>
              Record Payment
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  )
}

export default function PaymentsPage() {
  return (
    <PermissionGate superOnly>
      <PaymentsPageInner />
    </PermissionGate>
  )
}
