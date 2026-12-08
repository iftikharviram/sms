"use client"

import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { feesApi, studentsApi, classesApi } from "@/lib/api"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import Select from "@/components/ui/select"
import { Modal } from "@/components/ui/modal"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { formatCurrency, formatDate, downloadBlob, apiErrorMessage, generateTransactionId } from "@/lib/utils"
import type { FeeLedger, FeeLedgerInvoice, Student, SchoolClass } from "@/lib/types"
import { CreditCard, FileDown, ReceiptText } from "lucide-react"
import { toast } from "sonner"
import { PermissionGate } from "@/components/permission-gate"
import { SearchableSelect } from "@/components/ui/searchable-select"

function FeeLedgerPageInner() {
  const queryClient = useQueryClient()
  const [studentId, setStudentId] = useState("")
  const [classFilter, setClassFilter] = useState("")
  const [sectionFilter, setSectionFilter] = useState("")
  const [showPaymentModal, setShowPaymentModal] = useState<number | null>(null)
  const [paymentForm, setPaymentForm] = useState({ amount_paid: "", payment_date: new Date().toISOString().split("T")[0], payment_method: "cash", transaction_id: "", reference_number: "" })

  const { data: classes } = useQuery({ queryKey: ["classes"], queryFn: () => classesApi.list({ limit: 200 }).then(r => r.data as SchoolClass[]) })
  const { data: students, isLoading } = useQuery({
    queryKey: ["students-all", classFilter, sectionFilter],
    queryFn: () => studentsApi.list({
      limit: 500,
      class_id: classFilter ? Number(classFilter) : undefined,
      section_id: sectionFilter ? Number(sectionFilter) : undefined,
    }).then(r => r.data as Student[]),
  })
  const { data: ledger } = useQuery({
    queryKey: ["fee-ledger", studentId],
    queryFn: () => feesApi.invoices.ledger(Number(studentId)).then(r => r.data as FeeLedger),
    enabled: !!studentId,
  })

  const selectedClass = (classes || []).find(c => String(c.id) === classFilter)
  const classOptions = (classes || []).map(c => ({ value: c.id, label: c.name }))
  const sectionOptions: { value: number; label: string }[] = selectedClass
    ? selectedClass.sections.map(s => ({ value: s.id, label: s.name }))
    : (classes || []).flatMap(c => c.sections.map(s => ({ value: s.id, label: `${c.name} — ${s.name}` })))
  const studentOptions = (students || []).map(s => ({ value: s.id, label: `${s.first_name} ${s.last_name} (${s.student_id})` }))

  const createPayment = useMutation({
    mutationFn: (data: unknown) => feesApi.payments.create(data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["fee-ledger", studentId] })
      queryClient.invalidateQueries({ queryKey: ["fee-invoices"] })
      setShowPaymentModal(null)
      toast.success("Payment recorded")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed")),
  })

  const downloadReceipt = (inv: FeeLedgerInvoice) => {
    feesApi.invoices.receiptPdf(inv.id)
      .then(res => downloadBlob(res.data, `receipt-${inv.invoice_number}.pdf`))
      .catch(err => toast.error(apiErrorMessage(err, "Download failed")))
  }

  const downloadFeeSlip = () => {
    feesApi.invoices.feeSlipPdf(Number(studentId))
      .then(res => downloadBlob(res.data, `fee-slip-${ledger?.student_no}.pdf`))
      .catch(err => toast.error(apiErrorMessage(err, "Download failed")))
  }

  if (isLoading) return <Spinner />

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold">Student Fee Ledger</h1>
      </div>

      <Card>
        <CardContent className="py-4">
          <div className="grid grid-cols-2 md:grid-cols-3 gap-4">
            <Select
              label="Class"
              options={classOptions}
              placeholder="All Classes"
              value={classFilter}
              onChange={e => {
                setClassFilter(e.target.value)
                setSectionFilter("")
                setStudentId("")
              }}
            />
            <Select
              label="Section"
              options={sectionOptions}
              placeholder="All Sections"
              value={sectionFilter}
              onChange={e => {
                setSectionFilter(e.target.value)
                setStudentId("")
              }}
            />
            <SearchableSelect
              label="Select Student"
              options={studentOptions}
              placeholder="Search by name or student ID..."
              emptyText={students?.length ? "No student matches that search" : "No students match the filters"}
              value={studentId}
              onChange={setStudentId}
            />
          </div>
        </CardContent>
      </Card>

      {ledger && (
        <>
          <div className="grid grid-cols-2 lg:grid-cols-3 gap-4">
            <Card><CardContent className="py-5"><p className="text-sm text-gray-500">Invoiced</p><p className="text-xl sm:text-2xl font-bold">{formatCurrency(ledger.total_invoiced)}</p></CardContent></Card>
            <Card><CardContent className="py-5"><p className="text-sm text-gray-500">Paid</p><p className="text-xl sm:text-2xl font-bold text-green-600">{formatCurrency(ledger.total_paid)}</p></CardContent></Card>
            <Card><CardContent className="py-5"><p className="text-sm text-gray-500">Outstanding</p><p className="text-xl sm:text-2xl font-bold text-red-600">{formatCurrency(ledger.total_due)}</p></CardContent></Card>
          </div>

          <Card>
            <CardHeader>
              <div className="flex items-center justify-between gap-3 flex-wrap">
                <h3 className="font-semibold">{ledger.student_name} <span className="text-gray-400 font-normal">({ledger.student_no})</span></h3>
                <div className="flex flex-wrap items-center gap-3">
                  <div className="flex gap-3 text-sm text-gray-500">
                    {ledger.class_name && <span>{ledger.class_name}</span>}
                    {ledger.session && <span>Session {ledger.session}</span>}
                  </div>
                  <Button variant="outline" size="sm" onClick={downloadFeeSlip}>
                    <ReceiptText className="w-4 h-4 mr-1" /> Fee Slip PDF
                  </Button>
                </div>
              </div>
            </CardHeader>
            <CardContent className="p-0 overflow-x-auto">
              <table className="w-full">
                <thead className="bg-gray-50 border-b">
                  <tr>
                    <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Fee Head</th>
                    <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Frequency</th>
                    <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Amount</th>
                    <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Invoiced</th>
                    <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Paid</th>
                    <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Due</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {ledger.rows.map(row => (
                    <tr key={row.fee_head_id} className="hover:bg-gray-50">
                      <td className="px-6 py-4 text-sm font-medium">{row.fee_head_name}</td>
                      <td className="px-6 py-4 text-sm"><Badge variant={row.frequency === "monthly" ? "info" : "neutral"}>{row.frequency}</Badge></td>
                      <td className="px-6 py-4 text-sm text-right">{formatCurrency(row.amount)}</td>
                      <td className="px-6 py-4 text-sm text-right">{formatCurrency(row.invoiced)}</td>
                      <td className="px-6 py-4 text-sm text-right">{formatCurrency(row.paid)}</td>
                      <td className="px-6 py-4 text-sm text-right font-medium text-red-600">{formatCurrency(row.due)}</td>
                    </tr>
                  ))}
                  <tr className="bg-gray-50 font-semibold">
                    <td className="px-6 py-4 text-sm" colSpan={4}>Total</td>
                    <td className="px-6 py-4 text-sm text-right">{formatCurrency(ledger.total_paid)}</td>
                    <td className="px-6 py-4 text-sm text-right text-red-600">{formatCurrency(ledger.total_due)}</td>
                  </tr>
                </tbody>
              </table>
            </CardContent>
          </Card>

          <Card>
            <CardHeader><h3 className="font-semibold">Invoices</h3></CardHeader>
            <CardContent className="p-0 overflow-x-auto">
              <table className="w-full">
                <thead className="bg-gray-50 border-b">
                  <tr>
                    <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Invoice</th>
                    <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Head</th>
                    <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Period</th>
                    <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Amount</th>
                    <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Paid</th>
                    <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Balance</th>
                    <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Due Date</th>
                    <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Status</th>
                    <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {ledger.rows.flatMap(row => row.invoices || []).map(inv => (
                    <tr key={inv.id} className="hover:bg-gray-50">
                      <td className="px-6 py-4 text-sm font-mono">{inv.invoice_number}</td>
                      <td className="px-6 py-4 text-sm">{inv.fee_head_name}</td>
                      <td className="px-6 py-4 text-sm">{inv.period}</td>
                      <td className="px-6 py-4 text-sm text-right">{formatCurrency(inv.amount)}</td>
                      <td className="px-6 py-4 text-sm text-right">{formatCurrency(inv.paid_amount)}</td>
                      <td className="px-6 py-4 text-sm text-right font-medium">{formatCurrency(inv.balance)}</td>
                      <td className="px-6 py-4 text-sm">{formatDate(inv.due_date)}</td>
                      <td className="px-6 py-4">
                        <Badge variant={inv.status === "paid" ? "success" : inv.status === "partially_paid" ? "warning" : "danger"}>{inv.status.replace("_", " ")}</Badge>
                      </td>
                      <td className="px-6 py-4 text-right">
                        <div className="flex justify-end gap-1">
                          <Button variant="ghost" size="sm" onClick={() => downloadReceipt(inv)} title="Download receipt PDF">
                            <FileDown className="w-4 h-4 text-blue-600" />
                          </Button>
                          <Button variant="ghost" size="sm" onClick={() => { setShowPaymentModal(inv.id); setPaymentForm(p => ({ ...p, amount_paid: String(inv.balance), transaction_id: generateTransactionId() })) }} disabled={inv.status === "paid"}>
                            <CreditCard className="w-4 h-4" />
                          </Button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </CardContent>
          </Card>
        </>
      )}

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

export default function FeeLedgerPage() {
  return (
    <PermissionGate codename="view_feeinvoice">
      <FeeLedgerPageInner />
    </PermissionGate>
  )
}
