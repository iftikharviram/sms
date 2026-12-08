"use client"

import { useState } from "react"
import { useQuery } from "@tanstack/react-query"
import { feesApi, schoolSettingsApi, studentsApi } from "@/lib/api"
import { useAuth } from "@/lib/auth"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Select from "@/components/ui/select"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { downloadBlob, formatCurrency, formatDate, apiErrorMessage } from "@/lib/utils"
import type { FeeLedger, MyChild, StudentPortalSettings } from "@/lib/types"
import { Banknote, EyeOff, FileDown } from "lucide-react"
import { toast } from "sonner"

/** Fee statement for students (own) and parents (their children). */
export function StudentFeeView() {
  const { user, loading: authLoading } = useAuth()
  const [childId, setChildId] = useState("")
  const isParent = user?.role?.name === "Parent"
  const isStudent = user?.role?.name === "Student"

  const childrenQ = useQuery({
    queryKey: ["my-children"],
    queryFn: () => studentsApi.myChildren().then((r) => r.data as MyChild[]),
    enabled: isParent,
  })

  const meQ = useQuery({
    queryKey: ["my-student-profile"],
    queryFn: () => studentsApi.me().then((r) => r.data as MyChild),
    enabled: !isParent,
  })

  // Students only get a fee view unless the school opts out in Settings.
  const portalQ = useQuery({
    queryKey: ["school-settings", "student-portal"],
    queryFn: () => schoolSettingsApi.studentPortal().then((r) => r.data as StudentPortalSettings),
    enabled: isStudent,
    staleTime: 60_000,
  })
  const feesHidden = isStudent && portalQ.data?.show_fees_to_students === false

  const children: MyChild[] = isParent ? childrenQ.data ?? [] : meQ.data ? [meQ.data] : []
  const selected = children.find((c) => String(c.id) === childId) ?? children[0]
  const studentId = selected?.id

  const ledgerQ = useQuery({
    queryKey: ["fee-ledger", studentId],
    queryFn: () => feesApi.invoices.ledger(studentId as number).then((r) => r.data as FeeLedger),
    enabled: !!studentId && !feesHidden,
  })

  const downloadSlip = () => {
    if (!studentId) return
    feesApi.invoices
      .feeSlipPdf(studentId)
      .then((res) => downloadBlob(res.data, `fee-slip-${selected?.student_id ?? studentId}.pdf`))
      .catch((err) => toast.error(apiErrorMessage(err, "Download failed")))
  }

  if (authLoading || (isParent ? childrenQ.isLoading : meQ.isLoading) || (isStudent && portalQ.isLoading)) {
    return <Spinner />
  }

  if (feesHidden) {
    return (
      <div className="space-y-6">
        <h1 className="text-2xl font-bold">Fees</h1>
        <Card>
          <CardContent className="py-12 text-center text-gray-500">
            <EyeOff className="w-10 h-10 mx-auto mb-3 text-gray-300" />
            <p className="font-medium text-gray-700">Fee information is hidden by your school</p>
            <p className="text-sm mt-1">Your school has turned off fee visibility for students. Contact the school office.</p>
          </CardContent>
        </Card>
      </div>
    )
  }

  if (!studentId) {
    return (
      <Card>
        <CardContent className="py-10 text-center text-gray-500">No student profile linked</CardContent>
      </Card>
    )
  }

  const ledger = ledgerQ.data

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">Fees</h1>
          <p className="text-sm text-gray-500 mt-1">
            {selected?.first_name} {selected?.last_name} • {selected?.student_id}
            {selected?.class_name ? ` • ${selected.class_name} - ${selected.section_name}` : ""}
          </p>
        </div>
        <Button variant="secondary" size="sm" onClick={downloadSlip}>
          <FileDown className="w-4 h-4 mr-2" /> Fee Slip
        </Button>
      </div>

      {children.length > 1 && (
        <Select
          label="Select Child"
          value={String(selected?.id ?? "")}
          onChange={(e) => setChildId(e.target.value)}
          options={children.map((c) => ({
            value: String(c.id),
            label: `${c.first_name} ${c.last_name}${c.class_name ? ` — ${c.class_name} ${c.section_name}` : ""}`,
          }))}
        />
      )}

      {ledgerQ.isLoading ? (
        <Spinner />
      ) : !ledger ? (
        <Card>
          <CardContent className="py-10 text-center text-gray-500">Could not load the fee statement.</CardContent>
        </Card>
      ) : (
        <>
          <div className="grid grid-cols-2 md:grid-cols-3 gap-4">
            {(
              [
                { label: "Total Invoiced", value: ledger.total_invoiced, variant: "neutral" },
                { label: "Total Paid", value: ledger.total_paid, variant: "success" },
                { label: "Balance Due", value: ledger.total_due, variant: ledger.total_due > 0 ? "danger" : "success" },
              ] as { label: string; value: number; variant: "neutral" | "success" | "danger" }[]
            ).map((s) => (
              <Card key={s.label}>
                <CardContent className="py-5">
                  <div className="text-xs uppercase tracking-wide text-gray-500">{s.label}</div>
                  <div className="text-xl sm:text-2xl font-bold mt-1">{formatCurrency(s.value)}</div>
                  <Badge variant={s.variant} className="mt-2">
                    {s.variant === "danger" ? "Payment due" : s.label}
                  </Badge>
                </CardContent>
              </Card>
            ))}
          </div>

          <Card>
            <CardHeader>
              <h2 className="font-semibold">
                <Banknote className="w-4 h-4 inline mr-2" />Fee Statement
                {ledger.class_name ? ` — ${ledger.class_name}` : ""}
                {ledger.session ? ` • ${ledger.session}` : ""}
              </h2>
            </CardHeader>
            <CardContent className="p-0">
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="text-left text-gray-500 border-b">
                      <th className="px-4 py-2 font-medium">Fee Head</th>
                      <th className="px-4 py-2 font-medium">Frequency</th>
                      <th className="px-4 py-2 font-medium text-right">Amount</th>
                      <th className="px-4 py-2 font-medium text-right">Invoiced</th>
                      <th className="px-4 py-2 font-medium text-right">Paid</th>
                      <th className="px-4 py-2 font-medium text-right">Due</th>
                      <th className="px-4 py-2 font-medium">Invoices</th>
                    </tr>
                  </thead>
                  <tbody>
                    {ledger.rows.map((row) => (
                      <tr key={`${row.fee_head_id}-${row.frequency}`} className="border-b last:border-0 align-top hover:bg-gray-50">
                        <td className="px-4 py-3 font-medium">{row.fee_head_name}</td>
                        <td className="px-4 py-3 capitalize text-gray-600">{row.frequency}</td>
                        <td className="px-4 py-3 text-right">{formatCurrency(row.amount)}</td>
                        <td className="px-4 py-3 text-right">{formatCurrency(row.invoiced)}</td>
                        <td className="px-4 py-3 text-right text-green-700">{formatCurrency(row.paid)}</td>
                        <td className="px-4 py-3 text-right font-medium">{formatCurrency(row.due)}</td>
                        <td className="px-4 py-3">
                          <div className="space-y-1 min-w-[14rem]">
                            {row.invoices.map((inv) => (
                              <div key={inv.id} className="flex items-center justify-between gap-3 text-xs">
                                <span className="text-gray-600">
                                  {inv.invoice_number}
                                  {inv.period ? ` · ${inv.period}` : ""}
                                  {inv.due_date ? ` · due ${formatDate(inv.due_date)}` : ""}
                                </span>
                                <Badge
                                  variant={
                                    inv.status === "paid" ? "success" : inv.status === "partially_paid" ? "warning" : "danger"
                                  }
                                >
                                  {inv.status.replace("_", " ").toUpperCase()}
                                </Badge>
                              </div>
                            ))}
                            {!row.invoices.length && <span className="text-xs text-gray-400">No invoices</span>}
                          </div>
                        </td>
                      </tr>
                    ))}
                    {!ledger.rows.length && (
                      <tr>
                        <td colSpan={7} className="text-center text-gray-400 py-8">
                          No fee structure assigned yet
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            </CardContent>
          </Card>
        </>
      )}
    </div>
  )
}
