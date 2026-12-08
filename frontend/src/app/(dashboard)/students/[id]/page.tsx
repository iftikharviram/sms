"use client"

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useParams } from "next/navigation"
import { studentsApi, qrApi, promotionsApi, registrarApi } from "@/lib/api"
import { usePermission } from "@/lib/auth"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import Button from "@/components/ui/button"
import { apiErrorMessage, formatDate, formatDateTime } from "@/lib/utils"
import type { QrCodeInfo, StudentChangeRow, StudentHistory } from "@/lib/types"
import { Mail, Phone, BookOpen, Camera, User, Users, HeartHandshake, QrCode, RefreshCw, Ban, Copy, ExternalLink, Download, History, ArrowRight } from "lucide-react"
import Link from "next/link"
import { ArrowLeft } from "lucide-react"
import Image from "next/image"
import { toast } from "sonner"


async function blobToDataUrl(blob: Blob): Promise<string> {
  const bytes = new Uint8Array(await blob.arrayBuffer())
  let binary = ""
  for (let i = 0; i < bytes.length; i++) binary += String.fromCharCode(bytes[i])
  return `data:image/png;base64,${btoa(binary)}`
}

function StudentQrCard({ studentId }: { studentId: number }) {
  const queryClient = useQueryClient()

  const { data: qr } = useQuery({
    queryKey: ["student-qr", studentId],
    queryFn: () => qrApi.student(studentId).then(r => r.data as QrCodeInfo),
  })

  const { data: qrImage } = useQuery({
    queryKey: ["student-qr-image", studentId, qr?.path],
    enabled: !!qr?.is_active,
    queryFn: () => qrApi.studentImage(studentId).then(r => blobToDataUrl(r.data as Blob)),
  })

  const refresh = () => {
    queryClient.invalidateQueries({ queryKey: ["student-qr"] })
    queryClient.invalidateQueries({ queryKey: ["student-qr-image"] })
  }

  const rotate = useMutation({
    mutationFn: () => qrApi.rotateStudent(studentId),
    onSuccess: () => { refresh(); toast.success("New QR issued — previously printed copies no longer work") },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed")),
  })

  const revoke = useMutation({
    mutationFn: () => qrApi.revokeStudent(studentId),
    onSuccess: () => { refresh(); toast.success("QR revoked") },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed")),
  })

  if (!qr) return null

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(qr.url)
      toast.success("QR link copied")
    } catch {
      toast.error("Could not copy the link")
    }
  }

  const download = () => {
    if (!qrImage) return
    const a = document.createElement("a")
    a.href = qrImage
    a.download = `student-qr-${studentId}.png`
    a.click()
  }

  return (
    <Card className="mt-6">
      <CardHeader>
        <div className="flex items-center justify-between">
          <h3 className="font-semibold text-gray-700 flex items-center gap-2"><QrCode className="w-4 h-4" /> Student QR Code</h3>
          <Badge variant={qr.is_active ? "success" : "danger"}>{qr.is_active ? "ACTIVE" : "REVOKED"}</Badge>
        </div>
      </CardHeader>
      <CardContent>
        <div className="flex flex-col sm:flex-row gap-6 items-start">
          <div className="shrink-0">
            {qr.is_active && qrImage ? (
              // eslint-disable-next-line @next/next/no-img-element
              <img src={qrImage} alt="Student QR code" width={168} height={168} className="border rounded-lg" />
            ) : (
              <div className="w-[168px] h-[168px] border rounded-lg flex items-center justify-center text-gray-400 text-sm">
                Revoked
              </div>
            )}
          </div>
          <div className="flex-1 space-y-3 text-sm">
            <p className="text-gray-600">
              Print this once on the ID card / fee book — the same code works every month. It opens a public page with
              the student&apos;s profile, current fee balance and attendance. It never exposes the address, CNIC or
              phone numbers.
            </p>
            <div className="flex items-center gap-2">
              <code className="flex-1 truncate bg-gray-50 border rounded px-2 py-1 text-xs">{qr.url}</code>
              <Button variant="ghost" size="sm" onClick={copy} title="Copy link"><Copy className="w-4 h-4" /></Button>
              <a href={qr.url} target="_blank" rel="noreferrer" title="Open the scanned page">
                <Button variant="ghost" size="sm"><ExternalLink className="w-4 h-4" /></Button>
              </a>
              <Button variant="ghost" size="sm" onClick={download} disabled={!qrImage} title="Download PNG"><Download className="w-4 h-4" /></Button>
            </div>
            <div className="flex gap-3 pt-1">
              <Button variant="outline" size="sm" onClick={() => { if (confirm("Rotate the QR? Every already-printed copy of this code stops working.")) rotate.mutate() }} loading={rotate.isPending}>
                <RefreshCw className="w-4 h-4 mr-2" /> Rotate
              </Button>
              <Button variant="danger" size="sm" onClick={() => { if (confirm("Revoke the QR? Scanning any printed copy will fail.")) revoke.mutate() }} disabled={!qr.is_active} loading={revoke.isPending}>
                <Ban className="w-4 h-4 mr-2" /> Revoke
              </Button>
            </div>
          </div>
        </div>
      </CardContent>
    </Card>
  )
}

