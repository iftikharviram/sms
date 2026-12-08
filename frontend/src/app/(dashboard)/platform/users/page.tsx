"use client"

import { useState } from "react"
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query"
import { platformApi } from "@/lib/api"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import { Modal } from "@/components/ui/modal"
import { Spinner } from "@/components/ui/spinner"
import { PermissionGate } from "@/components/permission-gate"
import { apiErrorMessage } from "@/lib/utils"
import type { User } from "@/lib/types"
import { KeyRound, Pencil, Plus, ShieldCheck, Trash2, UserCog, X } from "lucide-react"
import { toast } from "sonner"

type UserForm = {
  username: string
  email: string
  first_name: string
  last_name: string
  phone: string
  password: string
  is_active: boolean
  is_superuser: boolean
}

const emptyForm: UserForm = {
  username: "",
  email: "",
  first_name: "",
  last_name: "",
  phone: "",
  password: "",
  is_active: true,
  is_superuser: false,
}

/**
 * The platform's own staff - accounts with no school attached, so they can
 * never see a tenant's data. The last platform superadmin cannot demote,
 * deactivate or delete themselves: the API refuses it so the portal can
 * never lock itself out.
 */
function PlatformUsersPageInner() {
  const queryClient = useQueryClient()
  const [modal, setModal] = useState<"create" | User | null>(null)
  const [form, setForm] = useState<UserForm>(emptyForm)
  const [passwordFor, setPasswordFor] = useState<User | null>(null)
  const [newPassword, setNewPassword] = useState("")

  const usersQuery = useQuery({
    queryKey: ["platform-users"],
    queryFn: () => platformApi.users.list().then((r) => r.data as User[]),
  })

  const invalidate = () => queryClient.invalidateQueries({ queryKey: ["platform-users"] })

  const saveUser = useMutation({
    mutationFn: () => {
      if (modal && modal !== "create") {
        // Password is set through its own endpoint; username is immutable
        // here. `phone` is only sent when typed - the form cannot prefill
        // it, and an empty string would silently clear the real number.
        const payload: Record<string, unknown> = {
          email: form.email.trim(),
          first_name: form.first_name.trim(),
          last_name: form.last_name.trim(),
          is_active: form.is_active,
          is_superuser: form.is_superuser,
        }
        if (form.phone.trim()) payload.phone = form.phone.trim()
        return platformApi.users.update(modal.id, payload)
      }
      return platformApi.users.create({
        username: form.username.trim(),
        email: form.email.trim(),
        first_name: form.first_name.trim(),
        last_name: form.last_name.trim(),
        phone: form.phone.trim() || null,
        password: form.password,
        is_superuser: form.is_superuser,
      })
    },
    onSuccess: () => {
      const wasCreate = modal === "create"
      invalidate()
      closeModal()
      toast.success(wasCreate ? "Platform user created" : "Platform user updated")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to save user")),
  })

  const setPassword = useMutation({
    mutationFn: () => platformApi.users.setPassword((passwordFor as User).id, newPassword),
    onSuccess: () => {
      closePassword()
      toast.success("Password reset")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to reset password")),
  })

  const deleteUser = useMutation({
    mutationFn: (id: number) => platformApi.users.remove(id),
    onSuccess: () => {
      invalidate()
      toast.success("Platform user deleted")
    },
    // 400 "Cannot delete yourself" / last-superadmin guards come through here.
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to delete user")),
  })

  function closeModal() {
    setModal(null)
    setForm(emptyForm)
  }
  function closePassword() {
    setPasswordFor(null)
    setNewPassword("")
  }

  function openEdit(user: User) {
    setForm({
      username: user.username,
      email: user.email,
      first_name: user.first_name,
      last_name: user.last_name,
      phone: "",
      password: "",
      is_active: user.is_active,
      is_superuser: user.is_superuser,
    })
    setModal(user)
  }

  function submit(e: React.FormEvent) {
    e.preventDefault()
    if (modal === "create") {
      if (!form.username.trim() || !form.email.trim()) {
        toast.error("Username and email are required")
        return
      }
      if (form.password.length < 6) {
        toast.error("Password must be at least 6 characters")
        return
      }
    } else {
      if (!form.first_name.trim() || !form.last_name.trim()) {
        toast.error("First and last name are required")
        return
      }
    }
    saveUser.mutate()
  }

  const users = usersQuery.data ?? []
  if (usersQuery.isLoading) return <Spinner />

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <div>
          <h1 className="text-2xl font-bold">Platform Users</h1>
          <p className="text-sm text-gray-500 mt-1">
            Staff accounts with no school attached - they run the platform itself. School logins live on each
            school&apos;s own portal, not here.
          </p>
        </div>
        <Button
          onClick={() => {
            setForm(emptyForm)
            setModal("create")
          }}
        >
          <Plus className="w-4 h-4 mr-2" /> New Platform User
        </Button>
      </div>

      <Card>
        <CardHeader className="flex items-center gap-2">
          <UserCog className="w-5 h-5 text-cyan-600" />
          <h2 className="font-semibold">Platform Staff</h2>
        </CardHeader>
        <CardContent className="p-0">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[760px]">
              <thead className="bg-gray-50 border-b">
                <tr>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">User</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Email</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Level</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Status</th>
                  <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {users.map((user) => (
                  <tr key={user.id} className="hover:bg-gray-50">
                    <td className="px-6 py-3">
                      <p className="text-sm font-medium">
                        {user.first_name} {user.last_name}
                      </p>
                      <p className="text-xs text-gray-500 font-mono">{user.username}</p>
                    </td>
                    <td className="px-6 py-3 text-sm text-gray-600">{user.email}</td>
                    <td className="px-6 py-3">
                      {user.is_superuser ? (
                        <Badge variant="info">
                          <ShieldCheck className="w-3 h-3 mr-1" /> Superadmin
                        </Badge>
                      ) : (
                        <Badge variant="neutral">Staff</Badge>
                      )}
                    </td>
                    <td className="px-6 py-3">
                      <Badge variant={user.is_active ? "success" : "danger"}>
                        {user.is_active ? "Active" : "Disabled"}
                      </Badge>
                    </td>
                    <td className="px-6 py-3">
                      <div className="flex items-center justify-end gap-1">
                        <Button variant="ghost" size="sm" title="Edit user" onClick={() => openEdit(user)}>
                          <Pencil className="w-4 h-4 text-gray-500" />
                        </Button>
                        <Button
                          variant="ghost"
                          size="sm"
                          title="Reset password"
                          onClick={() => {
                            setPasswordFor(user)
                            setNewPassword("")
                          }}
                        >
                          <KeyRound className="w-4 h-4 text-gray-500" />
                        </Button>
                        <Button
                          variant="ghost"
                          size="sm"
                          title="Delete user"
                          disabled={deleteUser.isPending}
                          onClick={() => {
                            if (confirm(`Delete platform user "${user.username}"?`)) deleteUser.mutate(user.id)
                          }}
                        >
                          <Trash2 className="w-4 h-4 text-red-500" />
                        </Button>
                      </div>
                    </td>
                  </tr>
                ))}
                {users.length === 0 && (
                  <tr>
                    <td colSpan={5} className="px-6 py-10 text-center text-sm text-gray-400">
                      No platform users yet.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </CardContent>
      </Card>

      <p className="text-xs text-gray-400">
        The portal refuses to demote, disable or delete its last superadmin - at least one must always remain,
        or the platform could lock itself out.
      </p>

      {/* ----------------------------- create / edit ----------------------------- */}
      <Modal
        open={modal !== null}
        onClose={closeModal}
        title={modal && modal !== "create" ? "Edit Platform User" : "New Platform User"}
      >
        <form onSubmit={submit} className="space-y-4">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <Input
              label="First Name"
              value={form.first_name}
              onChange={(e) => setForm((p) => ({ ...p, first_name: e.target.value }))}
              required
            />
            <Input
              label="Last Name"
              value={form.last_name}
              onChange={(e) => setForm((p) => ({ ...p, last_name: e.target.value }))}
              required
            />
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <Input
              label="Username"
              value={form.username}
              onChange={(e) => setForm((p) => ({ ...p, username: e.target.value }))}
              placeholder="e.g. platform.ops"
              autoComplete="off"
              disabled={modal !== "create"}
              required
            />
            <Input
              label="Email"
              type="email"
              value={form.email}
              onChange={(e) => setForm((p) => ({ ...p, email: e.target.value }))}
              required
            />
          </div>
          <Input
            label="Phone"
            value={form.phone}
            onChange={(e) => setForm((p) => ({ ...p, phone: e.target.value }))}
            placeholder="Optional"
          />
          {modal === "create" && (
            <Input
              label="Password"
              type="password"
              value={form.password}
              onChange={(e) => setForm((p) => ({ ...p, password: e.target.value }))}
              placeholder="Min 6 characters"
              autoComplete="new-password"
              minLength={6}
              required
            />
          )}
          {modal !== "create" && (
            <label className="flex items-start gap-2 text-sm font-medium text-gray-700">
              <input
                type="checkbox"
                checked={form.is_active}
                onChange={(e) => setForm((p) => ({ ...p, is_active: e.target.checked }))}
                className="mt-0.5 rounded border-gray-300 text-blue-600 focus:ring-blue-500"
              />
              <span>
                Account enabled
                <span className="block text-xs font-normal text-gray-500">
                  Turning this off blocks their login immediately.
                </span>
              </span>
            </label>
          )}
          <label className="flex items-start gap-2 text-sm font-medium text-gray-700">
            <input
              type="checkbox"
              checked={form.is_superuser}
              onChange={(e) => setForm((p) => ({ ...p, is_superuser: e.target.checked }))}
              className="mt-0.5 rounded border-gray-300 text-blue-600 focus:ring-blue-500"
            />
            <span>
              Superadmin
              <span className="block text-xs font-normal text-gray-500">
                Full platform access. The last superadmin cannot be demoted.
              </span>
            </span>
          </label>
          <div className="flex justify-end gap-3 pt-2">
            <Button variant="secondary" type="button" onClick={closeModal}>
              Cancel
            </Button>
            <Button type="submit" loading={saveUser.isPending}>
              {modal === "create" ? "Create User" : "Save Changes"}
            </Button>
          </div>
        </form>
      </Modal>

      {/* ---------------------------- reset password ---------------------------- */}
      <Modal open={!!passwordFor} onClose={closePassword} title="Reset Password" size="sm">
        <form
          onSubmit={(e) => {
            e.preventDefault()
            if (newPassword.length < 6) {
              toast.error("Password must be at least 6 characters")
              return
            }
            setPassword.mutate()
          }}
          className="space-y-4"
        >
          <p className="text-sm text-gray-600">
            Setting a new password for <span className="font-mono font-medium">{passwordFor?.username}</span>.
          </p>
          <Input
            label="New Password"
            type="password"
            value={newPassword}
            onChange={(e) => setNewPassword(e.target.value)}
            placeholder="Min 6 characters"
            autoComplete="new-password"
            minLength={6}
            required
          />
          <div className="flex justify-end gap-3 pt-2">
            <Button variant="secondary" type="button" onClick={closePassword}>
              <X className="w-3 h-3 mr-1" /> Cancel
            </Button>
            <Button type="submit" loading={setPassword.isPending}>
              Reset Password
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  )
}

export default function PlatformUsersPage() {
  return (
    <PermissionGate superOnly>
      <PlatformUsersPageInner />
    </PermissionGate>
  )
}
