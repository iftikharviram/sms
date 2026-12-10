"use client"

import { useState } from "react"
import Link from "next/link"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { registrarApi, studentsApi, classesApi } from "@/lib/api"
import { usePermission } from "@/lib/auth"
import { Card, CardContent } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import Select from "@/components/ui/select"
import { Modal } from "@/components/ui/modal"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { PermissionGate } from "@/components/permission-gate"
import { apiErrorMessage, downloadBlob, formatCurrency, formatDate } from "@/lib/utils"
import { toast } from "sonner"
import type {
  SchoolClass,
  Student,
  StudentCertificateRow,
  StudentWithdrawalRow,
} from "@/lib/types"
import {
  Archive,
  Award,
  Banknote,
  CheckCircle2,
  FileDown,
  Plus,
  Search,
  XCircle,
} from "lucide-react"

const STATUS_VARIANT: Record<string, "success" | "warning" | "danger" | "info" | "neutral"> = {
  submitted: "warning",
  approved: "success",
  rejected: "danger",
}

const DUES_VARIANT: Record<string, "success" | "warning"> = {
  cleared: "success",
  waived: "success",
  pending: "warning",
}

/**
 * Withdrawals and leaving certificates, end to end:
 *
 * 1. the registrar raises a request (leaving date, reason, last class,
 *    destination school, dues clearance, property returned);
 * 2. the Principal approves or rejects - approval refuses while dues are
 *    still pending, so nobody leaves with fees outstanding;
 * 3. only after approval can a leaving certificate (LC) or transfer
 *    certificate (TC) be generated, downloaded as a PDF, and the student is
 *    archived - never deleted: their academic and financial history stays.
 */
