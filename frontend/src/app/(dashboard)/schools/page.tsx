"use client"

import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query"
import Image from "next/image"
import { useRef, useState } from "react"
import { schoolsApi, platformApi } from "@/lib/api"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import { Modal } from "@/components/ui/modal"
import { Spinner } from "@/components/ui/spinner"
import { apiErrorMessage, formatDate } from "@/lib/utils"
import type { School, SchoolAdmin } from "@/lib/types"
import { Plus, Pencil, Trash2, Building2, Phone, Mail, MapPin, Upload, ImageIcon, KeyRound, Lock, UserX, UserCheck, UserPlus } from "lucide-react"
import { toast } from "sonner"
import { PermissionGate } from "@/components/permission-gate"

type AdminActionType = "create" | "username" | "password" | "toggle"

/** One school card's "School Admin" line: the login ID + status and the
 *  superadmin controls (reset ID / reset password / deactivate / activate). */
function SchoolAdminRow({
  school,
  admin,
  onAction,
}: {
  school: School
  admin?: SchoolAdmin
  onAction: (type: AdminActionType, school: School) => void
}) {
  return (
    <div className="flex items-center justify-between gap-2">
      <div className="min-w-0">
        <p className="text-xs text-gray-400">School Admin</p>
        {admin ? (
          <p className="text-sm font-medium font-mono truncate">
            {admin.username}
            <span
              className={`ml-2 inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-sans ${
                admin.is_active ? "bg-green-50 text-green-600" : "bg-red-50 text-red-500"
              }`}
            >
              <span className={`w-1.5 h-1.5 rounded-full ${admin.is_active ? "bg-green-500" : "bg-red-400"}`} />
              {admin.is_active ? "Active" : "Deactivated"}
            </span>
          </p>
        ) : (
          <p className="text-sm text-gray-500">No admin ID yet</p>
        )}
      </div>
      <div className="flex gap-1 shrink-0">
        {admin ? (
          <>
            <Button variant="ghost" size="sm" title="Reset admin ID" onClick={() => onAction("username", school)}>
              <KeyRound className="w-4 h-4" />
            </Button>
            <Button variant="ghost" size="sm" title="Reset admin password" onClick={() => onAction("password", school)}>
              <Lock className="w-4 h-4" />
            </Button>
            <Button
              variant="ghost"
              size="sm"
              title={admin.is_active ? "Deactivate admin" : "Activate admin"}
              onClick={() => onAction("toggle", school)}
            >
              {admin.is_active ? <UserX className="w-4 h-4 text-red-500" /> : <UserCheck className="w-4 h-4 text-green-600" />}
            </Button>
          </>
        ) : (
          <Button variant="ghost" size="sm" title="Create school admin ID" onClick={() => onAction("create", school)}>
            <UserPlus className="w-4 h-4" />
          </Button>
        )}
      </div>
    </div>
  )
}

