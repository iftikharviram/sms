"use client"

import { useEffect, useMemo, useRef, useState } from "react"
import Link from "next/link"
import { useRouter } from "next/navigation"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { registrarApi, classesApi } from "@/lib/api"
import { usePermission } from "@/lib/auth"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import Select from "@/components/ui/select"
import { Badge } from "@/components/ui/badge"
import { PermissionGate } from "@/components/permission-gate"
import { apiErrorMessage, formatDate } from "@/lib/utils"
import { toast } from "sonner"
import type { AdmissionApplication, AdmissionDocument, RegistrarParent, SchoolClass, SectionSeat } from "@/lib/types"
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  BookOpen,
  Check,
  FileText,
  Search,
  Upload,
  User,
  Users,
  X,
} from "lucide-react"

const STEPS = [
  { key: "personal", label: "Personal", icon: User },
  { key: "guardian", label: "Parent / Guardian", icon: Users },
  { key: "academic", label: "Academic", icon: BookOpen },
  { key: "documents", label: "Documents", icon: FileText },
  { key: "review", label: "Review", icon: Check },
]

const DOC_TYPES = [
  { value: "birth_certificate", label: "Birth certificate" },
  { value: "previous_report_card", label: "Previous report card" },
  { value: "transfer_certificate", label: "Transfer certificate" },
  { value: "student_photo", label: "Student photo" },
  { value: "guardian_cnic", label: "Guardian CNIC" },
  { value: "other", label: "Other" },
]

const DOC_VARIANT: Record<string, "success" | "warning" | "danger"> = {
  verified: "success",
  pending: "warning",
  rejected: "danger",
}

const EMPTY = {
  // step 1 - personal
  first_name: "",
  last_name: "",
  date_of_birth: "",
  gender: "",
  cnic: "",
  blood_group: "",
  religion: "",
  previous_school: "",
  previous_class: "",
  // step 2 - guardian
  father_name: "",
  father_phone: "",
  mother_name: "",
  mother_phone: "",
  guardian_name: "",
  guardian_relationship: "",
  guardian_phone: "",
  email: "",
  address: "",
  emergency_contact: "",
  primary_contact_person: "",
  authorized_pickup: "",
  parent_id: "",
  // step 3 - academic
  admission_date: new Date().toISOString().slice(0, 10),
  class_id: "",
  section_id: "",
  previous_record: "",
  previous_result: "",
  class_teacher: "",
  student_category: "regular",
}

type FormState = typeof EMPTY

/**
 * The five-step admission form.
 *
 * 1-3 build the application and can be saved as a draft at any point; step 4
 * attaches the paperwork (each file is pending until verified on the queue
 * page); step 5 is the read-over before it goes to review.
 *
 * Step 2 never duplicates a household: type an existing guardian's phone and
 * their record is offered for reuse, so a sibling lands in the same family.
 * Step 3 only offers sections that actually have a free seat.
 */