function LeavingCertificatesPageInner() {
  const queryClient = useQueryClient()
  const { can } = usePermission()

  const [tab, setTab] = useState<"withdrawals" | "certificates">("withdrawals")
  const [statusFilter, setStatusFilter] = useState("")
  const [showCreate, setShowCreate] = useState(false)
  const [search, setSearch] = useState("")
  const [picked, setPicked] = useState<Student | null>(null)
  const [form, setForm] = useState({
    leaving_date: new Date().toISOString().slice(0, 10),
    reason: "",
    last_class_id: "",
    transfer_to_school: "",
    dues_status: "pending",
    dues_note: "",
    property_returned: false,
    property_note: "",
  })
  const [decideFor, setDecideFor] = useState<{ row: StudentWithdrawalRow; action: "approve" | "reject" } | null>(null)
  const [note, setNote] = useState("")

  const { data: withdrawals, isLoading } = useQuery({
    queryKey: ["registrar-withdrawals", statusFilter],
    queryFn: () =>
      registrarApi.withdrawals.list({ status: statusFilter || undefined }).then((r) => r.data as StudentWithdrawalRow[]),
  })

  const { data: certificates, isLoading: certLoading } = useQuery({
    queryKey: ["registrar-certificates"],
    queryFn: () => registrarApi.certificates.list().then((r) => r.data as StudentCertificateRow[]),
    enabled: tab === "certificates",
  })

  const { data: candidates } = useQuery({
    queryKey: ["students-for-withdrawal", search],
    queryFn: () => studentsApi.list({ q: search, limit: 40 }).then((r) => r.data as Student[]),
    enabled: showCreate && search.trim().length >= 3,
  })

  const { data: classes } = useQuery({
    queryKey: ["classes"],
    queryFn: () => classesApi.list().then((r) => r.data as SchoolClass[]),
  })

  const refresh = () => {
    queryClient.invalidateQueries({ queryKey: ["registrar-withdrawals"] })
    queryClient.invalidateQueries({ queryKey: ["registrar-certificates"] })
    queryClient.invalidateQueries({ queryKey: ["registrar-dashboard"] })
    queryClient.invalidateQueries({ queryKey: ["registrar-admission-fees"] })
    queryClient.invalidateQueries({ queryKey: ["students"] })
  }

  const createMutation = useMutation({
    mutationFn: () =>
      registrarApi.withdrawals.create({
        student_id: picked!.id,
        leaving_date: form.leaving_date || null,
        reason: form.reason || null,
        last_class_id: form.last_class_id ? Number(form.last_class_id) : null,
        transfer_to_school: form.transfer_to_school || null,
        dues_status: form.dues_status,
        dues_note: form.dues_note || null,
        property_returned: form.property_returned,
        property_note: form.property_note || null,
      }),
    onSuccess: () => {
      refresh()
      setShowCreate(false)
      setPicked(null)
      setSearch("")
      toast.success("Withdrawal request submitted - approval and the certificate follow")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Could not raise the withdrawal")),
  })

  const decideMutation = useMutation({
    mutationFn: ({ id, action, note: n }: { id: number; action: "approve" | "reject"; note?: string }) =>
      registrarApi.withdrawals.decide(id, action, n),
    onSuccess: (_res, vars) => {
      refresh()
      setDecideFor(null)
      setNote("")
      toast.success(
        vars.action === "approve"
          ? "Withdrawal approved - the student is archived with their history intact"
          : "Withdrawal rejected"
      )
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Could not decide that withdrawal")),
  })

  const issueMutation = useMutation({
    mutationFn: (id: number) => registrarApi.withdrawals.certificate(id),
    onSuccess: () => {
      refresh()
      setTab("certificates")
      toast.success("Certificate generated")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Could not generate the certificate")),
  })

  const pdfMutation = useMutation({
    mutationFn: (id: number) => registrarApi.certificates.get(id, "pdf"),
    onSuccess: (res, id) => {
      const row = (certificates ?? []).find((c) => c.id === id)
      // Requested with responseType: "blob", so the body really is a Blob -
      // the type just cannot know that from the union above.
      downloadBlob(res.data as Blob, `${row?.certificate_number ?? `certificate-${id}`}.pdf`)
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Could not download the certificate")),
  })

  const canCreate = can("create_studentwithdrawal")
  const canDecide = can("approve_studentwithdrawal")
  const canIssue = can("create_studentcertificate")

  if (isLoading) return <Spinner />

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">Leaving Certificates</h1>
          <p className="text-sm text-gray-500 mt-1">
            {(withdrawals ?? []).filter((w) => w.status === "submitted").length} awaiting a decision ·{" "}
            {(certificates ?? []).length ?? 0} certificate{(certificates ?? []).length === 1 ? "" : "s"} issued
          </p>
        </div>
        {canCreate && (
          <Button
            onClick={() => {
              setPicked(null)
              setSearch("")
              setShowCreate(true)
            }}
          >
            <Plus className="w-4 h-4 mr-2" /> New withdrawal request
          </Button>
        )}
      </div>

      <div className="flex gap-2">
        <button
          onClick={() => setTab("withdrawals")}
          className={`rounded-lg px-4 py-2 text-sm font-medium ${tab === "withdrawals" ? "bg-blue-600 text-white" : "bg-gray-100 text-gray-700 hover:bg-gray-200"}`}
        >
          Withdrawals
        </button>
        <button
          onClick={() => setTab("certificates")}
          className={`rounded-lg px-4 py-2 text-sm font-medium ${tab === "certificates" ? "bg-blue-600 text-white" : "bg-gray-100 text-gray-700 hover:bg-gray-200"}`}
        >
          Certificates
        </button>
      </div>

      {/* -------------------------------------------------- withdrawals */}
      {tab === "withdrawals" && (
        <>
          <Select
            aria-label="Filter by status"
            className="w-52"
            options={[
              { value: "", label: "All statuses" },
              { value: "submitted", label: "Awaiting approval" },
              { value: "approved", label: "Approved" },
              { value: "rejected", label: "Rejected" },
            ]}
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
          />

          <Card>
            <CardContent className="p-0">
              <div className="overflow-x-auto">
                <table className="w-full min-w-[960px]">
                  <thead className="bg-gray-50 border-b">
                    <tr>
                      <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Student</th>
                      <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Leaving</th>
                      <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Last class</th>
                      <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Dues</th>
                      <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Property</th>
                      <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Status</th>
                      <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-gray-100">
                    {(withdrawals ?? []).map((row) => (
                      <tr key={row.id} className="hover:bg-gray-50">
                        <td className="px-6 py-3">
                          <Link href={`/students/${row.student_id}`} className="text-sm font-medium hover:text-blue-600">
                            {row.student_name ?? `Student #${row.student_id}`}
                          </Link>
                          <p className="text-xs text-gray-500">{row.student_number}</p>
                        </td>
                        <td className="px-6 py-3 text-sm text-gray-600">
                          {formatDate(row.leaving_date) || "-"}
                          {row.transfer_to_school && (
                            <p className="text-xs text-gray-400">to {row.transfer_to_school}</p>
                          )}
                          {row.reason && <p className="text-xs text-gray-400 max-w-[160px] truncate">{row.reason}</p>}
                        </td>
                        <td className="px-6 py-3 text-sm text-gray-600">{row.last_class_name ?? "-"}</td>
                        <td className="px-6 py-3">
                          <Badge variant={DUES_VARIANT[row.dues_status] ?? "neutral"}>{row.dues_status}</Badge>
                          {row.outstanding_dues > 0 && (
                            <p className="text-xs text-red-600 mt-0.5">{formatCurrency(row.outstanding_dues)} open</p>
                          )}
                          {row.dues_note && <p className="text-xs text-gray-400 max-w-[140px] truncate">{row.dues_note}</p>}
                        </td>
                        <td className="px-6 py-3 text-sm text-gray-600">
                          {row.property_returned ? "Returned" : "Not returned"}
                          {row.property_note && <p className="text-xs text-gray-400 max-w-[140px] truncate">{row.property_note}</p>}
                        </td>
                        <td className="px-6 py-3">
                          <Badge variant={STATUS_VARIANT[row.status] ?? "neutral"}>{row.status}</Badge>
                          {row.decision_note && (
                            <p className="text-xs text-gray-400 max-w-[150px] truncate mt-0.5">{row.decision_note}</p>
                          )}
                        </td>
                        <td className="px-6 py-3 text-right">
                          <div className="flex items-center justify-end gap-2">
                            {row.status === "submitted" && canDecide && (
                              <>
                                <Button
                                  variant="ghost"
                                  size="sm"
                                  onClick={() => {
                                    setDecideFor({ row, action: "approve" })
                                    setNote("")
                                  }}
                                >
                                  <CheckCircle2 className="w-3.5 h-3.5 mr-1" /> Approve
                                </Button>
                                <Button
                                  variant="ghost"
                                  size="sm"
                                  className="text-red-600"
                                  onClick={() => {
                                    setDecideFor({ row, action: "reject" })
                                    setNote("")
                                  }}
                                >
                                  <XCircle className="w-3.5 h-3.5 mr-1" /> Reject
                                </Button>
                              </>
                            )}
                            {row.status === "submitted" && !canDecide && (
                              <span className="text-xs text-gray-400">awaiting Principal approval</span>
                            )}
                            {row.status === "approved" && !row.certificates?.length && canIssue && (
                              <Button
                                variant="outline"
                                size="sm"
                                loading={issueMutation.isPending && issueMutation.variables === row.id}
                                onClick={() => issueMutation.mutate(row.id)}
                              >
                                <Award className="w-3.5 h-3.5 mr-1" />
                                Issue {row.transfer_to_school ? "TC" : "LC"}
                              </Button>
                            )}
                            {row.certificates?.length ? (
                              <Badge variant="success">certificate issued</Badge>
                            ) : null}
                          </div>
                        </td>
                      </tr>
                    ))}
                    {!(withdrawals ?? []).length && (
                      <tr>
                        <td colSpan={7} className="px-6 py-12 text-center text-sm text-gray-400">
                          No withdrawals yet
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            </CardContent>
          </Card>

          <p className="flex items-start gap-2 text-xs text-gray-400">
            <Archive className="w-3.5 h-3.5 mt-0.5 shrink-0" />
            Approving marks the student withdrawn (archived): their enrollments, attendance, exam results and fee
            records are all kept - nothing is ever deleted, and the request itself stays on file with who decided it.
          </p>
        </>
      )}

      {/* ------------------------------------------------- certificates */}
      {tab === "certificates" && (
        <Card>
          <CardContent className="p-0">
            {certLoading ? (
              <div className="py-10">
                <Spinner />
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[760px]">
                  <thead className="bg-gray-50 border-b">
                    <tr>
                      <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Number</th>
                      <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Student</th>
                      <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Type</th>
                      <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Issued</th>
                      <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Download</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-gray-100">
                    {(certificates ?? []).map((cert) => (
                      <tr key={cert.id} className="hover:bg-gray-50">
                        <td className="px-6 py-3 font-mono text-sm">{cert.certificate_number}</td>
                        <td className="px-6 py-3">
                          <Link href={`/students/${cert.student_id ?? ""}`} className="text-sm font-medium hover:text-blue-600">
                            {cert.student_name ?? `Student #${cert.student_id}`}
                          </Link>
                        </td>
                        <td className="px-6 py-3">
                          <Badge variant="info">{cert.certificate_type === "transfer" ? "Transfer (TC)" : "Leaving (LC)"}</Badge>
                        </td>
                        <td className="px-6 py-3 text-sm text-gray-600">{formatDate(cert.issued_date ?? cert.created_at)}</td>
                        <td className="px-6 py-3 text-right">
                          <Button
                            variant="outline"
                            size="sm"
                            loading={pdfMutation.isPending && pdfMutation.variables === cert.id}
                            onClick={() => pdfMutation.mutate(cert.id)}
                          >
                            <FileDown className="w-3.5 h-3.5 mr-1" /> PDF
                          </Button>
                        </td>
                      </tr>
                    ))}
                    {!(certificates ?? []).length && (
                      <tr>
                        <td colSpan={5} className="px-6 py-12 text-center text-sm text-gray-400">
                          No certificate has been issued yet - they are generated from an approved withdrawal
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            )}
          </CardContent>
        </Card>
      )}

      {/* ------------------------------------------------- new request */}
      <Modal open={showCreate} onClose={() => setShowCreate(false)} title="New withdrawal request" size="lg">
        <div className="space-y-4">
          {!picked ? (
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">Student</label>
              <div className="relative">
                <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
                <input
                  className="pl-10 pr-4 py-2 w-full border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                  placeholder="Search by name or admission number..."
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  aria-label="Search students"
                />
              </div>
              <div className="mt-2 max-h-56 overflow-y-auto space-y-1">
                {search.trim().length >= 3 &&
                  (candidates ?? []).map((s) => (
                    <button
                      key={s.id}
                      type="button"
                      onClick={() => {
                        setPicked(s)
                        setForm((f) => ({ ...f, last_class_id: s.class_id ? String(s.class_id) : "" }))
                      }}
                      className="w-full flex items-center justify-between gap-2 rounded-lg border border-gray-200 px-3 py-2 text-left text-sm hover:bg-gray-50"
                    >
                      <span>
                        <span className="font-medium">
                          {s.first_name} {s.last_name}
                        </span>
                        <span className="text-gray-500"> · {s.admission_number ?? s.student_id}</span>
                      </span>
                      <span className="text-xs text-gray-400">{s.enrollment_status}</span>
                    </button>
                  ))}
                {search.trim().length >= 3 && !(candidates ?? []).length && (
                  <p className="text-sm text-gray-400 py-2 text-center">No student matches</p>
                )}
              </div>
            </div>
          ) : (
            <>
              <div className="rounded-lg bg-gray-50 px-3 py-2 text-sm">
                <span className="font-medium">
                  {picked.first_name} {picked.last_name}
                </span>
                <span className="text-gray-500"> · {picked.admission_number ?? picked.student_id}</span>
              </div>

              <div className="grid sm:grid-cols-2 gap-4">
                <Input
                  label="Leaving date"
                  type="date"
                  value={form.leaving_date}
                  onChange={(e) => setForm({ ...form, leaving_date: e.target.value })}
                />
                <Select
                  label="Last class"
                  options={(classes ?? []).map((c) => ({ value: c.id, label: c.name }))}
                  placeholder="Current class"
                  value={form.last_class_id}
                  onChange={(e) => setForm({ ...form, last_class_id: e.target.value })}
                />
                <Input
                  label="Transfer to school (optional)"
                  value={form.transfer_to_school}
                  onChange={(e) => setForm({ ...form, transfer_to_school: e.target.value })}
                  placeholder="Leave blank for a leaving certificate"
                />
                <Select
                  label="Outstanding dues"
                  options={[
                    { value: "pending", label: "Pending - not cleared yet" },
                    { value: "cleared", label: "Cleared - nothing owed" },
                    { value: "waived", label: "Waived by the school" },
                  ]}
                  value={form.dues_status}
                  onChange={(e) => setForm({ ...form, dues_status: e.target.value })}
                />
              </div>

              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">Reason</label>
                <textarea
                  className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                  rows={2}
                  value={form.reason}
                  onChange={(e) => setForm({ ...form, reason: e.target.value })}
                  placeholder="Family relocation, transfer to another city..."
                />
              </div>

              {form.dues_status === "pending" && (
                <Input
                  label="Dues note"
                  value={form.dues_note}
                  onChange={(e) => setForm({ ...form, dues_note: e.target.value })}
                  placeholder="What is still owed / who is following up"
                />
              )}

              <label className="flex items-center gap-2 text-sm text-gray-700">
                <input
                  type="checkbox"
                  checked={form.property_returned}
                  onChange={(e) => setForm({ ...form, property_returned: e.target.checked })}
                  className="rounded border-gray-300"
                />
                School property returned (ID card, books, uniform...)
              </label>
              <Input
                label="Property note (optional)"
                value={form.property_note}
                onChange={(e) => setForm({ ...form, property_note: e.target.value })}
                placeholder="e.g. ID card and 2 books returned, uniform kept"
              />

              <div className="flex items-start gap-2 rounded-lg bg-amber-50 border border-amber-200 px-3 py-2 text-xs text-amber-800">
                <Banknote className="w-4 h-4 shrink-0 mt-0.5" />
                Approval is refused while dues are pending - the Accountant clears the fees; this desk only records the
                clearance status. Financial rows themselves are never edited here.
              </div>

              <div className="flex justify-end gap-2">
                <Button variant="secondary" onClick={() => setShowCreate(false)}>
                  Cancel
                </Button>
                <Button loading={createMutation.isPending} onClick={() => createMutation.mutate()}>
                  Submit request
                </Button>
              </div>
            </>
          )}
        </div>
      </Modal>

      {/* ---------------------------------------------- decide modal */}
      <Modal
        open={decideFor !== null}
        onClose={() => setDecideFor(null)}
        title={decideFor?.action === "approve" ? "Approve withdrawal" : "Reject withdrawal"}
      >
        <div className="space-y-4">
          <p className="text-sm text-gray-600">
            {decideFor?.row.student_name}
            {decideFor?.row.leaving_date ? ` · leaving ${formatDate(decideFor.row.leaving_date)}` : ""}
          </p>
          {decideFor?.action === "approve" && (
            <div className="rounded-lg bg-gray-50 px-3 py-2 text-sm space-y-1">
              <p>
                Dues: <Badge variant={DUES_VARIANT[decideFor.row.dues_status] ?? "neutral"}>{decideFor.row.dues_status}</Badge>
                {decideFor.row.outstanding_dues > 0 && (
                  <span className="text-red-600 ml-2">{formatCurrency(decideFor.row.outstanding_dues)} outstanding</span>
                )}
              </p>
              <p className="text-xs text-gray-500">
                Property: {decideFor.row.property_returned ? "returned" : "not returned"} · approving archives the
                student and keeps every academic and financial record.
              </p>
            </div>
          )}
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">
              {decideFor?.action === "approve" ? "Decision note (optional)" : "Rejection reason"}
            </label>
            <textarea
              className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
              rows={3}
              value={note}
              onChange={(e) => setNote(e.target.value)}
            />
          </div>
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={() => setDecideFor(null)}>
              Cancel
            </Button>
            <Button
              variant={decideFor?.action === "reject" ? "danger" : "primary"}
              loading={decideMutation.isPending}
              onClick={() =>
                decideFor &&
                decideMutation.mutate({
                  id: decideFor.row.id,
                  action: decideFor.action,
                  note: note || undefined,
                })
              }
            >
              {decideFor?.action === "approve" ? "Approve" : "Reject"}
            </Button>
          </div>
        </div>
      </Modal>
    </div>
  )
}

export default function LeavingCertificatesPage() {
  return (
    <PermissionGate codename="view_studentwithdrawal">
      <LeavingCertificatesPageInner />
    </PermissionGate>
  )
}
