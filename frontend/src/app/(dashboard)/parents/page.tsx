"use client"

import { useMemo, useState } from "react"
import Link from "next/link"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { registrarApi, studentsApi } from "@/lib/api"
import { usePermission } from "@/lib/auth"
import { Card, CardContent } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import Select from "@/components/ui/select"
import { Modal } from "@/components/ui/modal"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { PermissionGate } from "@/components/permission-gate"
import { apiErrorMessage } from "@/lib/utils"
import { toast } from "sonner"
import type { RegistrarParent, Student } from "@/lib/types"
import { KeyRound, Link2, Phone, Plus, Search, UserPlus, XCircle } from "lucide-react"

const RELATIONSHIPS = ["Father", "Mother", "Guardian", "Grandparent", "Uncle", "Aunt", "Other"]

const EMPTY_FORM = {
  first_name: "",
  last_name: "",
  phone: "",
  email: "",
  address: "",
  occupation: "",
  cnic: "",
  guardian_relationship: "Father",
  is_primary: false,
}

/**
 * Every parent and guardian of this school's students: search them by name
 * or phone, register a new one, link extra children (siblings share the
 * family), and switch their portal login on or off.
 *
 * The list is tenant-scoped on the server - another school's guardians are
 * never visible here, and a guardian is never created twice for one
 * household (the admission wizard reuses by phone for the same reason).
 */
