"use client"

import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { schoolAccountsApi, schoolsApi } from "@/lib/api"
import { Card, CardContent } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import { Modal } from "@/components/ui/modal"
import { Spinner } from "@/components/ui/spinner"
import Select from "@/components/ui/select"
import { apiErrorMessage } from "@/lib/utils"
import { usePermission } from "@/lib/auth"
import type { School, SchoolAccount, SchoolAccountList, SchoolAccountType } from "@/lib/types"
import {
  KeyRound,
  Lock,
  UserX,
  UserCheck,
  UserPlus,
  Search,
  Users,
  HeartHandshake,
  GraduationCap,
  Copy,
  Check,
} from "lucide-react"
import { toast } from "sonner"
import { PermissionGate } from "@/components/permission-gate"

type Tab = SchoolAccountType

const TABS: { key: Tab; label: string; icon: typeof Users; hint: string }[] = [
  { key: "student", label: "Students", icon: Users, hint: "ID from the admission number: STD-2026-001 → std2026001" },
  { key: "family", label: "Families", icon: HeartHandshake, hint: "One family ID opens every child of that family" },
  { key: "teacher", label: "Teachers & Employees", icon: GraduationCap, hint: "ID from the employee code: TCH001 → tch001" },
]

type ActionType = "create" | "username" | "password" | "toggle"

