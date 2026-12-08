"use client"

import { useMemo, useState } from "react"
import Link from "next/link"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { registrarApi, classesApi } from "@/lib/api"
import { usePermission } from "@/lib/auth"
import { Card, CardContent } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import Select from "@/components/ui/select"
import { Modal } from "@/components/ui/modal"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { PermissionGate } from "@/components/permission-gate"
import { apiErrorMessage, formatDate } from "@/lib/utils"
import { toast } from "sonner"
import type { AdmissionInquiry, SchoolClass } from "@/lib/types"
import { ArrowRight, Phone, Plus, Search, UserPlus } from "lucide-react"

/** Every state an inquiry can be in, in the order the pipeline moves them. */
const STATUSES = [
  { value: "new", label: "New" },
  { value: "contacted", label: "Contacted" },
  { value: "visit_scheduled", label: "Visit scheduled" },
  { value: "application_submitted", label: "Application submitted" },
  { value: "admission_approved", label: "Admission approved" },
  { value: "rejected", label: "Rejected" },
  { value: "converted", label: "Converted" },
]

const STATUS_VARIANT: Record<string, "success" | "warning" | "danger" | "info" | "neutral"> = {
  new: "warning",
  contacted: "info",
  visit_scheduled: "info",
  application_submitted: "info",
  admission_approved: "success",
  rejected: "danger",
  converted: "success",
}

const SOURCES = ["Website", "Walk-in", "Phone call", "WhatsApp", "Referral", "Advertisement", "Other"]

const EMPTY_FORM = {
  student_name: "",
  guardian_name: "",
  contact_number: "",
  interested_class_id: "",
  previous_school: "",
  inquiry_date: new Date().toISOString().slice(0, 10),
  source: "",
  remarks: "",
  status: "new",
}

/**
 * The admission pipeline's front door: everyone who called, walked in or
 * filled the form out is logged here with who they are and what they want,
 * then worked through the statuses until they are converted into a real
 * application (one click, never a re-typed record).
 */
