"use client"

import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { payrollApi, employeeApi } from "@/lib/api"
import { usePermission } from "@/lib/auth"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import Select from "@/components/ui/select"
import { Modal } from "@/components/ui/modal"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { formatCurrency, formatDate, downloadBlob, apiErrorMessage } from "@/lib/utils"
import type {
  EmployeeSalaryRow,
  PayrollRun,
  PayrollRunDetail,
  SalaryPaymentRow,
} from "@/lib/types"
import { BadgeCheck, Banknote, Calculator, ClipboardList, Coins, FileDown } from "lucide-react"
import { toast } from "sonner"
import { PermissionGate } from "@/components/permission-gate"

const MONTHS = Array.from({ length: 12 }, (_, i) => ({ value: i + 1, label: new Date(2000, i, 1).toLocaleString("en", { month: "long" }) }))
const METHODS = [
  { value: "cash", label: "Cash" },
  { value: "bank", label: "Bank" },
  { value: "bank_transfer", label: "Bank Transfer" },
  { value: "cheque", label: "Cheque" },
  { value: "online", label: "Online" },
]

const statusVariant = (status: string): "success" | "warning" | "danger" | "info" | "neutral" =>
  status === "paid" ? "success" : status === "approved" ? "info" : status === "submitted" ? "warning" : status === "rejected" ? "danger" : "neutral"

const thisMonth = new Date().getMonth() + 1
const thisYear = new Date().getFullYear()

/**
 * Salary & Payroll: build the monthly sheet from attendance and allowances,
 * open a run, submit it for approval, pay it once approved and hand out
 * payslips. Salary STRUCTURES stay with the school admin - this page only
 * runs the monthly cycle on top of them.
 */
