"use client"

import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { feeDefaultersApi, classesApi } from "@/lib/api"
import { usePermission } from "@/lib/auth"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import Select from "@/components/ui/select"
import { Modal } from "@/components/ui/modal"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { formatCurrency, formatDate, apiErrorMessage } from "@/lib/utils"
import type {
  DefaulterItem,
  DefaulterList,
  DefaulterSummary,
  FeeFollowup,
  SchoolClass,
} from "@/lib/types"
import { AlertTriangle, BellRing, Handshake, Phone } from "lucide-react"
import { toast } from "sonner"
import { PermissionGate } from "@/components/permission-gate"

const MODES = [
  { value: "call", label: "Call" },
  { value: "sms", label: "SMS" },
  { value: "email", label: "Email" },
  { value: "visit", label: "Visit" },
  { value: "notice", label: "Written Notice" },
]

/**
 * Fee Defaulters & Recovery: who owes what for how long, their payment
 * history, and the follow-up trail (calls, commitments, reminders). Nothing
 * here ever blocks a student from classes, exams or results - the policy note
 * the API returns says so, and the reminder action only sends a message.
 */
function FeeDefaultersPageInner() {
  const queryClient = useQueryClient()
  const { can } = usePermission()
  const [classFilter, setClassFilter] = useState("")
  const [sectionFilter, setSectionFilter] = useState("")
  const [search, setSearch] = useState("")
  const [minMonths, setMinMonths] = useState("1")
  const [tab, setTab] = useState<"defaulters" | "followups">("defaulters")
  const [active, setActive] = useState<DefaulterItem | null>(null)
  const [form, setForm] = useState({
    followup_date: new Date().toISOString().split("T")[0],
    contact_mode: "call",
    contact_name: "",
    note: "",
    commitment_amount: "",
    commitment_date: "",
    status: "open",
  })

  const { data: classes } = useQuery({
    queryKey: ["classes"],
    queryFn: () => classesApi.list({ limit: 200 }).then((r) => r.data as SchoolClass[]),
  })

  const { data: list, isLoading } = useQuery({
    queryKey: ["fee-defaulters", classFilter, sectionFilter, search, minMonths],
    queryFn: () =>
      feeDefaultersApi
        .list({
          class_id: classFilter ? Number(classFilter) : undefined,
          section_id: sectionFilter ? Number(sectionFilter) : undefined,
          search: search || undefined,
          min_months: Number(minMonths) || 1,
          limit: 300,
        })
        .then((r) => r.data as DefaulterList),
  })

  const { data: summary } = useQuery({
    queryKey: ["fee-defaulters-summary"],
    queryFn: () => feeDefaultersApi.summary().then((r) => r.data as DefaulterSummary),
  })

  const { data: followups } = useQuery({
    queryKey: ["fee-followups"],
    queryFn: () => feeDefaultersApi.followups.list({ limit: 200 }).then((r) => r.data as FeeFollowup[]),
  })

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ["fee-defaulters"] })
    queryClient.invalidateQueries({ queryKey: ["fee-defaulters-summary"] })
    queryClient.invalidateQueries({ queryKey: ["fee-followups"] })
    queryClient.invalidateQueries({ queryKey: ["accountant-dashboard"] })
  }
  const err = (e: unknown) => toast.error(apiErrorMessage(e, "Failed"))

  const saveFollowup = useMutation({
    mutationFn: (data: unknown) => feeDefaultersApi.followups.create(data),
    onSuccess: () => {
      invalidate()
      setActive(null)
      setForm({
        followup_date: new Date().toISOString().split("T")[0],
        contact_mode: "call",
        contact_name: "",
        note: "",
        commitment_amount: "",
        commitment_date: "",
        status: "open",
      })
      toast.success("Follow-up recorded")
    },
    onError: err,
  })

  const remind = useMutation({
    mutationFn: (studentId: number) => feeDefaultersApi.remind(studentId),
    onSuccess: () => toast.success("Reminder sent to the family"),
    onError: err,
  })

  const resolveFollowup = useMutation({
    mutationFn: ({ id, status }: { id: number; status: string }) =>
      feeDefaultersApi.followups.update(id, { status }),
    onSuccess: () => { invalidate(); toast.success("Follow-up updated") },
    onError: err,
  })

  const selectedClass = (classes || []).find((c) => String(c.id) === classFilter)
  const sectionOptions: { value: number | ""; label: string }[] = selectedClass
    ? [{ value: "", label: "All Sections" }, ...selectedClass.sections.map((s) => ({ value: s.id, label: s.name }))]
    : [{ value: "", label: "All Sections" }]

  const canRecover = can("manage_feerecovery")
  const studentFollowups = (followups || []).filter((f) => f.student_id === active?.student_id)

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">Fee Defaulters &amp; Recovery</h1>
          <p className="text-sm text-gray-500 mt-1">
            {list?.count || 0} student(s) with dues · {formatCurrency(list?.total_outstanding || summary?.total_outstanding || 0)} outstanding
          </p>
        </div>
        <div className="flex gap-2">
          <button
            onClick={() => setTab("defaulters")}
            className={`rounded-lg px-4 py-2 text-sm font-medium ${tab === "defaulters" ? "bg-blue-600 text-white" : "bg-gray-100 text-gray-700 hover:bg-gray-200"}`}
          >
            Defaulters
          </button>
          <button
            onClick={() => setTab("followups")}
            className={`rounded-lg px-4 py-2 text-sm font-medium ${tab === "followups" ? "bg-blue-600 text-white" : "bg-gray-100 text-gray-700 hover:bg-gray-200"}`}
          >
            Follow-ups
          </button>
        </div>
      </div>

      {(list?.policy_note || summary?.policy_note) && (
        <div className="flex items-start gap-3 rounded-lg border border-blue-200 bg-blue-50 px-4 py-3 text-sm text-blue-800">
          <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
          <span>{list?.policy_note || summary?.policy_note}</span>
        </div>
      )}

      {tab === "defaulters" ? (
        <>
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
            <Card><CardContent className="py-4"><p className="text-xs text-gray-500">Total outstanding</p><p className="text-xl font-bold text-red-600">{formatCurrency(summary?.total_outstanding)}</p></CardContent></Card>
            <Card><CardContent className="py-4"><p className="text-xs text-gray-500">Students with dues</p><p className="text-xl font-bold">{summary?.students_with_dues ?? "-"}</p></CardContent></Card>
            <Card><CardContent className="py-4"><p className="text-xs text-gray-500">Repeated late payers</p><p className="text-xl font-bold text-amber-600">{summary?.repeated_late_payers ?? "-"}</p></CardContent></Card>
            <Card><CardContent className="py-4"><p className="text-xs text-gray-500">Previous balances</p><p className="text-xl font-bold">{formatCurrency(summary?.previous_balance)}</p></CardContent></Card>
          </div>

          <div className="grid lg:grid-cols-2 gap-6">
            <Card>
              <CardHeader><h2 className="font-semibold">Class-wise Dues</h2></CardHeader>
              <CardContent className="p-0 overflow-x-auto">
                <table className="w-full text-sm">
                  <thead className="bg-gray-50 border-b">
                    <tr>
                      <th className="text-left px-4 py-2 text-xs font-medium text-gray-500 uppercase">Class</th>
                      <th className="text-right px-4 py-2 text-xs font-medium text-gray-500 uppercase">Students</th>
                      <th className="text-right px-4 py-2 text-xs font-medium text-gray-500 uppercase">Invoices</th>
                      <th className="text-right px-4 py-2 text-xs font-medium text-gray-500 uppercase">Outstanding</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y">
                    {summary?.by_class.length ? (
                      summary.by_class.map((row, i) => (
                        <tr key={i} className="hover:bg-gray-50">
                          <td className="px-4 py-2">{row.class_name}</td>
                          <td className="px-4 py-2 text-right">{row.students}</td>
                          <td className="px-4 py-2 text-right">{row.invoices}</td>
                          <td className="px-4 py-2 text-right font-medium">{formatCurrency(row.outstanding)}</td>
                        </tr>
                      ))
                    ) : (
                      <tr><td colSpan={4} className="px-4 py-6 text-center text-gray-500">No class-wise dues</td></tr>
                    )}
                  </tbody>
                </table>
              </CardContent>
            </Card>

            <Card>
              <CardHeader><h2 className="font-semibold">Month-wise Dues</h2></CardHeader>
              <CardContent className="p-0 overflow-x-auto">
                <table className="w-full text-sm">
                  <thead className="bg-gray-50 border-b">
                    <tr>
                      <th className="text-left px-4 py-2 text-xs font-medium text-gray-500 uppercase">Period</th>
                      <th className="text-right px-4 py-2 text-xs font-medium text-gray-500 uppercase">Students</th>
                      <th className="text-right px-4 py-2 text-xs font-medium text-gray-500 uppercase">Invoices</th>
                      <th className="text-right px-4 py-2 text-xs font-medium text-gray-500 uppercase">Outstanding</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y">
                    {summary?.by_month.length ? (
                      summary.by_month.map((row, i) => (
                        <tr key={i} className="hover:bg-gray-50">
                          <td className="px-4 py-2">{row.period}</td>
                          <td className="px-4 py-2 text-right">{row.students}</td>
                          <td className="px-4 py-2 text-right">{row.invoices}</td>
                          <td className="px-4 py-2 text-right font-medium">{formatCurrency(row.outstanding)}</td>
                        </tr>
                      ))
                    ) : (
                      <tr><td colSpan={4} className="px-4 py-6 text-center text-gray-500">No month-wise dues</td></tr>
                    )}
                  </tbody>
                </table>
              </CardContent>
            </Card>
          </div>

          <Card>
            <CardContent className="flex flex-wrap items-end gap-4 py-4">
              <div className="relative flex-1 min-w-56">
                <input
                  className="w-full border border-gray-300 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                  placeholder="Search student or admission no..."
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                />
              </div>
              <Select
                label="Class"
                options={[{ value: "", label: "All Classes" }, ...(classes || []).map((c) => ({ value: c.id, label: c.name }))]}
                value={classFilter}
                onChange={(e) => { setClassFilter(e.target.value); setSectionFilter("") }}
                className="w-full sm:w-48"
              />
              <Select
                label="Section"
                options={sectionOptions}
                value={sectionFilter}
                onChange={(e) => setSectionFilter(e.target.value)}
                className="w-full sm:w-48"
              />
              <Select
                label="Unpaid months at least"
                options={[1, 2, 3, 6].map((n) => ({ value: n, label: String(n) }))}
                value={minMonths}
                onChange={(e) => setMinMonths(e.target.value)}
                className="w-full sm:w-56"
              />
            </CardContent>
          </Card>

          <Card>
            <CardContent className="p-0 overflow-x-auto">
              {isLoading ? (
                <div className="py-10"><Spinner /></div>
              ) : (
                <table className="w-full">
                  <thead className="bg-gray-50 border-b">
                    <tr>
                      <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Student</th>
                      <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Class</th>
                      <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Outstanding</th>
                      <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Open invoices</th>
                      <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Unpaid months</th>
                      <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Last payment</th>
                      <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Last follow-up</th>
                      <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y">
                    {list?.items.length ? (
                      list.items.map((item) => (
                        <tr key={item.student_id} className="hover:bg-gray-50">
                          <td className="px-6 py-3">
                            <p className="text-sm font-medium">{item.student_name}</p>
                            <p className="text-xs text-gray-500">{item.admission_no || ""}</p>
                          </td>
                          <td className="px-6 py-3 text-sm text-gray-500">
                            {item.class_name || "-"}{item.section_name ? ` · ${item.section_name}` : ""}
                          </td>
                          <td className="px-6 py-3 text-sm text-right font-medium text-red-600">{formatCurrency(item.outstanding)}</td>
                          <td className="px-6 py-3 text-sm text-right">{item.open_invoices.length}</td>
                          <td className="px-6 py-3 text-sm">
                            <div className="flex flex-wrap gap-1">
                              {item.open_invoices.slice(0, 4).map((inv) => (
                                <Badge key={inv.invoice_id} variant="warning">{inv.period || inv.invoice_number}</Badge>
                              ))}
                              {item.open_invoices.length > 4 && <Badge variant="neutral">+{item.open_invoices.length - 4}</Badge>}
                            </div>
                          </td>
                          <td className="px-6 py-3 text-sm text-gray-500">
                            {item.last_payment_date ? `${formatDate(item.last_payment_date)} · ${formatCurrency(item.last_payment_amount)}` : "none"}
                          </td>
                          <td className="px-6 py-3 text-sm text-gray-500">
                            {item.last_followup_date ? formatDate(item.last_followup_date) : "-"}
                            {item.is_repeated_late_payer && <Badge variant="danger" className="ml-2">repeat</Badge>}
                          </td>
                          <td className="px-6 py-3 text-right">
                            <div className="flex justify-end gap-2">
                              <Button variant="outline" size="sm" onClick={() => setActive(item)}>
                                <Handshake className="w-4 h-4 mr-1" /> Follow-up
                              </Button>
                              {canRecover && (
                                <Button
                                  variant="ghost"
                                  size="sm"
                                  title="Send a fee reminder (never blocks academics)"
                                  onClick={() => remind.mutate(item.student_id)}
                                  loading={remind.isPending}
                                >
                                  <BellRing className="w-4 h-4 text-blue-600" />
                                </Button>
                              )}
                            </div>
                          </td>
                        </tr>
                      ))
                    ) : (
                      <tr>
                        <td colSpan={8} className="px-6 py-10 text-center text-sm text-gray-500">
                          No students match this defaulter filter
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
        <Card>
          <CardHeader>
            <div className="flex items-center gap-2">
              <Phone className="w-5 h-5 text-blue-600" />
              <h2 className="font-semibold">Recovery Follow-ups</h2>
            </div>
          </CardHeader>
          <CardContent className="p-0 overflow-x-auto">
            <table className="w-full">
              <thead className="bg-gray-50 border-b">
                <tr>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Date</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Student</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Mode</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Contact</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Note</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Commitment</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Status</th>
                  <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {followups?.length ? (
                  followups.map((row) => (
                    <tr key={row.id} className="hover:bg-gray-50">
                      <td className="px-6 py-3 text-sm text-gray-500">{formatDate(row.followup_date)}</td>
                      <td className="px-6 py-3 text-sm font-medium">{row.student_name || "-"}</td>
                      <td className="px-6 py-3 text-sm capitalize">{row.contact_mode}</td>
                      <td className="px-6 py-3 text-sm text-gray-500">{row.contact_name || "-"}</td>
                      <td className="px-6 py-3 text-sm">{row.note || "-"}</td>
                      <td className="px-6 py-3 text-sm">
                        {row.commitment_amount
                          ? `${formatCurrency(row.commitment_amount)} by ${formatDate(row.commitment_date)}`
                          : "-"}
                      </td>
                      <td className="px-6 py-3">
                        <Badge variant={row.status === "closed" ? "success" : row.status === "broken" ? "danger" : "warning"}>
                          {row.status}
                        </Badge>
                      </td>
                      <td className="px-6 py-3 text-right">
                        {canRecover && row.status === "open" && (
                          <Button variant="ghost" size="sm" onClick={() => resolveFollowup.mutate({ id: row.id, status: "closed" })}>
                            Mark done
                          </Button>
                        )}
                      </td>
                    </tr>
                  ))
                ) : (
                  <tr>
                    <td colSpan={8} className="px-6 py-10 text-center text-sm text-gray-500">
                      No follow-ups recorded yet
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </CardContent>
        </Card>
      )}

      <Modal open={active !== null} onClose={() => setActive(null)} title={`Follow-up · ${active?.student_name || ""}`}>
        <div className="space-y-4">
          <div className="rounded-lg bg-gray-50 px-4 py-3 text-sm text-gray-600">
            Outstanding <strong>{formatCurrency(active?.outstanding || 0)}</strong> across {active?.open_invoices.length || 0} invoice(s)
            {active?.previous_payments ? ` · paid before: ${formatCurrency(active.previous_payments)}` : ""}
          </div>

          {studentFollowups.length > 0 && (
            <div className="max-h-32 overflow-y-auto space-y-2">
              {studentFollowups.map((f) => (
                <div key={f.id} className="text-xs text-gray-600 border-b pb-1">
                  {formatDate(f.followup_date)} · {f.contact_mode} · {f.note || "-"}{" "}
                  <span className="text-gray-400">({f.status})</span>
                </div>
              ))}
            </div>
          )}

          {canRecover ? (
            <form
              onSubmit={(e) => {
                e.preventDefault()
                if (!active) return
                saveFollowup.mutate({
                  student_id: active.student_id,
                  followup_date: form.followup_date,
                  contact_mode: form.contact_mode,
                  contact_name: form.contact_name || null,
                  note: form.note || null,
                  commitment_amount: form.commitment_amount ? Number(form.commitment_amount) : null,
                  commitment_date: form.commitment_date || null,
                  status: form.status,
                })
              }}
              className="space-y-3"
            >
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <Input label="Date" type="date" value={form.followup_date} onChange={(e) => setForm((p) => ({ ...p, followup_date: e.target.value }))} required />
                <Select label="Mode" options={MODES} value={form.contact_mode} onChange={(e) => setForm((p) => ({ ...p, contact_mode: e.target.value }))} />
              </div>
              <Input label="Contacted person" value={form.contact_name} onChange={(e) => setForm((p) => ({ ...p, contact_name: e.target.value }))} placeholder="Guardian name" />
              <Input label="Note" value={form.note} onChange={(e) => setForm((p) => ({ ...p, note: e.target.value }))} placeholder="What was agreed?" />
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <Input label="Promised amount" type="number" min="0" value={form.commitment_amount} onChange={(e) => setForm((p) => ({ ...p, commitment_amount: e.target.value }))} />
                <Input label="Promised by" type="date" value={form.commitment_date} onChange={(e) => setForm((p) => ({ ...p, commitment_date: e.target.value }))} />
              </div>
              <Select
                label="Status"
                options={[
                  { value: "open", label: "Open" },
                  { value: "closed", label: "Closed" },
                  { value: "broken", label: "Commitment broken" },
                ]}
                value={form.status}
                onChange={(e) => setForm((p) => ({ ...p, status: e.target.value }))}
              />
              <div className="flex justify-end gap-3 pt-2">
                <Button variant="secondary" type="button" onClick={() => setActive(null)}>Cancel</Button>
                <Button type="submit" loading={saveFollowup.isPending}>Save Follow-up</Button>
              </div>
            </form>
          ) : (
            <div className="flex justify-end">
              <Button variant="secondary" onClick={() => setActive(null)}>Close</Button>
            </div>
          )}
        </div>
      </Modal>
    </div>
  )
}

export default function FeeDefaultersPage() {
  return (
    <PermissionGate codename="view_report">
      <FeeDefaultersPageInner />
    </PermissionGate>
  )
}
