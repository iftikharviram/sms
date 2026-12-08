"use client"

import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import Link from "next/link"
import { useParams } from "next/navigation"
import { familiesApi } from "@/lib/api"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import Select from "@/components/ui/select"
import { Modal } from "@/components/ui/modal"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { ArrowLeft, Users, Wallet as WalletIcon, Pencil, Trash2, Phone, MapPin, HandCoins } from "lucide-react"
import { apiErrorMessage } from "@/lib/utils"
import { toast } from "sonner"
import type { Family, FamilyAccount, FamilyWallet } from "@/lib/types"

export default function FamilyDetailPage() {
  const { id } = useParams<{ id: string }>()
  const familyId = Number(id)
  const queryClient = useQueryClient()

  const { data: family, isLoading } = useQuery({
    queryKey: ["family", id],
    queryFn: () => familiesApi.get(familyId).then(r => r.data as Family),
  })
  const { data: account } = useQuery({
    queryKey: ["family-account", id],
    queryFn: () => familiesApi.account(familyId).then(r => r.data as FamilyAccount),
  })
  const { data: wallet } = useQuery({
    queryKey: ["family-wallet", id],
    queryFn: () => familiesApi.wallet(familyId).then(r => r.data as FamilyWallet),
  })

  const [showEdit, setShowEdit] = useState(false)
  const [editForm, setEditForm] = useState({ family_name: "", primary_contact: "", address: "" })

  const [payment, setPayment] = useState({ amount: "", method: "cash" })
  const [applyAmount, setApplyAmount] = useState("")

  const updateMutation = useMutation({
    mutationFn: (data: unknown) => familiesApi.update(familyId, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["family", id] })
      setShowEdit(false)
      toast.success("Family updated")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to update family")),
  })

  const payMutation = useMutation({
    mutationFn: (data: unknown) => familiesApi.pay(familyId, data),
    onSuccess: (res) => {
      queryClient.invalidateQueries({ queryKey: ["family-account", id] })
      queryClient.invalidateQueries({ queryKey: ["family-wallet", id] })
      setPayment({ amount: "", method: "cash" })
      const r = res.data
      const lines = [`Paid: Rs. ${r.amount_allocated}`]
      if (r.wallet_credit > 0) lines.push(`Wallet credit (excess): Rs. ${r.wallet_credit}`)
      toast.success(lines.join(" / "))
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Payment failed")),
  })

  const walletApplyMutation = useMutation({
    mutationFn: (data: unknown) => familiesApi.applyWallet(familyId, data),
    onSuccess: (res) => {
      queryClient.invalidateQueries({ queryKey: ["family-account", id] })
      queryClient.invalidateQueries({ queryKey: ["family-wallet", id] })
      setApplyAmount("")
      toast.success(`Wallet applied: Rs. ${res.data.amount_allocated}`)
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Wallet apply failed")),
  })

  const deleteMutation = useMutation({
    mutationFn: () => familiesApi.delete(familyId),
    onSuccess: () => toast.success("Family deleted"),
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to delete family")),
  })

  if (isLoading) return <Spinner />
  if (!family) return <p className="text-gray-500">Family not found</p>

  const submitPayment = (e: React.FormEvent) => {
    e.preventDefault()
    const amount = Number(payment.amount)
    if (!amount || amount <= 0) return
    payMutation.mutate({ amount, payment_method: payment.method })
  }

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <Link href="/families" className="inline-flex items-center gap-1 text-sm text-gray-500 hover:text-gray-700 mb-1">
            <ArrowLeft className="w-4 h-4" /> Back to Families
          </Link>
          <div className="flex items-center gap-3">
            <h1 className="text-2xl font-bold">{family.family_name}</h1>
            <Badge variant="info" className="font-mono">{family.family_code}</Badge>
          </div>
          <div className="flex items-center gap-4 mt-1 text-sm text-gray-500">
            {family.primary_contact && <span className="flex items-center gap-1"><Phone className="w-3.5 h-3.5" /> {family.primary_contact}</span>}
            {family.address && <span className="flex items-center gap-1"><MapPin className="w-3.5 h-3.5" /> {family.address}</span>}
          </div>
        </div>
        <div className="flex gap-2">
          <Button variant="secondary" onClick={() => { setEditForm({ family_name: family.family_name, primary_contact: family.primary_contact || "", address: family.address || "" }); setShowEdit(true) }}>
            <Pencil className="w-4 h-4 mr-2" /> Edit
          </Button>
          <Button variant="danger" onClick={() => { if (confirm("Delete this family?")) deleteMutation.mutate() }}>
            <Trash2 className="w-4 h-4" />
          </Button>
        </div>
      </div>

      <div className="grid lg:grid-cols-3 gap-4">
        <Card className="lg:col-span-2">
          <CardHeader>
            <h2 className="font-semibold flex items-center gap-2"><Users className="w-4 h-4 text-blue-600" /> Children & Family Account</h2>
            <p className="text-sm text-gray-500">Sibling order is by admission (enrollment) date. Concessions apply to 2nd, 3rd ... children per the active policies.</p>
          </CardHeader>
          <CardContent className="p-0 overflow-x-auto">
            <table className="w-full">
              <thead className="bg-gray-50 border-b">
                <tr>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">#</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Student</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Class</th>
                  <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Invoiced</th>
                  <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Paid</th>
                  <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Outstanding</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {account?.children.map(c => (
                  <tr key={c.student_id} className="hover:bg-gray-50">
                    <td className="px-6 py-4">
                      {c.sibling_position > 0 ? (
                        <Badge variant={c.sibling_position >= 3 ? "info" : "warning"}>
                          Child #{c.sibling_position}
                        </Badge>
                      ) : <span className="text-gray-300">-</span>}
                    </td>
                    <td className="px-6 py-4">
                      <Link href={`/students/${c.student_id}`} className="text-sm font-medium text-blue-600 hover:underline">
                        {c.student_name}
                      </Link>
                      <span className="block text-xs text-gray-400 font-mono">{c.student_no}</span>
                    </td>
                    <td className="px-6 py-4 text-sm">{c.class_name || "-"}{c.section_name ? ` / ${c.section_name}` : ""}</td>
                    <td className="px-6 py-4 text-right text-sm">Rs. {c.total_invoiced.toLocaleString()}</td>
                    <td className="px-6 py-4 text-right text-sm text-emerald-600">Rs. {c.total_paid.toLocaleString()}</td>
                    <td className="px-6 py-4 text-right text-sm font-semibold">
                      {c.outstanding > 0 ? <span className="text-red-600">Rs. {c.outstanding.toLocaleString()}</span> : <span className="text-gray-400">Rs. 0</span>}
                    </td>
                  </tr>
                ))}
                {account?.children.length === 0 && (
                  <tr><td colSpan={6} className="px-6 py-12 text-center text-gray-400">
                    No children linked yet. Assign this family from the student form.
                  </td></tr>
                )}
              </tbody>
              <tfoot className="bg-gray-50 border-t">
                <tr>
                  <td colSpan={3} className="px-6 py-4 text-sm font-semibold">Family Total ({account?.children_count || 0} children)</td>
                  <td className="px-6 py-4 text-right text-sm font-semibold">Rs. {(account?.total_invoiced || 0).toLocaleString()}</td>
                  <td className="px-6 py-4 text-right text-sm font-semibold text-emerald-600">Rs. {(account?.total_paid || 0).toLocaleString()}</td>
                  <td className="px-6 py-4 text-right font-semibold">
                    <span className={account && account.total_outstanding > 0 ? "text-red-600" : "text-gray-400"}>
                      Rs. {(account?.total_outstanding || 0).toLocaleString()}
                    </span>
                  </td>
                </tr>
              </tfoot>
            </table>
          </CardContent>
        </Card>

        <div className="space-y-4">
          <Card>
            <CardHeader>
              <h2 className="font-semibold flex items-center gap-2"><HandCoins className="w-4 h-4 text-emerald-600" /> Family Payment</h2>
              <p className="text-sm text-gray-500">One payment is auto-allocated across all children (oldest invoices first). Excess becomes family credit.</p>
            </CardHeader>
            <CardContent>
              <form onSubmit={submitPayment} className="space-y-4">
                <Input label="Amount (Rs.)" type="number" min="0" step="0.01" value={payment.amount} onChange={e => setPayment(p => ({ ...p, amount: e.target.value }))} placeholder="e.g. 10000" required />
                <Select
                  label="Method"
                  options={[{ value: "cash", label: "Cash" }, { value: "bank", label: "Bank Transfer" }, { value: "card", label: "Card" }, { value: "cheque", label: "Cheque" }, { value: "jazzcash", label: "JazzCash" }, { value: "easypaisa", label: "Easypaisa" }]}
                  value={payment.method}
                  onChange={e => setPayment(p => ({ ...p, method: e.target.value }))}
                />
                <Button type="submit" className="w-full" loading={payMutation.isPending}>Allocate Payment</Button>
              </form>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <h2 className="font-semibold flex items-center gap-2"><WalletIcon className="w-4 h-4 text-violet-600" /> Family Credit / Advance</h2>
              <p className="text-sm text-gray-500">Balance: <span className="font-semibold text-violet-700">Rs. {(wallet?.balance || 0).toLocaleString()}</span></p>
            </CardHeader>
            <CardContent>
              <div className="space-y-3">
                <div className="flex gap-2">
                  <Input type="number" min="0" step="0.01" value={applyAmount} onChange={e => setApplyAmount(e.target.value)} placeholder="Amount to apply" className="text-sm" />
                  <Button
                    type="button"
                    variant="secondary"
                    disabled={!(Number(wallet?.balance || 0) > 0)}
                    onClick={() => walletApplyMutation.mutate({ amount: Number(applyAmount) || undefined })}
                    loading={walletApplyMutation.isPending}
                  >
                    Apply
                  </Button>
                </div>
                <div className="max-h-40 overflow-y-auto space-y-1.5">
                  {wallet?.transactions.length === 0 && <p className="text-xs text-gray-400">No wallet transactions yet.</p>}
                  {wallet?.transactions.map(t => (
                    <div key={t.id} className="flex items-center justify-between text-xs border-b border-gray-100 pb-1.5">
                      <div>
                        <Badge variant={t.transaction_type === "credit" ? "success" : "neutral"} className="!rounded" >
                          {t.transaction_type === "credit" ? "Credit" : "Debit"}
                        </Badge>
                        <span className="ml-2 text-gray-500">{t.notes || (t.method || "")}</span>
                      </div>
                      <span className={t.transaction_type === "credit" ? "text-emerald-600 font-medium" : "text-red-600 font-medium"}>
                        {t.transaction_type === "credit" ? "+" : "-"}Rs. {t.amount.toLocaleString()}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            </CardContent>
          </Card>
        </div>
      </div>

      <Card>
        <CardHeader>
          <h2 className="font-semibold flex items-center gap-2"><Users className="w-4 h-4 text-indigo-600" /> Guardians ({family.guardians.length})</h2>
        </CardHeader>
        <CardContent className="p-0">
          {family.guardians.length === 0 ? (
            <p className="px-6 py-8 text-center text-sm text-gray-400">
              No guardians linked. Create parents with a family from the Parents API / seed data.
            </p>
          ) : (
            <table className="w-full">
              <thead className="bg-gray-50 border-b">
                <tr>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Name</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Relationship</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Phone</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">CNIC</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Primary</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {family.guardians.map(g => (
                  <tr key={g.id} className="hover:bg-gray-50">
                    <td className="px-6 py-4 text-sm font-medium">{g.first_name} {g.last_name}</td>
                    <td className="px-6 py-4"><Badge variant="neutral" className="capitalize">{g.guardian_relationship || "-"}</Badge></td>
                    <td className="px-6 py-4 text-sm">{g.phone || "-"}</td>
                    <td className="px-6 py-4 text-sm font-mono">{g.cnic || "-"}</td>
                    <td className="px-6 py-4">{g.is_primary ? <Badge variant="success">Primary</Badge> : <span className="text-gray-300">-</span>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </CardContent>
      </Card>

      <Modal open={showEdit} onClose={() => setShowEdit(false)} title="Edit Family">
        <form onSubmit={(e) => { e.preventDefault(); updateMutation.mutate(editForm) }} className="space-y-4">
          <Input label="Family Name" value={editForm.family_name} onChange={e => setEditForm(p => ({ ...p, family_name: e.target.value }))} required />
          <Input label="Primary Contact" value={editForm.primary_contact} onChange={e => setEditForm(p => ({ ...p, primary_contact: e.target.value }))} />
          <Input label="Address" value={editForm.address} onChange={e => setEditForm(p => ({ ...p, address: e.target.value }))} />
          <div className="flex justify-end gap-3 pt-4 border-t">
            <Button variant="secondary" type="button" onClick={() => setShowEdit(false)}>Cancel</Button>
            <Button type="submit" loading={updateMutation.isPending}>Save</Button>
          </div>
        </form>
      </Modal>
    </div>
  )
}