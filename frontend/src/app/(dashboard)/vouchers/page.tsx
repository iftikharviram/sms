"use client"

import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { feesApi, qrApi } from "@/lib/api"
import { usePermission } from "@/lib/auth"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import Select from "@/components/ui/select"
import { Modal } from "@/components/ui/modal"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { formatCurrency, formatDate, downloadBlob, apiErrorMessage } from "@/lib/utils"
import type { FeeChallan, FeeInvoice } from "@/lib/types"
import { QrCode, FileDown, Receipt, Ticket, CheckCircle2 } from "lucide-react"
import { toast } from "sonner"
import { PermissionGate } from "@/components/permission-gate"

const currentPeriod = () => new Date().toISOString().slice(0, 7)

const METHODS = [
  { value: "cash", label: "Cash" },
  { value: "bank", label: "Bank" },
  { value: "bank_transfer", label: "Bank Transfer" },
  { value: "cheque", label: "Cheque" },
  { value: "online", label: "Online" },
]

const challanVariant = (status: string): "success" | "warning" | "danger" | "info" =>
  status === "paid"
    ? "success"
    : status === "partially_paid"
      ? "warning"
      : status === "cancelled"
        ? "info"
        : "danger"

const invoiceVariant = (status: string): "success" | "warning" | "danger" =>
  status === "paid" ? "success" : status === "partially_paid" ? "warning" : "danger"

/**
 * Vouchers & Receipts: generate fee vouchers (challans) with their PSID and
 * PDF, settle one when money arrives, and issue printable receipts with a QR
 * for any invoice. The QR carries only the public verification link - never
 * amounts or student details.
 */
