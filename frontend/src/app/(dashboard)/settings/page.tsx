"use client"

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { authApi, schoolSettingsApi } from "@/lib/api"
import { useAuth, usePermission } from "@/lib/auth"
import { apiErrorMessage, cn } from "@/lib/utils"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import type { AutoBillingSettings, ExamSlipSettings, Medium, MediumSettings, StudentPortalSettings } from "@/lib/types"
import { AcademicYears } from "@/components/settings/academic-years"
import { MediumToggle } from "@/components/ui/medium-toggle"
import { Eye, EyeOff, User, KeyRound, CalendarClock, Languages, Ticket } from "lucide-react"
import { toast } from "sonner"

export default function SettingsPage() {
  const { user } = useAuth()
  const { can } = usePermission()
  const queryClient = useQueryClient()
  const [passwordForm, setPasswordForm] = useState({ old_password: "", new_password: "", confirm_password: "" })

  // Only the school's own admins control what students may see.
  const managesSchool = can("update_school") && !!user?.school_id
  const portalQ = useQuery({
    queryKey: ["school-settings", "student-portal"],
    queryFn: () => schoolSettingsApi.studentPortal().then((r) => r.data as StudentPortalSettings),
    enabled: managesSchool,
  })
  // On by default - only a deliberate school opt-out hides the tab.
  const showFees = portalQ.data ? portalQ.data.show_fees_to_students : true

  const toggleFeesMutation = useMutation({
    mutationFn: (show: boolean) => schoolSettingsApi.updateStudentPortal({ show_fees_to_students: show }),
    onSuccess: (res) => {
      queryClient.setQueryData(["school-settings", "student-portal"], res.data)
      toast.success(
        res.data.show_fees_to_students
          ? "Students can now see their fee information"
          : "Fee information is now hidden from students"
      )
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to update student portal settings")),
  })

  // Automatic monthly billing. OFF (default) for the first month or two while
  // Generate Monthly is still clicked by hand; flip it on once the output is
  // trusted and the scheduler takes over invoices + challans on the 1st.
  const autoBillingQ = useQuery({
    queryKey: ["school-settings", "auto-billing"],
    queryFn: () => schoolSettingsApi.autoBilling().then((r) => r.data as AutoBillingSettings),
    enabled: managesSchool,
  })
  const autoBillingOn = autoBillingQ.data?.enabled ?? false

  const toggleAutoBillingMutation = useMutation({
    mutationFn: (enabled: boolean) => schoolSettingsApi.updateAutoBilling({ enabled }),
    onSuccess: (res) => {
      queryClient.setQueryData(["school-settings", "auto-billing"], res.data)
      toast.success(
        res.data.enabled
          ? "Automatic billing on: invoices and challans will generate on the 1st"
          : "Automatic billing off: generate invoices and challans by hand"
      )
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to update automatic billing")),
  })

  // Roll slips vs unpaid fees. OFF by default on purpose: an unpaid fee must
  // never auto-block a slip, so a campus has to opt in before a defaulter is
  // refused their own PDF.
  const slipQ = useQuery({
    queryKey: ["school-settings", "exam-slips"],
    queryFn: () => schoolSettingsApi.examSlips().then((r) => r.data as ExamSlipSettings),
    enabled: managesSchool,
  })
  const withholdSlips = slipQ.data?.withhold_unpaid ?? false

  const toggleSlipMutation = useMutation({
    mutationFn: (withhold_unpaid: boolean) => schoolSettingsApi.updateExamSlips({ withhold_unpaid }),
    onSuccess: (res) => {
      queryClient.setQueryData(["school-settings", "exam-slips"], res.data)
      toast.success(
        res.data.withhold_unpaid
          ? "Students with outstanding fees will be refused their roll slip"
          : "Roll slips are never withheld for unpaid fees"
      )
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to update the roll slip setting")),
  })

  // Instruction medium: the DEFAULT new questions and papers inherit. It does
  // not rewrite questions already in the bank, which is what lets a bilingual
  // campus flip it without relabelling everything.
  const mediumQ = useQuery({
    queryKey: ["school-settings", "medium"],
    queryFn: () => schoolSettingsApi.medium().then((r) => r.data as MediumSettings),
    enabled: managesSchool,
  })
  const medium = mediumQ.data?.medium ?? "english"

  const setMediumMutation = useMutation({
    mutationFn: (value: Medium) => schoolSettingsApi.updateMedium({ medium: value }),
    onSuccess: (res) => {
      queryClient.setQueryData(["school-settings", "medium"], res.data)
      toast.success(
        res.data.medium === "urdu"
          ? "Urdu medium on: new questions and papers default to Urdu"
          : "English medium on: new questions and papers default to English"
      )
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to update the instruction medium")),
  })

  const changePasswordMutation = useMutation({
    mutationFn: (data: { old_password: string; new_password: string }) => authApi.changePassword(data),
    onSuccess: () => { setPasswordForm({ old_password: "", new_password: "", confirm_password: "" }); toast.success("Password changed") },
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
    <div className="space-y-6 max-w-2xl">
      <h1 className="text-2xl font-bold">Settings</h1>

      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <User className="w-5 h-5 text-blue-600" />
            <h2 className="font-semibold">Profile</h2>
          </div>
        </CardHeader>
        <CardContent className="space-y-3">
          <div className="flex justify-between text-sm"><span className="text-gray-500">Username</span><span className="font-medium">{user?.username}</span></div>
          <div className="flex justify-between text-sm"><span className="text-gray-500">Email</span><span>{user?.email || "-"}</span></div>
          <div className="flex justify-between text-sm"><span className="text-gray-500">Role</span><span>{user?.role?.name || "Super Admin"}</span></div>
          <div className="flex justify-between text-sm"><span className="text-gray-500">Status</span><span>{user?.is_active ? "Active" : "Inactive"}</span></div>
        </CardContent>
      </Card>

      {managesSchool && (
        <Card>
          <CardHeader>
            <div className="flex items-center gap-2">
              {portalQ.data?.show_fees_to_students ? (
                <Eye className="w-5 h-5 text-blue-600" />
              ) : (
                <EyeOff className="w-5 h-5 text-gray-400" />
              )}
              <h2 className="font-semibold">Student Portal</h2>
            </div>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="flex items-start justify-between gap-4">
              <div>
                <p className="text-sm font-medium text-gray-900">Show fees to students</p>
                <p className="text-xs text-gray-500 mt-1">
                  On by default: every student sees their own fee ledger and fee slips. Turn it off and students keep
                  only their profile, attendance, results and timetable.
                </p>
              </div>
              <button
                type="button"
                role="switch"
                aria-checked={showFees}
                aria-label="Show fees to students"
                disabled={portalQ.isLoading || toggleFeesMutation.isPending}
                onClick={() => toggleFeesMutation.mutate(!showFees)}
                className={cn(
                  "relative inline-flex h-6 w-11 shrink-0 items-center rounded-full transition-colors cursor-pointer disabled:opacity-50",
                  showFees ? "bg-blue-600" : "bg-gray-300"
                )}
              >
                <span
                  className={cn(
                    "inline-block h-5 w-5 transform rounded-full bg-white transition-transform",
                    showFees ? "translate-x-5" : "translate-x-0.5"
                  )}
                />
              </button>
            </div>
            {portalQ.isError && (
              <p className="text-xs text-red-600">Could not load the student portal setting.</p>
            )}          </CardContent>
        </Card>
      )}

      {/* Which language this campus teaches in. Only the DEFAULT: questions
          already filed keep the medium they were written in, and every paper
          is still drawn in the single medium picked on the generator screen. */}
      {managesSchool && (
        <Card>
          <CardHeader>
            <div className="flex items-center gap-2">
              <Languages className="w-5 h-5 text-blue-600" />
              <h2 className="font-semibold">Instruction Medium</h2>
            </div>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div>
                <p className="text-sm font-medium text-gray-900">What this school teaches in</p>
                <p className="text-xs text-gray-500 mt-1 max-w-md">
                  New questions and generated papers start in this medium, so an Urdu-medium
                  teacher never has to pick it. It never rewrites questions already in the
                  Question Bank, and a bilingual campus can still choose the other medium on
                  either screen.
                </p>
              </div>
              <MediumToggle
                value={medium}
                onChange={(m) => setMediumMutation.mutate(m)}
                disabled={mediumQ.isLoading || setMediumMutation.isPending}
              />
            </div>
            {mediumQ.isError && (
              <p className="text-xs text-red-600">Could not load the instruction medium.</p>
            )}
          </CardContent>
        </Card>
      )}

      {/* Academic year sits above billing: the scheduler refuses to bill a year
          that has ended, so the fix for a blocked run is the card above it. */}
      <AcademicYears />

      {managesSchool && can("generate_feeinvoice") && (
        <Card>
          <CardHeader>
            <div className="flex items-center gap-2">
              <CalendarClock className={cn("w-5 h-5", autoBillingOn ? "text-emerald-600" : "text-gray-400")} />
              <h2 className="font-semibold">Automatic Monthly Billing</h2>
            </div>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="flex items-start justify-between gap-4">
              <div>
                <p className="text-sm font-medium text-gray-900">Generate invoices and challans on the 1st</p>
                <p className="text-xs text-gray-500 mt-1">
                  Off by default. Keep it off for the first month or two while you click{" "}
                  <span className="font-medium text-gray-700">Generate Monthly</span> by hand and check the result, then
                  switch it on: from the next 1st the scheduler bills the month unattended, skips anything already
                  generated, and refuses to bill an academic year that has ended.
                </p>
              </div>
              <button
                type="button"
                role="switch"
                aria-checked={autoBillingOn}
                aria-label="Automatic monthly billing"
                disabled={autoBillingQ.isLoading || toggleAutoBillingMutation.isPending}
                onClick={() => toggleAutoBillingMutation.mutate(!autoBillingOn)}
                className={cn(
                  "relative inline-flex h-6 w-11 shrink-0 items-center rounded-full transition-colors cursor-pointer disabled:opacity-50",
                  autoBillingOn ? "bg-emerald-600" : "bg-gray-300"
                )}
              >
                <span
                  className={cn(
                    "inline-block h-5 w-5 transform rounded-full bg-white transition-transform",
                    autoBillingOn ? "translate-x-5" : "translate-x-0.5"
                  )}
                />
              </button>
            </div>
            {autoBillingQ.isError && (
              <p className="text-xs text-red-600">Could not load the automatic billing setting.</p>
            )}
          </CardContent>
        </Card>
      )}

      {/* Roll slips: OFF on purpose. The examination rules say an unpaid fee
          must never auto-block a slip, so withholding is a campus opt-in. */}
      {managesSchool && (
        <Card>
          <CardHeader>
            <div className="flex items-center gap-2">
              <Ticket className={cn("w-5 h-5", withholdSlips ? "text-amber-600" : "text-gray-400")} />
              <h2 className="font-semibold">Roll Slips &amp; Unpaid Fees</h2>
            </div>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="flex items-start justify-between gap-4">
              <div>
                <p className="text-sm font-medium text-gray-900">Withhold a slip while fees are owed</p>
                <p className="text-xs text-gray-500 mt-1">
                  {withholdSlips
                    ? "On: a student with an outstanding fee balance is refused their own slip PDF until the dues clear. The controller's bulk and section print runs are unaffected."
                    : "Off (default): every issued student gets their slip, whatever the fee ledger says. Unpaid fees never block an exam slip."}
                </p>
              </div>
              <button
                type="button"
                role="switch"
                aria-checked={withholdSlips}
                aria-label="Withhold roll slips while fees are owed"
                disabled={slipQ.isLoading || toggleSlipMutation.isPending}
                onClick={() => toggleSlipMutation.mutate(!withholdSlips)}
                className={cn(
                  "relative inline-flex h-6 w-11 shrink-0 items-center rounded-full transition-colors cursor-pointer disabled:opacity-50",
                  withholdSlips ? "bg-amber-500" : "bg-gray-300"
                )}
              >
                <span
                  className={cn(
                    "inline-block h-5 w-5 transform rounded-full bg-white transition-transform",
                    withholdSlips ? "translate-x-5" : "translate-x-0.5"
                  )}
                />
              </button>
            </div>
            {slipQ.isError && (
              <p className="text-xs text-red-600">Could not load the roll slip setting.</p>
            )}
          </CardContent>
        </Card>
      )}

      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <KeyRound className="w-5 h-5 text-blue-600" />
            <h2 className="font-semibold">Change Password</h2>
          </div>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleChangePassword} className="space-y-4">
            <Input label="Current Password" type="password" value={passwordForm.old_password} onChange={e => setPasswordForm(p => ({ ...p, old_password: e.target.value }))} required />
            <Input label="New Password" type="password" value={passwordForm.new_password} onChange={e => setPasswordForm(p => ({ ...p, new_password: e.target.value }))} required />
            <Input label="Confirm Password" type="password" value={passwordForm.confirm_password} onChange={e => setPasswordForm(p => ({ ...p, confirm_password: e.target.value }))} required />
            <Button type="submit" loading={changePasswordMutation.isPending}>Change Password</Button>
          </form>
        </CardContent>
      </Card>
    </div>
  )
}
