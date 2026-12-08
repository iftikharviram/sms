"use client"

import Link from "next/link"
import { useParams, useRouter } from "next/navigation"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { registrarApi } from "@/lib/api"
import { usePermission } from "@/lib/auth"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Button from "@/components/ui/button"
import { Modal } from "@/components/ui/modal"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { PermissionGate } from "@/components/permission-gate"
import { apiErrorMessage, formatDate } from "@/lib/utils"
import { toast } from "sonner"
import type { AdmissionApplication } from "@/lib/types"
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  BadgeCheck,
  CheckCircle2,
  Eye,
  FileText,
  Trash2,
  UserCheck,
  XCircle,
} from "lucide-react"
import { useState } from "react"

const STATUS_VARIANT: Record<string, "success" | "warning" | "danger" | "info" | "neutral"> = {
  draft: "neutral",
  submitted: "warning",
  under_review: "info",
  approved: "success",
  rejected: "danger",
  enrolled: "success",
}

/** The legal moves out of each state - mirrors the backend state map and
 *  the permission each endpoint actually requires. */
const NEXT_ACTIONS: Record<string, { key: string; label: string; perm: string }[]> = {
  draft: [
    { key: "submit", label: "Submit for review", perm: "update_admission" },
    { key: "reject", label: "Reject", perm: "approve_admission" },
  ],
  submitted: [
    { key: "review", label: "Start review", perm: "update_admission" },
    { key: "reject", label: "Reject", perm: "approve_admission" },
  ],
  under_review: [
    { key: "approve", label: "Approve", perm: "approve_admission" },
    { key: "reject", label: "Reject", perm: "approve_admission" },
  ],
  approved: [{ key: "enroll", label: "Enroll student", perm: "create_admission" }],
}

/**
 * One application, end to end: what was entered, what paperwork came with
 * it, and the buttons that move it along the workflow. Approving mints the
 * admission number and creates the student; enrolling puts them in the
 * current session. Both steps tell you what happened rather than silently
 * failing when another approval is needed first.
 */