function ParentsPageInner() {
  const queryClient = useQueryClient()
  const { can } = usePermission()

  const [search, setSearch] = useState("")
  const [showCreate, setShowCreate] = useState(false)
  const [form, setForm] = useState(EMPTY_FORM)
  const [linkFor, setLinkFor] = useState<RegistrarParent | null>(null)
  const [linkSearch, setLinkSearch] = useState("")
  const [pickedStudents, setPickedStudents] = useState<number[]>([])
  const [portalFor, setPortalFor] = useState<RegistrarParent | null>(null)
  const [portalCreds, setPortalCreds] = useState({ username: "", password: "" })

  const { data: parents, isLoading } = useQuery({
    queryKey: ["registrar-parents", search],
    queryFn: () => registrarApi.parents.list(search).then((r) => r.data as RegistrarParent[]),
    enabled: search.trim().length >= 3 || search.trim().length === 0,
  })

  // Student picker for the "link children" modal.
  const { data: linkCandidates } = useQuery({
    queryKey: ["students-for-link", linkSearch],
    queryFn: () =>
      studentsApi.list({ q: linkSearch, limit: 50 }).then((r) => r.data as Student[]),
    enabled: linkFor !== null && linkSearch.trim().length >= 3,
  })

  const refresh = () => {
    queryClient.invalidateQueries({ queryKey: ["registrar-parents"] })
    queryClient.invalidateQueries({ queryKey: ["registrar-dashboard"] })
    queryClient.invalidateQueries({ queryKey: ["students-for-link"] })
  }

  const createMutation = useMutation({
    mutationFn: (payload: unknown) => registrarApi.parents.create(payload),
    onSuccess: () => {
      refresh()
      setShowCreate(false)
      setForm(EMPTY_FORM)
      toast.success("Guardian registered")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Could not register the guardian")),
  })

  const linkMutation = useMutation({
    mutationFn: ({ id, student_ids }: { id: number; student_ids: number[] }) =>
      registrarApi.parents.link(id, { student_ids }),
    onSuccess: () => {
      refresh()
      setLinkFor(null)
      setLinkSearch("")
      setPickedStudents([])
      toast.success("Children linked")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Could not link those students")),
  })

  const portalMutation = useMutation({
    mutationFn: ({ id, creds }: { id: number; creds?: { username: string; password: string } }) =>
      creds ? registrarApi.parents.activatePortal(id, creds) : registrarApi.parents.deactivatePortal(id),
    onSuccess: (_res, vars) => {
      refresh()
      setPortalFor(null)
      setPortalCreds({ username: "", password: "" })
      toast.success(vars.creds ? "Portal login activated" : "Portal login deactivated")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Could not change the portal login")),
  })

  const filtered = useMemo(() => {
    const rows = parents ?? []
    if (search.trim() && search.trim().length < 3) {
      const q = search.trim().toLowerCase()
      return rows.filter((row) =>
        [row.first_name, row.last_name, row.phone].some((v) => v?.toLowerCase().includes(q))
      )
    }
    return rows
  }, [parents, search])

  const activePortals = (parents ?? []).filter((p) => p.portal?.active).length

  if (isLoading) return <Spinner />

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">Parents & Guardians</h1>
          <p className="text-sm text-gray-500 mt-1">
            {filtered.length} guardian{filtered.length === 1 ? "" : "s"} · {activePortals} with a portal login
          </p>
        </div>
        {can("create_parent") && (
          <Button
            onClick={() => {
              setForm(EMPTY_FORM)
              setShowCreate(true)
            }}
          >
            <Plus className="w-4 h-4 mr-2" /> Register Guardian
          </Button>
        )}
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <div className="relative flex-1 min-w-[240px] max-w-md">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
          <input
            className="pl-10 pr-4 py-2 w-full border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
            placeholder="Search by name, phone, CNIC or email..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            aria-label="Search guardians"
          />
        </div>
      </div>

      <div className="grid md:grid-cols-2 xl:grid-cols-3 gap-4">
        {filtered.map((parent) => (
          <Card key={parent.id} className="h-full">
            <CardContent className="py-4 space-y-3">
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <p className="font-semibold truncate">
                    {parent.first_name} {parent.last_name}
                    {parent.is_primary && (
                      <Badge variant="info" className="ml-2">
                        primary
                      </Badge>
                    )}
                  </p>
                  <p className="text-sm text-gray-500 flex items-center gap-1 mt-0.5">
                    <Phone className="w-3.5 h-3.5" />
                    {parent.phone}
                    {parent.guardian_relationship && <span className="text-gray-400">· {parent.guardian_relationship}</span>}
                  </p>
                </div>
                <Badge variant={parent.portal?.active ? "success" : "neutral"}>
                  {parent.portal?.active ? "portal on" : "no portal"}
                </Badge>
              </div>

              <div className="text-sm text-gray-600">
                {parent.family_name && <p className="text-xs text-gray-400">Family {parent.family_name}</p>}
                {parent.students.length ? (
                  <ul className="mt-1 space-y-0.5">
                    {parent.students.map((s) => (
                      <li key={s.id} className="flex items-center justify-between gap-2">
                        <Link href={`/students/${s.id}`} className="truncate hover:text-blue-600">
                          {s.name}
                        </Link>
                        <span className="text-xs text-gray-400 shrink-0">
                          {s.class_name ?? "no class"}
                          {s.section_name ? ` - ${s.section_name}` : ""}
                        </span>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="text-xs text-amber-600 mt-1">Not linked to any student yet</p>
                )}
              </div>

              <div className="flex flex-wrap gap-2 pt-1">
                {can("update_parent") && (
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => {
                      setLinkFor(parent)
                      setLinkSearch("")
                      setPickedStudents([])
                    }}
                  >
                    <Link2 className="w-3.5 h-3.5 mr-1" /> Link children
                  </Button>
                )}
                {can("update_parent") &&
                  (parent.portal?.active ? (
                    <Button variant="ghost" size="sm" onClick={() => setPortalFor(parent)}>
                      <XCircle className="w-3.5 h-3.5 mr-1" /> Turn off portal
                    </Button>
                  ) : (
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() => {
                        setPortalFor(parent)
                        setPortalCreds({
                          username: `${parent.first_name}${parent.id}`.toLowerCase().replace(/[^a-z0-9]/g, ""),
                          password: "",
                        })
                      }}
                    >
                      <KeyRound className="w-3.5 h-3.5 mr-1" /> Activate portal
                    </Button>
                  ))}
              </div>
            </CardContent>
          </Card>
        ))}
        {!filtered.length && (
          <Card className="md:col-span-2 xl:col-span-3">
            <CardContent className="py-12 text-center text-sm text-gray-400">
              No guardian matches - register one, or admit a student and their parent is created with the application
            </CardContent>
          </Card>
        )}
      </div>

      <Card>
        <CardContent className="py-4 text-sm text-gray-500">
          A guardian belongs to exactly one school: this list never shows another campus&apos;s parents. One family
          shares a single portal login, so activating the father activates the household.
        </CardContent>
      </Card>

      {/* ------------------------------------------------ register guardian */}
      <Modal open={showCreate} onClose={() => setShowCreate(false)} title="Register a Guardian" size="lg">
        <form
          className="grid sm:grid-cols-2 gap-4"
          onSubmit={(e) => {
            e.preventDefault()
            createMutation.mutate({
              ...form,
              email: form.email || null,
              address: form.address || null,
              occupation: form.occupation || null,
              cnic: form.cnic || null,
            })
          }}
        >
          <Input
            label="First name *"
            required
            value={form.first_name}
            onChange={(e) => setForm({ ...form, first_name: e.target.value })}
          />
          <Input
            label="Last name *"
            required
            value={form.last_name}
            onChange={(e) => setForm({ ...form, last_name: e.target.value })}
          />
          <Input
            label="Phone *"
            required
            value={form.phone}
            onChange={(e) => setForm({ ...form, phone: e.target.value })}
          />
          <Select
            label="Relationship"
            options={RELATIONSHIPS.map((r) => ({ value: r, label: r }))}
            value={form.guardian_relationship}
            onChange={(e) => setForm({ ...form, guardian_relationship: e.target.value })}
          />
          <Input
            label="Email"
            type="email"
            value={form.email}
            onChange={(e) => setForm({ ...form, email: e.target.value })}
          />
          <Input label="CNIC" value={form.cnic} onChange={(e) => setForm({ ...form, cnic: e.target.value })} />
          <Input
            label="Occupation"
            value={form.occupation}
            onChange={(e) => setForm({ ...form, occupation: e.target.value })}
          />
          <label className="flex items-center gap-2 text-sm text-gray-700 self-end pb-2">
            <input
              type="checkbox"
              checked={form.is_primary}
              onChange={(e) => setForm({ ...form, is_primary: e.target.checked })}
              className="rounded border-gray-300"
            />
            Primary guardian for the family
          </label>
          <div className="sm:col-span-2">
            <label className="block text-sm font-medium text-gray-700 mb-1">Address</label>
            <textarea
              className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
              rows={2}
              value={form.address}
              onChange={(e) => setForm({ ...form, address: e.target.value })}
            />
          </div>
          <div className="sm:col-span-2 flex justify-end gap-2">
            <Button type="button" variant="secondary" onClick={() => setShowCreate(false)}>
              Cancel
            </Button>
            <Button type="submit" loading={createMutation.isPending}>
              <UserPlus className="w-4 h-4 mr-2" /> Register
            </Button>
          </div>
        </form>
      </Modal>

      {/* -------------------------------------------------- link children */}
      <Modal
        open={linkFor !== null}
        onClose={() => setLinkFor(null)}
        title={`Link children to ${linkFor?.first_name} ${linkFor?.last_name}`}
        size="lg"
      >
        <div className="space-y-4">
          <div className="relative">
            <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
            <input
              className="pl-10 pr-4 py-2 w-full border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
              placeholder="Search students by name or admission number..."
              value={linkSearch}
              onChange={(e) => setLinkSearch(e.target.value)}
              aria-label="Search students to link"
            />
          </div>

          <div className="space-y-1 max-h-64 overflow-y-auto">
            {linkSearch.trim().length < 3 && (
              <p className="text-sm text-gray-400 py-3 text-center">Type at least 3 characters to search</p>
            )}
            {linkSearch.trim().length >= 3 && !(linkCandidates ?? []).length && (
              <p className="text-sm text-gray-400 py-3 text-center">No student matches</p>
            )}
            {(linkCandidates ?? []).map((s) => {
              const already = linkFor?.students.some((st) => st.id === s.id)
              const picked = pickedStudents.includes(s.id)
              return (
                <button
                  key={s.id}
                  type="button"
                  disabled={already}
                  onClick={() =>
                    setPickedStudents((prev) =>
                      prev.includes(s.id) ? prev.filter((id) => id !== s.id) : [...prev, s.id]
                    )
                  }
                  className={`w-full flex items-center justify-between gap-3 rounded-lg border px-3 py-2 text-left text-sm ${
                    already
                      ? "border-gray-100 bg-gray-50 text-gray-400 cursor-not-allowed"
                      : picked
                        ? "border-blue-300 bg-blue-50"
                        : "border-gray-200 hover:bg-gray-50"
                  }`}
                >
                  <span>
                    <span className="font-medium">
                      {s.first_name} {s.last_name}
                    </span>
                    <span className="text-gray-500"> · {s.admission_number ?? s.student_id}</span>
                  </span>
                  {already ? <span className="text-xs">already linked</span> : picked ? <span className="text-xs text-blue-600">selected</span> : null}
                </button>
              )
            })}
          </div>

          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={() => setLinkFor(null)}>
              Cancel
            </Button>
            <Button
              disabled={!pickedStudents.length}
              loading={linkMutation.isPending}
              onClick={() => linkFor && linkMutation.mutate({ id: linkFor.id, student_ids: pickedStudents })}
            >
              <Link2 className="w-4 h-4 mr-2" /> Link {pickedStudents.length || ""} student
              {pickedStudents.length === 1 ? "" : "s"}
            </Button>
          </div>
        </div>
      </Modal>

      {/* --------------------------------------------------- portal toggle */}
      <Modal
        open={portalFor !== null}
        onClose={() => setPortalFor(null)}
        title={portalFor?.portal?.active ? "Turn off the portal login" : "Activate the parent portal"}
      >
        <div className="space-y-4">
          <p className="text-sm text-gray-600">
            {portalFor?.portal?.active
              ? `This deactivates ${portalFor?.portal?.username ?? "the shared login"} for the whole family. Their records stay exactly as they are.`
              : "One login serves the whole family. Give the guardian a username and password they can sign in with."}
          </p>
          {!portalFor?.portal?.active && (
            <div className="grid sm:grid-cols-2 gap-4">
              <Input
                label="Username *"
                required
                value={portalCreds.username}
                onChange={(e) => setPortalCreds({ ...portalCreds, username: e.target.value })}
              />
              <Input
                label="Password *"
                type="password"
                required
                value={portalCreds.password}
                onChange={(e) => setPortalCreds({ ...portalCreds, password: e.target.value })}
                placeholder="min 6 characters"
              />
            </div>
          )}
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={() => setPortalFor(null)}>
              Cancel
            </Button>
            <Button
              variant={portalFor?.portal?.active ? "danger" : "primary"}
              loading={portalMutation.isPending}
              onClick={() =>
                portalFor &&
                portalMutation.mutate(
                  portalFor.portal?.active
                    ? { id: portalFor.id }
                    : { id: portalFor.id, creds: portalCreds }
                )
              }
            >
              {portalFor?.portal?.active ? "Turn off" : "Activate"}
            </Button>
          </div>
        </div>
      </Modal>
    </div>
  )
}

export default function ParentsPage() {
  return (
    <PermissionGate codename="view_parent">
      <ParentsPageInner />
    </PermissionGate>
  )
}