function AdmissionInquiriesPageInner() {
  const queryClient = useQueryClient()
  const { can } = usePermission()

  const [search, setSearch] = useState("")
  const [statusFilter, setStatusFilter] = useState("")
  const [showModal, setShowModal] = useState(false)
  const [editId, setEditId] = useState<number | null>(null)
  const [form, setForm] = useState(EMPTY_FORM)

  const { data: inquiries, isLoading } = useQuery({
    queryKey: ["admission-inquiries", statusFilter],
    queryFn: () =>
      registrarApi.inquiries.list({ status: statusFilter || undefined, limit: 300 }).then(
        (r) => r.data as AdmissionInquiry[]
      ),
  })

  const { data: classes } = useQuery({
    queryKey: ["classes"],
    queryFn: () => classesApi.list().then((r) => r.data as SchoolClass[]),
  })

  const saveMutation = useMutation({
    mutationFn: (payload: unknown) =>
      editId ? registrarApi.inquiries.update(editId, payload) : registrarApi.inquiries.create(payload),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["admission-inquiries"] })
      queryClient.invalidateQueries({ queryKey: ["registrar-dashboard"] })
      setShowModal(false)
      setForm(EMPTY_FORM)
      setEditId(null)
      toast.success(editId ? "Inquiry updated" : "Inquiry recorded")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to save inquiry")),
  })

  const convertMutation = useMutation({
    mutationFn: (id: number) => registrarApi.inquiries.convert(id),
    onSuccess: (res) => {
      queryClient.invalidateQueries({ queryKey: ["admission-inquiries"] })
      queryClient.invalidateQueries({ queryKey: ["registrar-dashboard"] })
      const admissionId = (res.data as AdmissionInquiry).admission_id
      toast.success("Draft application opened")
      if (admissionId) window.location.href = `/admissions/${admissionId}`
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Could not convert this inquiry")),
  })

  const openCreate = () => {
    setEditId(null)
    setForm(EMPTY_FORM)
    setShowModal(true)
  }

  const openEdit = (inq: AdmissionInquiry) => {
    setEditId(inq.id)
    setForm({
      student_name: inq.student_name,
      guardian_name: inq.guardian_name ?? "",
      contact_number: inq.contact_number ?? "",
      interested_class_id: inq.interested_class_id ? String(inq.interested_class_id) : "",
      previous_school: inq.previous_school ?? "",
      inquiry_date: inq.inquiry_date,
      source: inq.source ?? "",
      remarks: inq.remarks ?? "",
      status: inq.status,
    })
    setShowModal(true)
  }

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    saveMutation.mutate({
      ...form,
      interested_class_id: form.interested_class_id ? Number(form.interested_class_id) : null,
      source: form.source || null,
      guardian_name: form.guardian_name || null,
      contact_number: form.contact_number || null,
      previous_school: form.previous_school || null,
      remarks: form.remarks || null,
    })
  }

  const filtered = useMemo(() => {
    const rows = inquiries ?? []
    if (!search.trim()) return rows
    const q = search.trim().toLowerCase()
    return rows.filter((row) =>
      [row.student_name, row.guardian_name, row.contact_number, row.previous_school, row.remarks]
        .filter(Boolean)
        .some((value) => value!.toLowerCase().includes(q))
    )
  }, [inquiries, search])

  const pendingCount = (inquiries ?? []).filter((row) =>
    ["new", "contacted", "visit_scheduled"].includes(row.status)
  ).length

  if (isLoading) return <Spinner />

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">Admission Inquiries</h1>
          <p className="text-sm text-gray-500 mt-1">
            {pendingCount} still open · convert a warm one straight into an application
          </p>
        </div>
        {can("create_admissioninquiry") && (
          <Button onClick={openCreate}>
            <Plus className="w-4 h-4 mr-2" /> Record Inquiry
          </Button>
        )}
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <div className="relative flex-1 min-w-[220px] max-w-sm">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
          <input
            className="pl-10 pr-4 py-2 w-full border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
            placeholder="Search by student, guardian, phone..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            aria-label="Search inquiries"
          />
        </div>
        <Select
          aria-label="Filter by status"
          options={[{ value: "", label: "All statuses" }, ...STATUSES]}
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="w-56"
        />
      </div>

      <Card>
        <CardContent className="p-0">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[860px]">
              <thead className="bg-gray-50 border-b">
                <tr>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Student</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Guardian</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Contact</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Interested Class</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Inquiry</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Status</th>
                  <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {filtered.map((inq) => (
                  <tr key={inq.id} className="hover:bg-gray-50">
                    <td className="px-6 py-3">
                      <p className="text-sm font-medium">{inq.student_name}</p>
                      {inq.previous_school && (
                        <p className="text-xs text-gray-500">from {inq.previous_school}</p>
                      )}
                    </td>
                    <td className="px-6 py-3 text-sm text-gray-600">{inq.guardian_name || "-"}</td>
                    <td className="px-6 py-3 text-sm text-gray-600">
                      {inq.contact_number ? (
                        <span className="inline-flex items-center gap-1">
                          <Phone className="w-3.5 h-3.5 text-gray-400" />
                          {inq.contact_number}
                        </span>
                      ) : (
                        "-"
                      )}
                    </td>
                    <td className="px-6 py-3 text-sm text-gray-600">
                      {inq.interested_class_name || "-"}
                    </td>
                    <td className="px-6 py-3 text-sm text-gray-600">
                      <p>{formatDate(inq.inquiry_date)}</p>
                      {inq.source && <p className="text-xs text-gray-400">{inq.source}</p>}
                    </td>
                    <td className="px-6 py-3">
                      <Badge variant={STATUS_VARIANT[inq.status] ?? "neutral"}>
                        {inq.status.replace(/_/g, " ")}
                      </Badge>
                    </td>
                    <td className="px-6 py-3">
                      <div className="flex items-center justify-end gap-2">
                        {can("update_admissioninquiry") && (
                          <Button variant="ghost" size="sm" onClick={() => openEdit(inq)}>
                            Edit
                          </Button>
                        )}
                        {can("create_admission") &&
                          !inq.admission_id &&
                          inq.status !== "rejected" && (
                            <Button
                              variant="outline"
                              size="sm"
                              loading={convertMutation.isPending && convertMutation.variables === inq.id}
                              onClick={() => convertMutation.mutate(inq.id)}
                            >
                              <UserPlus className="w-3.5 h-3.5 mr-1" /> Convert
                            </Button>
                          )}
                        {inq.admission_id && (
                          <Link href={`/admissions/${inq.admission_id}`}>
                            <Button variant="ghost" size="sm">
                              Application <ArrowRight className="w-3.5 h-3.5 ml-1" />
                            </Button>
                          </Link>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
                {!filtered.length && (
                  <tr>
                    <td colSpan={7} className="px-6 py-12 text-center text-sm text-gray-400">
                      No inquiries match - record the first one to start the pipeline
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardContent className="py-4 text-sm text-gray-500">
          Move an inquiry along its pipeline with the status column - only{" "}
          <span className="font-medium">new</span>, <span className="font-medium">contacted</span> and{" "}
          <span className="font-medium">visit scheduled</span> count as still-open on the dashboard.
        </CardContent>
      </Card>

      <Modal
        open={showModal}
        onClose={() => setShowModal(false)}
        title={editId ? "Edit Inquiry" : "Record an Inquiry"}
        size="lg"
      >
        <form onSubmit={handleSubmit} className="space-y-4">
          <div className="grid sm:grid-cols-2 gap-4">
            <Input
              label="Student name"
              required
              value={form.student_name}
              onChange={(e) => setForm({ ...form, student_name: e.target.value })}
            />
            <Input
              label="Parent / guardian"
              value={form.guardian_name}
              onChange={(e) => setForm({ ...form, guardian_name: e.target.value })}
            />
            <Input
              label="Contact number"
              value={form.contact_number}
              onChange={(e) => setForm({ ...form, contact_number: e.target.value })}
            />
            <Select
              label="Interested class"
              options={(classes ?? []).map((c) => ({ value: c.id, label: c.name }))}
              placeholder="Not decided yet"
              value={form.interested_class_id}
              onChange={(e) => setForm({ ...form, interested_class_id: e.target.value })}
            />
            <Input
              label="Previous school"
              value={form.previous_school}
              onChange={(e) => setForm({ ...form, previous_school: e.target.value })}
            />
            <Input
              label="Inquiry date"
              type="date"
              required
              value={form.inquiry_date}
              onChange={(e) => setForm({ ...form, inquiry_date: e.target.value })}
            />
            <Select
              label="Source"
              options={SOURCES.map((s) => ({ value: s, label: s }))}
              placeholder="How did they reach us?"
              value={form.source}
              onChange={(e) => setForm({ ...form, source: e.target.value })}
            />
            <Select
              label="Status"
              options={STATUSES}
              value={form.status}
              onChange={(e) => setForm({ ...form, status: e.target.value })}
            />
          </div>
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">Remarks</label>
            <textarea
              className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm shadow-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
              rows={3}
              value={form.remarks}
              onChange={(e) => setForm({ ...form, remarks: e.target.value })}
              placeholder="Anything worth remembering: sibling already here, wants class 7, visiting Friday..."
            />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="secondary" onClick={() => setShowModal(false)}>
              Cancel
            </Button>
            <Button type="submit" loading={saveMutation.isPending}>
              {editId ? "Save changes" : "Record inquiry"}
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  )
}

export default function AdmissionInquiriesPage() {
  return (
    <PermissionGate codename="view_admissioninquiry">
      <AdmissionInquiriesPageInner />
    </PermissionGate>
  )
}