function VouchersPageInner() {
  const queryClient = useQueryClient()
  const { can } = usePermission()
  const [tab, setTab] = useState<"vouchers" | "receipts">("vouchers")
  const [period, setPeriod] = useState(currentPeriod())
  const [challanStatus, setChallanStatus] = useState("")
  const [invoiceSearch, setInvoiceSearch] = useState("")
  const [invoiceStatus, setInvoiceStatus] = useState("")
  const [settleFor, setSettleFor] = useState<FeeChallan | null>(null)
  const [settleForm, setSettleForm] = useState({
    amount: "",
    payment_method: "cash",
    payment_date: new Date().toISOString().split("T")[0],
    reference_number: "",
  })
  const [qrFor, setQrFor] = useState<FeeInvoice | null>(null)
  const [qrData, setQrData] = useState<{ url: string; path?: string } | null>(null)

  const { data: challans, isLoading: loadingChallans } = useQuery({
    queryKey: ["fee-challans", period, challanStatus],
    queryFn: () =>
      feesApi.challans
        .list({ period, status_filter: challanStatus || undefined, limit: 300 })
        .then((r) => r.data as FeeChallan[]),
    enabled: tab === "vouchers",
  })

  const { data: invoices, isLoading: loadingInvoices } = useQuery({
    queryKey: ["fee-invoices", "vouchers", invoiceSearch, invoiceStatus],
    queryFn: () =>
      feesApi.invoices
        .list({
          status: invoiceStatus || undefined,
          limit: 300,
        })
        .then((r) => r.data as FeeInvoice[]),
    enabled: tab === "receipts",
  })

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ["fee-challans"] })
    queryClient.invalidateQueries({ queryKey: ["fee-invoices"] })
    queryClient.invalidateQueries({ queryKey: ["accountant-dashboard"] })
    queryClient.invalidateQueries({ queryKey: ["financial-balances"] })
    queryClient.invalidateQueries({ queryKey: ["financial-transactions"] })
  }
  const err = (e: unknown) => toast.error(apiErrorMessage(e, "Action failed"))

  const generateBulk = useMutation({
    mutationFn: () => feesApi.challans.generateBulk({ period }),
    onSuccess: (res) => {
      invalidate()
      const created = res.data?.created ?? res.data?.count
      toast.success(`Vouchers generated for ${created ?? "the"} period`)
    },
    onError: err,
  })

  const settle = useMutation({
    mutationFn: ({ id, data }: { id: number; data: unknown }) => feesApi.challans.settle(id, data as never),
    onSuccess: () => {
      invalidate()
      setSettleFor(null)
      toast.success("Voucher settled and posted to the ledger")
    },
    onError: err,
  })

  const downloadChallanPdf = (challan: FeeChallan) => {
    feesApi.challans
      .pdf(challan.id)
      .then((res) => downloadBlob(res.data, `${challan.challan_number}.pdf`))
      .catch((e) => toast.error(apiErrorMessage(e, "PDF failed")))
  }

  const downloadReceiptPdf = (invoice: FeeInvoice) => {
    feesApi.invoices
      .receiptPdf(invoice.id)
      .then((res) => downloadBlob(res.data, `receipt-${invoice.invoice_number}.pdf`))
      .catch((e) => toast.error(apiErrorMessage(e, "PDF failed")))
  }

  const openQr = async (invoice: FeeInvoice) => {
    setQrFor(invoice)
    setQrData(null)
    try {
      const res = await qrApi.invoice(invoice.id)
      setQrData(res.data as { url: string; path?: string })
    } catch (e) {
      toast.error(apiErrorMessage(e, "QR code unavailable"))
    }
  }

  const visibleInvoices = (invoices || []).filter((inv) => {
    if (!invoiceSearch) return true
    const needle = invoiceSearch.toLowerCase()
    return (
      inv.invoice_number.toLowerCase().includes(needle) ||
      (inv.student_name || "").toLowerCase().includes(needle)
    )
  })

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">Vouchers &amp; Receipts</h1>
          <p className="text-sm text-gray-500 mt-1">
            Fee vouchers with PSID and QR · printable receipts for every collection
          </p>
        </div>
        <div className="flex gap-2">
          <button
            onClick={() => setTab("vouchers")}
            className={`rounded-lg px-4 py-2 text-sm font-medium ${
              tab === "vouchers" ? "bg-blue-600 text-white" : "bg-gray-100 text-gray-700 hover:bg-gray-200"
            }`}
          >
            <Ticket className="w-4 h-4 inline mr-2" /> Fee Vouchers
          </button>
          <button
            onClick={() => setTab("receipts")}
            className={`rounded-lg px-4 py-2 text-sm font-medium ${
              tab === "receipts" ? "bg-blue-600 text-white" : "bg-gray-100 text-gray-700 hover:bg-gray-200"
            }`}
          >
            <Receipt className="w-4 h-4 inline mr-2" /> Receipts
          </button>
        </div>
      </div>

      {tab === "vouchers" ? (
        <>
          <Card>
            <CardContent className="flex flex-wrap items-end gap-4 py-4">
              <Input
                label="Period"
                type="month"
                value={period}
                onChange={(e) => setPeriod(e.target.value)}
                className="w-48"
              />
              <Select
                label="Status"
                options={[
                  { value: "", label: "Any status" },
                  { value: "unpaid", label: "Unpaid" },
                  { value: "partially_paid", label: "Partially paid" },
                  { value: "paid", label: "Paid" },
                  { value: "cancelled", label: "Cancelled" },
                ]}
                value={challanStatus}
                onChange={(e) => setChallanStatus(e.target.value)}
                className="w-48"
              />
              <div className="flex gap-2 pb-0.5">
                {can("create_feechallan") && (
                  <Button
                    onClick={() => generateBulk.mutate()}
                    loading={generateBulk.isPending}
                  >
                    Generate Vouchers
                  </Button>
                )}
                {can("update_feechallan") && (
                  <span className="self-center text-xs text-gray-400">
                    Settling a voucher records the payment
                  </span>
                )}
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <div className="flex items-center gap-2">
                <Ticket className="w-5 h-5 text-indigo-600" />
                <h2 className="font-semibold">Fee Vouchers · {period}</h2>
              </div>
            </CardHeader>
            <CardContent className="p-0 overflow-x-auto">
              {loadingChallans ? (
                <div className="py-10">
                  <Spinner />
                </div>
              ) : (
                <table className="w-full">
                  <thead className="bg-gray-50 border-b">
                    <tr>
                      <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Voucher</th>
                      <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Student</th>
                      <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Class</th>
                      <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Due date</th>
                      <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Amount</th>
                      <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Paid</th>
                      <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Status</th>
                      <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y">
                    {challans?.length ? (
                      challans.map((challan) => (
                        <tr key={challan.id} className="hover:bg-gray-50">
                          <td className="px-6 py-3">
                            <p className="text-sm font-mono font-medium">{challan.challan_number}</p>
                            <p className="text-xs text-gray-500 font-mono">PSID {challan.psid}</p>
                          </td>
                          <td className="px-6 py-3 text-sm">{challan.student_name || "-"}</td>
                          <td className="px-6 py-3 text-sm text-gray-500">
                            {challan.class_name || "-"}
                            {challan.section_name ? ` · ${challan.section_name}` : ""}
                          </td>
                          <td className="px-6 py-3 text-sm text-gray-500">{formatDate(challan.due_date)}</td>
                          <td className="px-6 py-3 text-sm text-right font-medium">
                            {formatCurrency(challan.amount)}
                          </td>
                          <td className="px-6 py-3 text-sm text-right text-green-600">
                            {formatCurrency(challan.paid_amount)}
                          </td>
                          <td className="px-6 py-3">
                            <Badge variant={challanVariant(challan.status)}>{challan.status}</Badge>
                          </td>
                          <td className="px-6 py-3 text-right">
                            <div className="flex justify-end gap-1">
                              <Button
                                variant="ghost"
                                size="sm"
                                title="Download voucher PDF"
                                onClick={() => downloadChallanPdf(challan)}
                              >
                                <FileDown className="w-4 h-4 text-blue-600" />
                              </Button>
                              {can("update_feechallan") &&
                                challan.status !== "paid" &&
                                challan.status !== "cancelled" && (
                                  <Button
                                    variant="ghost"
                                    size="sm"
                                    title="Record payment against this voucher"
                                    onClick={() => {
                                      setSettleFor(challan)
                                      setSettleForm((p) => ({
                                        ...p,
                                        amount: String(challan.balance),
                                      }))
                                    }}
                                  >
                                    <CheckCircle2 className="w-4 h-4 text-green-600" />
                                  </Button>
                                )}
                            </div>
                          </td>
                        </tr>
                      ))
                    ) : (
                      <tr>
                        <td colSpan={8} className="px-6 py-10 text-center text-sm text-gray-500">
                          No fee vouchers for {period} - generate them first
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              )}
            </CardContent>
          </Card>
        </>
      ) : (
        <>
          <Card>
            <CardContent className="flex flex-wrap items-end gap-4 py-4">
              <Input
                label="Search"
                value={invoiceSearch}
                onChange={(e) => setInvoiceSearch(e.target.value)}
                placeholder="Invoice number or student..."
                className="w-full sm:w-72"
              />
              <Select
                label="Status"
                options={[
                  { value: "", label: "Any status" },
                  { value: "unpaid", label: "Unpaid" },
                  { value: "partially_paid", label: "Partially paid" },
                  { value: "paid", label: "Paid" },
                ]}
                value={invoiceStatus}
                onChange={(e) => setInvoiceStatus(e.target.value)}
                className="w-48"
              />
              <p className="pb-2 text-xs text-gray-400">
                Every paid invoice gets a printable receipt with a verification QR.
              </p>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <div className="flex items-center gap-2">
                <Receipt className="w-5 h-5 text-green-600" />
                <h2 className="font-semibold">Receipts</h2>
              </div>
            </CardHeader>
            <CardContent className="p-0 overflow-x-auto">
              {loadingInvoices ? (
                <div className="py-10">
                  <Spinner />
                </div>
              ) : (
                <table className="w-full">
                  <thead className="bg-gray-50 border-b">
                    <tr>
                      <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Invoice</th>
                      <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Student</th>
                      <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Head</th>
                      <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Amount</th>
                      <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Paid</th>
                      <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Balance</th>
                      <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Status</th>
                      <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y">
                    {visibleInvoices.length ? (
                      visibleInvoices.map((inv) => (
                        <tr key={inv.id} className="hover:bg-gray-50">
                          <td className="px-6 py-3">
                            <p className="text-sm font-mono font-medium">{inv.invoice_number}</p>
                            <p className="text-xs text-gray-500">Due {formatDate(inv.due_date)}</p>
                          </td>
                          <td className="px-6 py-3 text-sm">{inv.student_name}</td>
                          <td className="px-6 py-3 text-sm text-gray-500">{inv.fee_head_name || "-"}</td>
                          <td className="px-6 py-3 text-sm text-right font-medium">
                            {formatCurrency(inv.amount)}
                          </td>
                          <td className="px-6 py-3 text-sm text-right text-green-600">
                            {formatCurrency(inv.paid_amount)}
                          </td>
                          <td className="px-6 py-3 text-sm text-right text-red-600">
                            {formatCurrency(inv.balance)}
                          </td>
                          <td className="px-6 py-3">
                            <Badge variant={invoiceVariant(inv.status)}>{inv.status}</Badge>
                          </td>
                          <td className="px-6 py-3 text-right">
                            <div className="flex justify-end gap-1">
                              <Button
                                variant="ghost"
                                size="sm"
                                title="Receipt PDF"
                                onClick={() => downloadReceiptPdf(inv)}
                              >
                                <FileDown className="w-4 h-4 text-blue-600" />
                              </Button>
                              <Button
                                variant="ghost"
                                size="sm"
                                title="Verification QR code"
                                onClick={() => openQr(inv)}
                              >
                                <QrCode className="w-4 h-4 text-gray-600" />
                              </Button>
                            </div>
                          </td>
                        </tr>
                      ))
                    ) : (
                      <tr>
                        <td colSpan={8} className="px-6 py-10 text-center text-sm text-gray-500">
                          No invoices match this search
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              )}
            </CardContent>
          </Card>
        </>
      )}

      {/* Settle a voucher: money in against the outstanding balance. */}
      <Modal
        open={settleFor !== null}
        onClose={() => setSettleFor(null)}
        title={`Settle ${settleFor?.challan_number || ""}`}
      >
        <form
          onSubmit={(e) => {
            e.preventDefault()
            if (!settleFor) return
            settle.mutate({
              id: settleFor.id,
              data: {
                amount: Number(settleForm.amount),
                payment_method: settleForm.payment_method,
                payment_date: settleForm.payment_date,
                reference_number: settleForm.reference_number || undefined,
              },
            })
          }}
          className="space-y-4"
        >
          <div className="rounded-lg bg-gray-50 px-4 py-3 text-sm text-gray-600">
            {settleFor && (
              <>
                Outstanding <strong>{formatCurrency(settleFor.balance)}</strong> of{" "}
                {formatCurrency(settleFor.amount)} for {settleFor.student_name}
              </>
            )}
          </div>
          <Input
            label="Amount received"
            type="number"
            min="0.01"
            step="0.01"
            value={settleForm.amount}
            onChange={(e) => setSettleForm((p) => ({ ...p, amount: e.target.value }))}
            required
          />
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <Select
              label="Method"
              options={METHODS}
              value={settleForm.payment_method}
              onChange={(e) => setSettleForm((p) => ({ ...p, payment_method: e.target.value }))}
            />
            <Input
              label="Date"
              type="date"
              value={settleForm.payment_date}
              onChange={(e) => setSettleForm((p) => ({ ...p, payment_date: e.target.value }))}
              required
            />
          </div>
          <Input
            label="Reference (cheque / txid)"
            value={settleForm.reference_number}
            onChange={(e) => setSettleForm((p) => ({ ...p, reference_number: e.target.value }))}
          />
          <p className="text-xs text-gray-500">
            Settling posts the receipt to the ledger - it is never also recorded under Other Income.
          </p>
          <div className="flex justify-end gap-3 pt-2">
            <Button variant="secondary" type="button" onClick={() => setSettleFor(null)}>
              Cancel
            </Button>
            <Button type="submit" loading={settle.isPending}>
              Record Payment
            </Button>
          </div>
        </form>
      </Modal>

      {/* QR preview: public verification link only. */}
      <Modal open={qrFor !== null} onClose={() => setQrFor(null)} title="Verification QR">
        <div className="space-y-4 text-center">
          <p className="text-sm text-gray-600">
            {qrFor?.invoice_number} · {qrFor?.student_name}
          </p>
          {qrData ? (
            <>
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img
                src={qrData.url}
                alt="Verification QR"
                className="mx-auto h-48 w-48 rounded-lg border"
              />
              <p className="text-xs text-gray-500">
                The code opens the public verification page only - no amounts or personal details are
                stored inside it.
              </p>
              <div className="flex justify-center gap-3">
                <Button variant="outline" onClick={() => window.open(qrData.url, "_blank")}>
                  Open link
                </Button>
              </div>
            </>
          ) : (
            <div className="py-6">
              <Spinner />
            </div>
          )}
        </div>
      </Modal>
    </div>
  )
}

export default function VouchersPage() {
  return (
    <PermissionGate codename="view_feeinvoice">
      <VouchersPageInner />
    </PermissionGate>
  )
}