function PayrollPageInner() {
  const queryClient = useQueryClient()
  const { can } = usePermission()
  const [month, setMonth] = useState(thisMonth)
  const [year, setYear] = useState(thisYear)
  const [openRunId, setOpenRunId] = useState<number | null>(null)
  const [payFor, setPayFor] = useState<PayrollRun | null>(null)
  const [payForm, setPayForm] = useState({
    payment_date: new Date().toISOString().split("T")[0],
    payment_method: "cash",
    remarks: "",
  })
  const [payslip, setPayslip] = useState<{ salaryId: number } | null>(null)

  const { data: runs, isLoading } = useQuery({
    queryKey: ["payroll-runs", month, year],
    queryFn: () => payrollApi.runs.list({ month, year, limit: 50 }).then((r) => r.data as PayrollRun[]),
  })

  const { data: sheet } = useQuery({
    queryKey: ["employee-salaries", month, year],
    queryFn: () => employeeApi.salaries.list({ month, year, limit: 500 }).then((r) => r.data as EmployeeSalaryRow[]),
  })

  const { data: payments } = useQuery({
    queryKey: ["payroll-payments", month, year],
    queryFn: () => payrollApi.payments.list({ month, year, limit: 200 }).then((r) => r.data as SalaryPaymentRow[]),
  })

  const { data: runDetail, isLoading: loadingRun } = useQuery({
    queryKey: ["payroll-run", openRunId],
    queryFn: () => payrollApi.runs.get(openRunId as number).then((r) => r.data as PayrollRunDetail),
    enabled: openRunId !== null,
  })

  const { data: payslipData, isLoading: loadingPayslip } = useQuery({
    queryKey: ["payslip", payslip?.salaryId],
    queryFn: () => payrollApi.payslips.get(payslip?.salaryId as number).then((r) => r.data),
    enabled: payslip !== null,
  })

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ["payroll-runs"] })
    queryClient.invalidateQueries({ queryKey: ["payroll-run"] })
    queryClient.invalidateQueries({ queryKey: ["employee-salaries"] })
    queryClient.invalidateQueries({ queryKey: ["payroll-payments"] })
    queryClient.invalidateQueries({ queryKey: ["accountant-dashboard"] })
    queryClient.invalidateQueries({ queryKey: ["financial-balances"] })
    queryClient.invalidateQueries({ queryKey: ["financial-approvals"] })
  }
  const err = (e: unknown) => toast.error(apiErrorMessage(e, "Failed"))

  const calculate = useMutation({
    mutationFn: () => employeeApi.salaries.calculate({ month, year }),
    onSuccess: (res) => { invalidate(); toast.success(`Salary sheet ready for ${res.data.length} employee(s)`) },
    onError: err,
  })

  const createRun = useMutation({
    mutationFn: () => payrollApi.runs.create({ month, year, notes: `Payroll ${month}/${year}` }),
    onSuccess: (res) => { invalidate(); setOpenRunId(res.data.id); toast.success("Payroll run created as draft") },
    onError: err,
  })

  const submit = useMutation({
    mutationFn: (id: number) => payrollApi.runs.submit(id),
    onSuccess: () => { invalidate(); toast.success("Submitted for approval") },
    onError: err,
  })

  const approve = useMutation({
    mutationFn: (id: number) => payrollApi.runs.approve(id),
    onSuccess: () => { invalidate(); toast.success("Payroll approved - sheet finalized") },
    onError: err,
  })

  const pay = useMutation({
    mutationFn: ({ id, data }: { id: number; data: unknown }) => payrollApi.runs.pay(id, data),
    onSuccess: () => { invalidate(); setPayFor(null); toast.success("Salaries paid and posted to the ledger") },
    onError: err,
  })

  const downloadPayslip = () => {
    if (!payslip) return
    payrollApi.payslips
      .pdf(payslip.salaryId)
      .then((res) => downloadBlob(res.data, `payslip-${payslip.salaryId}.pdf`))
      .catch((e) => toast.error(apiErrorMessage(e, "Download failed")))
  }

  const sheetNet = (sheet || []).reduce((sum, row) => sum + Number(row.net_salary), 0)
  const paidTotal = (payments || []).filter((p) => p.status === "paid").reduce((sum, p) => sum + Number(p.amount), 0)
  const latestRun = runs?.[0]

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">Salary &amp; Payroll</h1>
          <p className="text-sm text-gray-500 mt-1">
            Monthly sheet → approval → payment → payslip. Salary structures are set by the school admin.
          </p>
        </div>
        <div className="flex flex-wrap items-end gap-3">
          <Select label="Month" options={MONTHS} value={month} onChange={(e) => setMonth(Number(e.target.value))} className="w-40" />
          <Input label="Year" type="number" value={year} onChange={(e) => setYear(Number(e.target.value))} className="w-28" />
          {can("create_employeesalary") && (
            <Button variant="outline" onClick={() => calculate.mutate()} loading={calculate.isPending}>
              <Calculator className="w-4 h-4 mr-2" /> Calculate Sheet
            </Button>
          )}
          {can("manage_payroll") && !latestRun && (
            <Button onClick={() => createRun.mutate()} loading={createRun.isPending} disabled={!sheet?.length}>
              <ClipboardList className="w-4 h-4 mr-2" /> Open Payroll Run
            </Button>
          )}
        </div>
      </div>

      <div className="grid grid-cols-2 lg:grid-cols-5 gap-4">
        <Card><CardContent className="py-4"><p className="text-xs text-gray-500">Employees on sheet</p><p className="text-xl font-bold">{sheet?.length || 0}</p></CardContent></Card>
        <Card><CardContent className="py-4"><p className="text-xs text-gray-500">Net payable</p><p className="text-xl font-bold">{formatCurrency(sheetNet)}</p></CardContent></Card>
        <Card><CardContent className="py-4"><p className="text-xs text-gray-500">Paid this month</p><p className="text-xl font-bold text-green-600">{formatCurrency(paidTotal)}</p></CardContent></Card>
        <Card><CardContent className="py-4"><p className="text-xs text-gray-500">Runs</p><p className="text-xl font-bold">{runs?.length || 0}</p></CardContent></Card>
        <Card><CardContent className="py-4"><p className="text-xs text-gray-500">Payroll status</p><p className="text-lg font-bold capitalize">{latestRun?.status || "no run"}</p></CardContent></Card>
      </div>

      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <Coins className="w-5 h-5 text-purple-600" />
            <h2 className="font-semibold">Payroll Runs</h2>
          </div>
        </CardHeader>
        <CardContent className="p-0 overflow-x-auto">
          {isLoading ? (
            <div className="py-10"><Spinner /></div>
          ) : (
            <table className="w-full">
              <thead className="bg-gray-50 border-b">
                <tr>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Period</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Status</th>
                  <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Employees</th>
                  <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Gross</th>
                  <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Deductions</th>
                  <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Net</th>
                  <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Paid</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Approved by</th>
                  <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {runs?.length ? (
                  runs.map((run) => (
                    <tr key={run.id} className="hover:bg-gray-50">
                      <td className="px-6 py-3 text-sm font-medium">{MONTHS[run.month - 1]?.label} {run.year}</td>
                      <td className="px-6 py-3"><Badge variant={statusVariant(run.status)}>{run.status}</Badge></td>
                      <td className="px-6 py-3 text-sm text-right">{run.employee_count}</td>
                      <td className="px-6 py-3 text-sm text-right">{formatCurrency(run.total_gross)}</td>
                      <td className="px-6 py-3 text-sm text-right">{formatCurrency(run.total_deductions)}</td>
                      <td className="px-6 py-3 text-sm text-right font-medium">{formatCurrency(run.total_net)}</td>
                      <td className="px-6 py-3 text-sm text-right text-green-600">{formatCurrency(run.total_paid)}</td>
                      <td className="px-6 py-3 text-sm text-gray-500">{run.approved_by_name || "-"}</td>
                      <td className="px-6 py-3 text-right">
                        <div className="flex justify-end gap-2">
                          <Button variant="ghost" size="sm" onClick={() => setOpenRunId(run.id)} title="View sheet">View</Button>
                          {run.status === "draft" && can("manage_payroll") && (
                            <Button variant="outline" size="sm" onClick={() => submit.mutate(run.id)} loading={submit.isPending}>Submit</Button>
                          )}
                          {run.status === "submitted" && can("approve_payroll") && (
                            <Button size="sm" onClick={() => approve.mutate(run.id)} loading={approve.isPending}>Approve</Button>
                          )}
                          {run.status === "approved" && can("pay_salary") && (
                            <Button size="sm" onClick={() => { setPayFor(run); setPayForm((p) => ({ ...p, payment_date: new Date().toISOString().split("T")[0] })) }}>
                              Pay
                            </Button>
                          )}
                          {run.status === "paid" && (
                            <Button variant="outline" size="sm" onClick={() => setOpenRunId(run.id)}>Payments</Button>
                          )}
                        </div>
                      </td>
                    </tr>
                  ))
                ) : (
                  <tr>
                    <td colSpan={9} className="px-6 py-10 text-center text-sm text-gray-500">
                      No payroll run for this month yet{sheet?.length ? " - calculate the sheet, then open a run" : " - calculate the salary sheet first"}
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <Banknote className="w-5 h-5 text-green-600" />
            <h2 className="font-semibold">Salary Payments</h2>
          </div>
        </CardHeader>
        <CardContent className="p-0 overflow-x-auto">
          <table className="w-full">
            <thead className="bg-gray-50 border-b">
              <tr>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Date</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Employee</th>
                <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Amount</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Method</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Paid by</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Status</th>
                <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Payslip</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {payments?.length ? (
                payments.map((payment) => (
                  <tr key={payment.id} className="hover:bg-gray-50">
                    <td className="px-6 py-3 text-sm text-gray-500">{formatDate(payment.payment_date)}</td>
                    <td className="px-6 py-3 text-sm">{payment.teacher_name || "-"}</td>
                    <td className="px-6 py-3 text-sm text-right font-medium">{formatCurrency(payment.amount)}</td>
                    <td className="px-6 py-3 text-sm capitalize">{payment.payment_method}</td>
                    <td className="px-6 py-3 text-sm text-gray-500">{payment.paid_by_name || "-"}</td>
                    <td className="px-6 py-3">
                      <Badge variant={payment.status === "paid" ? "success" : "danger"}>{payment.status}</Badge>
                    </td>
                    <td className="px-6 py-3 text-right">
                      {payment.salary_id && (
                        <Button variant="ghost" size="sm" onClick={() => setPayslip({ salaryId: payment.salary_id as number })}>
                          <FileDown className="w-4 h-4 text-blue-600" />
                        </Button>
                      )}
                    </td>
                  </tr>
                ))
              ) : (
                <tr>
                  <td colSpan={7} className="px-6 py-8 text-center text-sm text-gray-500">No salary payments recorded for this month</td>
                </tr>
              )}
            </tbody>
          </table>
        </CardContent>
      </Card>

      {/* Run detail: the sheet, row by row, with payslips. */}
      <Modal open={openRunId !== null} onClose={() => setOpenRunId(null)} title={`Payroll Run ${runDetail ? `${runDetail.month}/${runDetail.year}` : ""}`}>
        {loadingRun || !runDetail ? (
          <div className="py-8"><Spinner /></div>
        ) : (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center gap-2 text-sm">
              <Badge variant={statusVariant(runDetail.status)}>{runDetail.status}</Badge>
              <span className="text-gray-500">Net {formatCurrency(runDetail.total_net)}</span>
              <span className="text-gray-500">·</span>
              <span className="text-gray-500">{runDetail.employee_count} employee(s)</span>
            </div>
            <div className="max-h-96 overflow-y-auto border rounded-lg">
              <table className="w-full text-sm">
                <thead className="bg-gray-50 border-b sticky top-0">
                  <tr>
                    <th className="text-left px-3 py-2 text-xs font-medium text-gray-500 uppercase">Employee</th>
                    <th className="text-right px-3 py-2 text-xs font-medium text-gray-500 uppercase">Gross</th>
                    <th className="text-right px-3 py-2 text-xs font-medium text-gray-500 uppercase">Deductions</th>
                    <th className="text-right px-3 py-2 text-xs font-medium text-gray-500 uppercase">Net</th>
                    <th className="text-right px-3 py-2 text-xs font-medium text-gray-500 uppercase">Paid</th>
                    <th />
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {runDetail.rows.map((row) => (
                    <tr key={row.salary_id}>
                      <td className="px-3 py-2">{row.teacher_name}</td>
                      <td className="px-3 py-2 text-right">{formatCurrency(row.gross_salary)}</td>
                      <td className="px-3 py-2 text-right text-red-600">{formatCurrency(Number(row.total_deductions) + Number(row.attendance_deduction))}</td>
                      <td className="px-3 py-2 text-right font-medium">{formatCurrency(row.net_salary)}</td>
                      <td className="px-3 py-2 text-right text-green-600">{formatCurrency(row.paid_amount || 0)}</td>
                      <td className="px-3 py-2 text-right">
                        <Button variant="ghost" size="sm" onClick={() => setPayslip({ salaryId: row.salary_id })}>Payslip</Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {runDetail.payments.length > 0 && (
              <div className="text-sm text-gray-600">
                {runDetail.payments.length} payment(s) recorded on{" "}
                {formatDate(runDetail.payments[0].payment_date)}.
              </div>
            )}
          </div>
        )}
      </Modal>

      {/* Pay the run: date, method, remarks. */}
      <Modal open={payFor !== null} onClose={() => setPayFor(null)} title="Record Salary Payment">
        <form
          onSubmit={(e) => {
            e.preventDefault()
            if (payFor) pay.mutate({ id: payFor.id, data: payForm })
          }}
          className="space-y-4"
        >
          <div className="rounded-lg bg-gray-50 px-4 py-3 text-sm text-gray-600">
            {payFor && `${payFor.employee_count} employee(s) · net ${formatCurrency(payFor.total_net)}`}
          </div>
          <Input label="Payment date" type="date" value={payForm.payment_date} onChange={(e) => setPayForm((p) => ({ ...p, payment_date: e.target.value }))} required />
          <Select label="Method" options={METHODS} value={payForm.payment_method} onChange={(e) => setPayForm((p) => ({ ...p, payment_method: e.target.value }))} />
          <Input label="Remarks" value={payForm.remarks} onChange={(e) => setPayForm((p) => ({ ...p, remarks: e.target.value }))} />
          <p className="text-xs text-gray-500">Each salary line posts to the ledger as money out of the chosen account.</p>
          <div className="flex justify-end gap-3 pt-2">
            <Button variant="secondary" type="button" onClick={() => setPayFor(null)}>Cancel</Button>
            <Button type="submit" loading={pay.isPending}>Pay Salaries</Button>
          </div>
        </form>
      </Modal>

      {/* Payslip preview + PDF. */}
      <Modal open={payslip !== null} onClose={() => setPayslip(null)} title="Salary Slip">
        {loadingPayslip || !payslipData ? (
          <div className="py-8"><Spinner /></div>
        ) : (
          <div className="space-y-4 text-sm">
            <div className="flex items-center justify-between">
              <div>
                <p className="font-semibold text-base">{payslipData.teacher_name}</p>
                <p className="text-gray-500">
                  {MONTHS[(payslipData.month || 1) - 1]?.label} {payslipData.year} · {payslipData.school_name || ""}
                </p>
              </div>
              <Badge variant={payslipData.is_finalized ? "success" : "warning"}>
                {payslipData.is_finalized ? "Final" : "Draft"}
              </Badge>
            </div>
            <table className="w-full">
              <tbody className="divide-y">
                <tr><td className="py-2 text-gray-500">Base salary</td><td className="py-2 text-right">{formatCurrency(payslipData.base_salary)}</td></tr>
                <tr><td className="py-2 text-gray-500">Allowances</td><td className="py-2 text-right text-green-600">+{formatCurrency(payslipData.total_allowances)}</td></tr>
                <tr><td className="py-2 text-gray-500">Gross</td><td className="py-2 text-right font-medium">{formatCurrency(payslipData.gross_salary)}</td></tr>
                <tr><td className="py-2 text-gray-500">Deductions</td><td className="py-2 text-right text-red-600">-{formatCurrency(payslipData.total_deductions)}</td></tr>
                <tr><td className="py-2 text-gray-500">Attendance adjustment</td><td className="py-2 text-right text-red-600">-{formatCurrency(payslipData.attendance_deduction)}</td></tr>
                <tr><td className="py-2 font-medium">Net salary</td><td className="py-2 text-right font-bold">{formatCurrency(payslipData.net_salary)}</td></tr>
                <tr><td className="py-2 text-gray-500">Paid</td><td className="py-2 text-right">{formatCurrency(payslipData.paid_amount)}</td></tr>
              </tbody>
            </table>
            <div className="flex justify-end gap-3">
              <Button variant="secondary" onClick={() => setPayslip(null)}>Close</Button>
              <Button onClick={downloadPayslip}>
                <BadgeCheck className="w-4 h-4 mr-2" /> Download PDF
              </Button>
            </div>
          </div>
        )}
      </Modal>
    </div>
  )
}

export default function PayrollPage() {
  return (
    <PermissionGate codename="view_payroll">
      <PayrollPageInner />
    </PermissionGate>
  )
}