function StatusBadge({ hasAccount, isActive }: { hasAccount: boolean; isActive: boolean }) {
  if (!hasAccount)
    return (
      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs bg-gray-100 text-gray-500">
        <span className="w-1.5 h-1.5 rounded-full bg-gray-400" />
        No ID yet
      </span>
    )
  return (
    <span
      className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs ${
        isActive ? "bg-green-50 text-green-600" : "bg-red-50 text-red-500"
      }`}
    >
      <span className={`w-1.5 h-1.5 rounded-full ${isActive ? "bg-green-500" : "bg-red-400"}`} />
      {isActive ? "Active" : "Deactivated"}
    </span>
  )
}

function AccountsPageInner() {
  const queryClient = useQueryClient()
  const { isPlatformSuper, user } = usePermission()

  const [tab, setTab] = useState<Tab>("student")
  const [search, setSearch] = useState("")
  const [filter, setFilter] = useState<"all" | "with" | "without">("all")
  const [schoolId, setSchoolId] = useState<number | "">(user?.school_id ?? "")

  const [action, setAction] = useState<{ type: ActionType; account: SchoolAccount } | null>(null)
  const [username, setUsername] = useState("")
  const [password, setPassword] = useState("")
  const [created, setCreated] = useState<{ username: string; password: string } | null>(null)
  const [copied, setCopied] = useState(false)

  const effectiveSchoolId = isPlatformSuper ? (schoolId === "" ? undefined : schoolId) : undefined

  const { data: accounts, isLoading } = useQuery({
    queryKey: ["school-accounts", tab, effectiveSchoolId, filter],
    queryFn: () =>
      schoolAccountsApi
        .list({ entity_type: tab, school_id: effectiveSchoolId, account: filter, limit: 500 })
        .then(r => r.data as SchoolAccountList),
    enabled: !isPlatformSuper || schoolId !== "",
  })

  const { data: schools } = useQuery({
    queryKey: ["schools-for-accounts"],
    queryFn: () => schoolsApi.list({ limit: 200 }).then(r => r.data as School[]),
    enabled: isPlatformSuper,
  })

  const invalidate = () => queryClient.invalidateQueries({ queryKey: ["school-accounts"] })

  const createMutation = useMutation({
    mutationFn: ({ account, data }: { account: SchoolAccount; data: { username?: string; password?: string } }) =>
      schoolAccountsApi.create(account.entity_type, account.entity_id, data, effectiveSchoolId),
    onSuccess: res => {
      const payload = res.data as { account: { username: string }; password: string }
      invalidate()
      closeAction()
      setCreated({ username: payload.account.username, password: payload.password })
      toast.success("ID created")
    },
    onError: err => toast.error(apiErrorMessage(err, "Failed to create ID")),
  })

  const updateMutation = useMutation({
    mutationFn: ({
      account,
      data,
      message,
    }: {
      account: SchoolAccount
      data: { username?: string; password?: string; is_active?: boolean }
      message: string
    }) => schoolAccountsApi.update(account.entity_type, account.entity_id, data, effectiveSchoolId).then(() => message),
    onSuccess: message => {
      invalidate()
      closeAction()
      toast.success(message)
    },
    onError: err => toast.error(apiErrorMessage(err, "Failed")),
  })

  const busy = createMutation.isPending || updateMutation.isPending

  function closeAction() {
    setAction(null)
    setUsername("")
    setPassword("")
  }

  function openAction(type: ActionType, account: SchoolAccount) {
    setUsername(type === "create" || type === "username" ? account.suggested_username : "")
    setPassword("")
    setAction({ type, account })
  }

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault()
    if (!action) return
    const { type, account } = action
    if (type === "create") {
      if (password && password.length < 6) {
        toast.error("Password must be at least 6 characters")
        return
      }
      createMutation.mutate({ account, data: { username: username.trim() || undefined, password: password || undefined } })
    } else if (type === "username") {
      updateMutation.mutate({ account, data: { username: username.trim() }, message: "ID reset" })
    } else if (type === "password") {
      if (password.length < 6) {
        toast.error("Password must be at least 6 characters")
        return
      }
      updateMutation.mutate({ account, data: { password }, message: "Password reset" })
    } else {
      updateMutation.mutate({
        account,
        data: { is_active: !account.is_active },
        message: account.is_active ? "Account deactivated" : "Account activated",
      })
    }
  }

  const rows = (accounts?.accounts ?? []).filter(a =>
    !search ? true : (a.code + " " + a.name + " " + (a.username ?? "")).toLowerCase().includes(search.toLowerCase())
  )

  if (isLoading) return <Spinner />

  const activeTab = TABS.find(t => t.key === tab)!

  return (
    <div className="space-y-6">
      <div className="flex items-start justify-between gap-3 flex-wrap">
        <div>
          <h1 className="text-2xl font-bold">IDs & Passwords</h1>
          <p className="text-sm text-gray-500 mt-1">
            Create and manage the logins of your own school&apos;s students, families, teachers and employees.
          </p>
        </div>
        {isPlatformSuper && schools && (
          <div className="w-full sm:w-64">
            <Select
              label="School"
              value={schoolId}
              onChange={e => setSchoolId(e.target.value ? Number(e.target.value) : "")}
              options={[
                { value: "", label: "Choose a school..." },
                ...schools.map(s => ({ value: s.id, label: s.name })),
              ]}
            />
          </div>
        )}
      </div>

      <div className="flex gap-2 flex-wrap">
        {TABS.map(t => (
          <button
            key={t.key}
            onClick={() => setTab(t.key)}
            className={`inline-flex items-center gap-2 px-4 py-2 rounded-lg text-sm font-medium transition-colors cursor-pointer ${
              tab === t.key ? "bg-blue-600 text-white" : "bg-white border border-gray-200 text-gray-600 hover:bg-gray-50"
            }`}
          >
            <t.icon className="w-4 h-4" />
            {t.label}
          </button>
        ))}
      </div>

      <p className="text-xs text-gray-500">{activeTab.hint}</p>

      <div className="flex flex-col sm:flex-row gap-3 sm:items-center">
        <div className="relative flex-1 max-w-md">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
          <input
            className="pl-10 pr-4 py-2 w-full border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
            placeholder="Search by code, name or ID..."
            value={search}
            onChange={e => setSearch(e.target.value)}
          />
        </div>
        <div className="flex gap-2">
          {(["all", "with", "without"] as const).map(f => (
            <button
              key={f}
              onClick={() => setFilter(f)}
              className={`px-3 py-1.5 rounded-lg text-xs font-medium cursor-pointer ${
                filter === f ? "bg-gray-900 text-white" : "bg-white border border-gray-200 text-gray-600 hover:bg-gray-50"
              }`}
            >
              {f === "all" ? "All" : f === "with" ? "With ID" : "Without ID"}
            </button>
          ))}
        </div>
      </div>

      {!isPlatformSuper || schoolId !== "" ? (
        rows.length === 0 ? (
          <Card>
            <CardContent className="py-12 text-center">
              <Users className="w-12 h-12 text-gray-300 mx-auto mb-3" />
              <p className="text-gray-500">No people found</p>
            </CardContent>
          </Card>
        ) : (
          <Card>
            <CardContent className="p-0">
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="border-b border-gray-200 bg-gray-50 text-left text-xs uppercase text-gray-500">
                      <th className="px-4 sm:px-6 py-3 whitespace-nowrap">
                        {tab === "student" ? "Admission No." : tab === "family" ? "Family Code" : "Employee Code"}
                      </th>
                      <th className="px-4 sm:px-6 py-3 whitespace-nowrap">Name</th>
                      <th className="px-4 sm:px-6 py-3 whitespace-nowrap">Login ID</th>
                      <th className="px-4 sm:px-6 py-3 whitespace-nowrap">Status</th>
                      <th className="px-4 sm:px-6 py-3 text-right whitespace-nowrap">Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map(a => (
                      <tr key={a.entity_id} className="border-b border-gray-100 hover:bg-gray-50">
                        <td className="px-4 sm:px-6 py-3 font-mono text-xs sm:text-sm whitespace-nowrap">{a.code}</td>
                        <td className="px-4 sm:px-6 py-3 whitespace-nowrap">
                          <span className="font-medium">{a.name}</span>
                          {tab === "family" && a.children_count > 0 && (
                            <span className="ml-2 text-xs text-gray-400">({a.children_count} children)</span>
                          )}
                        </td>
                        <td className="px-4 sm:px-6 py-3">
                          {a.username ? (
                            <span className="font-mono text-sm">{a.username}</span>
                          ) : (
                            <span className="text-xs text-gray-400">
                              suggested: <span className="font-mono text-gray-500">{a.suggested_username}</span>
                            </span>
                          )}
                        </td>
                        <td className="px-4 sm:px-6 py-3">
                          <StatusBadge hasAccount={a.has_account} isActive={a.is_active} />
                        </td>
                        <td className="px-4 sm:px-6 py-3">
                          <div className="flex gap-1 justify-end">
                            {a.has_account ? (
                              <>
                                <Button variant="ghost" size="sm" title="Reset ID" onClick={() => openAction("username", a)}>
                                  <KeyRound className="w-4 h-4" />
                                </Button>
                                <Button variant="ghost" size="sm" title="Reset password" onClick={() => openAction("password", a)}>
                                  <Lock className="w-4 h-4" />
                                </Button>
                                <Button
                                  variant="ghost"
                                  size="sm"
                                  title={a.is_active ? "Deactivate" : "Activate"}
                                  onClick={() => openAction("toggle", a)}
                                >
                                  {a.is_active ? (
                                    <UserX className="w-4 h-4 text-red-500" />
                                  ) : (
                                    <UserCheck className="w-4 h-4 text-green-600" />
                                  )}
                                </Button>
                              </>
                            ) : (
                              <Button variant="ghost" size="sm" title="Create ID & password" onClick={() => openAction("create", a)}>
                                <UserPlus className="w-4 h-4" />
                              </Button>
                            )}
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </CardContent>
          </Card>
        )
      ) : (
        <Card>
          <CardContent className="py-10 text-center text-gray-500">Choose a school to list its accounts.</CardContent>
        </Card>
      )}

      <Modal
        open={!!action}
        onClose={closeAction}
        title={
          action?.type === "create"
            ? "Create ID & Password"
            : action?.type === "username"
              ? "Reset ID"
              : action?.type === "password"
                ? "Reset Password"
                : action?.account.is_active
                  ? "Deactivate Account"
                  : "Activate Account"
        }
      >
        {action && (
          <form onSubmit={handleSubmit} className="space-y-4">
            <p className="text-sm text-gray-600">
              {action.type === "toggle"
                ? action.account.is_active
                  ? `Deactivating "${action.account.username}" blocks that login immediately until you activate it again.`
                  : `"${action.account.username}" will be able to sign in again.`
                : `${action.account.name} (${action.account.code})`}
            </p>

            {(action.type === "create" || action.type === "username") && (
              <Input
                label={tab === "family" ? "Family ID" : "Login ID"}
                value={username}
                onChange={e => setUsername(e.target.value)}
                placeholder={action.account.suggested_username}
                autoComplete="off"
                required
              />
            )}
            {action.type === "create" && (
              <p className="text-xs text-gray-500 -mt-2">
                Derived from{" "}
                <span className="font-mono">{action.account.code}</span> →{" "}
                <span className="font-mono">{action.account.suggested_username}</span>
              </p>
            )}

            {(action.type === "create" || action.type === "password") && (
              <Input
                label={action.type === "create" ? "Password (blank = auto-generate)" : "New Password"}
                type="text"
                value={password}
                onChange={e => setPassword(e.target.value)}
                placeholder="Min 6 characters"
                autoComplete="new-password"
                minLength={action.type === "password" ? 6 : 0}
                required={action.type === "password"}
              />
            )}

            <div className="flex justify-end gap-3 pt-2">
              <Button variant="secondary" type="button" onClick={closeAction}>
                Cancel
              </Button>
              <Button
                type="submit"
                variant={action.type === "toggle" && action.account.is_active ? "danger" : "primary"}
                loading={busy}
              >
                {action.type === "create"
                  ? "Create"
                  : action.type === "username"
                    ? "Reset ID"
                    : action.type === "password"
                      ? "Reset Password"
                      : action.account.is_active
                        ? "Deactivate"
                        : "Activate"}
              </Button>
            </div>
          </form>
        )}
      </Modal>

      <Modal open={!!created} onClose={() => setCreated(null)} title="Login created">
        {created && (
          <div className="space-y-4">
            <p className="text-sm text-gray-600">
              Hand these credentials to the person below - the password is shown only now and cannot be read back.
            </p>
            <div className="rounded-lg border border-gray-200 bg-gray-50 p-4 space-y-3">
              <div className="flex items-center justify-between gap-3">
                <div className="min-w-0">
                  <p className="text-xs text-gray-500">ID</p>
                  <p className="font-mono font-semibold truncate">{created.username}</p>
                </div>
                <CopyButton value={created.username} />
              </div>
              <div className="flex items-center justify-between gap-3">
                <div className="min-w-0">
                  <p className="text-xs text-gray-500">Password</p>
                  <p className="font-mono font-semibold truncate">{created.password}</p>
                </div>
                <CopyButton value={created.password} />
              </div>
            </div>
            <div className="flex justify-end">
              <Button
                onClick={() => {
                  copyText(`${created.username} / ${created.password}`)
                  setCopied(true)
                  setTimeout(() => setCopied(false), 2000)
                }}
              >
                {copied ? <Check className="w-4 h-4 mr-2" /> : <Copy className="w-4 h-4 mr-2" />}
                Copy both
              </Button>
            </div>
          </div>
        )}
      </Modal>
    </div>
  )
}

function copyText(text: string) {
  navigator.clipboard?.writeText(text).catch(() => {})
}

function CopyButton({ value }: { value: string }) {
  const [done, setDone] = useState(false)
  return (
    <Button
      variant="secondary"
      size="sm"
      onClick={() => {
        copyText(value)
        setDone(true)
        setTimeout(() => setDone(false), 1500)
      }}
    >
      {done ? <Check className="w-4 h-4" /> : <Copy className="w-4 h-4" />}
    </Button>
  )
}

export default function AccountsPage() {
  return (
    <PermissionGate codename="view_user">
      <AccountsPageInner />
    </PermissionGate>
  )
}
