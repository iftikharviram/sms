"use client"

import { useMemo, useState } from "react"
import Link from "next/link"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { registrarApi, fileUrl } from "@/lib/api"
import { usePermission } from "@/lib/auth"
import { Card, CardContent } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Select from "@/components/ui/select"
import { Modal } from "@/components/ui/modal"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { PermissionGate } from "@/components/permission-gate"
import { apiErrorMessage, formatDate } from "@/lib/utils"
import { toast } from "sonner"
import type { AdmissionDocument } from "@/lib/types"
import { BadgeCheck, ExternalLink, FileCheck2, Search, XCircle } from "lucide-react"

const STATUSES = [
  { value: "", label: "All documents" },
  { value: "pending", label: "Pending" },
  { value: "verified", label: "Verified" },
  { value: "rejected", label: "Rejected" },
]

const VARIANT: Record<string, "success" | "warning" | "danger"> = {
  verified: "success",
  pending: "warning",
  rejected: "danger",
}

const TYPE_LABEL: Record<string, string> = {
  birth_certificate: "Birth certificate",
  previous_report_card: "Previous report card",
  transfer_certificate: "Transfer certificate",
  student_photo: "Student photo",
  guardian_cnic: "Guardian CNIC",
  other: "Other",
}

/**
 * The document verification queue. Pending files land here (from an
 * application or uploaded against a student), and the Registrar marks each
 * one verified or rejected with a note - every decision is stamped with who
 * and when, and written to the student's change history.
 *
 * Verification never moves money and never changes a student's status; it
 * only clears paperwork.
 */
