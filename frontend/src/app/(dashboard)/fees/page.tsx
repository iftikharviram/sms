"use client"

import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { feesApi, studentsApi, classesApi } from "@/lib/api"
import { usePermission } from "@/lib/auth"
import { StudentFeeView } from "@/components/fees/student-fee-view"
import { BillingRuns } from "@/components/fees/billing-runs"
import { Card, CardContent } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import Select from "@/components/ui/select"
import { Modal } from "@/components/ui/modal"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { formatCurrency, formatDate, downloadBlob, apiErrorMessage, generateTransactionId } from "@/lib/utils"
import type { FeeInvoice, FeeType, Student, SchoolClass } from "@/lib/types"
import { Plus, Search, CreditCard, FileDown } from "lucide-react"
import Link from "next/link"
import { toast } from "sonner"
import { PermissionGate } from "@/components/permission-gate"
import { SearchableSelect } from "@/components/ui/searchable-select"

function StaffFeesPage() {
  const queryClient = useQueryClient()
  const { can } = usePermission()
  const [search, setSearch] = useState("")
  const [statusFilter, setStatusFilter] = useState("")
  const [classFilter, setClassFilter] = useState("")
  const [sectionFilter, setSectionFilter] = useState("")
  const [showInvoiceModal, setShowInvoiceModal] = useState(false)
  const [showPaymentModal, setShowPaymentModal] = useState<number | null>(null)
  const [invoiceForm, setInvoiceForm] = useState({ student_id: "", fee_type_id: "", amount: "", due_date: "", notes: "" })
  const [paymentForm, setPaymentForm] = useState({ amount_paid: "", payment_date: new Date().toISOString().split("T")[0], payment_method: "cash", transaction_id: "", reference_number: "" })

  const { data: invoices, isLoading } = useQuery({
    queryKey: ["fee-invoices", statusFilter, classFilter, sectionFilter],
    queryFn: () => feesApi.invoices.list({
      status: statusFilter || undefined,
      class_id: classFilter ? Number(classFilter) : undefined,
      section_id: sectionFilter ? Number(sectionFilter) : undefined,
      limit: 200,
    }).then(r => r.data as FeeInvoice[]),
  })

  const { data: students } = useQuery({ queryKey: ["students-all"], queryFn: () => studentsApi.list({ limit: 500 }).then(r => r.data as Student[]) })
  const { data: feeTypes } = useQuery({ queryKey: ["fee-types"], queryFn: () => feesApi.types.list().then(r => r.data as FeeType[]) })
  const { data: classes } = useQuery({ queryKey: ["classes"], queryFn: () => classesApi.list({ limit: 200 }).then(r => r.data as SchoolClass[]) })

  const selectedClass = (classes || []).find(c => String(c.id) === classFilter)
  const classOptions = [{ value: "", label: "All Classes" }, ...(classes || []).map(c => ({ value: c.id, label: c.name }))]
  const sectionOptions: { value: number | ""; label: string }[] = selectedClass
    ? [{ value: "", label: "All Sections" }, ...selectedClass.sections.map(s => ({ value: s.id, label: s.name }))]
    : [
        { value: "", label: "All Sections" },
        ...(classes || []).flatMap(c => c.sections.map(s => ({ value: s.id, label: `${c.name} — ${s.name}` }))),
      ]

  const createInvoice = useMutation({
    mutationFn: (data: unknown) => feesApi.invoices.create(data),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ["fee-invoices"] }); setShowInvoiceModal(false); toast.success("Invoice created") },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed")),
  })

  const createPayment = useMutation({
    mutationFn: (data: unknown) => feesApi.payments.create(data),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ["fee-invoices"] }); setShowPaymentModal(null); toast.success("Payment recorded") },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed")),
  })

  const deleteInvoice = useMutation({
    mutationFn: (id: number) => feesApi.invoices.delete(id),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ["fee-invoices"] }); toast.success("Invoice deleted") },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed")),
  })

  const generateMonthly = useMutation({
    mutationFn: () => feesApi.invoices.generateMonthly(),
    onSuccess: (res) => {
      queryClient.invalidateQueries({ queryKey: ["fee-invoices"] })
      queryClient.invalidateQueries({ queryKey: ["school-settings", "billing-runs"] })
      toast.success(`${res.data.created} monthly invoice(s) generated`)
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed")),
  })

  const downloadReceipt = (inv: FeeInvoice) => {
    feesApi.invoices.receiptPdf(inv.id)
      .then(res => downloadBlob(res.data, `receipt-${inv.invoice_number}.pdf`))
      .catch(err => toast.error(apiErrorMessage(err, "Download failed")))
  }

  if (isLoading) return <Spinner />

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <h1 className="text-2xl font-bold">Fee Management</h1>
        <div className="flex gap-3 flex-wrap">
          {can("view_feeassignment") && (
            <Link href="/fees/setup"><Button variant="outline">Setup</Button></Link>
          )}
          <Link href="/fees/ledger"><Button variant="outline">Ledger</Button></Link>
          <Link href="/fees/challans"><Button variant="outline">Challans</Button></Link>
          {can("generate_feeinvoice") && (
            <Button variant="outline" onClick={() => generateMonthly.mutate()} loading={generateMonthly.isPending}>
              Generate Monthly
            </Button>
          )}
          {can("create_feeinvoice") && (
            <Button onClick={() => setShowInvoiceModal(true)}><Plus className="w-4 h-4 mr-2" /> New Invoice</Button>
          )}
        </div>
      </div>

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <Card><CardContent className="py-5"><p className="text-sm text-gray-500">Total Invoices</p><p className="text-xl sm:text-2xl font-bold">{invoices?.length || 0}</p></CardContent></Card>
        <Card><CardContent className="py-5"><p className="text-sm text-gray-500">Total Amount</p><p className="text-xl sm:text-2xl font-bold">{formatCurrency(invoices?.reduce((s, i) => s + i.amount, 0) || 0)}</p></CardContent></Card>
        <Card><CardContent className="py-5"><p className="text-sm text-gray-500">Collected</p><p className="text-xl sm:text-2xl font-bold text-green-600">{formatCurrency(invoices?.reduce((s, i) => s + i.paid_amount, 0) || 0)}</p></CardContent></Card>
        <Card><CardContent className="py-5"><p className="text-sm text-gray-500">Outstanding</p><p className="text-xl sm:text-2xl font-bold text-red-600">{formatCurrency(invoices?.reduce((s, i) => s + (i.amount - i.paid_amount), 0) || 0)}</p></CardContent></Card>
      </div>

      <BillingRuns />

      <div className="flex gap-4 flex-wrap">
        <div className="relative flex-1 max-w-sm">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
          <input className="pl-10 pr-4 py-2 w-full border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500" placeholder="Search invoices..." value={search} onChange={e => setSearch(e.target.value)} />
        </div>
        <Select options={[{ value: "", label: "All Status" }, { value: "pending", label: "Pending" }, { value: "paid", label: "Paid" }, { value: "partially_paid", label: "Partially Paid" }, { value: "overdue", label: "Overdue" }]} value={statusFilter} onChange={e => setStatusFilter(e.target.value)} className="w-full sm:w-48" />
        <Select
          options={classOptions}
          value={classFilter}
          onChange={e => { setClassFilter(e.target.value); setSectionFilter("") }}
          className="w-full sm:w-48"
          aria-label="Filter by class"
        />
        <Select
          options={sectionOptions}
          value={sectionFilter}
          onChange={e => setSectionFilter(e.target.value)}
          className="w-full sm:w-48"
          aria-label="Filter by section"
        />
      </div>

      <Card>
        <CardContent className="p-0 overflow-x-auto">
          <table className="w-full">
            <thead className="bg-gray-50 border-b">
              <tr>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Invoice</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Student</th>
                <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Amount</th>
                <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Paid</th>
                <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Balance</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Due Date</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Status</th>
                <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {invoices
                ?.filter(inv => !search || inv.invoice_number.toLowerCase().includes(search.toLowerCase()) || (inv.student_name || "").toLowerCase().includes(search.toLowerCase()))
                .map(inv => (
                <tr key={inv.id} className="hover:bg-gray-50">
                  <td className="px-6 py-4 text-sm font-mono">{inv.invoice_number}</td>
                  <td className="px-6 py-4 text-sm">{inv.student_name || "-"}</td>
                  <td className="px-6 py-4 text-sm text-right">{formatCurrency(inv.amount)}</td>
                  <td className="px-6 py-4 text-sm text-right">{formatCurrency(inv.paid_amount)}</td>
                  <td className="px-6 py-4 text-sm text-right font-medium">{formatCurrency(inv.balance)}</td>
                  <td className="px-6 py-4 text-sm">{formatDate(inv.due_date)}</td>
                  <td className="px-6 py-4">
                    <Badge variant={inv.status === "paid" ? "success" : inv.status === "overdue" ? "danger" : inv.status === "partially_paid" ? "warning" : "danger"}>{inv.status.replace("_", " ")}</Badge>
                  </td>
                  <td className="px-6 py-4 text-right">
                    <div className="flex justify-end gap-2">
                      <Button variant="ghost" size="sm" onClick={() => downloadReceipt(inv)} title="Download receipt PDF">
                        <FileDown className="w-4 h-4 text-blue-600" />
                      </Button>
                      {can("create_feepayment") && (
                        <Button variant="ghost" size="sm" onClick={() => { setShowPaymentModal(inv.id); setPaymentForm(p => ({ ...p, amount_paid: (inv.amount - inv.paid_amount).toString(), transaction_id: generateTransactionId() })) }} disabled={inv.status === "paid"} title="Record payment">
                          <CreditCard className="w-4 h-4" />
                        </Button>
                      )}
                      {can("delete_feeinvoice") && (
                        <Button variant="ghost" size="sm" onClick={() => { if (confirm("Delete this invoice? This cannot be undone.")) deleteInvoice.mutate(inv.id) }} disabled={inv.status === "paid"} title="Delete invoice">X</Button>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </CardContent>
      </Card>

      <Modal open={showInvoiceModal} onClose={() => setShowInvoiceModal(false)} title="New Invoice">
        <form onSubmit={e => { e.preventDefault(); createInvoice.mutate({ ...invoiceForm, student_id: Number(invoiceForm.student_id), fee_type_id: Number(invoiceForm.fee_type_id), amount: Number(invoiceForm.amount) }) }} className="space-y-4">
          <SearchableSelect
            label="Student"
            options={students?.map(s => ({ value: s.id, label: `${s.first_name} ${s.last_name} (${s.student_id})` })) || []}
            placeholder="Search by name or student ID..."
            emptyText={students?.length ? "No student matches that search" : "No students match the filters"}
            value={invoiceForm.student_id}
            onChange={v => setInvoiceForm(p => ({ ...p, student_id: v }))}
            required
          />
          <Select label="Fee Type" options={feeTypes?.map(ft => ({ value: ft.id, label: `${ft.name} (${formatCurrency(ft.amount)})` })) || []} placeholder="Select" value={invoiceForm.fee_type_id} onChange={e => setInvoiceForm(p => ({ ...p, fee_type_id: e.target.value }))} required />
          <Input label="Amount" type="number" value={invoiceForm.amount} onChange={e => setInvoiceForm(p => ({ ...p, amount: e.target.value }))} required />
          <Input label="Due Date" type="date" value={invoiceForm.due_date} onChange={e => setInvoiceForm(p => ({ ...p, due_date: e.target.value }))} required />
          <Input label="Notes" value={invoiceForm.notes} onChange={e => setInvoiceForm(p => ({ ...p, notes: e.target.value }))} />
          <div className="flex justify-end gap-3 pt-2">
            <Button variant="secondary" type="button" onClick={() => setShowInvoiceModal(false)}>Cancel</Button>
            <Button type="submit" loading={createInvoice.isPending}>Create</Button>
          </div>
        </form>
      </Modal>

      <Modal open={showPaymentModal !== null} onClose={() => setShowPaymentModal(null)} title="Record Payment">
        <form onSubmit={e => { e.preventDefault(); createPayment.mutate({ ...paymentForm, invoice_id: showPaymentModal, amount_paid: Number(paymentForm.amount_paid) }) }} className="space-y-4">
          <Input label="Amount" type="number" value={paymentForm.amount_paid} onChange={e => setPaymentForm(p => ({ ...p, amount_paid: e.target.value }))} required />
          <Input label="Payment Date" type="date" value={paymentForm.payment_date} onChange={e => setPaymentForm(p => ({ ...p, payment_date: e.target.value }))} required />
          <Select label="Method" options={[{ value: "cash", label: "Cash" }, { value: "online", label: "Online" }, { value: "cheque", label: "Cheque" }, { value: "bank_transfer", label: "Bank Transfer" }]} value={paymentForm.payment_method} onChange={e => setPaymentForm(p => ({ ...p, payment_method: e.target.value }))} />
          <Input label="Transaction ID" value={paymentForm.transaction_id} onChange={e => setPaymentForm(p => ({ ...p, transaction_id: e.target.value }))} />
          <div className="flex justify-end gap-3 pt-2">
            <Button variant="secondary" type="button" onClick={() => setShowPaymentModal(null)}>Cancel</Button>
            <Button type="submit" loading={createPayment.isPending}>Record</Button>
          </div>
        </form>
      </Modal>
    </div>
  )
}

function FeesPageInner() {
  const { isSelfService } = usePermission()
  if (isSelfService) return <StudentFeeView />
  return <StaffFeesPage />
}

export default function FeesPage() {
  return (
    <PermissionGate codename="view_feeinvoice" allowSelfService>
      <FeesPageInner />
    </PermissionGate>
  )
}
