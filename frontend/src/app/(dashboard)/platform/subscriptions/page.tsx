"use client"

import { useState } from "react"
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query"
import { platformApi, schoolsApi } from "@/lib/api"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import Select from "@/components/ui/select"
import { Modal } from "@/components/ui/modal"
import { Spinner } from "@/components/ui/spinner"
import { PermissionGate } from "@/components/permission-gate"
import { apiErrorMessage, formatCurrency, formatDate } from "@/lib/utils"
import type { School, Subscription, SubscriptionPlan } from "@/lib/types"
import { BadgeCheck, Pencil, Plus, Tag, Trash2, X } from "lucide-react"
import { toast } from "sonner"

const SUB_STATUSES = [
  { value: "trial", label: "Trial" },
  { value: "active", label: "Active" },
  { value: "past_due", label: "Past due" },
  { value: "cancelled", label: "Cancelled" },
]

const STATUS_VARIANT: Record<string, "success" | "warning" | "danger" | "info" | "neutral"> = {
  active: "success",
  trial: "info",
  past_due: "warning",
  cancelled: "neutral",
}

type PlanForm = {
  code: string
  name: string
  description: string
  monthly_fee: string
  max_students: string
  is_active: boolean
}

const emptyPlan: PlanForm = {
  code: "",
  name: "",
  description: "",
  monthly_fee: "",
  max_students: "",
  is_active: true,
}

type SubForm = {
  school_id: string
  plan_id: string
  monthly_fee: string
  status: string
  start_date: string
  notes: string
}

/**
 * The price list and every school's deal with the platform. The fee on a
 * subscription is frozen when it is signed (it only moves when the plan
 * moves), one school can hold only one subscription, and a subscription
 * that has been invoiced is cancelled rather than deleted - the money
 * history behind it must stay.
 */
