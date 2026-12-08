"use client"

import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query"
import { useRef, useState } from "react"
import { studentsApi, classesApi, sectionsApi, familiesApi, transportApi } from "@/lib/api"
import { usePermission } from "@/lib/auth"
import { Card, CardContent } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import Select from "@/components/ui/select"
import { Modal } from "@/components/ui/modal"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { Search, Pencil, Trash2, UserPlus, Camera, X, Printer, Bus } from "lucide-react"
import { apiErrorMessage, formatCurrency } from "@/lib/utils"
import type { SchoolClass, Section, Student, Family, TransportRoute } from "@/lib/types"
import Link from "next/link"
import { toast } from "sonner"
import Image from "next/image"
import { PermissionGate } from "@/components/permission-gate"

function StudentsPageInner() {
  const queryClient = useQueryClient()
  const { can } = usePermission()
  const [search, setSearch] = useState("")
  const [viewMode, setViewMode] = useState<"all" | "class" | "section" | null>(null)
  const [classFilter, setClassFilter] = useState("")
  const [sectionFilter, setSectionFilter] = useState("")
  const [showModal, setShowModal] = useState(false)
  const [editId, setEditId] = useState<number | null>(null)
  const [photoFile, setPhotoFile] = useState<File | null>(null)
  const [photoPreview, setPhotoPreview] = useState<string | null>(null)
  const fileInputRef = useRef<HTMLInputElement>(null)
  const [editTransportId, setEditTransportId] = useState<number | null>(null)
  const [form, setForm] = useState({
    first_name: "", last_name: "", gender: "",
    date_of_birth: "", cnic: "", admission_date: "", phone: "", email: "",
    address: "", class_id: "", section_id: "", family_id: "",
    religion: "", urdu_name: "",
    father_name: "", father_cnic: "", father_phone: "", father_whatsapp: "", father_workplace: "",
    mother_name: "", mother_cnic: "", mother_phone: "", mother_whatsapp: "", mother_workplace: "",
    uses_transport: "no", transport_route_id: "", transport_stop_id: "",
    transport_fee_mode: "route", transport_custom_fee: "",
    transport_start_date: new Date().toISOString().slice(0, 10),
  })

  const { data: students, isLoading } = useQuery({
    queryKey: ["students", viewMode, classFilter, sectionFilter],
    queryFn: () => studentsApi.list({
      class_id: classFilter ? Number(classFilter) : undefined,
      section_id: sectionFilter ? Number(sectionFilter) : undefined,
      limit: 200,
    }).then(r => r.data as Student[]),
    enabled: viewMode === "all" || viewMode === "class" || viewMode === "section",
  })

  const { data: classes } = useQuery({
    queryKey: ["classes"],
    queryFn: () => classesApi.list().then(r => r.data as SchoolClass[]),
  })

  const { data: families } = useQuery({
    queryKey: ["families"],
    queryFn: () => familiesApi.list({ limit: 200 }).then(r => r.data as Family[]),
    enabled: can("view_family"),
  })

  const { data: formSections } = useQuery({
    queryKey: ["sections", form.class_id],
    queryFn: () => sectionsApi.list(form.class_id ? Number(form.class_id) : undefined).then(r => r.data as Section[]),
    enabled: !!form.class_id,
  })

  const { data: sectionOptions } = useQuery({
    queryKey: ["sections-filter", classFilter],
    queryFn: () => sectionsApi.list(classFilter ? Number(classFilter) : undefined).then(r => r.data as Section[]),
    enabled: viewMode === "section" && !!classFilter,
  })

  const { data: transportRoutes } = useQuery({
    queryKey: ["transport-routes"],
    queryFn: () => transportApi.routes.list().then(r => r.data as TransportRoute[]),
    enabled: showModal,
  })

  const createMutation = useMutation({
    mutationFn: (data: unknown) => studentsApi.create(data),
    onSuccess: (res) => {
      queryClient.invalidateQueries({ queryKey: ["students"] })
      queryClient.invalidateQueries({ queryKey: ["fee-assignments"] })
      queryClient.invalidateQueries({ queryKey: ["transport-assignments"] })
      if (photoFile) {
        studentsApi.uploadPhoto(res.data.id, photoFile).then(() => {
          queryClient.invalidateQueries({ queryKey: ["students"] })
        })
      }
      setShowModal(false); resetForm(); toast.success("Student created")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to create student")),
  })

  const updateMutation = useMutation({
    mutationFn: ({ id, data }: { id: number; data: unknown }) => studentsApi.update(id, data),
    onSuccess: (res) => {
      queryClient.invalidateQueries({ queryKey: ["students"] })
      queryClient.invalidateQueries({ queryKey: ["fee-assignments"] })
      queryClient.invalidateQueries({ queryKey: ["transport-assignments"] })
      if (photoFile) {
        studentsApi.uploadPhoto(res.data.id, photoFile).then(() => {
          queryClient.invalidateQueries({ queryKey: ["students"] })
        })
      }
      setShowModal(false); resetForm(); toast.success("Student updated")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to update student")),
  })

  const deleteMutation = useMutation({
    mutationFn: (id: number) => studentsApi.delete(id),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ["students"] }); toast.success("Student deleted") },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to delete student")),
  })

  const handlePrint = () => window.print()

  const resetForm = () => {
    setForm({ first_name: "", last_name: "", gender: "", date_of_birth: "", cnic: "", admission_date: "", phone: "", email: "", address: "", class_id: "", section_id: "", family_id: "", religion: "", urdu_name: "", father_name: "", father_cnic: "", father_phone: "", father_whatsapp: "", father_workplace: "", mother_name: "", mother_cnic: "", mother_phone: "", mother_whatsapp: "", mother_workplace: "", uses_transport: "no", transport_route_id: "", transport_stop_id: "", transport_fee_mode: "route", transport_custom_fee: "", transport_start_date: new Date().toISOString().slice(0, 10) })
    setPhotoFile(null)
    setPhotoPreview(null)
    setEditId(null)
    setEditTransportId(null)
  }

  const handlePhotoSelect = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (file) {
      setPhotoFile(file)
      setPhotoPreview(URL.createObjectURL(file))
    }
  }

  const clearPhoto = () => {
    setPhotoFile(null)
    setPhotoPreview(null)
    if (fileInputRef.current) fileInputRef.current.value = ""
  }

  const openEdit = async (s: Student) => {
    setEditId(s.id)
    setForm({
      first_name: s.first_name,
      last_name: s.last_name,
      gender: s.gender || "",
      date_of_birth: s.date_of_birth?.split("T")[0] || "",
      cnic: s.cnic || "",
      admission_date: s.admission_date?.split("T")[0] || "",
      phone: s.phone || "",
      email: s.email || "",
      address: s.address || "",
      class_id: s.class_id?.toString() || "",
      section_id: s.section_id?.toString() || "",
      family_id: s.family_id?.toString() || "",
      religion: s.religion || "",
      urdu_name: s.urdu_name || "",
      father_name: s.father_name || "",
      father_cnic: s.father_cnic || "",
      father_phone: s.father_phone || "",
      father_whatsapp: s.father_whatsapp || "",
      father_workplace: s.father_workplace || "",
      mother_name: s.mother_name || "",
      mother_cnic: s.mother_cnic || "",
      mother_phone: s.mother_phone || "",
      mother_whatsapp: s.mother_whatsapp || "",
      mother_workplace: s.mother_workplace || "",
      uses_transport: "no", transport_route_id: "", transport_stop_id: "",
      transport_fee_mode: "route", transport_custom_fee: "",
      transport_start_date: new Date().toISOString().slice(0, 10),
    })
    setEditTransportId(null)
    try {
      const res = await transportApi.assignments.active(s.id)
      const a = res.data
      if (a) {
        setEditTransportId(a.id)
        setForm(p => ({
          ...p,
          uses_transport: "yes",
          transport_route_id: String(a.route_id),
          transport_stop_id: a.stop_id ? String(a.stop_id) : "",
          transport_fee_mode: a.fee_mode,
          transport_custom_fee: a.custom_fee != null ? String(a.custom_fee) : "",
          transport_start_date: a.start_date,
        }))
      }
    } catch { /* no active transport */ }
    setPhotoPreview(s.photo ? studentsApi.photoUrl(s.photo) : null)
    setPhotoFile(null)
    setShowModal(true)
  }

  const transportPayload = () => {
    if (form.uses_transport !== "yes" || !form.transport_route_id) return null
    return {
      route_id: Number(form.transport_route_id),
      stop_id: form.transport_stop_id ? Number(form.transport_stop_id) : null,
      fee_mode: form.transport_fee_mode,
      custom_fee: form.transport_fee_mode === "custom" ? Number(form.transport_custom_fee || 0) : null,
      start_date: form.transport_start_date || null,
    }
  }

  const syncEditTransport = () => {
    const payload = transportPayload()
    if (payload && editTransportId) {
      transportApi.assignments.update(editTransportId, { ...payload, is_active: true }).then(() => {
        queryClient.invalidateQueries({ queryKey: ["transport-assignments"] })
        queryClient.invalidateQueries({ queryKey: ["fee-assignments"] })
      }).catch((e) => toast.error(apiErrorMessage(e, "Failed to update transport")))
    } else if (payload && editId) {
      transportApi.assignments.create({ student_id: editId, ...payload }).then(() => {
        queryClient.invalidateQueries({ queryKey: ["transport-assignments"] })
        queryClient.invalidateQueries({ queryKey: ["fee-assignments"] })
      }).catch((e) => toast.error(apiErrorMessage(e, "Failed to assign transport")))
    } else if (!payload && editTransportId) {
      transportApi.assignments.update(editTransportId, { is_active: false, end_date: new Date().toISOString().slice(0, 10) }).then(() => {
        queryClient.invalidateQueries({ queryKey: ["transport-assignments"] })
        queryClient.invalidateQueries({ queryKey: ["fee-assignments"] })
      }).catch((e) => toast.error(apiErrorMessage(e, "Failed to end transport")))
    }
  }

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    const base: Record<string, unknown> = { ...form }
    ;["uses_transport", "transport_route_id", "transport_stop_id", "transport_fee_mode", "transport_custom_fee", "transport_start_date"].forEach(k => delete base[k])
    const payload: Record<string, unknown> = { ...base, class_id: form.class_id ? Number(form.class_id) : null, section_id: form.section_id ? Number(form.section_id) : null, family_id: form.family_id ? Number(form.family_id) : null }
    if (editId) {
      syncEditTransport()
      updateMutation.mutate({ id: editId, data: payload })
    } else {
      const transport = transportPayload()
      if (transport) payload.transport = transport
      createMutation.mutate(payload)
    }
  }

  const filtered = students?.filter(s => {
    if (!search) return true
    const q = search.toLowerCase()
    return s.first_name?.toLowerCase().includes(q)
      || s.last_name?.toLowerCase().includes(q)
      || `${s.first_name} ${s.last_name}`.toLowerCase().includes(q)
      || s.student_id?.toLowerCase().includes(q)
      || s.roll_number?.toString().includes(q)
      || s.school_class?.name?.toLowerCase().includes(q)
      || s.section?.name?.toLowerCase().includes(q)
  })

  if (isLoading) return <Spinner />

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-3 flex-wrap print:hidden">
        <h1 className="text-2xl font-bold">Students</h1>
        {can("create_student") && (
          <Button onClick={() => { resetForm(); setShowModal(true) }}>
            <UserPlus className="w-4 h-4 mr-2" /> Add Student
          </Button>
        )}
      </div>

      <div className="flex flex-wrap items-center gap-3 print:hidden">
        <Button variant={viewMode === "all" ? "primary" : "secondary"} size="sm" onClick={() => { setViewMode("all"); setClassFilter(""); setSectionFilter("") }}>
          All Students
        </Button>
        <Button variant={viewMode === "class" ? "primary" : "secondary"} size="sm" onClick={() => { setViewMode("class"); setSectionFilter("") }}>
          Class Wise
        </Button>
        <Button variant={viewMode === "section" ? "primary" : "secondary"} size="sm" onClick={() => { setViewMode("section"); setClassFilter("") }}>
          Section Wise
        </Button>

        <div className="relative flex-1 min-w-[200px] max-w-sm">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
          <input className="pl-10 pr-4 py-2 w-full border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500" placeholder="Search by name, roll#, reg#, class, section..." value={search} onChange={e => setSearch(e.target.value)} />
        </div>

        {viewMode === "class" && (
          <Select options={[{ value: "", label: "All Classes" }, ...(classes?.map(c => ({ value: c.id, label: c.name })) || [])]} value={classFilter} onChange={e => { setClassFilter(e.target.value); setSectionFilter("") }} className="w-full sm:w-44" />
        )}
        {viewMode === "section" && (
          <>
            <Select options={[{ value: "", label: "Select Class" }, ...(classes?.map(c => ({ value: c.id, label: c.name })) || [])]} value={classFilter} onChange={e => { setClassFilter(e.target.value); setSectionFilter("") }} className="w-full sm:w-44" />
            <Select options={[{ value: "", label: "Select Section" }, ...(sectionOptions?.map(s => ({ value: s.id, label: s.name })) || [])]} value={sectionFilter} onChange={e => setSectionFilter(e.target.value)} className="w-full sm:w-44" disabled={!classFilter} />
          </>
        )}
      </div>

      {viewMode ? (
        <Card className="print:hidden">
          <CardContent className="p-0">
            <div className="overflow-x-auto">
            <table className="w-full min-w-[720px]">
              <thead className="bg-gray-50 border-b">
                <tr>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Photo</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Roll#</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Reg#</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Name</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Gender</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Class</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Family</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Status</th>
                  <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {filtered?.length === 0 ? (
                  <tr><td colSpan={9} className="px-6 py-12 text-center text-gray-400">No students found</td></tr>
                ) : (
                  filtered?.map(s => (
                    <tr key={s.id} className="hover:bg-gray-50">
                      <td className="px-6 py-4">
                        <div className="w-10 h-10 rounded-full overflow-hidden bg-gray-100">
                          {s.photo ? (
                            <Image src={studentsApi.photoUrl(s.photo)!} alt="" width={40} height={40} className="object-cover w-full h-full" />
                          ) : (
                            <div className="w-full h-full flex items-center justify-center text-gray-400"><Camera className="w-4 h-4" /></div>
                          )}
                        </div>
                      </td>
                      <td className="px-6 py-4 text-sm font-mono">{s.roll_number || "-"}</td>
                      <td className="px-6 py-4 text-sm font-mono">{s.student_id}</td>
                      <td className="px-6 py-4"><Link href={`/students/${s.id}`} className="text-sm font-medium text-blue-600 hover:underline">{s.first_name} {s.last_name}</Link></td>
                      <td className="px-6 py-4 text-sm capitalize">{s.gender || "-"}</td>
                      <td className="px-6 py-4 text-sm">{s.school_class?.name || "-"}{s.section ? ` / ${s.section.name}` : ""}</td>
                      <td className="px-6 py-4">
                        {s.family && can("view_family") ? (
                          <Link href={`/families/${s.family.id}`} className="text-sm font-mono text-indigo-600 hover:underline">{s.family.family_code}</Link>
                        ) : s.family ? (
                          <span className="text-sm font-mono text-gray-500">{s.family.family_code}</span>
                        ) : <span className="text-gray-300">-</span>}
                      </td>
                      <td className="px-6 py-4"><Badge variant={s.enrollment_status === "active" ? "success" : "danger"}>{s.enrollment_status}</Badge></td>
                      <td className="px-6 py-4 text-right">
                        <div className="flex justify-end gap-2">
                          {can("update_student") && <Button variant="ghost" size="sm" onClick={() => openEdit(s)}><Pencil className="w-4 h-4" /></Button>}
                          {can("delete_student") && <Button variant="ghost" size="sm" onClick={() => { if (confirm("Delete this student?")) deleteMutation.mutate(s.id) }}><Trash2 className="w-4 h-4 text-red-500" /></Button>}
                        </div>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
            </div>
          </CardContent>
        </Card>
      ) : (
        <div className="flex flex-col items-center justify-center py-20 text-gray-400 print:hidden">
          <Search className="w-16 h-16 mb-4 stroke-1" />
          <p className="text-lg font-medium">Select a view mode</p>
          <p className="text-sm">Click &quot;All Students&quot;, &quot;Class Wise&quot;, or &quot;Section Wise&quot; to display students</p>
        </div>
      )}

      <Modal open={showModal} onClose={() => { setShowModal(false); resetForm() }} title={editId ? "Edit Student" : "Add Student"} size="full">
        <form onSubmit={handleSubmit} className="space-y-6">
          <div className="flex items-center gap-6 p-4 bg-gradient-to-r from-amber-50 to-orange-50 rounded-xl border border-amber-200 print:hidden">
            <div className="relative w-24 h-24 rounded-full overflow-hidden flex-shrink-0 ring-4 ring-amber-200 bg-gradient-to-br from-amber-100 to-orange-100">
              {photoPreview ? (
                <Image src={photoPreview} alt="Preview" width={96} height={96} className="object-cover w-full h-full" />
              ) : (
                <div className="w-full h-full flex items-center justify-center text-amber-400"><Camera className="w-8 h-8" /></div>
              )}
            </div>
            <div className="flex flex-col gap-2">
              <input ref={fileInputRef} type="file" accept="image/jpeg,image/png,image/gif,image/webp" onChange={handlePhotoSelect} className="hidden" />
              <Button type="button" variant="secondary" size="sm" onClick={() => fileInputRef.current?.click()} className="!border-amber-300 !text-amber-700 !bg-amber-50 hover:!bg-amber-100">
                <Camera className="w-4 h-4 mr-1" /> {photoPreview ? "Change Photo" : "Upload Photo"}
              </Button>
              {photoPreview && (
                <Button type="button" variant="ghost" size="sm" onClick={clearPhoto} className="!text-red-500 hover:!bg-red-50">
                  <X className="w-4 h-4 mr-1" /> Remove
                </Button>
              )}
              <span className="text-xs text-amber-500">Upload student photo (optional)</span>
            </div>
          </div>

          <div className="rounded-xl overflow-hidden border border-sky-200">
            <div className="bg-gradient-to-r from-sky-600 to-blue-600 px-5 py-3 flex items-center gap-2">
              <div className="w-2 h-2 rounded-full bg-white/80" />
              <h3 className="text-white font-semibold text-sm uppercase tracking-wider">Student Information</h3>
            </div>
            <div className="bg-gradient-to-br from-sky-50 to-blue-50 p-5">
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
                <Input label="First Name" value={form.first_name} onChange={e => setForm(p => ({ ...p, first_name: e.target.value }))} required className="!border-sky-300 focus:!ring-sky-500 focus:!border-sky-500" />
                <Input label="Last Name" value={form.last_name} onChange={e => setForm(p => ({ ...p, last_name: e.target.value }))} required className="!border-sky-300 focus:!ring-sky-500 focus:!border-sky-500" />
                <Select label="Gender" options={[{ value: "male", label: "Male" }, { value: "female", label: "Female" }]} placeholder="Select" value={form.gender} onChange={e => setForm(p => ({ ...p, gender: e.target.value }))} className="!border-sky-300 focus:!ring-sky-500" />
                <Input label="Date of Birth" type="date" value={form.date_of_birth} onChange={e => setForm(p => ({ ...p, date_of_birth: e.target.value }))} className="!border-sky-300 focus:!ring-sky-500 focus:!border-sky-500" />
                <Input label="CNIC / B-Form" value={form.cnic} onChange={e => setForm(p => ({ ...p, cnic: e.target.value }))} className="!border-sky-300 focus:!ring-sky-500 focus:!border-sky-500" />
                <Input label="Admission Date" type="date" value={form.admission_date} onChange={e => setForm(p => ({ ...p, admission_date: e.target.value }))} className="!border-sky-300 focus:!ring-sky-500 focus:!border-sky-500" />
                <Input label="Phone" value={form.phone} onChange={e => setForm(p => ({ ...p, phone: e.target.value }))} className="!border-sky-300 focus:!ring-sky-500 focus:!border-sky-500" />
                <Input label="Email" type="email" value={form.email} onChange={e => setForm(p => ({ ...p, email: e.target.value }))} className="!border-sky-300 focus:!ring-sky-500 focus:!border-sky-500" />
                <Input label="Religion" value={form.religion} onChange={e => setForm(p => ({ ...p, religion: e.target.value }))} className="!border-sky-300 focus:!ring-sky-500 focus:!border-sky-500" />
                <Input label="Name in Urdu" value={form.urdu_name} onChange={e => setForm(p => ({ ...p, urdu_name: e.target.value }))} className="!border-sky-300 focus:!ring-sky-500 focus:!border-sky-500" />
                <Select label="Class" options={classes?.map(c => ({ value: c.id, label: c.name })) || []} placeholder="Select Class" value={form.class_id} onChange={e => setForm(p => ({ ...p, class_id: e.target.value, section_id: "" }))} className="!border-sky-300 focus:!ring-sky-500" />
                <Select label="Section" options={formSections?.map(s => ({ value: s.id, label: s.name })) || []} placeholder="Select Section" value={form.section_id} onChange={e => setForm(p => ({ ...p, section_id: e.target.value }))} disabled={!form.class_id} className="!border-sky-300 focus:!ring-sky-500" />
                <Select label="Family / Siblings" options={families?.map(f => ({ value: f.id, label: `${f.family_name} (${f.family_code})` })) || []} placeholder="Select Family" value={form.family_id} onChange={e => setForm(p => ({ ...p, family_id: e.target.value }))} className="!border-sky-300 focus:!ring-sky-500" />
              </div>
              <p className="mt-3 text-xs text-sky-500">Assigning a family links brothers/sisters for sibling fee concessions, family payments and the family account.</p>
              <div className="mt-4">
                <Input label="Address" value={form.address} onChange={e => setForm(p => ({ ...p, address: e.target.value }))} className="!border-sky-300 focus:!ring-sky-500 focus:!border-sky-500" />
              </div>
            </div>
          </div>

          <div className="rounded-xl overflow-hidden border border-teal-200">
            <div className="bg-gradient-to-r from-teal-600 to-cyan-600 px-5 py-3 flex items-center gap-2">
              <div className="w-2 h-2 rounded-full bg-white/80" />
              <h3 className="text-white font-semibold text-sm uppercase tracking-wider flex items-center gap-2"><Bus className="w-4 h-4" /> Student Transport Details</h3>
            </div>
            <div className="bg-gradient-to-br from-teal-50 to-cyan-50 p-5 space-y-4">
              <div className="flex flex-wrap gap-6 text-sm">
                <label className="flex items-center gap-2 cursor-pointer">
                  <input type="radio" name="uses_transport" checked={form.uses_transport === "no"} onChange={() => setForm(p => ({ ...p, uses_transport: "no", transport_route_id: "", transport_stop_id: "" }))} />
                  No, student does not use transport
                </label>
                <label className="flex items-center gap-2 cursor-pointer">
                  <input type="radio" name="uses_transport" checked={form.uses_transport === "yes"} onChange={() => setForm(p => ({ ...p, uses_transport: "yes" }))} />
                  Yes, student uses school transport
                </label>
              </div>
              {form.uses_transport === "yes" && (
                <>
                  <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
                    <Select label="Transport Route / Stop" options={transportRoutes?.map(r => ({ value: r.id, label: `${r.name} — ${formatCurrency(r.monthly_fee)}/month` })) || []} placeholder="Select route" value={form.transport_route_id} onChange={e => setForm(p => ({ ...p, transport_route_id: e.target.value, transport_stop_id: "" }))} className="!border-teal-300 focus:!ring-teal-500" />
                    <Select label="Stop (optional)" options={transportRoutes?.find(r => r.id === Number(form.transport_route_id))?.stops.map(s => ({ value: s.id, label: `${s.name} — ${formatCurrency(s.monthly_fee)}/month` })) || []} placeholder="Route standard fee" value={form.transport_stop_id} onChange={e => setForm(p => ({ ...p, transport_stop_id: e.target.value }))} disabled={!form.transport_route_id} className="!border-teal-300 focus:!ring-teal-500" />
                    <Input label="Effective From" type="date" value={form.transport_start_date} onChange={e => setForm(p => ({ ...p, transport_start_date: e.target.value }))} className="!border-teal-300 focus:!ring-teal-500 focus:!border-teal-500" />
                  </div>
                  <div>
                    <label className="block text-sm font-medium text-gray-700 mb-1">Transport Fee Calculation</label>
                    <div className="flex flex-wrap gap-6 text-sm">
                      <label className="flex items-center gap-2 cursor-pointer"><input type="radio" name="transport_fee_mode" checked={form.transport_fee_mode === "route"} onChange={() => setForm(p => ({ ...p, transport_fee_mode: "route" }))} /> Use route&apos;s standard fee</label>
                      <label className="flex items-center gap-2 cursor-pointer"><input type="radio" name="transport_fee_mode" checked={form.transport_fee_mode === "custom"} onChange={() => setForm(p => ({ ...p, transport_fee_mode: "custom" }))} /> Set a student-specific fee</label>
                    </div>
                  </div>
                  {form.transport_fee_mode === "custom" && (
                    <Input label="Custom Monthly Transport Fee" type="number" value={form.transport_custom_fee} onChange={e => setForm(p => ({ ...p, transport_custom_fee: e.target.value }))} className="!border-teal-300 focus:!ring-teal-500 focus:!border-teal-500" />
                  )}
                  <p className="text-xs text-teal-600">
                    Monthly transport charge: <strong>
                      {form.transport_fee_mode === "custom"
                        ? formatCurrency(Number(form.transport_custom_fee || 0))
                        : form.transport_stop_id
                          ? formatCurrency(transportRoutes?.find(r => r.id === Number(form.transport_route_id))?.stops.find(s => s.id === Number(form.transport_stop_id))?.monthly_fee ?? 0)
                          : formatCurrency(transportRoutes?.find(r => r.id === Number(form.transport_route_id))?.monthly_fee ?? 0)}
                    </strong> — added to this student&apos;s monthly challan (Rs. 0 if route not selected yet).
                  </p>
                </>
              )}
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-6">
            <div className="rounded-xl overflow-hidden border border-indigo-200">
              <div className="bg-gradient-to-r from-indigo-600 to-indigo-700 px-5 py-3 flex items-center gap-2">
                <div className="w-2 h-2 rounded-full bg-white/80" />
                <h3 className="text-white font-semibold text-sm uppercase tracking-wider">Father&apos;s Information</h3>
              </div>
              <div className="bg-gradient-to-br from-indigo-50 to-indigo-100/50 p-5 space-y-4">
                <Input label="Father Name" value={form.father_name} onChange={e => setForm(p => ({ ...p, father_name: e.target.value }))} className="!border-indigo-300 focus:!ring-indigo-500 focus:!border-indigo-500" />
                <Input label="Father CNIC" value={form.father_cnic} onChange={e => setForm(p => ({ ...p, father_cnic: e.target.value }))} className="!border-indigo-300 focus:!ring-indigo-500 focus:!border-indigo-500" />
                <Input label="Father Phone No" value={form.father_phone} onChange={e => setForm(p => ({ ...p, father_phone: e.target.value }))} className="!border-indigo-300 focus:!ring-indigo-500 focus:!border-indigo-500" />
                <Input label="Father WhatsApp No" value={form.father_whatsapp} onChange={e => setForm(p => ({ ...p, father_whatsapp: e.target.value }))} className="!border-indigo-300 focus:!ring-indigo-500 focus:!border-indigo-500" />
                <Input label="Father Workplace" value={form.father_workplace} onChange={e => setForm(p => ({ ...p, father_workplace: e.target.value }))} className="!border-indigo-300 focus:!ring-indigo-500 focus:!border-indigo-500" />
              </div>
            </div>
            <div className="rounded-xl overflow-hidden border border-violet-200">
              <div className="bg-gradient-to-r from-violet-600 to-purple-600 px-5 py-3 flex items-center gap-2">
                <div className="w-2 h-2 rounded-full bg-white/80" />
                <h3 className="text-white font-semibold text-sm uppercase tracking-wider">Mother&apos;s Information</h3>
              </div>
              <div className="bg-gradient-to-br from-violet-50 to-purple-50 p-5 space-y-4">
                <Input label="Mother Name" value={form.mother_name} onChange={e => setForm(p => ({ ...p, mother_name: e.target.value }))} className="!border-violet-300 focus:!ring-violet-500 focus:!border-violet-500" />
                <Input label="Mother CNIC" value={form.mother_cnic} onChange={e => setForm(p => ({ ...p, mother_cnic: e.target.value }))} className="!border-violet-300 focus:!ring-violet-500 focus:!border-violet-500" />
                <Input label="Mother Phone No" value={form.mother_phone} onChange={e => setForm(p => ({ ...p, mother_phone: e.target.value }))} className="!border-violet-300 focus:!ring-violet-500 focus:!border-violet-500" />
                <Input label="Mother WhatsApp No" value={form.mother_whatsapp} onChange={e => setForm(p => ({ ...p, mother_whatsapp: e.target.value }))} className="!border-violet-300 focus:!ring-violet-500 focus:!border-violet-500" />
                <Input label="Mother Workplace" value={form.mother_workplace} onChange={e => setForm(p => ({ ...p, mother_workplace: e.target.value }))} className="!border-violet-300 focus:!ring-violet-500 focus:!border-violet-500" />
              </div>
            </div>
          </div>

          <div className="flex justify-end gap-3 pt-4 border-t print:hidden">
            <Button variant="secondary" type="button" onClick={handlePrint} className="!border-emerald-300 !text-emerald-700 !bg-emerald-50 hover:!bg-emerald-100">
              <Printer className="w-4 h-4 mr-1" /> Print
            </Button>
            <Button variant="secondary" type="button" onClick={() => { setShowModal(false); resetForm() }}>
              Cancel
            </Button>
            <Button type="submit" loading={createMutation.isPending || updateMutation.isPending} className="!bg-gradient-to-r !from-emerald-600 !to-teal-600 hover:!from-emerald-700 hover:!to-teal-700 !text-white !shadow-lg !shadow-emerald-200">
              {editId ? "Update" : "Create"}
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  )
}

export default function StudentsPage() {
  return (
    <PermissionGate codename="view_student">
      <StudentsPageInner />
    </PermissionGate>
  )
}