function NewAdmissionPageInner() {
  const router = useRouter()
  const queryClient = useQueryClient()
  const { can } = usePermission()

  const [step, setStep] = useState(0)
  const [form, setForm] = useState<FormState>(EMPTY)
  const [admissionId, setAdmissionId] = useState<number | null>(null)
  const [docType, setDocType] = useState("birth_certificate")
  const [docFile, setDocFile] = useState<File | null>(null)
  const [guardianSearch, setGuardianSearch] = useState("")
  const createdRef = useRef(false)

  const set = (patch: Partial<FormState>) => setForm((f) => ({ ...f, ...patch }))

  const { data: classes } = useQuery({
    queryKey: ["classes"],
    queryFn: () => classesApi.list().then((r) => r.data as SchoolClass[]),
  })

  // Seats are only meaningful once a class is chosen, and the list refreshes
  // as other applications take seats.
  const { data: seats } = useQuery({
    queryKey: ["section-seats", form.class_id],
    queryFn: () =>
      registrarApi.admissions.seats().then((r) => r.data as SectionSeat[]),
    enabled: !!form.class_id,
  })

  const classSections = useMemo(() => {
    const cls = (classes ?? []).find((c) => String(c.id) === form.class_id)
    if (!cls) return []
    const withSeats = (seats ?? []).filter((s) => s.class_id === cls.id)
    // Fall back to the class's own sections if seats have not loaded yet.
    return withSeats.length ? withSeats : cls.sections.map((s) => ({ ...s, occupied: 0, free: s.capacity ?? null, is_full: false }))
  }, [classes, seats, form.class_id])

  const { data: guardians } = useQuery({
    queryKey: ["registrar-parents", guardianSearch],
    queryFn: () => registrarApi.parents.list(guardianSearch).then((r) => r.data as RegistrarParent[]),
    enabled: guardianSearch.trim().length >= 3,
  })

  const { data: application } = useQuery({
    queryKey: ["admission", admissionId],
    queryFn: () => registrarApi.admissions.get(admissionId!).then((r) => r.data as AdmissionApplication),
    enabled: admissionId !== null,
  })

  const createMutation = useMutation({
    mutationFn: (payload: unknown) => registrarApi.admissions.create(payload),
    onSuccess: (res) => {
      const created = res.data as AdmissionApplication
      setAdmissionId(created.id)
      createdRef.current = true
      queryClient.invalidateQueries({ queryKey: ["admissions"] })
      queryClient.invalidateQueries({ queryKey: ["registrar-dashboard"] })
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Could not start the application")),
  })

  const updateMutation = useMutation({
    mutationFn: ({ id, payload }: { id: number; payload: unknown }) =>
      registrarApi.admissions.update(id, payload),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["admissions"] })
      queryClient.invalidateQueries({ queryKey: ["admission", admissionId] })
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Could not save the application")),
  })

  const uploadMutation = useMutation({
    mutationFn: ({ id, file, type }: { id: number; file: File; type: string }) =>
      registrarApi.admissions.uploadDocument(id, file, type),
    onSuccess: () => {
      setDocFile(null)
      queryClient.invalidateQueries({ queryKey: ["admission", admissionId] })
      toast.success("Document attached - it is pending verification")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Upload failed")),
  })

  const payloadFor = (f: FormState) => ({
    first_name: f.first_name.trim(),
    last_name: f.last_name.trim(),
    date_of_birth: f.date_of_birth || null,
    gender: f.gender || null,
    cnic: f.cnic || null,
    blood_group: f.blood_group || null,
    religion: f.religion || null,
    previous_school: f.previous_school || null,
    previous_class: f.previous_class || null,
    father_name: f.father_name || null,
    father_phone: f.father_phone || null,
    mother_name: f.mother_name || null,
    mother_phone: f.mother_phone || null,
    guardian_name: f.guardian_name || null,
    guardian_relationship: f.guardian_relationship || null,
    guardian_phone: f.guardian_phone || null,
    email: f.email || null,
    address: f.address || null,
    emergency_contact: f.emergency_contact || null,
    primary_contact_person: f.primary_contact_person || null,
    authorized_pickup: f.authorized_pickup || null,
    parent_id: f.parent_id ? Number(f.parent_id) : null,
    admission_date: f.admission_date || null,
    class_id: f.class_id ? Number(f.class_id) : null,
    section_id: f.section_id ? Number(f.section_id) : null,
    previous_record: f.previous_record || null,
    previous_result: f.previous_result || null,
    class_teacher: f.class_teacher || null,
    student_category: f.student_category,
  })

  /** Persist whatever steps have been filled in, creating the draft once. */
  const save = async (): Promise<number | null> => {
    const payload = payloadFor(form)
    if (admissionId) {
      await updateMutation.mutateAsync({ id: admissionId, payload })
      return admissionId
    }
    const res = await createMutation.mutateAsync(payload)
    const created = res.data as AdmissionApplication
    setAdmissionId(created.id)
    return created.id
  }

  const goNext = async () => {
    if (step === 0 && (!form.first_name.trim() || !form.last_name.trim())) {
      toast.error("First and last name are required")
      return
    }
    if (step === 2 && form.class_id && !form.section_id) {
      // A class without a section is legal (placement happens later), but a
      // chosen section that is full is not.
      toast.error("Pick a section with a free seat, or leave the section empty")
      return
    }
    try {
      await save()
      setStep((s) => Math.min(s + 1, STEPS.length - 1))
    } catch {
      /* toast already shown */
    }
  }

  const goBack = () => setStep((s) => Math.max(s - 1, 0))

  const submitMutation = useMutation({
    mutationFn: async () => {
      const id = await save()
      if (!id) throw new Error("no id")
      return registrarApi.admissions.submit(id)
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["admissions"] })
      queryClient.invalidateQueries({ queryKey: ["registrar-dashboard"] })
      toast.success("Application submitted for review")
      router.push(admissionId ? `/admissions/${admissionId}` : "/admissions")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Could not submit the application")),
  })

  // Seed the guardian step with the applicant's own name as a sensible start.
  useEffect(() => {
    if (!form.guardian_name && form.first_name && createdRef.current === false && step === 1) {
      set({ guardian_name: form.father_name || form.mother_name || "" })
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [step])

  const setSection = (value: string) => {
    const seat = classSections.find((s) => String(s.id) === value)
    if (seat?.is_full) {
      toast.error(`Section ${seat.name} is full (${seat.occupied}/${seat.capacity})`)
      return
    }
    set({ section_id: value })
  }

  const applyGuardian = (parent: RegistrarParent) => {
    const relationship = parent.guardian_relationship || "Guardian"
    set({
      parent_id: String(parent.id),
      guardian_name: `${parent.first_name} ${parent.last_name}`.trim(),
      guardian_relationship: relationship,
      guardian_phone: parent.phone,
      // Reusing an existing guardian keeps their address and email on file.
      address: parent.address ?? form.address,
      email: parent.email ?? form.email,
    })
    toast.success(`Reusing ${parent.first_name} ${parent.last_name}'s record - no duplicate guardian will be created`)
  }

  const missingDocs = (application?.documents ?? []).filter((d) => d.status === "pending").length

  return (
    <div className="space-y-6 max-w-5xl">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">New Student Admission</h1>
          <p className="text-sm text-gray-500 mt-1">
            {admissionId
              ? `Draft application #${admissionId} - saved as you go`
              : "The application is created as soon as you leave step 1"}
          </p>
        </div>
        <Link href="/admissions">
          <Button variant="secondary">
            <X className="w-4 h-4 mr-2" /> Cancel
          </Button>
        </Link>
      </div>

      {/* Step indicator */}
      <ol className="flex flex-wrap gap-2">
        {STEPS.map((s, i) => (
          <li key={s.key}>
            <button
              type="button"
              onClick={() => i < step && setStep(i)}
              className={`flex items-center gap-2 rounded-lg px-3 py-2 text-sm font-medium transition-colors ${
                i === step
                  ? "bg-blue-600 text-white"
                  : i < step
                    ? "bg-blue-50 text-blue-700 hover:bg-blue-100"
                    : "bg-gray-100 text-gray-500"
              } ${i < step ? "cursor-pointer" : "cursor-default"}`}
            >
              <s.icon className="w-4 h-4" />
              <span className="hidden sm:inline">{s.label}</span>
              <span className="sm:hidden">{i + 1}</span>
              {i < step && <Check className="w-3.5 h-3.5" />}
            </button>
          </li>
        ))}
      </ol>

      {/* ---------------------------------------------------- step 1 */}
      {step === 0 && (
        <Card>
          <CardHeader>
            <h2 className="font-semibold">Personal details</h2>
          </CardHeader>
          <CardContent className="grid sm:grid-cols-2 gap-4">
            <Input label="First name *" required value={form.first_name} onChange={(e) => set({ first_name: e.target.value })} />
            <Input label="Last name *" required value={form.last_name} onChange={(e) => set({ last_name: e.target.value })} />
            <Input label="Date of birth" type="date" value={form.date_of_birth} onChange={(e) => set({ date_of_birth: e.target.value })} />
            <Select
              label="Gender"
              options={[
                { value: "Male", label: "Male" },
                { value: "Female", label: "Female" },
                { value: "Other", label: "Other" },
              ]}
              placeholder="Select"
              value={form.gender}
              onChange={(e) => set({ gender: e.target.value })}
            />
            <Input label="CNIC / B-Form" value={form.cnic} onChange={(e) => set({ cnic: e.target.value })} />
            <Select
              label="Blood group"
              options={["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"].map((b) => ({ value: b, label: b }))}
              placeholder="Select"
              value={form.blood_group}
              onChange={(e) => set({ blood_group: e.target.value })}
            />
            <Input label="Religion" value={form.religion} onChange={(e) => set({ religion: e.target.value })} />
            <Input label="Previous school" value={form.previous_school} onChange={(e) => set({ previous_school: e.target.value })} />
            <Input label="Previous class" value={form.previous_class} onChange={(e) => set({ previous_class: e.target.value })} placeholder="Class 5" />
          </CardContent>
        </Card>
      )}

      {/* ---------------------------------------------------- step 2 */}
      {step === 1 && (
        <div className="space-y-4">
          <Card>
            <CardHeader>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="font-semibold">Parent / guardian</h2>
                {can("view_parent") && (
                  <div className="relative w-64">
                    <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
                    <input
                      className="pl-10 pr-4 py-2 w-full border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                      placeholder="Reuse by phone or name..."
                      value={guardianSearch}
                      onChange={(e) => setGuardianSearch(e.target.value)}
                      aria-label="Search existing guardians"
                    />
                  </div>
                )}
              </div>
              {guardianSearch.trim().length >= 3 && (
                <div className="mt-3 space-y-1">
                  {(guardians ?? []).length === 0 && (
                    <p className="text-sm text-gray-400">No existing guardian matches - a new one will be created on save.</p>
                  )}
                  {(guardians ?? []).map((g) => (
                    <button
                      key={g.id}
                      type="button"
                      onClick={() => applyGuardian(g)}
                      className="w-full flex items-center justify-between gap-3 rounded-lg border border-gray-200 px-3 py-2 text-left text-sm hover:bg-gray-50"
                    >
                      <span>
                        <span className="font-medium">{g.first_name} {g.last_name}</span>
                        <span className="text-gray-500"> · {g.phone}</span>
                        {g.students.length > 0 && (
                          <span className="text-gray-400"> · parent of {g.students.length} student{g.students.length > 1 ? "s" : ""}</span>
                        )}
                      </span>
                      <Badge variant="info">Reuse</Badge>
                    </button>
                  ))}
                </div>
              )}
            </CardHeader>
            <CardContent className="grid sm:grid-cols-2 gap-4">
              <Input label="Father's name" value={form.father_name} onChange={(e) => set({ father_name: e.target.value })} />
              <Input label="Father's phone" value={form.father_phone} onChange={(e) => set({ father_phone: e.target.value })} />
              <Input label="Mother's name" value={form.mother_name} onChange={(e) => set({ mother_name: e.target.value })} />
              <Input label="Mother's phone" value={form.mother_phone} onChange={(e) => set({ mother_phone: e.target.value })} />
              <Input label="Guardian name" value={form.guardian_name} onChange={(e) => set({ guardian_name: e.target.value })} />
              <Select
                label="Relationship"
                options={["Father", "Mother", "Guardian", "Grandparent", "Uncle", "Aunt", "Other"].map((r) => ({ value: r, label: r }))}
                placeholder="Select"
                value={form.guardian_relationship}
                onChange={(e) => set({ guardian_relationship: e.target.value })}
              />
              <Input label="Guardian phone" value={form.guardian_phone} onChange={(e) => set({ guardian_phone: e.target.value })} />
              <Input label="Emergency contact" value={form.emergency_contact} onChange={(e) => set({ emergency_contact: e.target.value })} />
              <Input label="Email" type="email" value={form.email} onChange={(e) => set({ email: e.target.value })} />
              <Input label="Primary contact person" value={form.primary_contact_person} onChange={(e) => set({ primary_contact_person: e.target.value })} />
              <Input label="Authorized pickup" value={form.authorized_pickup} onChange={(e) => set({ authorized_pickup: e.target.value })} />
              <div className="sm:col-span-2">
                <label className="block text-sm font-medium text-gray-700 mb-1">Address</label>
                <textarea
                  className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm shadow-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                  rows={2}
                  value={form.address}
                  onChange={(e) => set({ address: e.target.value })}
                />
              </div>
            </CardContent>
          </Card>

          <p className="text-sm text-gray-500">
            A sibling never gets a second guardian record: search the parent&apos;s phone above and reuse them - the
            children then share one family and one portal login.
          </p>
        </div>
      )}

      {/* ---------------------------------------------------- step 3 */}
      {step === 2 && (
        <Card>
          <CardHeader>
            <h2 className="font-semibold">Academic placement</h2>
          </CardHeader>
          <CardContent className="grid sm:grid-cols-2 gap-4">
            <Input label="Admission date" type="date" value={form.admission_date} onChange={(e) => set({ admission_date: e.target.value })} />
            <Select
              label="Student category"
              options={[
                { value: "regular", label: "Regular" },
                { value: "scholarship", label: "Scholarship" },
                { value: "sports", label: "Sports quota" },
                { value: "reduced_fee", label: "Reduced fee" },
              ]}
              value={form.student_category}
              onChange={(e) => set({ student_category: e.target.value })}
            />
            <Select
              label="Class"
              options={(classes ?? []).map((c) => ({ value: c.id, label: c.name }))}
              placeholder="Decide later"
              value={form.class_id}
              onChange={(e) => set({ class_id: e.target.value, section_id: "" })}
            />
            <Select
              label="Section (only seats that are free)"
              options={classSections.map((s) => ({
                value: s.id,
                label: s.is_full
                  ? `${s.name} - FULL (${s.occupied}/${s.capacity})`
                  : `${s.name} - ${s.free ?? 0} free of ${s.capacity ?? "?"}`,
              }))}
              placeholder={form.class_id ? "Decide later" : "Choose a class first"}
              disabled={!form.class_id}
              value={form.section_id}
              onChange={(e) => setSection(e.target.value)}
            />
            <Input label="Previous record" value={form.previous_record} onChange={(e) => set({ previous_record: e.target.value })} placeholder="A grade, scholarship..." />
            <Input label="Previous result" value={form.previous_result} onChange={(e) => set({ previous_result: e.target.value })} placeholder="85%" />
            <Input label="Class teacher" value={form.class_teacher} onChange={(e) => set({ class_teacher: e.target.value })} />
          </CardContent>
        </Card>
      )}

      {/* ---------------------------------------------------- step 4 */}
      {step === 3 && (
        <div className="space-y-4">
          <Card>
            <CardHeader>
              <h2 className="font-semibold">Documents</h2>
            </CardHeader>
            <CardContent className="space-y-4">
              {!admissionId ? (
                <p className="text-sm text-gray-500">Save the application first (go back a step) to attach documents.</p>
              ) : (
                <>
                  <div className="flex flex-wrap items-end gap-3">
                    <Select
                      label="Document type"
                      options={DOC_TYPES}
                      value={docType}
                      onChange={(e) => setDocType(e.target.value)}
                      className="w-56"
                    />
                    <div className="flex-1 min-w-[200px]">
                      <label className="block text-sm font-medium text-gray-700 mb-1">File</label>
                      <input
                        type="file"
                        accept=".jpg,.jpeg,.png,.gif,.webp,.pdf"
                        onChange={(e) => setDocFile(e.target.files?.[0] ?? null)}
                        className="block w-full text-sm text-gray-600 file:mr-3 file:rounded-lg file:border-0 file:bg-blue-50 file:px-3 file:py-2 file:text-blue-700 hover:file:bg-blue-100"
                      />
                    </div>
                    <Button
                      disabled={!docFile}
                      loading={uploadMutation.isPending}
                      onClick={() =>
                        docFile && uploadMutation.mutate({ id: admissionId, file: docFile, type: docType })
                      }
                    >
                      <Upload className="w-4 h-4 mr-2" /> Attach
                    </Button>
                  </div>
                  <p className="text-xs text-gray-500">JPG, PNG, GIF, WEBP or PDF - up to 10 MB each.</p>

                  <div className="divide-y divide-gray-100 border-t">
                    {(application?.documents ?? []).map((doc: AdmissionDocument) => (
                      <div key={doc.id} className="flex items-center justify-between gap-3 py-3">
                        <div className="min-w-0">
                          <p className="text-sm font-medium truncate">
                            {DOC_TYPES.find((t) => t.value === doc.document_type)?.label ?? doc.document_type}
                          </p>
                          <p className="text-xs text-gray-500 truncate">{doc.file_name || doc.document_url}</p>
                        </div>
                        <Badge variant={DOC_VARIANT[doc.status] ?? "neutral"}>{doc.status}</Badge>
                      </div>
                    ))}
                    {!(application?.documents ?? []).length && (
                      <p className="py-6 text-center text-sm text-gray-400">
                        No documents yet - the registrar can still submit without them, but the queue will show them as
                        missing.
                      </p>
                    )}
                  </div>

                  {missingDocs > 0 && (
                    <p className="flex items-center gap-2 text-sm text-amber-700">
                      <AlertTriangle className="w-4 h-4" />
                      {missingDocs} document{missingDocs === 1 ? "" : "s"} pending verification
                    </p>
                  )}
                </>
              )}
            </CardContent>
          </Card>
        </div>
      )}

      {/* ---------------------------------------------------- step 5 */}
      {step === 4 && (
        <div className="space-y-4">
          <Card>
            <CardHeader>
              <div className="flex items-center justify-between">
                <h2 className="font-semibold">Review and submit</h2>
                <Badge variant="neutral">draft</Badge>
              </div>
            </CardHeader>
            <CardContent className="space-y-5">
              <ReviewSection title="Personal">
                <ReviewRow label="Name" value={`${form.first_name} ${form.last_name}`} />
                <ReviewRow label="Date of birth" value={formatDate(form.date_of_birth)} />
                <ReviewRow label="Gender" value={form.gender} />
                <ReviewRow label="CNIC" value={form.cnic} />
                <ReviewRow label="Previous school" value={form.previous_school} />
              </ReviewSection>

              <ReviewSection title="Parent / guardian">
                <ReviewRow label="Father" value={form.father_name} hint={form.father_phone} />
                <ReviewRow label="Mother" value={form.mother_name} hint={form.mother_phone} />
                <ReviewRow label="Guardian" value={form.guardian_name} hint={`${form.guardian_relationship || ""} ${form.guardian_phone || ""}`.trim()} />
                <ReviewRow label="Address" value={form.address} />
                {form.parent_id && (
                  <p className="text-xs text-green-700">
                    Reusing an existing guardian record - no duplicate will be created.
                  </p>
                )}
              </ReviewSection>

              <ReviewSection title="Academic">
                <ReviewRow label="Admission date" value={formatDate(form.admission_date)} />
                <ReviewRow
                  label="Class / section"
                  value={
                    (classes ?? []).find((c) => String(c.id) === form.class_id)?.name || "not decided"
                  }
                  hint={
                    classSections.find((s) => String(s.id) === form.section_id)?.name
                      ? `Section ${classSections.find((s) => String(s.id) === form.section_id)?.name}`
                      : "section to be allocated later"
                  }
                />
                <ReviewRow label="Category" value={form.student_category} />
                <ReviewRow label="Previous result" value={form.previous_result} />
              </ReviewSection>

              <ReviewSection title="Documents">
                {(application?.documents ?? []).length ? (
                  (application?.documents ?? []).map((doc) => (
                    <div key={doc.id} className="flex items-center justify-between text-sm">
                      <span className="text-gray-600">{doc.file_name || doc.document_type}</span>
                      <Badge variant={DOC_VARIANT[doc.status] ?? "neutral"}>{doc.status}</Badge>
                    </div>
                  ))
                ) : (
                  <p className="text-sm text-gray-400">No documents attached</p>
                )}
              </ReviewSection>

              <p className="text-sm text-gray-500">
                Submitting moves the application to <span className="font-medium">submitted</span>. It can still be
                edited until it is approved - and enrollment only happens after approval.
              </p>
            </CardContent>
          </Card>
        </div>
      )}

      {/* ------------------------------------------------- navigation */}
      <div className="flex items-center justify-between gap-3">
        <Button variant="secondary" onClick={goBack} disabled={step === 0 || createMutation.isPending}>
          <ArrowLeft className="w-4 h-4 mr-2" /> Back
        </Button>

        <div className="flex items-center gap-2">
          {step < STEPS.length - 1 ? (
            <Button onClick={goNext} loading={createMutation.isPending || updateMutation.isPending}>
              Next <ArrowRight className="w-4 h-4 ml-2" />
            </Button>
          ) : (
            <Button onClick={() => submitMutation.mutate()} loading={submitMutation.isPending}>
              Submit application
            </Button>
          )}
        </div>
      </div>
    </div>
  )
}

function ReviewSection({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div>
      <p className="text-xs font-medium text-gray-500 uppercase mb-2">{title}</p>
      <div className="space-y-1.5 rounded-lg bg-gray-50 p-3">{children}</div>
    </div>
  )
}

function ReviewRow({ label, value, hint }: { label: string; value?: string | null; hint?: string | null }) {
  if (!value && !hint) return null
  return (
    <div className="flex items-baseline justify-between gap-3 text-sm">
      <span className="text-gray-500 shrink-0">{label}</span>
      <span className="text-right font-medium text-gray-800">
        {value}
        {hint && <span className="block text-xs font-normal text-gray-500">{hint}</span>}
      </span>
    </div>
  )
}

export default function NewAdmissionPage() {
  return (
    <PermissionGate codename="create_admission">
      <NewAdmissionPageInner />
    </PermissionGate>
  )
}