function AdmissionDetailPageInner() {
  const params = useParams<{ id: string }>()
  const router = useRouter()
  const queryClient = useQueryClient()
  const { can } = usePermission()
  const admissionId = Number(params.id)

  const [note, setNote] = useState("")
  const [noteFor, setNoteFor] = useState<string | null>(null)

  const { data: admission, isLoading, isError } = useQuery({
    queryKey: ["admission", admissionId],
    queryFn: () => registrarApi.admissions.get(admissionId).then((r) => r.data as AdmissionApplication),
    enabled: Number.isFinite(admissionId),
  })

  const refresh = () => {
    queryClient.invalidateQueries({ queryKey: ["admission", admissionId] })
    queryClient.invalidateQueries({ queryKey: ["admissions"] })
    queryClient.invalidateQueries({ queryKey: ["registrar-dashboard"] })
    queryClient.invalidateQueries({ queryKey: ["students"] })
  }

  const act = useMutation({
    mutationFn: ({ action, note: n }: { action: string; note?: string }) => {
      switch (action) {
        case "submit":
          return registrarApi.admissions.submit(admissionId)
        case "review":
          return registrarApi.admissions.review(admissionId)
        case "approve":
          return registrarApi.admissions.approve(admissionId, n)
        case "reject":
          return registrarApi.admissions.reject(admissionId, n || "Does not meet the admission criteria")
        case "enroll":
          return registrarApi.admissions.enroll(admissionId)
        default:
          throw new Error(`unknown action ${action}`)
      }
    },
    onSuccess: (_res, variables) => {
      refresh()
      setNoteFor(null)
      setNote("")
      const messages: Record<string, string> = {
        submit: "Application submitted for review",
        review: "Moved to under review",
        approve: "Approved - admission number assigned and student record created",
        reject: "Application rejected",
        enroll: "Student enrolled in the current session",
      }
      toast.success(messages[variables.action] ?? "Saved")
      if (variables.action === "approve") {
        const id = _res.data as AdmissionApplication
        if (id.student_id) router.push(`/students/${id.student_id}`)
      }
    },
    onError: (err) => toast.error(apiErrorMessage(err, "That step is not allowed right now")),
  })

  if (isLoading) return <Spinner />
  if (isError || !admission) {
    return (
      <Card>
        <CardContent className="py-12 text-center text-sm text-gray-500">
          This application could not be loaded.
          <Link href="/admissions" className="block mt-3 text-blue-600 hover:underline">
            Back to applications
          </Link>
        </CardContent>
      </Card>
    )
  }

  const actions = (NEXT_ACTIONS[admission.status] ?? []).filter((a) => can(a.perm))
  const isFinal = ["approved", "enrolled", "rejected"].includes(admission.status)

  const run = (action: string) => {
    // Approve / reject carry a note, so ask for it first.
    if (action === "approve" || action === "reject") {
      setNoteFor(action)
      return
    }
    act.mutate({ action })
  }

  return (
    <div className="space-y-6 max-w-5xl">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <Link href="/admissions">
            <Button variant="ghost" size="sm">
              <ArrowLeft className="w-4 h-4" />
            </Button>
          </Link>
          <div>
            <h1 className="text-2xl font-bold">
              {admission.first_name} {admission.last_name}
            </h1>
            <p className="text-sm text-gray-500">
              {admission.admission_number || "No admission number yet"} · applied{" "}
              {formatDate(admission.submitted_at ?? admission.created_at)}
            </p>
          </div>
        </div>
        <Badge variant={STATUS_VARIANT[admission.status] ?? "neutral"}>
          {admission.status.replace(/_/g, " ")}
        </Badge>
      </div>

      {admission.status === "rejected" && admission.rejection_reason && (
        <div className="flex items-start gap-2 rounded-lg bg-red-50 border border-red-200 px-4 py-3 text-sm text-red-800">
          <XCircle className="w-4 h-4 mt-0.5 shrink-0" />
          <span>Rejected: {admission.rejection_reason}</span>
        </div>
      )}
      {admission.review_notes && admission.status !== "rejected" && (
        <div className="flex items-start gap-2 rounded-lg bg-blue-50 border border-blue-200 px-4 py-3 text-sm text-blue-800">
          <Eye className="w-4 h-4 mt-0.5 shrink-0" />
          <span>Review note: {admission.review_notes}</span>
        </div>
      )}

      {actions.length > 0 && (
        <Card>
          <CardContent className="flex flex-wrap items-center gap-2 py-4">
            <span className="text-sm font-medium text-gray-500 mr-2">Next step:</span>
            {actions.map((a) => (
              <Button
                key={a.key}
                variant={a.key === "reject" ? "danger" : a.key === "approve" ? "primary" : "secondary"}
                loading={act.isPending && act.variables?.action === a.key}
                onClick={() => run(a.key)}
              >
                {a.key === "submit" && <ArrowRight className="w-4 h-4 mr-2" />}
                {a.key === "review" && <Eye className="w-4 h-4 mr-2" />}
                {a.key === "approve" && <BadgeCheck className="w-4 h-4 mr-2" />}
                {a.key === "reject" && <XCircle className="w-4 h-4 mr-2" />}
                {a.key === "enroll" && <UserCheck className="w-4 h-4 mr-2" />}
                {a.label}
              </Button>
            ))}
            {admission.status === "approved" && admission.student_id && (
              <Link href={`/students/${admission.student_id}`}>
                <Button variant="ghost">
                  Open student record <ArrowRight className="w-4 h-4 ml-2" />
                </Button>
              </Link>
            )}
          </CardContent>
        </Card>
      )}

      <div className="grid lg:grid-cols-2 gap-6">
        <Card>
          <CardHeader>
            <h2 className="font-semibold">Personal</h2>
          </CardHeader>
          <CardContent className="grid grid-cols-1 sm:grid-cols-2 gap-y-2.5 text-sm">
            <Field label="Full name" value={`${admission.first_name} ${admission.last_name}`} />
            <Field label="Date of birth" value={formatDate(admission.date_of_birth)} />
            <Field label="Gender" value={admission.gender} />
            <Field label="CNIC" value={admission.cnic} />
            <Field label="Blood group" value={admission.blood_group} />
            <Field label="Religion" value={admission.religion} />
            <Field label="Previous school" value={admission.previous_school} />
            <Field label="Previous class" value={admission.previous_class} />
            <Field label="Previous result" value={admission.previous_result} />
            <Field label="Category" value={admission.student_category} />
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <h2 className="font-semibold">Parent / guardian</h2>
          </CardHeader>
          <CardContent className="grid grid-cols-1 sm:grid-cols-2 gap-y-2.5 text-sm">
            <Field label="Father" value={admission.father_name} hint={admission.father_phone} />
            <Field label="Mother" value={admission.mother_name} hint={admission.mother_phone} />
            <Field
              label="Guardian"
              value={admission.guardian_name}
              hint={`${admission.guardian_relationship ?? ""} ${admission.guardian_phone ?? ""}`.trim()}
            />
            <Field label="Emergency contact" value={admission.emergency_contact} />
            <Field label="Email" value={admission.email} />
            <Field label="Primary contact" value={admission.primary_contact_person} />
            <Field label="Authorized pickup" value={admission.authorized_pickup} />
            <Field label="Address" value={admission.address} full />
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <h2 className="font-semibold">Academic</h2>
          </CardHeader>
          <CardContent className="grid grid-cols-1 sm:grid-cols-2 gap-y-2.5 text-sm">
            <Field label="Admission date" value={formatDate(admission.admission_date)} />
            <Field label="Class id" value={admission.class_id ? String(admission.class_id) : null} />
            <Field label="Section id" value={admission.section_id ? String(admission.section_id) : null} />
            <Field label="Class teacher" value={admission.class_teacher} />
            <Field label="Previous record" value={admission.previous_record} full />
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <div className="flex items-center gap-2">
              <FileText className="w-5 h-5 text-blue-600" />
              <h2 className="font-semibold">Documents</h2>
            </div>
          </CardHeader>
          <CardContent className="space-y-2">
            {admission.documents.length ? (
              admission.documents.map((doc) => (
                <div key={doc.id} className="flex items-center justify-between gap-3 rounded-lg border border-gray-100 px-3 py-2">
                  <div className="min-w-0">
                    <p className="text-sm font-medium truncate">{doc.file_name || doc.document_type}</p>
                    <p className="text-xs text-gray-500">{doc.document_type.replace(/_/g, " ")}</p>
                  </div>
                  <Badge variant={doc.status === "verified" ? "success" : doc.status === "rejected" ? "danger" : "warning"}>
                    {doc.status}
                  </Badge>
                </div>
              ))
            ) : (
              <p className="text-sm text-gray-400 py-4 text-center">No documents attached</p>
            )}
            <Link href="/student-documents" className="block text-center text-sm text-blue-600 hover:underline pt-1">
              Verify on the documents queue
            </Link>
          </CardContent>
        </Card>
      </div>

      {!isFinal && (
        <p className="flex items-center gap-2 text-sm text-gray-500">
          <AlertTriangle className="w-4 h-4 text-amber-500" />
          Steps 1-3 stay editable while the application is open - once it is approved the record is frozen and edits go
          to the student&apos;s own record.
        </p>
      )}

      {/* Approve / reject with a note */}
      <Modal
        open={noteFor !== null}
        onClose={() => setNoteFor(null)}
        title={noteFor === "approve" ? "Approve admission" : "Reject application"}
      >
        <div className="space-y-4">
          <p className="text-sm text-gray-600">
            {noteFor === "approve"
              ? "Approving assigns the admission number (SCHOOL-CODE-YEAR-00001) and creates the student record. The student is enrolled in the next step."
              : "The reason is stored on the application and shown to anyone who opens it."}
          </p>
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">
              {noteFor === "approve" ? "Approval note (optional)" : "Rejection reason"}
            </label>
            <textarea
              className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
              rows={3}
              value={note}
              onChange={(e) => setNote(e.target.value)}
              placeholder={noteFor === "approve" ? "Documents verified, seat available" : "Seat unavailable for this session"}
            />
          </div>
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={() => setNoteFor(null)}>
              Cancel
            </Button>
            <Button
              variant={noteFor === "reject" ? "danger" : "primary"}
              loading={act.isPending}
              onClick={() => noteFor && act.mutate({ action: noteFor, note })}
            >
              {noteFor === "approve" ? (
                <>
                  <CheckCircle2 className="w-4 h-4 mr-2" /> Approve
                </>
              ) : (
                <>
                  <Trash2 className="w-4 h-4 mr-2" /> Reject
                </>
              )}
            </Button>
          </div>
        </div>
      </Modal>
    </div>
  )
}

function Field({ label, value, hint, full }: { label: string; value?: string | null; hint?: string | null; full?: boolean }) {
  if (!value && !hint) return null
  return (
    <div className={full ? "col-span-2" : ""}>
      <p className="text-xs text-gray-500">{label}</p>
      <p className="font-medium text-gray-800">
        {value}
        {hint && <span className="block text-xs font-normal text-gray-500">{hint}</span>}
      </p>
    </div>
  )
}

export default function AdmissionDetailPage() {
  return (
    <PermissionGate codename="view_admission">
      <AdmissionDetailPageInner />
    </PermissionGate>
  )
}
