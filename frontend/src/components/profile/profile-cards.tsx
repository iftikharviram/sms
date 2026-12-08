"use client"

import { useState } from "react"
import { useMutation } from "@tanstack/react-query"
import { authApi } from "@/lib/api"
import { useAuth } from "@/lib/auth"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import { apiErrorMessage } from "@/lib/utils"
import { KeyRound, User } from "lucide-react"
import { toast } from "sonner"

/**
 * The login half of every self-service profile (student, family, staff): who
 * you are, plus the one thing such a login may always change - its password.
 */
export function LoginCard() {
  const { user } = useAuth()

  const rows: Array<{ label: string; value: string }> = [
    { label: "Full Name", value: [user?.first_name, user?.last_name].filter(Boolean).join(" ") || "-" },
    { label: "Username", value: user?.username || "-" },
    { label: "Email", value: user?.email || "-" },
    { label: "Role", value: user?.role?.name || "-" },
    { label: "Status", value: user?.is_active ? "Active" : "Inactive" },
  ]

  return (
    <Card>
      <CardHeader>
        <div className="flex items-center gap-2">
          <User className="w-5 h-5 text-blue-600" />
          <h2 className="font-semibold">My Login</h2>
        </div>
      </CardHeader>
      <CardContent className="space-y-1">
        {rows.map((r) => (
          <div key={r.label} className="flex justify-between text-sm border-b border-gray-50 py-1">
            <span className="text-gray-500">{r.label}</span>
            <span className="font-medium">{r.value}</span>
          </div>
        ))}
      </CardContent>
    </Card>
  )
}

/** Change your own password (current password required) - students and families alike. */
export function ChangePasswordCard() {
  const [passwordForm, setPasswordForm] = useState({ old_password: "", new_password: "", confirm_password: "" })

  const changePasswordMutation = useMutation({
    mutationFn: (data: { old_password: string; new_password: string }) => authApi.changePassword(data),
    onSuccess: () => {
      setPasswordForm({ old_password: "", new_password: "", confirm_password: "" })
      toast.success("Password changed")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to change password")),
  })

  const handleChangePassword = (e: React.FormEvent) => {
    e.preventDefault()
    if (passwordForm.new_password !== passwordForm.confirm_password) {
      toast.error("Passwords do not match")
      return
    }
    changePasswordMutation.mutate({ old_password: passwordForm.old_password, new_password: passwordForm.new_password })
  }

  return (
    <Card>
      <CardHeader>
        <div className="flex items-center gap-2">
          <KeyRound className="w-5 h-5 text-blue-600" />
          <h2 className="font-semibold">Change Password</h2>
        </div>
      </CardHeader>
      <CardContent>
        <form onSubmit={handleChangePassword} className="space-y-4">
          <Input
            label="Current Password"
            type="password"
            value={passwordForm.old_password}
            onChange={(e) => setPasswordForm((p) => ({ ...p, old_password: e.target.value }))}
            required
          />
          <Input
            label="New Password"
            type="password"
            value={passwordForm.new_password}
            onChange={(e) => setPasswordForm((p) => ({ ...p, new_password: e.target.value }))}
            required
          />
          <Input
            label="Confirm Password"
            type="password"
            value={passwordForm.confirm_password}
            onChange={(e) => setPasswordForm((p) => ({ ...p, confirm_password: e.target.value }))}
            required
          />
          <Button type="submit" loading={changePasswordMutation.isPending}>
            Change Password
          </Button>
        </form>
      </CardContent>
    </Card>
  )
}
