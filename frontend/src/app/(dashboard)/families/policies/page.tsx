"use client"

import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import Link from "next/link"
import { concessionPoliciesApi, familyFeeProfilesApi, familiesApi, feesApi, academicYearsApi } from "@/lib/api"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import Select from "@/components/ui/select"
import { Modal } from "@/components/ui/modal"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { ArrowLeft, Pencil, Trash2, Plus, Percent, ToggleLeft, ToggleRight } from "lucide-react"
import { apiErrorMessage } from "@/lib/utils"
import { toast } from "sonner"
import type { AcademicYear, ConcessionPolicy, Family, FamilyFeeProfile, FeeHead } from "@/lib/types"
import { PermissionGate } from "@/components/permission-gate"

function PoliciesPageInner() {
  const queryClient = useQueryClient()

  const { data: policies, isLoading } = useQuery({
    queryKey: ["concession-policies"],
    queryFn: () => concessionPoliciesApi.list().then(r => r.data as ConcessionPolicy[]),
  })
  const { data: profiles } = useQuery({
    queryKey: ["family-fee-profiles"],
    queryFn: () => familyFeeProfilesApi.list().then(r => r.data as FamilyFeeProfile[]),
  })
  const { data: families } = useQuery({
    queryKey: ["families"],
    queryFn: () => familiesApi.list({ limit: 200 }).then(r => r.data as Family[]),
  })
  const { data: feeHeads } = useQuery({
    queryKey: ["fee-heads"],
    queryFn: () => feesApi.heads.list().then(r => r.data as FeeHead[]),
  })
  const { data: academicYears } = useQuery({
    queryKey: ["academic-years"],
    queryFn: () => academicYearsApi.list().then(r => r.data as AcademicYear[]),
  })

  const [showPolicy, setShowPolicy] = useState(false)
  const [editPolicyId, setEditPolicyId] = useState<number | null>(null)
  const [policyForm, setPolicyForm] = useState({
    name: "", concession_type: "percent", value: "10", min_child_position: "2",
    applies_to_fee_head_id: "", academic_year_id: "", is_active: true,
  })

  const [showProfile, setShowProfile] = useState(false)
  const [editProfileId, setEditProfileId] = useState<number | null>(null)
  const [profileForm, setProfileForm] = useState({
    family_id: "", academic_year_id: "", sibling_discount_enabled: true,
  })

  const resetPolicyForm = () => {
    setPolicyForm({ name: "", concession_type: "percent", value: "10", min_child_position: "2", applies_to_fee_head_id: "", academic_year_id: "", is_active: true })
    setEditPolicyId(null)
  }
  const resetProfileForm = () => {
    setProfileForm({ family_id: "", academic_year_id: "", sibling_discount_enabled: true })
    setEditProfileId(null)
  }

  const policyMutation = useMutation({
    mutationFn: ({ id, data }: { id: number | null; data: unknown }) =>
      id ? concessionPoliciesApi.update(id, data) : concessionPoliciesApi.create(data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["concession-policies"] })
      setShowPolicy(false)
      resetPolicyForm()
      toast.success(editPolicyId ? "Policy updated" : "Policy created")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to save policy")),
  })

  const deletePolicyMutation = useMutation({
    mutationFn: (id: number) => concessionPoliciesApi.delete(id),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ["concession-policies"] }); toast.success("Policy deleted") },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to delete policy")),
  })

  const profileMutation = useMutation({
    mutationFn: ({ id, data }: { id: number | null; data: unknown }) =>
      id ? familyFeeProfilesApi.update(id, data) : familyFeeProfilesApi.create(data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["family-fee-profiles"] })
      setShowProfile(false)
      resetProfileForm()
      toast.success(editProfileId ? "Profile updated" : "Profile created")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to save profile")),
  })

  const deleteProfileMutation = useMutation({
    mutationFn: (id: number) => familyFeeProfilesApi.delete(id),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ["family-fee-profiles"] }); toast.success("Profile deleted") },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to delete profile")),
  })

  const toggleProfile = (p: FamilyFeeProfile) => {
    profileMutation.mutate({ id: p.id, data: { sibling_discount_enabled: !p.sibling_discount_enabled } })
  }

  const submitPolicy = (e: React.FormEvent) => {
    e.preventDefault()
    policyMutation.mutate({
      id: editPolicyId,
      data: {
        name: policyForm.name,
        concession_type: policyForm.concession_type,
        value: Number(policyForm.value),
        min_child_position: Number(policyForm.min_child_position),
        applies_to_fee_head_id: policyForm.applies_to_fee_head_id ? Number(policyForm.applies_to_fee_head_id) : null,
        academic_year_id: policyForm.academic_year_id ? Number(policyForm.academic_year_id) : null,
        is_active: policyForm.is_active,
      },
    })
  }

  const submitProfile = (e: React.FormEvent) => {
    e.preventDefault()
    profileMutation.mutate({
      id: editProfileId,
      data: {
        family_id: Number(profileForm.family_id),
        academic_year_id: Number(profileForm.academic_year_id),
        sibling_discount_enabled: profileForm.sibling_discount_enabled,
      },
    })
  }

  if (isLoading) return <Spinner />

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <Link href="/families" className="inline-flex items-center gap-1 text-sm text-gray-500 hover:text-gray-700 mb-1">
            <ArrowLeft className="w-4 h-4" /> Back to Families
          </Link>
          <h1 className="text-2xl font-bold">Sibling Concession Policies</h1>
          <p className="text-sm text-gray-500">
            Discounts apply by sibling position (2nd child, 3rd child...) and never change the original fee — they are kept as a discount on each invoice.
          </p>
        </div>
        <div className="flex gap-2">
          <Button onClick={() => { resetProfileForm(); setShowProfile(true) }}>
            <Plus className="w-4 h-4 mr-2" /> Enable Family
          </Button>
          <Button variant="secondary" onClick={() => { resetPolicyForm(); setShowPolicy(true) }}>
            <Plus className="w-4 h-4 mr-2" /> New Policy
          </Button>
        </div>
      </div>

      <Card>
        <CardHeader>
          <h2 className="font-semibold flex items-center gap-2"><Percent className="w-4 h-4 text-blue-600" /> Concession Policies</h2>
        </CardHeader>
        <CardContent className="p-0 overflow-x-auto">
          <table className="w-full">
            <thead className="bg-gray-50 border-b">
              <tr>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Name</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Applies To</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Child Position</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Concession</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Session</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Status</th>
                <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {policies?.length === 0 ? (
                <tr><td colSpan={7} className="px-6 py-12 text-center text-gray-400">No policies yet. Create one, e.g. &quot;Second Child Discount 10%&quot;.</td></tr>
              ) : (
                policies?.map(p => (
                  <tr key={p.id} className="hover:bg-gray-50">
                    <td className="px-6 py-4 text-sm font-medium">{p.name}</td>
                    <td className="px-6 py-4 text-sm">{p.applies_to_fee_head_id ? (p.fee_head_name || `Head ${p.applies_to_fee_head_id}`) : "All fee heads"}</td>
                    <td className="px-6 py-4 text-sm">
                      {p.min_child_position === 2 ? "2nd child" : p.min_child_position === 3 ? "3rd child" : `${p.min_child_position}th child`}
                    </td>
                    <td className="px-6 py-4">
                      <Badge variant={p.concession_type === "percent" ? "info" : "warning"}>
                        {p.concession_type === "percent" ? `${p.value}%` : `Rs. ${p.value}`}
                      </Badge>
                    </td>
                    <td className="px-6 py-4 text-sm">{p.academic_year_name || "All sessions"}</td>
                    <td className="px-6 py-4"><Badge variant={p.is_active ? "success" : "neutral"}>{p.is_active ? "Active" : "Inactive"}</Badge></td>
                    <td className="px-6 py-4 text-right">
                      <div className="flex justify-end gap-2">
                        <Button variant="ghost" size="sm" onClick={() => {
                          setEditPolicyId(p.id)
                          setPolicyForm({
                            name: p.name, concession_type: p.concession_type, value: String(p.value),
                            min_child_position: String(p.min_child_position),
                            applies_to_fee_head_id: p.applies_to_fee_head_id ? String(p.applies_to_fee_head_id) : "",
                            academic_year_id: p.academic_year_id ? String(p.academic_year_id) : "",
                            is_active: p.is_active,
                          })
                          setShowPolicy(true)
                        }}>
                          <Pencil className="w-4 h-4" />
                        </Button>
                        <Button variant="ghost" size="sm" onClick={() => { if (confirm("Delete this policy?")) deletePolicyMutation.mutate(p.id) }}>
                          <Trash2 className="w-4 h-4 text-red-500" />
                        </Button>
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <h2 className="font-semibold">Family Fee Profiles</h2>
          <p className="text-sm text-gray-500">Opt each family into sibling discounts for a given session. Only then are the policies above applied.</p>
        </CardHeader>
        <CardContent className="p-0 overflow-x-auto">
          <table className="w-full">
            <thead className="bg-gray-50 border-b">
              <tr>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Family</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Session</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Status</th>
                <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {profiles?.length === 0 ? (
                <tr><td colSpan={4} className="px-6 py-12 text-center text-gray-400">No family profiles yet. Enable sibling discounts for a family to get started.</td></tr>
              ) : (
                profiles?.map(p => (
                  <tr key={p.id} className="hover:bg-gray-50">
                    <td className="px-6 py-4 text-sm font-medium">{p.family_name || `Family #${p.family_id}`} <span className="text-gray-400 font-mono text-xs ml-1">{p.family_code}</span></td>
                    <td className="px-6 py-4 text-sm">{p.academic_year_name}</td>
                    <td className="px-6 py-4">
                      <button onClick={() => toggleProfile(p)} className="flex items-center gap-2 text-sm cursor-pointer">
                        {p.sibling_discount_enabled
                          ? <><ToggleRight className="w-5 h-5 text-emerald-600" /><span className="text-emerald-600 font-medium">Enabled</span></>
                          : <><ToggleLeft className="w-5 h-5 text-gray-400" /><span className="text-gray-400 font-medium">Disabled</span></>}
                      </button>
                    </td>
                    <td className="px-6 py-4 text-right">
                      <Button variant="ghost" size="sm" onClick={() => { if (confirm("Delete this profile?")) deleteProfileMutation.mutate(p.id) }}>
                        <Trash2 className="w-4 h-4 text-red-500" />
                      </Button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </CardContent>
      </Card>

      <Modal open={showPolicy} onClose={() => { setShowPolicy(false); resetPolicyForm() }} title={editPolicyId ? "Edit Policy" : "New Concession Policy"}>
        <form onSubmit={submitPolicy} className="space-y-4">
          <Input label="Policy Name" value={policyForm.name} onChange={e => setPolicyForm(p => ({ ...p, name: e.target.value }))} placeholder="e.g. Second Child Discount" required />
          <Select
            label="Child Position"
            options={[{ value: "2", label: "2nd child" }, { value: "3", label: "3rd child" }, { value: "4", label: "4th child" }, { value: "5", label: "5th child" }]}
            value={policyForm.min_child_position}
            onChange={e => setPolicyForm(p => ({ ...p, min_child_position: e.target.value }))}
          />
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <Select
              label="Concession Type"
              options={[{ value: "percent", label: "Percentage" }, { value: "fixed", label: "Fixed Amount" }]}
              value={policyForm.concession_type}
              onChange={e => setPolicyForm(p => ({ ...p, concession_type: e.target.value }))}
            />
            <Input label={policyForm.concession_type === "percent" ? "Value (%)" : "Value (Rs.)"} type="number" min="0" max={policyForm.concession_type === "percent" ? "100" : undefined} step="0.01" value={policyForm.value} onChange={e => setPolicyForm(p => ({ ...p, value: e.target.value }))} required />
          </div>
          <Select
            label="Applies To Fee Head"
            options={[{ value: "", label: "All fee heads" }, ...(feeHeads?.map(h => ({ value: h.id, label: h.name })) || [])]}
            value={policyForm.applies_to_fee_head_id}
            onChange={e => setPolicyForm(p => ({ ...p, applies_to_fee_head_id: e.target.value }))}
          />
          <Select
            label="Session (optional)"
            options={[{ value: "", label: "All sessions" }, ...(academicYears?.map(a => ({ value: a.id, label: a.name })) || [])]}
            value={policyForm.academic_year_id}
            onChange={e => setPolicyForm(p => ({ ...p, academic_year_id: e.target.value }))}
          />
          <label className="flex items-center gap-2 text-sm cursor-pointer">
            <input type="checkbox" checked={policyForm.is_active} onChange={e => setPolicyForm(p => ({ ...p, is_active: e.target.checked }))} className="w-4 h-4" />
            Active
          </label>
          <div className="flex justify-end gap-3 pt-4 border-t">
            <Button variant="secondary" type="button" onClick={() => { setShowPolicy(false); resetPolicyForm() }}>Cancel</Button>
            <Button type="submit" loading={policyMutation.isPending}>{editPolicyId ? "Update" : "Create"}</Button>
          </div>
        </form>
      </Modal>

      <Modal open={showProfile} onClose={() => { setShowProfile(false); resetProfileForm() }} title="Enable Sibling Discount for Family">
        <form onSubmit={submitProfile} className="space-y-4">
          <Select label="Family" options={families?.map(f => ({ value: f.id, label: `${f.family_name} (${f.family_code})` })) || []} placeholder="Select family" value={profileForm.family_id} onChange={e => setProfileForm(p => ({ ...p, family_id: e.target.value }))} required />
          <Select label="Session" options={academicYears?.map(a => ({ value: a.id, label: a.name })) || []} placeholder="Select session" value={profileForm.academic_year_id} onChange={e => setProfileForm(p => ({ ...p, academic_year_id: e.target.value }))} required />
          <label className="flex items-center gap-2 text-sm cursor-pointer">
            <input type="checkbox" checked={profileForm.sibling_discount_enabled} onChange={e => setProfileForm(p => ({ ...p, sibling_discount_enabled: e.target.checked }))} className="w-4 h-4" />
            Sibling discount enabled
          </label>
          <p className="text-xs text-gray-500">
            New invoices for this family&apos;s 2nd+, 3rd+ ... children will automatically include the matching policy concession.
          </p>
          <div className="flex justify-end gap-3 pt-4 border-t">
            <Button variant="secondary" type="button" onClick={() => { setShowProfile(false); resetProfileForm() }}>Cancel</Button>
            <Button type="submit" loading={profileMutation.isPending}>Enable</Button>
          </div>
        </form>
      </Modal>
    </div>
  )
}

export default function PoliciesPage() {
  return (
    <PermissionGate codename="view_familyprofile">
      <PoliciesPageInner />
    </PermissionGate>
  )
}
