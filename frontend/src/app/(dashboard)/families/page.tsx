"use client"

import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import Link from "next/link"
import { familiesApi } from "@/lib/api"
import { Card, CardContent } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import { Modal } from "@/components/ui/modal"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { Search, Users, Pencil, Trash2, Plus, Wallet, Percent } from "lucide-react"
import { apiErrorMessage } from "@/lib/utils"
import { toast } from "sonner"
import type { Family } from "@/lib/types"
import { PermissionGate } from "@/components/permission-gate"

function FamiliesPageInner() {
  const queryClient = useQueryClient()
  const [search, setSearch] = useState("")
  const [showModal, setShowModal] = useState(false)
  const [editId, setEditId] = useState<number | null>(null)
  const [form, setForm] = useState({ family_name: "", primary_contact: "", address: "" })

  const { data: families, isLoading } = useQuery({
    queryKey: ["families"],
    queryFn: () => familiesApi.list({ limit: 200 }).then(r => r.data as Family[]),
  })

  const createMutation = useMutation({
    mutationFn: (data: unknown) => familiesApi.create(data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["families"] })
      setShowModal(false)
      resetForm()
      toast.success("Family created")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to create family")),
  })

  const updateMutation = useMutation({
    mutationFn: ({ id, data }: { id: number; data: unknown }) => familiesApi.update(id, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["families"] })
      setShowModal(false)
      resetForm()
      toast.success("Family updated")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to update family")),
  })

  const deleteMutation = useMutation({
    mutationFn: (id: number) => familiesApi.delete(id),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ["families"] }); toast.success("Family deleted") },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to delete family")),
  })

  const resetForm = () => {
    setForm({ family_name: "", primary_contact: "", address: "" })
    setEditId(null)
  }

  const openEdit = (f: Family) => {
    setEditId(f.id)
    setForm({ family_name: f.family_name, primary_contact: f.primary_contact || "", address: f.address || "" })
    setShowModal(true)
  }

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    if (editId) updateMutation.mutate({ id: editId, data: form })
    else createMutation.mutate(form)
  }

  const filtered = families?.filter(f => {
    if (!search) return true
    const q = search.toLowerCase()
    return f.family_name?.toLowerCase().includes(q)
      || f.family_code?.toLowerCase().includes(q)
      || f.primary_contact?.toLowerCase().includes(q)
  })

  if (isLoading) return <Spinner />

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <h1 className="text-2xl font-bold">Families</h1>
        <div className="flex flex-wrap gap-2">
          <Link href="/families/policies">
            <Button variant="secondary">
              <Percent className="w-4 h-4 mr-2" /> Concession Policies
            </Button>
          </Link>
          <Button onClick={() => { resetForm(); setShowModal(true) }}>
            <Plus className="w-4 h-4 mr-2" /> Add Family
          </Button>
        </div>
      </div>

      <div className="flex items-center gap-3">
        <div className="relative flex-1 min-w-[200px] max-w-sm">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
          <input className="pl-10 pr-4 py-2 w-full border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500" placeholder="Search by family name, code, contact..." value={search} onChange={e => setSearch(e.target.value)} />
        </div>
      </div>

      <Card>
        <CardContent className="p-0">
          <div className="overflow-x-auto">
          <table className="w-full min-w-[640px]">
            <thead className="bg-gray-50 border-b">
              <tr>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Family Code</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Name</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Primary Contact</th>
                <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Children</th>
                <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {filtered?.length === 0 ? (
                <tr><td colSpan={5} className="px-6 py-12 text-center text-gray-400">No families found</td></tr>
              ) : (
                filtered?.map(f => (
                  <tr key={f.id} className="hover:bg-gray-50">
                    <td className="px-6 py-4">
                      <Link href={`/families/${f.id}`} className="text-sm font-mono font-medium text-blue-600 hover:underline">{f.family_code}</Link>
                    </td>
                    <td className="px-6 py-4">
                      <Link href={`/families/${f.id}`} className="text-sm font-medium hover:text-blue-600">{f.family_name}</Link>
                    </td>
                    <td className="px-6 py-4 text-sm">{f.primary_contact || "-"}</td>
                    <td className="px-6 py-4">
                      <Badge variant={f.children_count > 0 ? "success" : "neutral"}>
                        <Users className="w-3 h-3 mr-1" /> {f.children_count} child{f.children_count !== 1 ? "ren" : ""}
                      </Badge>
                    </td>
                    <td className="px-6 py-4 text-right">
                      <div className="flex justify-end gap-2">
                        <Link href={`/families/${f.id}`}>
                          <Button variant="ghost" size="sm"><Wallet className="w-4 h-4" /></Button>
                        </Link>
                        <Button variant="ghost" size="sm" onClick={() => openEdit(f)}><Pencil className="w-4 h-4" /></Button>
                        <Button variant="ghost" size="sm" onClick={() => { if (confirm("Delete this family? Children and guardians will be unlinked.")) deleteMutation.mutate(f.id) }}>
                          <Trash2 className="w-4 h-4 text-red-500" />
                        </Button>
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
          </div>
        </CardContent>
      </Card>

      <Modal open={showModal} onClose={() => { setShowModal(false); resetForm() }} title={editId ? "Edit Family" : "Add Family"}>
        <form onSubmit={handleSubmit} className="space-y-4">
          <Input label="Family Name" value={form.family_name} onChange={e => setForm(p => ({ ...p, family_name: e.target.value }))} placeholder="e.g. Ahmed Family" required />
          <Input label="Primary Contact" value={form.primary_contact} onChange={e => setForm(p => ({ ...p, primary_contact: e.target.value }))} placeholder="e.g. 0300-xxxxxxx" />
          <Input label="Address" value={form.address} onChange={e => setForm(p => ({ ...p, address: e.target.value }))} />
          <div className="flex justify-end gap-3 pt-4 border-t">
            <Button variant="secondary" type="button" onClick={() => { setShowModal(false); resetForm() }}>Cancel</Button>
            <Button type="submit" loading={createMutation.isPending || updateMutation.isPending}>{editId ? "Update" : "Create"}</Button>
          </div>
        </form>
      </Modal>
    </div>
  )
}

export default function FamiliesPage() {
  return (
    <PermissionGate codename="view_family">
      <FamiliesPageInner />
    </PermissionGate>
  )
}
