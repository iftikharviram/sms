"use client"

import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query"
import { useMemo, useState } from "react"
import { feesApi, classesApi } from "@/lib/api"
import { Card, CardContent } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import Select from "@/components/ui/select"
import { Modal } from "@/components/ui/modal"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { formatCurrency, formatDate, downloadBlob, apiErrorMessage } from "@/lib/utils"
import type { FeeChallan, FeeChallanSummary, FeeChallanBulkResult, SchoolClass } from "@/lib/types"
import { Search, FileDown, PlusCircle, Banknote, Ban, RefreshCw } from "lucide-react"
import Link from "next/link"
import { toast } from "sonner"
import { PermissionGate } from "@/components/permission-gate"

const currentPeriod = () => new Date().toISOString().slice(0, 7)

const statusVariant = (status: string): "success" | "warning" | "danger" | "info" =>
  status === "paid" ? "success" : status === "partially_paid" ? "warning" : status === "cancelled" ? "info" : "danger"

function FeeChallansPageInner() {
  const queryClient = useQueryClient()
  const [period, setPeriod] = useState(currentPeriod())
  const [search, setSearch] = useState("")
  const [statusFilter, setStatusFilter] = useState("")
  const [classFilter, setClassFilter] = useState("")
  const [showBulkModal, setShowBulkModal] = useState(false)
  const [settleFor, setSettleFor] = useState<FeeChallan | null>(null)
  const [cancelFor, setCancelFor] = useState<FeeChallan | null>(null)
  const [settleForm, setSettleForm] = useState({ amount: "", payment_method: "cash", payment_date: new Date().toISOString().split("T")[0], transaction_id: "" })
  const [cancelReason, setCancelReason] = useState("")

  const { data: challans, isLoading } = useQuery({
    queryKey: ["fee-challans", period, statusFilter, classFilter],
    queryFn: () => feesApi.challans.list({
      period,
      status_filter: statusFilter || undefined,
      class_id: classFilter ? Number(classFilter) : undefined,
      limit: 500,
    }).then(r => r.data as FeeChallan[]),
  })

  const { data: summary } = useQuery({
    queryKey: ["fee-challans-summary", period],
    queryFn: () => feesApi.challans.summary(period).then(r => r.data as FeeChallanSummary),
  })

  const { data: classes } = useQuery({
    queryKey: ["classes"],
    queryFn: () => classesApi.list({ limit: 200 }).then(r => r.data as SchoolClass[]),
  })

  const { data: gateway } = useQuery({
    queryKey: ["gateway-health"],
    queryFn: () => feesApi.challans.gatewayHealth().then(r => r.data as { gateway: string; simulator: boolean; onebill_configured: boolean }),
  })

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ["fee-challans"] })
    queryClient.invalidateQueries({ queryKey: ["fee-challans-summary"] })
    queryClient.invalidateQueries({ queryKey: ["fee-invoices"] })
  }

  const generateBulk = useMutation({
    mutationFn: (data: { period: string; class_id?: number | null }) => feesApi.challans.generateBulk(data),
    onSuccess: (res) => {
      const result = res.data as FeeChallanBulkResult
      invalidate()
      setShowBulkModal(false)
      toast.success(`${result.created} challan(s) created, ${result.updated} refreshed, ${result.skipped} student(s) skipped`)
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Generation failed")),
  })

  const settle = useMutation({
    mutationFn: ({ id, data }: { id: number; data: unknown }) => feesApi.challans.settle(id, data as never),
    onSuccess: () => { invalidate(); setSettleFor(null); toast.success("Challan settled") },
    onError: (err) => toast.error(apiErrorMessage(err, "Settlement failed")),
  })

  const cancel = useMutation({
    mutationFn: ({ id, reason }: { id: number; reason: string }) => feesApi.challans.cancel(id, reason),
    onSuccess: () => { invalidate(); setCancelFor(null); setCancelReason(""); toast.success("Challan cancelled") },
    onError: (err) => toast.error(apiErrorMessage(err, "Cancel failed")),
  })

  const inquiry = useMutation({
    mutationFn: (id: number) => feesApi.challans.inquiry(id),
    onSuccess: (res) => {
      invalidate()
      const body = res.data
      toast.success(body.settled ? "Bank reports PAID — database updated" : `Gateway status: ${body.gateway_status}`)
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Inquiry failed")),
  })

  const simulate = useMutation({
    mutationFn: (psid: string) => feesApi.challans.simulatePayment(psid),
    onSuccess: () => { invalidate(); toast.success("Simulated bank payment received") },
    onError: (err) => toast.error(apiErrorMessage(err, "Simulation failed")),
  })

  const downloadPdf = (challan: FeeChallan) => {
    feesApi.challans.pdf(challan.id)
      .then(res => downloadBlob(res.data, `challan-${challan.challan_number}-${challan.psid}.pdf`))
      .catch(err => toast.error(apiErrorMessage(err, "Download failed")))
  }

  const visible = useMemo(() => {
    const needle = search.trim().toLowerCase()
    return (challans || []).filter(c =>
      !needle ||
      c.psid.includes(needle) ||
      c.challan_number.toLowerCase().includes(needle) ||
      (c.student_name || "").toLowerCase().includes(needle) ||
      (c.student_no || "").toLowerCase().includes(needle)
    )
  }, [challans, search])

  const classOptions = [{ value: "", label: "All Classes" }, ...(classes || []).map(c => ({ value: c.id, label: c.name }))]

  if (isLoading) return <Spinner />

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold">Fee Challans (PSID)</h1>
          <p className="text-sm text-gray-500">3-copy bank voucher — one challan per student per month with a unique 15-digit PSID</p>
        </div>
        <div className="flex gap-3">
          <Link href="/fees"><Button variant="outline">Back to Fees</Button></Link>
          <Button variant="outline" onClick={() => setShowBulkModal(true)}><PlusCircle className="w-4 h-4 mr-2" />Generate</Button>
        </div>
      </div>

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <Card><CardContent className="py-5"><p className="text-sm text-gray-500">Challans</p><p className="text-xl sm:text-2xl font-bold">{summary?.count ?? 0}</p></CardContent></Card>
        <Card><CardContent className="py-5"><p className="text-sm text-gray-500">Total Billed</p><p className="text-xl sm:text-2xl font-bold">{formatCurrency(summary?.total_amount || 0)}</p></CardContent></Card>
        <Card><CardContent className="py-5"><p className="text-sm text-gray-500">Collected</p><p className="text-xl sm:text-2xl font-bold text-green-600">{formatCurrency(summary?.collected || 0)}</p></CardContent></Card>
        <Card><CardContent className="py-5"><p className="text-sm text-gray-500">Outstanding</p><p className="text-xl sm:text-2xl font-bold text-red-600">{formatCurrency(summary?.outstanding || 0)}</p></CardContent></Card>
      </div>

      {gateway && (
        <div className="text-xs text-gray-500 flex flex-wrap gap-4">
          <span>Gateway: <b className="uppercase">{gateway.gateway}</b></span>
          <span>Simulator: <b>{gateway.simulator ? "ON" : "OFF"}</b></span>
          <span>1Bill configured: <b>{gateway.onebill_configured ? "yes" : "no"}</b></span>
        </div>
      )}

      <div className="flex flex-wrap gap-4 items-end">
        <Input label="Billing Period" type="month" value={period} onChange={e => setPeriod(e.target.value)} className="w-44" />
        <Select options={[{ value: "", label: "All Status" }, { value: "pending", label: "Pending" }, { value: "partially_paid", label: "Partially Paid" }, { value: "paid", label: "Paid" }, { value: "cancelled", label: "Cancelled" }]} value={statusFilter} onChange={e => setStatusFilter(e.target.value)} className="w-48" aria-label="Filter by status" />
        <Select options={classOptions} value={classFilter} onChange={e => setClassFilter(e.target.value)} className="w-48" aria-label="Filter by class" />
        <div className="relative flex-1 min-w-[16rem] max-w-sm">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
          <input className="pl-10 pr-4 py-2 w-full border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500" placeholder="Search PSID, challan no, student..." value={search} onChange={e => setSearch(e.target.value)} />
        </div>
      </div>

      <Card>
        <CardContent className="p-0 overflow-x-auto">
          <table className="w-full">
            <thead className="bg-gray-50 border-b">
              <tr>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Challan</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">PSID</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Student</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Class</th>
                <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Amount</th>
                <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Paid</th>
                <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Balance</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Due</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Status</th>
                <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {visible.length === 0 && (
                <tr><td colSpan={10} className="px-6 py-10 text-center text-sm text-gray-500">No challans for this period. Use Generate to issue vouchers for every student with unpaid invoices.</td></tr>
              )}
              {visible.map(c => (
                <tr key={c.id} className="hover:bg-gray-50">
                  <td className="px-6 py-4 text-sm font-mono whitespace-nowrap">{c.challan_number}</td>
                  <td className="px-6 py-4 text-sm font-mono font-bold tracking-wide whitespace-nowrap">{c.psid}</td>
                  <td className="px-6 py-4 text-sm whitespace-nowrap">{c.student_name || "-"}<div className="text-xs text-gray-400">{c.student_no}</div></td>
                  <td className="px-6 py-4 text-sm whitespace-nowrap">{c.class_name || "-"}{c.section_name ? ` — ${c.section_name}` : ""}</td>
                  <td className="px-6 py-4 text-sm text-right">{formatCurrency(c.amount)}</td>
                  <td className="px-6 py-4 text-sm text-right text-green-600">{formatCurrency(c.paid_amount)}</td>
                  <td className="px-6 py-4 text-sm text-right font-medium">{formatCurrency(c.balance)}</td>
                  <td className="px-6 py-4 text-sm whitespace-nowrap">{formatDate(c.due_date)}</td>
                  <td className="px-6 py-4"><Badge variant={statusVariant(c.status)}>{c.status.replace("_", " ")}</Badge></td>
                  <td className="px-6 py-4 text-right">
                    <div className="flex justify-end gap-2">
                      <Button variant="ghost" size="sm" onClick={() => downloadPdf(c)} title="Download 3-copy challan PDF">
                        <FileDown className="w-4 h-4 text-blue-600" />
                      </Button>
                      <Button variant="ghost" size="sm" onClick={() => inquiry.mutate(c.id)} title="Ask the bank about this PSID" disabled={c.status === "cancelled"}>
                        <RefreshCw className={`w-4 h-4 text-indigo-600 ${inquiry.isPending ? "animate-spin" : ""}`} />
                      </Button>
                      <Button variant="ghost" size="sm" onClick={() => { setSettleFor(c); setSettleForm(p => ({ ...p, amount: String(c.balance) })) }} disabled={c.status !== "pending" && c.status !== "partially_paid"} title="Record payment">
                        <Banknote className="w-4 h-4 text-green-600" />
                      </Button>
                      <Button variant="ghost" size="sm" onClick={() => simulate.mutate(c.psid)} disabled={!gateway?.simulator || c.status !== "pending"} title="Simulate a bank payment (dev only)">
                        <span className="text-xs font-medium text-orange-600">SIM</span>
                      </Button>
                      <Button variant="ghost" size="sm" onClick={() => setCancelFor(c)} disabled={c.status === "paid" || c.status === "cancelled"} title="Cancel challan">
                        <Ban className="w-4 h-4 text-red-600" />
                      </Button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </CardContent>
      </Card>

      <Modal open={showBulkModal} onClose={() => setShowBulkModal(false)} title="Generate Fee Challans">
        <form onSubmit={e => { e.preventDefault(); generateBulk.mutate({ period, class_id: classFilter ? Number(classFilter) : null }) }} className="space-y-4">
          <p className="text-sm text-gray-600">
            Issues one challan per student for <b>{period}</b> covering every unpaid invoice of that month.
            Students who already have an open challan are refreshed, not duplicated.
          </p>
          <Input label="Billing Period" type="month" value={period} onChange={e => setPeriod(e.target.value)} required />
          <Select label="Limit to class" options={classOptions} value={classFilter} onChange={e => setClassFilter(e.target.value)} />
          <div className="flex justify-end gap-3 pt-2">
            <Button variant="secondary" type="button" onClick={() => setShowBulkModal(false)}>Cancel</Button>
            <Button type="submit" loading={generateBulk.isPending}>Generate</Button>
          </div>
        </form>
      </Modal>

      <Modal open={settleFor !== null} onClose={() => setSettleFor(null)} title={`Settle ${settleFor?.challan_number || ""}`}>
        <form onSubmit={e => {
          e.preventDefault()
          if (!settleFor) return
          settle.mutate({ id: settleFor.id, data: { amount: Number(settleForm.amount), payment_method: settleForm.payment_method, payment_date: settleForm.payment_date, transaction_id: settleForm.transaction_id || undefined } })
        }} className="space-y-4">
          <div className="text-sm text-gray-600">
            PSID <b className="font-mono">{settleFor?.psid}</b> · Balance <b>{formatCurrency(settleFor?.balance || 0)}</b>
          </div>
          <Input label="Amount" type="number" step="0.01" min="0.01" value={settleForm.amount} onChange={e => setSettleForm(p => ({ ...p, amount: e.target.value }))} required />
          <Input label="Payment Date" type="date" value={settleForm.payment_date} onChange={e => setSettleForm(p => ({ ...p, payment_date: e.target.value }))} required />
          <Select label="Method" options={[{ value: "cash", label: "Cash" }, { value: "card", label: "Card" }, { value: "bank", label: "Bank Transfer" }, { value: "mobile", label: "Mobile Wallet" }, { value: "cheque", label: "Cheque" }]} value={settleForm.payment_method} onChange={e => setSettleForm(p => ({ ...p, payment_method: e.target.value }))} />
          <Input label="Transaction / Reference" value={settleForm.transaction_id} onChange={e => setSettleForm(p => ({ ...p, transaction_id: e.target.value }))} />
          <div className="flex justify-end gap-3 pt-2">
            <Button variant="secondary" type="button" onClick={() => setSettleFor(null)}>Cancel</Button>
            <Button type="submit" loading={settle.isPending}>Settle</Button>
          </div>
        </form>
      </Modal>

      <Modal open={cancelFor !== null} onClose={() => setCancelFor(null)} title={`Cancel ${cancelFor?.challan_number || ""}`}>
        <form onSubmit={e => { e.preventDefault(); if (cancelFor) cancel.mutate({ id: cancelFor.id, reason: cancelReason }) }} className="space-y-4">
          <p className="text-sm text-gray-600">Cancelling voids the PSID — the bank will no longer accept payments against it.</p>
          <Input label="Reason" value={cancelReason} onChange={e => setCancelReason(e.target.value)} required />
          <div className="flex justify-end gap-3 pt-2">
            <Button variant="secondary" type="button" onClick={() => setCancelFor(null)}>Keep</Button>
            <Button type="submit" variant="danger" loading={cancel.isPending}>Cancel Challan</Button>
          </div>
        </form>
      </Modal>
    </div>
  )
}

export default function FeeChallansPage() {
  return (
    <PermissionGate codename="view_feechallan">
      <FeeChallansPageInner />
    </PermissionGate>
  )
}