function StudentDocumentsPageInner() {
  const queryClient = useQueryClient()
  const { can } = usePermission()

  const [statusFilter, setStatusFilter] = useState("pending")
  const [search, setSearch] = useState("")
  const [decision, setDecision] = useState<{ doc: AdmissionDocument; status: "verified" | "rejected" } | null>(null)
  const [note, setNote] = useState("")

  const { data: documents, isLoading } = useQuery({
    queryKey: ["registrar-documents", statusFilter],
    queryFn: () =>
      registrarApi.documents
        .list({ status: statusFilter || undefined, limit: 300 })
        .then((r) => r.data as AdmissionDocument[]),
  })

  const verify = useMutation({
    mutationFn: ({ id, status, note: n }: { id: number; status: "verified" | "rejected"; note?: string }) =>
      registrarApi.documents.verify(id, status, n),
    onSuccess: (_res, vars) => {
      queryClient.invalidateQueries({ queryKey: ["registrar-documents"] })
      queryClient.invalidateQueries({ queryKey: ["registrar-dashboard"] })
      queryClient.invalidateQueries({ queryKey: ["student-changes"] })
      setDecision(null)
      setNote("")
      toast.success(vars.status === "verified" ? "Document verified" : "Document rejected")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Could not update the document")),
  })

  const filtered = useMemo(() => {
    const rows = documents ?? []
    if (!search.trim()) return rows
    const q = search.trim().toLowerCase()
    return rows.filter((row) =>
      [row.student_name, row.file_name, row.document_type].filter(Boolean).some((v) => v!.toLowerCase().includes(q))
    )
  }, [documents, search])

  const pendingCount = (documents ?? []).filter((d) => d.status === "pending").length

  if (isLoading) return <Spinner />

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">Student Documents</h1>
          <p className="text-sm text-gray-500 mt-1">
            {statusFilter === "pending" || statusFilter === ""
              ? `${pendingCount} document${pendingCount === 1 ? "" : "s"} waiting for verification`
              : `${filtered.length} document${filtered.length === 1 ? "" : "s"}`}
          </p>
        </div>
        <Link href="/admissions">
          <Button variant="outline">
            <FileCheck2 className="w-4 h-4 mr-2" /> Attach from an application
          </Button>
        </Link>
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <div className="relative flex-1 min-w-[220px] max-w-sm">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
          <input
            className="pl-10 pr-4 py-2 w-full border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
            placeholder="Search by student or file name..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            aria-label="Search documents"
          />
        </div>
        <Select
          aria-label="Filter by status"
          options={STATUSES}
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="w-48"
        />
      </div>

      <Card>
        <CardContent className="p-0">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[840px]">
              <thead className="bg-gray-50 border-b">
                <tr>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Student</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Document</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">File</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Uploaded</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Status</th>
                  <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {filtered.map((doc) => (
                  <tr key={doc.id} className="hover:bg-gray-50">
                    <td className="px-6 py-3">
                      {doc.student_id ? (
                        <Link href={`/students/${doc.student_id}`} className="text-sm font-medium hover:text-blue-600">
                          {doc.student_name || "Student"}
                        </Link>
                      ) : (
                        <span className="text-sm font-medium">{doc.student_name || "Application (not enrolled yet)"}</span>
                      )}
                      {doc.admission_id && !doc.student_id && (
                        <Link href={`/admissions/${doc.admission_id}`} className="block text-xs text-blue-600 hover:underline">
                          open application
                        </Link>
                      )}
                    </td>
                    <td className="px-6 py-3 text-sm text-gray-600">
                      {TYPE_LABEL[doc.document_type] ?? doc.document_type}
                    </td>
                    <td className="px-6 py-3 text-sm text-gray-600">
                      <a
                        href={fileUrl(doc.document_url) ?? undefined}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 text-blue-600 hover:underline max-w-[220px] truncate"
                      >
                        <ExternalLink className="w-3.5 h-3.5 shrink-0" />
                        {doc.file_name || "view file"}
                      </a>
                    </td>
                    <td className="px-6 py-3 text-sm text-gray-600">{formatDate(doc.created_at)}</td>
                    <td className="px-6 py-3">
                      <Badge variant={VARIANT[doc.status] ?? "neutral"}>{doc.status}</Badge>
                    </td>
                    <td className="px-6 py-3 text-right">
                      <div className="flex items-center justify-end gap-2">
                        {can("update_studentdocument") && (
                          <Button
                            variant="ghost"
                            size="sm"
                            onClick={() => {
                              setDecision({ doc, status: "verified" })
                              setNote("")
                            }}
                            disabled={doc.status === "verified"}
                          >
                            <BadgeCheck className="w-3.5 h-3.5 mr-1" /> Verify
                          </Button>
                        )}
                        {can("update_studentdocument") && (
                          <Button
                            variant="ghost"
                            size="sm"
                            className="text-red-600"
                            onClick={() => {
                              setDecision({ doc, status: "rejected" })
                              setNote("")
                            }}
                            disabled={doc.status === "rejected"}
                          >
                            <XCircle className="w-3.5 h-3.5 mr-1" /> Reject
                          </Button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
                {!filtered.length && (
                  <tr>
                    <td colSpan={6} className="px-6 py-12 text-center text-sm text-gray-400">
                      {statusFilter === "pending"
                        ? "Nothing pending - every document has been verified"
                        : "No documents match"}
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </CardContent>
      </Card>

      <Modal
        open={decision !== null}
        onClose={() => setDecision(null)}
        title={decision?.status === "verified" ? "Verify document" : "Reject document"}
      >
        <div className="space-y-4">
          <p className="text-sm text-gray-600">
            {decision?.doc.file_name || decision?.doc.document_type}
            {decision?.doc.student_name ? ` for ${decision.doc.student_name}` : ""}
          </p>
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">
              {decision?.status === "verified" ? "Note (optional)" : "Rejection reason"}
            </label>
            <textarea
              className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
              rows={3}
              value={note}
              onChange={(e) => setNote(e.target.value)}
              placeholder={
                decision?.status === "verified" ? "Original seen and matches the application" : "Blurry scan - please re-upload"
              }
            />
          </div>
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={() => setDecision(null)}>
              Cancel
            </Button>
            <Button
              variant={decision?.status === "rejected" ? "danger" : "primary"}
              loading={verify.isPending}
              onClick={() =>
                decision && verify.mutate({ id: decision.doc.id, status: decision.status, note: note || undefined })
              }
            >
              {decision?.status === "verified" ? "Mark verified" : "Reject document"}
            </Button>
          </div>
        </div>
      </Modal>
    </div>
  )
}

export default function StudentDocumentsPage() {
  return (
    <PermissionGate codename="view_studentdocument">
      <StudentDocumentsPageInner />
    </PermissionGate>
  )
}