function SubscriptionsPageInner() {
  const queryClient = useQueryClient()

  // ---- price list ----
  const [planModal, setPlanModal] = useState<"create" | SubscriptionPlan | null>(null)
  const [planForm, setPlanForm] = useState<PlanForm>(emptyPlan)

  // ---- subscriptions ----
  const [statusFilter, setStatusFilter] = useState("")
  const [subModal, setSubModal] = useState<"create" | Subscription | null>(null)
  const [subForm, setSubForm] = useState<SubForm>({
    school_id: "",
    plan_id: "",
    monthly_fee: "",
    status: "trial",
    start_date: new Date().toISOString().slice(0, 10),
    notes: "",
  })

  const plansQuery = useQuery({
    queryKey: ["platform-plans"],
    queryFn: () => platformApi.plans.list().then((r) => r.data as SubscriptionPlan[]),
  })

  const subsQuery = useQuery({
    queryKey: ["platform-subscriptions", statusFilter],
    queryFn: () =>
      platformApi.subscriptions.list(statusFilter ? { status: statusFilter } : undefined).then((r) => r.data as Subscription[]),
  })

  const schoolsQuery = useQuery({
    queryKey: ["schools"],
    queryFn: () => schoolsApi.list({ limit: 200 }).then((r) => r.data as School[]),
  })

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ["platform-plans"] })
    queryClient.invalidateQueries({ queryKey: ["platform-subscriptions"] })
    queryClient.invalidateQueries({ queryKey: ["platform-dashboard"] })
  }

  // ---- plan mutations ----
  const savePlan = useMutation({
    mutationFn: (data: Record<string, unknown>) =>
      planModal && planModal !== "create"
        ? platformApi.plans.update(planModal.id, data)
        : platformApi.plans.create(data),
    onSuccess: () => {
      invalidate()
      closePlanModal()
      toast.success("Plan saved")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to save plan")),
  })

  const deletePlan = useMutation({
    mutationFn: (id: number) => platformApi.plans.remove(id),
    onSuccess: () => {
      invalidate()
      toast.success("Plan deleted")
    },
    // 409 when subscriptions still use it - the message says so.
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to delete plan")),
  })

  // ---- subscription mutations ----
  const saveSub = useMutation({
    mutationFn: (data: Record<string, unknown>) =>
      subModal && subModal !== "create"
        ? platformApi.subscriptions.update(subModal.id, data)
        : platformApi.subscriptions.create(data),
    onSuccess: () => {
      invalidate()
      closeSubModal()
      toast.success("Subscription saved")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to save subscription")),
  })

  const deleteSub = useMutation({
    mutationFn: (id: number) => platformApi.subscriptions.remove(id),
    onSuccess: () => {
      invalidate()
      toast.success("Subscription deleted")
    },
    // 409 once it has invoices: "Cancel it instead".
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to delete subscription")),
  })

  function openPlanModal(plan?: SubscriptionPlan) {
    setPlanForm(
      plan
        ? {
            code: plan.code,
            name: plan.name,
            description: plan.description ?? "",
            monthly_fee: String(plan.monthly_fee),
            max_students: plan.max_students == null ? "" : String(plan.max_students),
            is_active: plan.is_active,
          }
        : emptyPlan
    )
    setPlanModal(plan ?? "create")
  }
  function closePlanModal() {
    setPlanModal(null)
    setPlanForm(emptyPlan)
  }

  function submitPlan(e: React.FormEvent) {
    e.preventDefault()
    if (!planForm.code.trim() || !planForm.name.trim()) {
      toast.error("Code and name are required")
      return
    }
    const fee = Number(planForm.monthly_fee)
    if (!Number.isFinite(fee) || fee < 0) {
      toast.error("Monthly fee must be 0 or more")
      return
    }
    savePlan.mutate({
      code: planForm.code.trim(),
      name: planForm.name.trim(),
      description: planForm.description.trim() || null,
      monthly_fee: fee,
      max_students: planForm.max_students ? Number(planForm.max_students) : null,
      is_active: planForm.is_active,
    })
  }

  function openSubModal(sub?: Subscription) {
    setSubForm(
      sub
        ? {
            school_id: String(sub.school_id),
            plan_id: String(sub.plan_id),
            monthly_fee: String(sub.monthly_fee),
            status: sub.status,
            start_date: sub.start_date,
            notes: sub.notes ?? "",
          }
        : {
            school_id: "",
            plan_id: "",
            monthly_fee: "",
            status: "trial",
            start_date: new Date().toISOString().slice(0, 10),
            notes: "",
          }
    )
    setSubModal(sub ?? "create")
  }
  function closeSubModal() {
    setSubModal(null)
  }

  function submitSub(e: React.FormEvent) {
    e.preventDefault()
    if (!subForm.school_id || !subForm.plan_id) {
      toast.error("Pick a school and a plan")
      return
    }
    const payload: Record<string, unknown> = {
      school_id: Number(subForm.school_id),
      plan_id: Number(subForm.plan_id),
      status: subForm.status,
      start_date: subForm.start_date,
      notes: subForm.notes.trim() || null,
    }
    // Blank fee = the plan's current price (the API's default).
    if (subForm.monthly_fee !== "") {
      const fee = Number(subForm.monthly_fee)
      if (!Number.isFinite(fee) || fee < 0) {
        toast.error("Monthly fee must be 0 or more")
        return
      }
      payload.monthly_fee = fee
    }
    saveSub.mutate(payload)
  }

  const plans = plansQuery.data ?? []
  const subs = subsQuery.data ?? []
  const schools = schoolsQuery.data ?? []

  if (plansQuery.isLoading || subsQuery.isLoading) return <Spinner />

  const planPrice = (planId: number) => plans.find((p) => p.id === planId)?.monthly_fee

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold">Plans &amp; Subscriptions</h1>
        <p className="text-sm text-gray-500 mt-1">
          The price list every tenant is billed from, and each school&apos;s single subscription. The fee is
          frozen when the subscription is signed; moving the plan later re-prices it.
        </p>
      </div>

      {/* ------------------------------ price list ------------------------------ */}
      <Card>
        <CardHeader className="flex flex-row items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <Tag className="w-5 h-5 text-blue-600" />
            <h2 className="font-semibold">Price List</h2>
          </div>
          <Button size="sm" onClick={() => openPlanModal()}>
            <Plus className="w-4 h-4 mr-1.5" /> New Plan
          </Button>
        </CardHeader>
        <CardContent className="p-0">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[720px]">
              <thead className="bg-gray-50 border-b">
                <tr>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Code</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Plan</th>
                  <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Monthly Fee</th>
                  <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Max Students</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Status</th>
                  <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {plans.map((plan) => (
                  <tr key={plan.id} className="hover:bg-gray-50">
                    <td className="px-6 py-3 text-sm font-mono">{plan.code}</td>
                    <td className="px-6 py-3">
                      <p className="text-sm font-medium">{plan.name}</p>
                      {plan.description && <p className="text-xs text-gray-500">{plan.description}</p>}
                    </td>
                    <td className="px-6 py-3 text-sm text-gray-600 text-right font-medium">
                      {formatCurrency(plan.monthly_fee)}
                    </td>
                    <td className="px-6 py-3 text-sm text-gray-600 text-right">
                      {plan.max_students ?? <span className="text-gray-400">unlimited</span>}
                    </td>
                    <td className="px-6 py-3">
                      <Badge variant={plan.is_active ? "success" : "neutral"}>
                        {plan.is_active ? "Active" : "Hidden"}
                      </Badge>
                    </td>
                    <td className="px-6 py-3">
                      <div className="flex items-center justify-end gap-1">
                        <Button variant="ghost" size="sm" title="Edit plan" onClick={() => openPlanModal(plan)}>
                          <Pencil className="w-4 h-4 text-gray-500" />
                        </Button>
                        <Button
                          variant="ghost"
                          size="sm"
                          title="Delete plan"
                          disabled={deletePlan.isPending}
                          onClick={() => {
                            if (confirm(`Delete plan "${plan.name}"?`)) deletePlan.mutate(plan.id)
                          }}
                        >
                          <Trash2 className="w-4 h-4 text-red-500" />
                        </Button>
                      </div>
                    </td>
                  </tr>
                ))}
                {plans.length === 0 && (
                  <tr>
                    <td colSpan={6} className="px-6 py-10 text-center text-sm text-gray-400">
                      No plans yet - create the first one.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </CardContent>
      </Card>

      {/* --------------------------- subscriptions --------------------------- */}
      <Card>
        <CardHeader className="flex flex-row items-center justify-between gap-3 flex-wrap">
          <div className="flex items-center gap-2">
            <BadgeCheck className="w-5 h-5 text-emerald-600" />
            <h2 className="font-semibold">Subscriptions</h2>
          </div>
          <div className="flex items-center gap-2">
            <Select
              aria-label="Filter by status"
              options={[{ value: "", label: "All statuses" }, ...SUB_STATUSES]}
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="w-44"
            />
            <Button size="sm" onClick={() => openSubModal()}>
              <Plus className="w-4 h-4 mr-1.5" /> New Subscription
            </Button>
          </div>
        </CardHeader>
        <CardContent className="p-0">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[860px]">
              <thead className="bg-gray-50 border-b">
                <tr>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">School</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Plan</th>
                  <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Monthly Fee</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Status</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Period</th>
                  <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {subs.map((sub) => (
                  <tr key={sub.id} className="hover:bg-gray-50">
                    <td className="px-6 py-3">
                      <p className="text-sm font-medium">{sub.school_name}</p>
                      <p className="text-xs text-gray-500 font-mono">{sub.school_code}</p>
                    </td>
                    <td className="px-6 py-3 text-sm text-gray-600">{sub.plan_name ?? "-"}</td>
                    <td className="px-6 py-3 text-sm text-gray-600 text-right font-medium">
                      {formatCurrency(sub.monthly_fee)}
                    </td>
                    <td className="px-6 py-3">
                      <Badge variant={STATUS_VARIANT[sub.status] ?? "neutral"}>{sub.status_label}</Badge>
                    </td>
                    <td className="px-6 py-3 text-sm text-gray-600">
                      {formatDate(sub.start_date)}
                      {sub.end_date ? ` - ${formatDate(sub.end_date)}` : " -"}
                    </td>
                    <td className="px-6 py-3">
                      <div className="flex items-center justify-end gap-1">
                        <Button variant="ghost" size="sm" title="Edit subscription" onClick={() => openSubModal(sub)}>
                          <Pencil className="w-4 h-4 text-gray-500" />
                        </Button>
                        <Button
                          variant="ghost"
                          size="sm"
                          title="Delete subscription"
                          disabled={deleteSub.isPending}
                          onClick={() => {
                            if (confirm(`Delete ${sub.school_name}'s subscription?`)) deleteSub.mutate(sub.id)
                          }}
                        >
                          <Trash2 className="w-4 h-4 text-red-500" />
                        </Button>
                      </div>
                    </td>
                  </tr>
                ))}
                {subs.length === 0 && (
                  <tr>
                    <td colSpan={6} className="px-6 py-10 text-center text-sm text-gray-400">
                      No subscriptions{statusFilter ? " with this status" : ""} yet - sign one up to start billing.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </CardContent>
      </Card>

      {/* ------------------------------ plan modal ------------------------------ */}
      <Modal
        open={planModal !== null}
        onClose={closePlanModal}
        title={planModal && planModal !== "create" ? "Edit Plan" : "New Plan"}
      >
        <form onSubmit={submitPlan} className="space-y-4">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <Input
              label="Code"
              value={planForm.code}
              onChange={(e) => setPlanForm((p) => ({ ...p, code: e.target.value }))}
              placeholder="e.g. BASIC"
              required
            />
            <Input
              label="Name"
              value={planForm.name}
              onChange={(e) => setPlanForm((p) => ({ ...p, name: e.target.value }))}
              placeholder="e.g. Basic"
              required
            />
          </div>
          <div>
            <label htmlFor="plan-desc" className="block text-sm font-medium text-gray-700 mb-1">
              Description
            </label>
            <textarea
              id="plan-desc"
              rows={2}
              value={planForm.description}
              onChange={(e) => setPlanForm((p) => ({ ...p, description: e.target.value }))}
              placeholder="What the plan includes"
              className="block w-full rounded-lg border border-gray-300 px-3 py-2 text-sm shadow-sm focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500"
            />
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <Input
              label="Monthly Fee"
              type="number"
              min={0}
              step="0.01"
              value={planForm.monthly_fee}
              onChange={(e) => setPlanForm((p) => ({ ...p, monthly_fee: e.target.value }))}
              placeholder="e.g. 15000"
              required
            />
            <Input
              label="Max Students"
              type="number"
              min={1}
              value={planForm.max_students}
              onChange={(e) => setPlanForm((p) => ({ ...p, max_students: e.target.value }))}
              placeholder="Leave blank for unlimited"
            />
          </div>
          <label className="flex items-center gap-2 text-sm font-medium text-gray-700">
            <input
              type="checkbox"
              checked={planForm.is_active}
              onChange={(e) => setPlanForm((p) => ({ ...p, is_active: e.target.checked }))}
              className="rounded border-gray-300 text-blue-600 focus:ring-blue-500"
            />
            Offered to tenants
          </label>
          <div className="flex justify-end gap-3 pt-2">
            <Button variant="secondary" type="button" onClick={closePlanModal}>
              Cancel
            </Button>
            <Button type="submit" loading={savePlan.isPending}>
              Save Plan
            </Button>
          </div>
        </form>
      </Modal>

      {/* --------------------------- subscription modal --------------------------- */}
      <Modal
        open={subModal !== null}
        onClose={closeSubModal}
        title={subModal && subModal !== "create" ? "Edit Subscription" : "New Subscription"}
      >
        <form onSubmit={submitSub} className="space-y-4">
          <Select
            label="School"
            options={schools.map((s) => ({ value: s.id, label: `${s.name} (${s.code})` }))}
            placeholder="Pick a school"
            value={subForm.school_id}
            onChange={(e) => setSubForm((p) => ({ ...p, school_id: e.target.value }))}
            disabled={!!(subModal && subModal !== "create")}
            required
          />
          <Select
            label="Plan"
            options={plans.filter((p) => p.is_active || (subModal && subModal !== "create" && p.id === subModal.plan_id)).map((p) => ({
              value: p.id,
              label: `${p.name} - ${formatCurrency(p.monthly_fee)}/mo`,
            }))}
            placeholder="Pick a plan"
            value={subForm.plan_id}
            onChange={(e) => {
              // A blank fee always follows the plan; an override the user
              // typed stays exactly as typed.
              setSubForm((p) => ({ ...p, plan_id: e.target.value }))
            }}
            required
          />
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <Input
              label="Monthly Fee"
              type="number"
              min={0}
              step="0.01"
              value={subForm.monthly_fee}
              onChange={(e) => setSubForm((p) => ({ ...p, monthly_fee: e.target.value }))}
              placeholder={subForm.plan_id ? `${planPrice(Number(subForm.plan_id)) ?? 0} (plan price)` : "Plan price"}
            />
            <Select
              label="Status"
              options={SUB_STATUSES}
              value={subForm.status}
              onChange={(e) => setSubForm((p) => ({ ...p, status: e.target.value }))}
            />
          </div>
          <p className="text-xs text-gray-500 -mt-2">
            Blank fee = the plan&apos;s current price. Cancelling stamps today as the end date; the money already
            invoiced stays on the books.
          </p>
          <Input
            label="Start Date"
            type="date"
            value={subForm.start_date}
            onChange={(e) => setSubForm((p) => ({ ...p, start_date: e.target.value }))}
            required
          />
          <div>
            <label htmlFor="sub-notes" className="block text-sm font-medium text-gray-700 mb-1">
              Notes
            </label>
            <textarea
              id="sub-notes"
              rows={2}
              value={subForm.notes}
              onChange={(e) => setSubForm((p) => ({ ...p, notes: e.target.value }))}
              placeholder="Anything about this deal"
              className="block w-full rounded-lg border border-gray-300 px-3 py-2 text-sm shadow-sm focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500"
            />
          </div>
          <div className="flex justify-end gap-3 pt-2">
            <Button variant="secondary" type="button" onClick={closeSubModal}>
              <X className="w-3 h-3 mr-1" /> Cancel
            </Button>
            <Button type="submit" loading={saveSub.isPending}>
              Save Subscription
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  )
}

export default function SubscriptionsPage() {
  return (
    <PermissionGate superOnly>
      <SubscriptionsPageInner />
    </PermissionGate>
  )
}