function historyDecisionBadge(decision: string) {
  switch (decision) {
    case "promoted":
      return <Badge variant="success">Promoted</Badge>
    case "repeated":
      return <Badge variant="danger">Repeated</Badge>
    case "graduated":
      return <Badge variant="info">Graduated</Badge>
    case "withdrawn":
      return <Badge variant="neutral">Withdrawn</Badge>
    default:
      return <Badge variant="neutral">{decision}</Badge>
  }
}

function AcademicHistoryCard({ studentId }: { studentId: number }) {
  const { can } = usePermission()
  const { data: history, isLoading } = useQuery({
    queryKey: ["student-history", studentId],
    enabled: can("view_promotion"),
    queryFn: () => promotionsApi.studentHistory(studentId).then(r => r.data as StudentHistory),
  })

  if (!can("view_promotion")) return null
  if (isLoading) return <Spinner />
  if (!history) return null

  const hasEnrollments = history.enrollments.length > 0
  const hasPromotions = history.promotions.length > 0
  if (!hasEnrollments && !hasPromotions) return null

  return (
    <Card>
      <CardHeader>
        <h3 className="font-semibold text-gray-700 flex items-center gap-2"><History className="w-4 h-4" /> Academic History</h3>
      </CardHeader>
      <CardContent className="space-y-6">
        {hasEnrollments && (
          <div className="space-y-2">
            <h4 className="text-sm font-medium text-gray-600">Year-wise enrollment</h4>
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="bg-gray-50 border-b text-xs text-gray-500 uppercase">
                  <tr>
                    <th className="text-left px-3 py-2">Academic year</th>
                    <th className="text-left px-3 py-2">Class</th>
                    <th className="text-left px-3 py-2">Section</th>
                    <th className="text-right px-3 py-2">Roll no</th>
                    <th className="text-left px-3 py-2">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {history.enrollments.map((e) => (
                    <tr key={e.id}>
                      <td className="px-3 py-2 font-medium">{e.academic_year || "-"}</td>
                      <td className="px-3 py-2">{e.class_name || "-"}</td>
                      <td className="px-3 py-2">{e.section_name || "-"}</td>
                      <td className="px-3 py-2 text-right">{e.roll_number || "-"}</td>
                      <td className="px-3 py-2"><Badge variant={e.status === "active" ? "success" : "neutral"}>{e.status}</Badge></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="text-xs text-gray-500">
              Past years are kept forever - closing a year never rewrites these rows.
            </p>
          </div>
        )}

        {hasPromotions && (
          <div className="space-y-2">
            <h4 className="text-sm font-medium text-gray-600">Promotion decisions</h4>
            <div className="space-y-2">
              {history.promotions.map((p) => (
                <div key={p.id} className="rounded-lg border border-gray-200 px-4 py-3 text-sm">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-gray-600">
                      {p.from_academic_year} · {p.from_class || "-"}
                      {p.from_section ? ` · ${p.from_section}` : ""}
                    </span>
                    <ArrowRight className="w-4 h-4 text-gray-400" />
                    <span className="text-gray-600">
                      {p.to_academic_year || "-"} · {p.to_class || "-"}
                      {p.to_section ? ` · ${p.to_section}` : ""}
                    </span>
                    {historyDecisionBadge(p.decision)}
                    {p.is_overridden && <Badge variant="warning">override</Badge>}
                  </div>
                  <div className="mt-1 text-xs text-gray-500 flex flex-wrap gap-x-3">
                    {p.average_percentage !== null && <span>Average {p.average_percentage}%</span>}
                    {p.pass_status && <span className="capitalize">{p.pass_status}</span>}
                    {p.promoted_by && <span>by {p.promoted_by}</span>}
                    {p.processed_at && <span>{formatDate(p.processed_at)}</span>}
                    {p.remarks && <span className="text-gray-600">{p.remarks}</span>}
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}
      </CardContent>
    </Card>
  )
}

/**
 * Who changed what on this record and when - the registrar's audit trail
 * (admission, allocation, document and status edits all land here). Only
 * staff with `view_student` can read it; the endpoint itself refuses anyone
 * without that permission, so the query is simply never fired otherwise.
 */
function ChangeHistoryCard({ studentId }: { studentId: number }) {
  const { can } = usePermission()
  const enabled = can("view_student")

  const { data: changes, isLoading } = useQuery({
    queryKey: ["student-changes", studentId],
    queryFn: () => registrarApi.students.changes({ student_id: studentId, limit: 50 }).then(r => r.data as StudentChangeRow[]),
    enabled,
  })

  if (!enabled) return null

  return (
    <Card>
      <CardHeader>
        <h3 className="font-semibold text-gray-700 flex items-center gap-2">
          <History className="w-4 h-4" /> Change History
        </h3>
      </CardHeader>
      <CardContent>
        {isLoading ? (
          <Spinner />
        ) : !(changes ?? []).length ? (
          <p className="text-sm text-gray-400 py-4 text-center">
            Nothing has been changed on this record since admission
          </p>
        ) : (
          <ol className="space-y-3">
            {changes!.map(row => (
              <li key={row.id} className="rounded-lg border border-gray-100 px-3 py-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-sm font-medium capitalize">{row.section}</span>
                  <span className="text-xs text-gray-400">
                    {row.changed_by_name ? `${row.changed_by_name} · ` : ""}
                    {row.created_at ? formatDateTime(row.created_at) : "-"}
                  </span>
                </div>
                <ul className="mt-1 space-y-0.5 text-xs text-gray-600">
                  {Object.entries(row.changes || {}).map(([field, delta]) => (
                    <li key={field}>
                      <span className="text-gray-500">{field}:</span>{" "}
                      <span className="text-red-500 line-through">{String(delta?.from ?? "—")}</span>{" "}
                      <ArrowRight className="w-3 h-3 inline" />{" "}
                      <span className="text-green-700">{String(delta?.to ?? "—")}</span>
                    </li>
                  ))}
                </ul>
                {row.note && <p className="mt-1 text-xs text-gray-500">{row.note}</p>}
              </li>
            ))}
          </ol>
        )}
      </CardContent>
    </Card>
  )
}

export default function StudentDetailPage() {
  const { id } = useParams<{ id: string }>()
  const { data: student, isLoading } = useQuery({
    queryKey: ["student", id],
    queryFn: () => studentsApi.get(Number(id)).then(r => r.data),
  })

  if (isLoading) return <Spinner />
  if (!student) return <p className="text-gray-500">Student not found</p>

  return (
    <div className="space-y-6">
      <Link href="/students" className="inline-flex items-center gap-1 text-sm text-gray-500 hover:text-gray-700">
        <ArrowLeft className="w-4 h-4" /> Back to Students
      </Link>

      <Card>
        <CardHeader>
          <div className="flex items-start justify-between">
            <div className="flex items-center gap-4">
              <div className="w-16 h-16 rounded-full overflow-hidden bg-gray-100 flex-shrink-0">
                {student.photo ? (
                  <Image src={studentsApi.photoUrl(student.photo)!} alt="" width={64} height={64} className="object-cover w-full h-full" />
                ) : (
                  <div className="w-full h-full flex items-center justify-center text-gray-400"><Camera className="w-6 h-6" /></div>
                )}
              </div>
              <div>
                <h1 className="text-2xl font-bold">{student.first_name} {student.last_name}</h1>
                <p className="text-gray-500 font-mono">{student.student_id}</p>
                {student.roll_number && <p className="text-sm text-gray-400">Roll No: {student.roll_number}</p>}
              </div>
            </div>
            <Badge variant={student.enrollment_status === "active" ? "success" : "danger"}>
              {student.enrollment_status}
            </Badge>
          </div>
        </CardHeader>
        <CardContent>
          <div className="grid md:grid-cols-2 gap-6">
            <div className="space-y-4">
              <h3 className="font-semibold text-gray-700 flex items-center gap-2"><BookOpen className="w-4 h-4" /> Academic</h3>
              <div className="space-y-2 text-sm">
                <div className="flex justify-between"><span className="text-gray-500">Class</span><span>{student.school_class?.name || "-"}</span></div>
                <div className="flex justify-between"><span className="text-gray-500">Section</span><span>{student.section?.name || "-"}</span></div>
                <div className="flex justify-between"><span className="text-gray-500">Roll Number</span><span>{student.roll_number || "-"}</span></div>
                <div className="flex justify-between"><span className="text-gray-500">Admission Date</span><span>{formatDate(student.admission_date)}</span></div>
                {student.family && (
                  <div className="flex justify-between items-center">
                    <span className="text-gray-500 flex items-center gap-1"><HeartHandshake className="w-3 h-3" /> Family</span>
                    <Link href={`/families/${student.family.id}`} className="font-mono text-indigo-600 hover:underline">
                      {student.family.family_code} · {student.family.family_name}
                    </Link>
                  </div>
                )}
              </div>
            </div>
            <div className="space-y-4">
              <h3 className="font-semibold text-gray-700 flex items-center gap-2"><User className="w-4 h-4" /> Personal</h3>
              <div className="space-y-2 text-sm">
                <div className="flex justify-between"><span className="text-gray-500">Gender</span><span className="capitalize">{student.gender || "-"}</span></div>
                <div className="flex justify-between"><span className="text-gray-500">Date of Birth</span><span>{formatDate(student.date_of_birth)}</span></div>
                <div className="flex justify-between"><span className="text-gray-500">CNIC / B-Form</span><span>{student.cnic || "-"}</span></div>
                <div className="flex justify-between"><span className="text-gray-500">Phone</span><span className="flex items-center gap-1"><Phone className="w-3 h-3" />{student.phone || "-"}</span></div>
                <div className="flex justify-between"><span className="text-gray-500">Email</span><span className="flex items-center gap-1"><Mail className="w-3 h-3" />{student.email || "-"}</span></div>
                <div className="flex justify-between"><span className="text-gray-500">Address</span><span>{student.address || "-"}</span></div>
              </div>
            </div>
          </div>

          <div className="grid md:grid-cols-2 gap-6 mt-6 pt-6 border-t">
            <div className="space-y-4">
              <h3 className="font-semibold text-gray-700 flex items-center gap-2"><Users className="w-4 h-4" /> Father&apos;s Information</h3>
              <div className="space-y-2 text-sm">
                <div className="flex justify-between"><span className="text-gray-500">Name</span><span>{student.father_name || "-"}</span></div>
                <div className="flex justify-between"><span className="text-gray-500">CNIC</span><span>{student.father_cnic || "-"}</span></div>
                <div className="flex justify-between"><span className="text-gray-500">Phone</span><span className="flex items-center gap-1"><Phone className="w-3 h-3" />{student.father_phone || "-"}</span></div>
                <div className="flex justify-between"><span className="text-gray-500">WhatsApp</span><span>{student.father_whatsapp || "-"}</span></div>
                <div className="flex justify-between"><span className="text-gray-500">Workplace</span><span>{student.father_workplace || "-"}</span></div>
              </div>
            </div>
            <div className="space-y-4">
              <h3 className="font-semibold text-gray-700 flex items-center gap-2"><Users className="w-4 h-4" /> Mother&apos;s Information</h3>
              <div className="space-y-2 text-sm">
                <div className="flex justify-between"><span className="text-gray-500">Name</span><span>{student.mother_name || "-"}</span></div>
                <div className="flex justify-between"><span className="text-gray-500">CNIC</span><span>{student.mother_cnic || "-"}</span></div>
                <div className="flex justify-between"><span className="text-gray-500">Phone</span><span className="flex items-center gap-1"><Phone className="w-3 h-3" />{student.mother_phone || "-"}</span></div>
                <div className="flex justify-between"><span className="text-gray-500">WhatsApp</span><span>{student.mother_whatsapp || "-"}</span></div>
                <div className="flex justify-between"><span className="text-gray-500">Workplace</span><span>{student.mother_workplace || "-"}</span></div>
              </div>
            </div>
          </div>
        </CardContent>
      </Card>
      <StudentQrCard studentId={student.id} />
      <AcademicHistoryCard studentId={student.id} />
      <ChangeHistoryCard studentId={student.id} />
    </div>
  )
}
