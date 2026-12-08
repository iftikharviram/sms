"use client"

import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { usersApi, rolesApi } from "@/lib/api"
import { usePermission } from "@/lib/auth"
import { Card, CardContent } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import { Modal } from "@/components/ui/modal"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import {
  Search,
  ShieldCheck,
  Pencil,
  UserPlus,
  History,
  Check,
  X,
  Star,
  KeyRound,
  Lock,
  UserX,
  UserCheck,
} from "lucide-react"
import { apiErrorMessage, formatDate, formatDateTime } from "@/lib/utils"
import { toast } from "sonner"
import type { AssignedRole, Role, RoleAuditEntry, User } from "@/lib/types"
import { PermissionGate } from "@/components/permission-gate"

/**
 * Staff Accounts - the School Admin's multi-role RBAC module.
 *
 * One login may hold SEVERAL portal roles: permissions union across them,
 * while the ACTIVE role picks the dashboard (the star button below). Every
 * assignment records who made it (`assigned_by`) and lands in the audit
 * trail at the bottom of the page.
 */
type ActionType = "username" | "password" | "toggle"

function StaffAccountsPageInner() {
  const queryClient = useQueryClient()
  const { can, user: me } = usePermission()

  const [search, setSearch] = useState("")
  const [editing, setEditing] = useState<User | null>(null)
  const [selected, setSelected] = useState<number[]>([])
  const [showCreate, setShowCreate] = useState(false)
  const [showAudit, setShowAudit] = useState(false)
  // Credential maintenance on a staff row: Reset ID / Reset password /
  // Deactivate-Activate (the same three actions the IDs & Passwords pane
  // offers for students, families and teachers).
  const [action, setAction] = useState<{ type: ActionType; target: User } | null>(null)
  const [username, setUsername] = useState("")
  const [password, setPassword] = useState("")
  const [form, setForm] = useState({
    email: "",
    username: "",
    first_name: "",
    last_name: "",
    password: "",
    role_id: "",
  })

  const canManage = can("update_user")

  const { data: users, isLoading } = useQuery({
    queryKey: ["staff-users"],
    queryFn: () => usersApi.list({ limit: 300 }).then(r => r.data as User[]),
  })

  const { data: roles } = useQuery({
    queryKey: ["roles"],
    queryFn: () => rolesApi.list().then(r => r.data as Role[]),
  })

  const { data: audit } = useQuery({
    queryKey: ["role-audit"],
    queryFn: () => usersApi.roleAudit(30).then(r => r.data as RoleAuditEntry[]),
    enabled: showAudit && can("view_user"),
  })

  // Per-login roles (with assigned_by) fetched when the edit modal opens.
  const { data: assignedRoles } = useQuery({
    queryKey: ["user-roles", editing?.id],
    queryFn: () => usersApi.roles(editing!.id).then(r => r.data as AssignedRole[]),
    enabled: !!editing,
  })

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ["staff-users"] })
    queryClient.invalidateQueries({ queryKey: ["user-roles"] })
    queryClient.invalidateQueries({ queryKey: ["role-audit"] })
    queryClient.invalidateQueries({ queryKey: ["auth-me"] })
  }

  const replaceMutation = useMutation({
    mutationFn: ({ id, roleIds }: { id: number; roleIds: number[] }) => usersApi.replaceRoles(id, roleIds),
    onSuccess: () => {
      invalidate()
      setEditing(null)
      toast.success("Roles updated")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to update roles")),
  })

  const revokeMutation = useMutation({
    mutationFn: ({ id, roleId }: { id: number; roleId: number }) => usersApi.revokeRole(id, roleId),
    onSuccess: () => {
      invalidate()
      toast.success("Role revoked")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to revoke role")),
  })

  // Switching the ACTIVE role only re-picks the dashboard: it never grants
  // anything new (the backend refuses roles the login does not hold).
  const activateMutation = useMutation({
    mutationFn: ({ id, roleId }: { id: number; roleId: number }) => usersApi.update(id, { role_id: roleId }),
    onSuccess: () => {
      invalidate()
      toast.success("Active role changed")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to change active role")),
  })

  const createMutation = useMutation({
    mutationFn: (data: unknown) => usersApi.create(data),
    onSuccess: () => {
      invalidate()
      setShowCreate(false)
      setForm({ email: "", username: "", first_name: "", last_name: "", password: "", role_id: "" })
      toast.success("Staff login created")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to create login")),
  })

  // Reset ID / Reset password / Deactivate-Activate on a staff row.
  const updateMutation = useMutation({
    mutationFn: ({
      id,
      data,
      message,
    }: {
      id: number
      data: { username?: string; password?: string; is_active?: boolean }
      message: string
    }) => usersApi.update(id, data).then(() => message),
    onSuccess: (message) => {
      invalidate()
      closeAction()
      toast.success(message)
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed")),
  })

  const busy = updateMutation.isPending

  function closeAction() {
    setAction(null)
    setUsername("")
    setPassword("")
  }

  function openAction(type: ActionType, target: User) {
    setUsername(type === "username" ? target.username : "")
    setPassword("")
    setAction({ type, target })
  }

  function handleActionSubmit(e: React.FormEvent) {
    e.preventDefault()
    if (!action) return
    const { type, target } = action
    if (type === "username") {
      const next = username.trim()
      if (!next) return
      updateMutation.mutate({ id: target.id, data: { username: next }, message: "ID reset" })
    } else if (type === "password") {
      if (password.length < 6) {
        toast.error("Password must be at least 6 characters")
        return
      }
      updateMutation.mutate({ id: target.id, data: { password }, message: "Password reset" })
    } else {
      updateMutation.mutate({
        id: target.id,
        data: { is_active: !target.is_active },
        message: target.is_active ? "Login deactivated" : "Login activated",
      })
    }
  }

  // Admin logins (school admins and superusers) are managed from their own
  // modules - the backend refuses credential changes here, so hide them.
  const canResetCredentials = (u: User) => !u.is_superuser && !u.is_school_admin

  const openEdit = (u: User) => {
    setEditing(u)
    setSelected((u.roles ?? []).map(r => r.id))
  }

  const toggleRole = (roleId: number) =>
    setSelected((prev) => (prev.includes(roleId) ? prev.filter((id) => id !== roleId) : [...prev, roleId]))

  const filtered = (users ?? []).filter((u) => {
    const q = search.toLowerCase()
    return (
      !q ||
      u.username.toLowerCase().includes(q) ||
      u.email.toLowerCase().includes(q) ||
      `${u.first_name} ${u.last_name}`.toLowerCase().includes(q)
    )
  })

  if (isLoading) return <Spinner />

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold flex items-center gap-2">
            <ShieldCheck className="w-6 h-6 text-blue-600" /> Staff Accounts
          </h1>
          <p className="text-sm text-gray-500 mt-1">
            One login, several portal roles - permissions are the union of every assigned role.
          </p>
        </div>
        <div className="flex gap-2">
          <Button variant="secondary" onClick={() => setShowAudit(true)}>
            <History className="w-4 h-4 mr-2" /> Audit Trail
          </Button>
          {can("create_user") && (
            <Button onClick={() => setShowCreate(true)}>
              <UserPlus className="w-4 h-4 mr-2" /> New Staff Login
            </Button>
          )}
        </div>
      </div>

      <Card>
        <CardContent className="py-4">
          <div className="relative max-w-md">
            <Search className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-gray-400" />
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search by name, username or email..."
              className="w-full pl-9 pr-3 py-2 text-sm rounded-lg border border-gray-300 focus:outline-none focus:ring-2 focus:ring-blue-500"
            />
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardContent className="p-0">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[720px]">
              <thead className="bg-gray-50 border-b">
                <tr className="text-left text-xs font-medium text-gray-500 uppercase">
                  <th className="px-4 py-3">Person</th>
                  <th className="px-4 py-3">Username</th>
                  <th className="px-4 py-3">Assigned roles</th>
                  <th className="px-4 py-3">Status</th>
                  {canManage && <th className="px-4 py-3 text-right">Actions</th>}
                </tr>
              </thead>
              <tbody className="divide-y">
                {filtered.map((u) => {
                  const assigned = u.roles ?? []
                  const activeName = u.role?.name
                  return (
                    <tr key={u.id} className="hover:bg-gray-50">
                      <td className="px-4 py-3">
                        <div className="font-medium text-sm">{u.first_name} {u.last_name}</div>
                        <div className="text-xs text-gray-500">{u.email}</div>
                      </td>
                      <td className="px-4 py-3 text-sm font-mono">{u.username}</td>
                      <td className="px-4 py-3">
                        <div className="flex flex-wrap gap-1.5">
                          {assigned.length === 0 && <span className="text-xs text-gray-400">No roles</span>}
                          {assigned.map((r) => (
                            <Badge key={r.id} variant={r.name === activeName ? "info" : "neutral"}>
                              {r.name === activeName && "★ "}{r.name}
                            </Badge>
                          ))}
                        </div>
                      </td>
                      <td className="px-4 py-3">
                        <Badge variant={u.is_active ? "success" : "danger"}>
                          {u.is_active ? "Active" : "Disabled"}
                        </Badge>
                      </td>
                      {canManage && (
                        <td className="px-4 py-3 text-right">
                          <div className="flex gap-1 justify-end">
                            <Button variant="ghost" size="sm" title="Edit roles" onClick={() => openEdit(u)}>
                              <Pencil className="w-4 h-4" />
                            </Button>
                            {canResetCredentials(u) && (
                              <>
                                <Button variant="ghost" size="sm" title="Reset ID" onClick={() => openAction("username", u)}>
                                  <KeyRound className="w-4 h-4" />
                                </Button>
                                <Button variant="ghost" size="sm" title="Reset password" onClick={() => openAction("password", u)}>
                                  <Lock className="w-4 h-4" />
                                </Button>
                                {u.id !== me?.id && (
                                  <Button
                                    variant="ghost"
                                    size="sm"
                                    title={u.is_active ? "Deactivate" : "Activate"}
                                    onClick={() => openAction("toggle", u)}
                                  >
                                    {u.is_active ? (
                                      <UserX className="w-4 h-4 text-red-500" />
                                    ) : (
                                      <UserCheck className="w-4 h-4 text-green-600" />
                                    )}
                                  </Button>
                                )}
                              </>
                            )}
                          </div>
                        </td>
                      )}
                    </tr>
                  )
                })}
                {filtered.length === 0 && (
                  <tr>
                    <td colSpan={5} className="px-4 py-8 text-center text-sm text-gray-500">
                      No staff logins found.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </CardContent>
      </Card>

      {/* ---- Edit roles: the multi-role assignment form ---- */}
      <Modal
        open={!!editing}
        onClose={() => setEditing(null)}
        title={editing ? `Roles - ${editing.first_name} ${editing.last_name}` : "Roles"}
        size="lg"
      >
        {editing && (
          <div className="space-y-4">
            <p className="text-sm text-gray-500">
              Tick every portal this login should reach. Permissions union across the ticked roles;
              the <strong>active</strong> role (★) decides which dashboard opens after login.
            </p>

            <div className="grid sm:grid-cols-2 gap-2 max-h-72 overflow-y-auto pr-1">
              {(roles ?? []).map((r) => {
                const held = selected.includes(r.id)
                const isActive = editing.role_id === r.id
                return (
                  <label
                    key={r.id}
                    className={`flex items-center gap-2 rounded-lg border px-3 py-2 text-sm cursor-pointer transition-colors ${
                      held ? "border-blue-300 bg-blue-50" : "border-gray-200 hover:bg-gray-50"
                    }`}
                  >
                    <input
                      type="checkbox"
                      checked={held}
                      onChange={() => toggleRole(r.id)}
                      className="rounded accent-blue-600 cursor-pointer"
                    />
                    <span className="flex-1">{r.name}</span>
                    {isActive && <span className="text-blue-600 text-xs font-medium">active</span>}
                  </label>
                )
              })}
            </div>

            {/* Per-role quick actions with the assignment audit */}
            <div className="border-t pt-3 space-y-2">
              <p className="text-xs font-medium text-gray-500 uppercase">Assigned to this login</p>
              {(assignedRoles ?? []).length === 0 && (
                <p className="text-sm text-gray-400">No roles loaded.</p>
              )}
              {(assignedRoles ?? []).map((r) => (
                <div key={r.id} className="flex items-center justify-between gap-2 text-sm">
                  <div className="min-w-0">
                    <span className="font-medium">{r.name}</span>
                    <span className="text-xs text-gray-500 ml-2">
                      {r.assigned_by_name
                        ? `granted by ${r.assigned_by_name}`
                        : r.assigned_at
                          ? "granted at account creation"
                          : ""}
                      {r.assigned_at ? ` · ${formatDate(r.assigned_at)}` : ""}
                    </span>
                  </div>
                  <div className="flex gap-1 shrink-0">
                    {editing.role_id !== r.id && (
                      <Button
                        variant="ghost"
                        size="sm"
                        title="Make active (opens this dashboard)"
                        onClick={() => activateMutation.mutate({ id: editing.id, roleId: r.id })}
                      >
                        <Star className="w-4 h-4" />
                      </Button>
                    )}
                    {(assignedRoles ?? []).length > 1 && (
                      <Button
                        variant="ghost"
                        size="sm"
                        title="Revoke this role"
                        onClick={() => revokeMutation.mutate({ id: editing.id, roleId: r.id })}
                      >
                        <X className="w-4 h-4 text-red-500" />
                      </Button>
                    )}
                  </div>
                </div>
              ))}
            </div>

            <div className="flex justify-end gap-3 pt-2 border-t">
              <Button variant="secondary" type="button" onClick={() => setEditing(null)}>
                Cancel
              </Button>
              <Button
                type="button"
                disabled={selected.length === 0 || replaceMutation.isPending}
                onClick={() => replaceMutation.mutate({ id: editing.id, roleIds: selected })}
              >
                <Check className="w-4 h-4 mr-2" /> Save roles ({selected.length})
              </Button>
            </div>
          </div>
        )}
      </Modal>

      {/* ---- Reset ID / Reset password / Activate-Deactivate ---- */}
      <Modal
        open={!!action}
        onClose={closeAction}
        title={
          action?.type === "username"
            ? "Reset ID"
            : action?.type === "password"
              ? "Reset Password"
              : action?.target.is_active
                ? "Deactivate Login"
                : "Activate Login"
        }
      >
        {action && (
          <form onSubmit={handleActionSubmit} className="space-y-4">
            <p className="text-sm text-gray-600">
              {action.type === "toggle"
                ? action.target.is_active
                  ? `Deactivating "${action.target.username}" blocks that login immediately until you activate it again.`
                  : `"${action.target.username}" will be able to sign in again.`
                : `${action.target.first_name} ${action.target.last_name} (${action.target.username})`}
            </p>

            {action.type === "username" && (
              <Input
                label="New login ID"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                autoComplete="off"
                required
              />
            )}
            {action.type === "password" && (
              <Input
                label="New password"
                type="text"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Min 6 characters"
                autoComplete="new-password"
                minLength={6}
                required
              />
            )}

            <div className="flex justify-end gap-3 pt-2">
              <Button variant="secondary" type="button" onClick={closeAction}>
                Cancel
              </Button>
              <Button
                type="submit"
                variant={action.type === "toggle" && action.target.is_active ? "danger" : "primary"}
                loading={busy}
              >
                {action.type === "username"
                  ? "Reset ID"
                  : action.type === "password"
                    ? "Reset Password"
                    : action.target.is_active
                      ? "Deactivate"
                      : "Activate"}
              </Button>
            </div>
          </form>
        )}
      </Modal>

      {/* ---- New staff login ---- */}
      <Modal open={showCreate} onClose={() => setShowCreate(false)} title="New Staff Login">
        <form
          onSubmit={(e) => {
            e.preventDefault()
            createMutation.mutate({
              email: form.email,
              username: form.username,
              first_name: form.first_name,
              last_name: form.last_name,
              password: form.password,
              role_id: form.role_id ? Number(form.role_id) : null,
            })
          }}
          className="space-y-4"
        >
          <div className="grid sm:grid-cols-2 gap-3">
            <Input label="First name" value={form.first_name} onChange={(e) => setForm((p) => ({ ...p, first_name: e.target.value }))} required />
            <Input label="Last name" value={form.last_name} onChange={(e) => setForm((p) => ({ ...p, last_name: e.target.value }))} required />
          </div>
          <Input label="Email" type="email" value={form.email} onChange={(e) => setForm((p) => ({ ...p, email: e.target.value }))} required />
          <div className="grid sm:grid-cols-2 gap-3">
            <Input label="Username" value={form.username} onChange={(e) => setForm((p) => ({ ...p, username: e.target.value }))} required />
            <Input label="Password" type="password" value={form.password} onChange={(e) => setForm((p) => ({ ...p, password: e.target.value }))} required />
          </div>
          <div className="w-full">
            <label className="block text-sm font-medium text-gray-700 mb-1">Portal role</label>
            <select
              value={form.role_id}
              onChange={(e) => setForm((p) => ({ ...p, role_id: e.target.value }))}
              className="block w-full rounded-lg border border-gray-300 px-3 py-2 text-sm shadow-sm focus:outline-none focus:ring-2 focus:ring-blue-500 bg-white"
            >
              <option value="">No role yet</option>
              {(roles ?? []).map((r) => (
                <option key={r.id} value={r.id}>
                  {r.name}
                </option>
              ))}
            </select>
            <p className="text-xs text-gray-500 mt-1">
              More roles can be granted afterwards from the row&apos;s edit button.
            </p>
          </div>
          <div className="flex justify-end gap-3 pt-2">
            <Button variant="secondary" type="button" onClick={() => setShowCreate(false)}>
              Cancel
            </Button>
            <Button type="submit" disabled={createMutation.isPending}>Create login</Button>
          </div>
        </form>
      </Modal>

      {/* ---- Audit trail ---- */}
      <Modal open={showAudit} onClose={() => setShowAudit(false)} title="Role Audit Trail" size="lg">
        <div className="space-y-2 max-h-96 overflow-y-auto">
          {!audit && <Spinner />}
          {audit?.length === 0 && <p className="text-sm text-gray-500 py-6 text-center">No role changes recorded yet.</p>}
          {audit?.map((row) => {
            const [verb, ...rest] = row.action.split(":")
            const roleName = rest.join(":")
            const granted = verb === "ROLE_ASSIGN"
            return (
              <div key={row.id} className="flex items-center justify-between gap-3 text-sm border-b pb-2">
                <div>
                  <span className={granted ? "text-green-700 font-medium" : "text-red-600 font-medium"}>
                    {granted ? "Granted" : "Revoked"}
                  </span>{" "}
                  <span className="font-medium">{roleName}</span>
                  <span className="text-gray-500"> · {row.actor_name ?? "system"}</span>
                </div>
                <span className="text-xs text-gray-400 shrink-0">
                  {row.created_at ? formatDateTime(row.created_at) : "-"}
                </span>
              </div>
            )
          })}
        </div>
      </Modal>
    </div>
  )
}

export default function StaffAccountsPage() {
  return (
    <PermissionGate codename="view_user">
      <StaffAccountsPageInner />
    </PermissionGate>
  )
}