function SchoolsPageInner() {
  const queryClient = useQueryClient()
  const [showModal, setShowModal] = useState(false)
  const [editId, setEditId] = useState<number | null>(null)
  const [form, setForm] = useState({
    name: "",
    code: "",
    campus_code: "",
    address: "",
    phone: "",
    email: "",
    logo_url: "",
    is_active: true,
    admin_username: "",
    admin_password: "",
  })
  const [logoFile, setLogoFile] = useState<File | null>(null)
  const [logoPreview, setLogoPreview] = useState<string | null>(null)
  const logoInputRef = useRef<HTMLInputElement>(null)

  // Which school-admin action the modal is performing right now.
  const [adminAction, setAdminAction] = useState<{ type: AdminActionType; school: School } | null>(null)
  const [adminUsername, setAdminUsername] = useState("")
  const [adminPassword, setAdminPassword] = useState("")

  const { data: schools, isLoading } = useQuery({
    queryKey: ["schools"],
    queryFn: () => schoolsApi.list({ limit: 200 }).then(r => r.data as School[]),
  })

  const { data: schoolAdmins } = useQuery({
    queryKey: ["school-admins"],
    queryFn: () => schoolsApi.admins().then(r => r.data as SchoolAdmin[]),
  })

  const adminFor = (schoolId: number) => schoolAdmins?.find(a => a.school_id === schoolId)

  const createSchool = useMutation({
    mutationFn: async ({ data, logo }: { data: unknown; logo?: File | null }) => {
      const res = await schoolsApi.create(data)
      if (logo) await schoolsApi.uploadLogo((res.data as School).id, logo)
      return res
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["schools"] })
      setShowModal(false)
      resetForm()
      toast.success("School created")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed")),
  })

  const updateSchool = useMutation({
    mutationFn: async ({ id, data, logo }: { id: number; data: unknown; logo?: File | null }) => {
      const res = await schoolsApi.update(id, data)
      if (logo) await schoolsApi.uploadLogo(id, logo)
      return res
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["schools"] })
      setShowModal(false)
      resetForm()
      toast.success("School updated")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed")),
  })

  const deleteSchool = useMutation({
    mutationFn: (id: number) => schoolsApi.delete(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["schools"] })
      toast.success("School deleted")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed")),
  })

  // The tenant kill switch: suspension flips schools.is_active, which stops
  // that school's logins and kills its already-issued tokens on the next
  // request. Reactivate and everything works again.
  const toggleSuspend = useMutation({
    mutationFn: ({ id, suspend }: { id: number; suspend: boolean }) =>
      suspend ? platformApi.suspendSchool(id) : platformApi.activateSchool(id),
    onSuccess: (_res, { suspend }) => {
      queryClient.invalidateQueries({ queryKey: ["schools"] })
      queryClient.invalidateQueries({ queryKey: ["platform-dashboard"] })
      toast.success(suspend ? "School suspended - its logins are blocked" : "School activated")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed")),
  })

  const createSchoolAdmin = useMutation({
    mutationFn: ({ schoolId, data }: { schoolId: number; data: unknown }) => schoolsApi.createAdmin(schoolId, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["school-admins"] })
      closeAdminAction()
      toast.success("School admin created")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed")),
  })

  const updateSchoolAdmin = useMutation({
    mutationFn: ({ schoolId, data, message }: { schoolId: number; data: unknown; message: string }) =>
      schoolsApi.updateAdmin(schoolId, data).then(() => message),
    onSuccess: (message) => {
      queryClient.invalidateQueries({ queryKey: ["school-admins"] })
      closeAdminAction()
      toast.success(message)
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed")),
  })

  const adminBusy = createSchoolAdmin.isPending || updateSchoolAdmin.isPending

  function closeAdminAction() {
    setAdminAction(null)
    setAdminUsername("")
    setAdminPassword("")
  }

  function openAdminAction(type: AdminActionType, school: School) {
    setAdminUsername("")
    setAdminPassword("")
    setAdminAction({ type, school })
  }

  function handleAdminSubmit(e: React.FormEvent) {
    e.preventDefault()
    if (!adminAction) return
    const { type, school } = adminAction
    if (type === "create") {
      if (adminPassword.length < 6) {
        toast.error("Password must be at least 6 characters")
        return
      }
      createSchoolAdmin.mutate({
        schoolId: school.id,
        data: { username: adminUsername.trim(), password: adminPassword },
      })
    } else if (type === "username") {
      updateSchoolAdmin.mutate({
        schoolId: school.id,
        data: { username: adminUsername.trim() },
        message: "School admin ID reset",
      })
    } else if (type === "password") {
      if (adminPassword.length < 6) {
        toast.error("Password must be at least 6 characters")
        return
      }
      updateSchoolAdmin.mutate({
        schoolId: school.id,
        data: { password: adminPassword },
        message: "School admin password reset",
      })
    } else {
      const admin = adminFor(school.id)
      updateSchoolAdmin.mutate({
        schoolId: school.id,
        data: { is_active: !admin?.is_active },
        message: admin?.is_active ? "School admin deactivated" : "School admin activated",
      })
    }
  }

  function resetForm() {
    setForm({ name: "", code: "", campus_code: "", address: "", phone: "", email: "", logo_url: "", is_active: true, admin_username: "", admin_password: "" })
    setEditId(null)
    setLogoFile(null)
    setLogoPreview(null)
    if (logoInputRef.current) logoInputRef.current.value = ""
  }

  function openCreate() {
    resetForm()
    setShowModal(true)
  }

  function openEdit(school: School) {
    setEditId(school.id)
    setForm({
      name: school.name,
      code: school.code,
      campus_code: school.campus_code || "",
      address: school.address || "",
      phone: school.phone || "",
      email: school.email || "",
      logo_url: school.logo_url || "",
      is_active: school.is_active,
      admin_username: "",
      admin_password: "",
    })
    setLogoFile(null)
    setLogoPreview(null)
    if (logoInputRef.current) logoInputRef.current.value = ""
    setShowModal(true)
  }

  function handleLogoSelect(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0]
    if (!file) return
    if (!file.type.startsWith("image/")) {
      toast.error("Please choose an image file (JPG, PNG, GIF or WebP)")
      return
    }
    if (file.size > 5 * 1024 * 1024) {
      toast.error("Logo must be smaller than 5MB")
      return
    }
    setLogoFile(file)
    setLogoPreview(URL.createObjectURL(file))
  }

  function clearLogoSelection() {
    setLogoFile(null)
    setLogoPreview(null)
    if (logoInputRef.current) logoInputRef.current.value = ""
  }

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault()
    const payload: Record<string, unknown> = {
      name: form.name,
      code: form.code,
      campus_code: form.campus_code || null,
      address: form.address || null,
      phone: form.phone || null,
      email: form.email || null,
      logo_url: form.logo_url || null,
      is_active: form.is_active,
    }
    if (editId) {
      updateSchool.mutate({ id: editId, data: payload, logo: logoFile })
    } else {
      // A new school comes with its own school-admin login.
      const adminUsername = form.admin_username.trim()
      if (!adminUsername) {
        toast.error("Enter a school admin ID")
        return
      }
      if (form.admin_password.length < 6) {
        toast.error("School admin password must be at least 6 characters")
        return
      }
      payload.admin_username = adminUsername
      payload.admin_password = form.admin_password
      createSchool.mutate({ data: payload, logo: logoFile })
    }
  }

  if (isLoading) return <Spinner />

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <div>
          <h1 className="text-2xl font-bold">Schools</h1>
          <p className="text-sm text-gray-500 mt-1">Manage all schools in the system</p>
        </div>
        <Button onClick={openCreate}><Plus className="w-4 h-4 mr-2" /> Add School</Button>
      </div>

      {!schools || schools.length === 0 ? (
        <Card>
          <CardContent className="py-12 text-center">
            <Building2 className="w-12 h-12 text-gray-300 mx-auto mb-3" />
            <p className="text-gray-500">No schools found</p>
            <Button className="mt-4" onClick={openCreate}>Create your first school</Button>
          </CardContent>
        </Card>
      ) : (
        <div className="grid md:grid-cols-2 lg:grid-cols-3 gap-4">
          {schools.map(school => (
            <Card key={school.id} className={!school.is_active ? "opacity-60" : ""}>
              <CardHeader>
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-3">
                    <div className="w-10 h-10 rounded-lg bg-blue-100 flex items-center justify-center shrink-0">
                      {school.logo_url ? (
                        <Image src={schoolsApi.logoUrl(school.logo_url) || school.logo_url} alt={school.name} width={40} height={40} unoptimized className="w-10 h-10 rounded-lg object-cover" />
                      ) : (
                        <Building2 className="w-5 h-5 text-blue-600" />
                      )}
                    </div>
                    <div>
                      <h3 className="font-semibold">{school.name}</h3>
                      <p className="text-xs text-gray-500 font-mono">
                        {school.code}
                        {school.campus_code && <span className="ml-2 text-blue-600">PSID campus {school.campus_code}</span>}
                      </p>
                    </div>
                  </div>
                  <div className="flex gap-1 shrink-0">
                    <Button variant="ghost" size="sm" onClick={() => openEdit(school)}><Pencil className="w-4 h-4" /></Button>
                    <Button variant="ghost" size="sm" onClick={() => { if (confirm(`Delete school "${school.name}"?`)) deleteSchool.mutate(school.id) }}><Trash2 className="w-4 h-4 text-red-500" /></Button>
                  </div>
                </div>
              </CardHeader>
              <CardContent>
                <div className="space-y-2 text-sm text-gray-600">
                  {school.address && (
                    <div className="flex items-center gap-2">
                      <MapPin className="w-4 h-4 text-gray-400 shrink-0" />
                      <span className="truncate">{school.address}</span>
                    </div>
                  )}
                  {school.phone && (
                    <div className="flex items-center gap-2">
                      <Phone className="w-4 h-4 text-gray-400 shrink-0" />
                      <span>{school.phone}</span>
                    </div>
                  )}
                  {school.email && (
                    <div className="flex items-center gap-2">
                      <Mail className="w-4 h-4 text-gray-400 shrink-0" />
                      <span className="truncate">{school.email}</span>
                    </div>
                  )}
                </div>
                <div className="mt-3 pt-3 border-t border-gray-100">
                  <SchoolAdminRow school={school} admin={adminFor(school.id)} onAction={openAdminAction} />
                </div>
                <div className="mt-3 pt-3 border-t border-gray-100 flex items-center justify-between gap-2 text-xs text-gray-400">
                  <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full ${school.is_active ? "bg-green-50 text-green-600" : "bg-gray-100 text-gray-500"}`}>
                    <span className={`w-1.5 h-1.5 rounded-full ${school.is_active ? "bg-green-500" : "bg-gray-400"}`} />
                    {school.is_active ? "Active" : "Suspended"}
                  </span>
                  <div className="flex items-center gap-2">
                    <span>Created {formatDate(school.created_at)}</span>
                    <Button
                      variant={school.is_active ? "danger" : "outline"}
                      size="sm"
                      disabled={toggleSuspend.isPending}
                      title={
                        school.is_active
                          ? "Suspend: block this school's logins immediately"
                          : "Activate: let this school's users sign in again"
                      }
                      onClick={() => {
                        if (
                          school.is_active
                            ? confirm(
                                `Suspend "${school.name}"? Every user of that school is logged out and cannot sign in until you activate it again.`
                              )
                            : confirm(`Activate "${school.name}"? Its users can sign in again.`)
                        ) {
                          toggleSuspend.mutate({ id: school.id, suspend: school.is_active })
                        }
                      }}
                    >
                      {school.is_active ? "Suspend" : "Activate"}
                    </Button>
                  </div>
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      )}

      <Modal open={showModal} onClose={() => { setShowModal(false); resetForm() }} title={editId ? "Edit School" : "Add School"}>
        <form onSubmit={handleSubmit} className="space-y-4">
          <Input
            label="School Name"
            value={form.name}
            onChange={e => setForm(p => ({ ...p, name: e.target.value }))}
            placeholder="e.g. Green Valley High School"
            required
          />
          <Input
            label="School Code"
            value={form.code}
            onChange={e => setForm(p => ({ ...p, code: e.target.value }))}
            placeholder="e.g. GVHS"
            required
            disabled={!!editId}
          />
          <Input
            label="Campus Code (PSID)"
            value={form.campus_code}
            onChange={e => setForm(p => ({ ...p, campus_code: e.target.value.replace(/\\D/g, "").slice(0, 3) }))}
            placeholder="e.g. 101"
            inputMode="numeric"
            maxLength={3}
          />
          <Input
            label="Address"
            value={form.address}
            onChange={e => setForm(p => ({ ...p, address: e.target.value }))}
            placeholder="Full address"
          />
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <Input
              label="Phone"
              value={form.phone}
              onChange={e => setForm(p => ({ ...p, phone: e.target.value }))}
              placeholder="Phone number"
            />
            <Input
              label="Email"
              type="email"
              value={form.email}
              onChange={e => setForm(p => ({ ...p, email: e.target.value }))}
              placeholder="Email address"
            />
          </div>
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1.5">School Logo</label>
            <div className="flex items-center gap-3">
              <div className="w-16 h-16 rounded-lg border border-gray-200 bg-gray-50 flex items-center justify-center overflow-hidden shrink-0">
                {logoPreview ? (
                  // eslint-disable-next-line @next/next/no-img-element
                  <img src={logoPreview} alt="Logo preview" className="w-full h-full object-cover" />
                ) : form.logo_url ? (
                  <Image
                    src={schoolsApi.logoUrl(form.logo_url) || form.logo_url}
                    alt="Current logo"
                    width={64}
                    height={64}
                    unoptimized
                    className="w-full h-full object-cover"
                  />
                ) : (
                  <ImageIcon className="w-5 h-5 text-gray-400" />
                )}
              </div>
              <div className="flex-1 min-w-0 space-y-1.5">
                <input
                  ref={logoInputRef}
                  type="file"
                  accept="image/jpeg,image/png,image/gif,image/webp"
                  onChange={handleLogoSelect}
                  className="hidden"
                />
                <div className="flex items-center gap-2 flex-wrap">
                  <Button type="button" variant="secondary" size="sm" onClick={() => logoInputRef.current?.click()}>
                    <Upload className="w-4 h-4 mr-1.5" /> Choose from device
                  </Button>
                  {logoFile && (
                    <Button type="button" variant="ghost" size="sm" onClick={clearLogoSelection}>
                      Remove
                    </Button>
                  )}
                </div>
                <p className="text-xs text-gray-500 truncate">
                  {logoFile ? logoFile.name : "JPG, PNG, GIF or WebP, max 5MB"}
                </p>
              </div>
            </div>
            <div className="mt-3">
              <Input
                label="Logo URL (optional, used if no file chosen)"
                value={form.logo_url}
                onChange={e => setForm(p => ({ ...p, logo_url: e.target.value }))}
                placeholder="https://..."
              />
            </div>
          </div>
          <div className="flex items-center gap-2">
            <input
              type="checkbox"
              id="is_active"
              checked={form.is_active}
              onChange={e => setForm(p => ({ ...p, is_active: e.target.checked }))}
              className="rounded border-gray-300 text-blue-600 focus:ring-blue-500"
            />
            <label htmlFor="is_active" className="text-sm font-medium text-gray-700">Active</label>
          </div>
          {!editId && (
            <div className="border-t border-gray-100 pt-4 space-y-3">
              <div>
                <h3 className="text-sm font-semibold text-gray-800">School Admin Login</h3>
                <p className="text-xs text-gray-500 mt-0.5">
                  The ID and password the school admin signs in with. You can reset or deactivate them later from this page.
                </p>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <Input
                  label="Admin ID"
                  value={form.admin_username}
                  onChange={e => setForm(p => ({ ...p, admin_username: e.target.value }))}
                  placeholder="e.g. gvhs.admin"
                  autoComplete="off"
                  required
                />
                <Input
                  label="Admin Password"
                  type="password"
                  value={form.admin_password}
                  onChange={e => setForm(p => ({ ...p, admin_password: e.target.value }))}
                  placeholder="Min 6 characters"
                  autoComplete="new-password"
                  minLength={6}
                  required
                />
              </div>
            </div>
          )}
          <div className="flex justify-end gap-3 pt-2">
            <Button variant="secondary" type="button" onClick={() => { setShowModal(false); resetForm() }}>Cancel</Button>
            <Button type="submit" loading={createSchool.isPending || updateSchool.isPending}>{editId ? "Update" : "Create"}</Button>
          </div>
        </form>
      </Modal>

      <Modal
        open={!!adminAction}
        onClose={closeAdminAction}
        title={
          adminAction?.type === "create"
            ? "Create School Admin"
            : adminAction?.type === "username"
              ? "Reset School Admin ID"
              : adminAction?.type === "password"
                ? "Reset School Admin Password"
                : adminAction?.school.is_active
                  ? "Deactivate School Admin"
                  : "Activate School Admin"
        }
      >
        {adminAction && (
          <form onSubmit={handleAdminSubmit} className="space-y-4">
            <p className="text-sm text-gray-600">
              {adminAction.type === "toggle"
                ? adminAction.school.is_active
                  ? `Deactivating "${adminFor(adminAction.school.id)?.username}" blocks that login immediately - the school admin won't be able to sign in until you activate it again.`
                  : `"${adminFor(adminAction.school.id)?.username}" will be able to sign in again.`
                : `School: ${adminAction.school.name}`}
            </p>
            {(adminAction.type === "create" || adminAction.type === "username") && (
              <Input
                label="School Admin ID"
                value={adminUsername}
                onChange={e => setAdminUsername(e.target.value)}
                placeholder="e.g. gvhs.admin"
                autoComplete="off"
                required
              />
            )}
            {(adminAction.type === "create" || adminAction.type === "password") && (
              <Input
                label={adminAction.type === "create" ? "Password" : "New Password"}
                type="password"
                value={adminPassword}
                onChange={e => setAdminPassword(e.target.value)}
                placeholder="Min 6 characters"
                autoComplete="new-password"
                minLength={6}
                required
              />
            )}
            <div className="flex justify-end gap-3 pt-2">
              <Button variant="secondary" type="button" onClick={closeAdminAction}>Cancel</Button>
              <Button
                type="submit"
                variant={adminAction.type === "toggle" && adminAction.school.is_active ? "danger" : "primary"}
                loading={adminBusy}
              >
                {adminAction.type === "create"
                  ? "Create"
                  : adminAction.type === "username"
                    ? "Reset ID"
                    : adminAction.type === "password"
                      ? "Reset Password"
                      : adminAction.school.is_active
                        ? "Deactivate"
                        : "Activate"}
              </Button>
            </div>
          </form>
        )}
      </Modal>
    </div>
  )
}

export default function SchoolsPage() {
  return (
    <PermissionGate superOnly>
      <SchoolsPageInner />
    </PermissionGate>
  )
}
