"use client"

import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { feesApi, classesApi, academicYearsApi, studentsApi } from "@/lib/api"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import Select from "@/components/ui/select"
import { Modal } from "@/components/ui/modal"
import { Spinner } from "@/components/ui/spinner"
import { Badge } from "@/components/ui/badge"
import { formatCurrency, formatDate, apiErrorMessage } from "@/lib/utils"
import type { AcademicYear, BoardFeeSchedule, FeeConcession, FeeGroup, FeeHead, FeeStructure, SchoolClass, Student } from "@/lib/types"
import type { LucideIcon } from "lucide-react"
import { Plus, Pencil, Trash2, Layers, Tags, Landmark, Percent } from "lucide-react"
import { toast } from "sonner"
import { PermissionGate } from "@/components/permission-gate"
import { SearchableSelect } from "@/components/ui/searchable-select"
import { usePermission } from "@/lib/auth"

type Tab = "heads" | "groups" | "board" | "concessions"

function FeeSetupPageInner() {
  const queryClient = useQueryClient()
  const [tab, setTab] = useState<Tab>("heads")

  const [showHeadModal, setShowHeadModal] = useState(false)
  const [editHeadId, setEditHeadId] = useState<number | null>(null)
  const [headForm, setHeadForm] = useState({ name: "", description: "", is_recurring: false, is_optional: false })

  const [selectedGroupId, setSelectedGroupId] = useState<number | null>(null)
  const [showGroupModal, setShowGroupModal] = useState(false)
  const [editGroupId, setEditGroupId] = useState<number | null>(null)
  const [groupForm, setGroupForm] = useState({ name: "", academic_year_id: "", class_ids: [] as string[] })
  const [showStructureModal, setShowStructureModal] = useState(false)
  const [structureForm, setStructureForm] = useState({ fee_head_id: "", amount: "", frequency: "monthly", is_optional: false })

  const [showBoardModal, setShowBoardModal] = useState(false)
  const [editBoardId, setEditBoardId] = useState<number | null>(null)
  const [boardForm, setBoardForm] = useState({ class_id: "", amount: "", effective_date: "", is_active: true })

  const [showConcModal, setShowConcModal] = useState(false)
  const [editConcId, setEditConcId] = useState<number | null>(null)
  const [concForm, setConcForm] = useState({ student_id: "", fee_head_id: "", concession_type: "percent", value: "" })

  const { data: heads, isLoading } = useQuery({ queryKey: ["fee-heads"], queryFn: () => feesApi.heads.list().then(r => r.data as FeeHead[]) })
  const { data: groups } = useQuery({ queryKey: ["fee-groups"], queryFn: () => feesApi.groups.list().then(r => r.data as FeeGroup[]) })
  const { data: structures } = useQuery({ queryKey: ["fee-structures"], queryFn: () => feesApi.structures.list().then(r => r.data as FeeStructure[]) })
  const { data: boardFees } = useQuery({ queryKey: ["board-fees"], queryFn: () => feesApi.boardFees.list().then(r => r.data as BoardFeeSchedule[]) })
  const { data: concessions } = useQuery({ queryKey: ["fee-concessions"], queryFn: () => feesApi.concessions.list().then(r => r.data as FeeConcession[]) })
  const { data: classList } = useQuery({ queryKey: ["classes-all"], queryFn: () => classesApi.list({ limit: 200 }).then(r => r.data as SchoolClass[]) })
  const { data: years } = useQuery({ queryKey: ["academic-years"], queryFn: () => academicYearsApi.list().then(r => r.data as AcademicYear[]) })
  const { data: students } = useQuery({ queryKey: ["students-all"], queryFn: () => studentsApi.list({ limit: 500 }).then(r => r.data as Student[]) })

  const invalidate = () => {
    ["fee-heads", "fee-groups", "fee-structures", "board-fees", "fee-concessions"].forEach(k => queryClient.invalidateQueries({ queryKey: [k] }))
  }
  const err = (e: unknown) => toast.error(apiErrorMessage(e, "Failed"))

  // Fee structure changes belong to the School Admin: roles holding only the
  // view permissions (the Accountant, by default) browse this page read-only.
  const { can } = usePermission()
  const canWrite = {
    heads: can("create_feehead"),
    editHeads: can("update_feehead"),
    delHeads: can("delete_feehead"),
    groups: can("create_feegroup"),
    editGroups: can("update_feegroup"),
    delGroups: can("delete_feegroup"),
    structures: can("create_feestructure"),
    delStructures: can("delete_feestructure"),
    board: can("create_boardfee"),
    generate: can("generate_feeinvoice"),
    editBoard: can("update_boardfee"),
    delBoard: can("delete_boardfee"),
    concessions: can("create_feeconcession"),
    editConc: can("update_feeconcession"),
    delConc: can("delete_feeconcession"),
  }
  const readOnly = !canWrite[tab]

  const createHead = useMutation({ mutationFn: (d: unknown) => feesApi.heads.create(d), onSuccess: () => { invalidate(); setShowHeadModal(false); setHeadForm({ name: "", description: "", is_recurring: false, is_optional: false }); toast.success("Fee head created") }, onError: err })
  const updateHead = useMutation({ mutationFn: ({ id, d }: { id: number; d: unknown }) => feesApi.heads.update(id, d), onSuccess: () => { invalidate(); setShowHeadModal(false); setEditHeadId(null); toast.success("Fee head updated") }, onError: err })
  const deleteHead = useMutation({ mutationFn: (id: number) => feesApi.heads.delete(id), onSuccess: () => { invalidate(); toast.success("Fee head deleted") }, onError: err })

  const createGroup = useMutation({ mutationFn: (d: unknown) => feesApi.groups.create(d), onSuccess: () => { invalidate(); setShowGroupModal(false); toast.success("Fee group created") }, onError: err })
  const updateGroup = useMutation({ mutationFn: ({ id, d }: { id: number; d: unknown }) => feesApi.groups.update(id, d), onSuccess: () => { invalidate(); setShowGroupModal(false); setEditGroupId(null); toast.success("Fee group updated") }, onError: err })
  const deleteGroup = useMutation({ mutationFn: (id: number) => feesApi.groups.delete(id), onSuccess: (_, id: number) => { invalidate(); if (selectedGroupId === id) setSelectedGroupId(null); toast.success("Fee group deleted") }, onError: err })

  const createStructure = useMutation({ mutationFn: (d: unknown) => feesApi.structures.create(d), onSuccess: () => { invalidate(); setShowStructureModal(false); setStructureForm({ fee_head_id: "", amount: "", frequency: "monthly", is_optional: false }); toast.success("Structure added") }, onError: err })
  const deleteStructure = useMutation({ mutationFn: (id: number) => feesApi.structures.delete(id), onSuccess: () => { invalidate(); toast.success("Structure removed") }, onError: err })

  const createBoard = useMutation({ mutationFn: (d: unknown) => feesApi.boardFees.create(d), onSuccess: () => { invalidate(); setShowBoardModal(false); setBoardForm({ class_id: "", amount: "", effective_date: "", is_active: true }); toast.success("Board fee schedule created") }, onError: err })
  const updateBoard = useMutation({ mutationFn: ({ id, d }: { id: number; d: unknown }) => feesApi.boardFees.update(id, d), onSuccess: () => { invalidate(); setShowBoardModal(false); setEditBoardId(null); toast.success("Board fee schedule updated") }, onError: err })
  const deleteBoard = useMutation({ mutationFn: (id: number) => feesApi.boardFees.delete(id), onSuccess: () => { invalidate(); toast.success("Board fee schedule deleted") }, onError: err })
  const generateBoard = useMutation({ mutationFn: (id: number) => feesApi.boardFees.generate(id), onSuccess: (res) => { invalidate(); toast.success(`${res.data.created} board fee invoice(s) generated`) }, onError: err })

  const createConc = useMutation({ mutationFn: (d: unknown) => feesApi.concessions.create(d), onSuccess: () => { invalidate(); setShowConcModal(false); setConcForm({ student_id: "", fee_head_id: "", concession_type: "percent", value: "" }); toast.success("Concession added") }, onError: err })
  const updateConc = useMutation({ mutationFn: ({ id, d }: { id: number; d: unknown }) => feesApi.concessions.update(id, d), onSuccess: () => { invalidate(); setShowConcModal(false); setEditConcId(null); toast.success("Concession updated") }, onError: err })
  const deleteConc = useMutation({ mutationFn: (id: number) => feesApi.concessions.delete(id), onSuccess: () => { invalidate(); toast.success("Concession deleted") }, onError: err })

  if (isLoading) return <Spinner />

  const selectedGroup = groups?.find(g => g.id === selectedGroupId) || null
  const groupStructures = selectedGroup
    ? structures?.filter(s => s.fee_group_id === selectedGroup.id) || []
    : []

  const tabs: { key: Tab; label: string; icon: LucideIcon }[] = [
    { key: "heads", label: "Fee Heads", icon: Tags },
    { key: "groups", label: "Fee Groups", icon: Layers },
    { key: "board", label: "Board Fees", icon: Landmark },
    { key: "concessions", label: "Concessions", icon: Percent },
  ]

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <h1 className="text-2xl font-bold">Fee Setup</h1>
        {readOnly && (
          <span className="rounded-lg bg-gray-100 px-3 py-1.5 text-xs font-medium text-gray-600">
            Read-only: changing fee structure needs the school admin
          </span>
        )}
        {tab === "heads" && canWrite.heads && <Button onClick={() => { setEditHeadId(null); setHeadForm({ name: "", description: "", is_recurring: false, is_optional: false }); setShowHeadModal(true) }}><Plus className="w-4 h-4 mr-2" /> Add Head</Button>}
        {tab === "groups" && canWrite.groups && <Button onClick={() => { setEditGroupId(null); setGroupForm({ name: "", academic_year_id: "", class_ids: [] }); setShowGroupModal(true) }}><Plus className="w-4 h-4 mr-2" /> Add Group</Button>}
        {tab === "board" && canWrite.board && <Button onClick={() => { setEditBoardId(null); setBoardForm({ class_id: "", amount: "", effective_date: "", is_active: true }); setShowBoardModal(true) }}><Plus className="w-4 h-4 mr-2" /> Add Board Fee</Button>}
        {tab === "concessions" && canWrite.concessions && <Button onClick={() => { setEditConcId(null); setConcForm({ student_id: "", fee_head_id: "", concession_type: "percent", value: "" }); setShowConcModal(true) }}><Plus className="w-4 h-4 mr-2" /> Add Concession</Button>}
      </div>

      <div className="flex gap-2 border-b pb-3 flex-wrap">
        {tabs.map((t) => (
          <button key={t.key} onClick={() => setTab(t.key)}
            className={`flex items-center gap-2 px-4 py-2 rounded-lg text-sm font-medium cursor-pointer ${tab === t.key ? "bg-blue-600 text-white" : "bg-white border border-gray-200 text-gray-600 hover:bg-gray-50"}`}>
            <t.icon className="w-4 h-4" /> {t.label}
          </button>
        ))}
      </div>

      {tab === "heads" && (
        <Card>
          <CardContent className="p-0 overflow-x-auto">
            <table className="w-full">
              <thead className="bg-gray-50 border-b">
                <tr>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Name</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Description</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Nature</th>
                  <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y">
{heads?.map(h => (
                  <tr key={h.id} className="hover:bg-gray-50">
                    <td className="px-6 py-4 text-sm font-medium">{h.name}</td>
                    <td className="px-6 py-4 text-sm text-gray-500">{h.description || "-"}</td>
                    <td className="px-6 py-4 text-sm">
                      <div className="flex gap-2">
                        {h.is_recurring && <Badge variant="info">Recurring</Badge>}
                        {h.is_optional && <Badge variant="warning">Optional</Badge>}
                      </div>
                    </td>
                    <td className="px-6 py-4 text-right">
                      <div className="flex justify-end gap-2">
                        {canWrite.editHeads && <Button variant="ghost" size="sm" onClick={() => { setEditHeadId(h.id); setHeadForm({ name: h.name, description: h.description || "", is_recurring: h.is_recurring, is_optional: h.is_optional }); setShowHeadModal(true) }}><Pencil className="w-4 h-4" /></Button>}
                        {canWrite.delHeads && <Button variant="ghost" size="sm" onClick={() => { if (confirm("Delete?")) deleteHead.mutate(h.id) }}><Trash2 className="w-4 h-4 text-red-500" /></Button>}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </CardContent>
        </Card>
      )}

      {tab === "groups" && (
        <div className="grid lg:grid-cols-3 gap-4">
          <Card className="lg:col-span-1">
            <CardContent className="p-0 overflow-x-auto">
              <table className="w-full">
                <thead className="bg-gray-50 border-b">
                  <tr>
                    <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Group</th>
                    <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {groups?.map(g => (
                    <tr key={g.id} onClick={() => setSelectedGroupId(g.id)} className={`hover:bg-gray-50 cursor-pointer ${selectedGroupId === g.id ? "bg-blue-50" : ""}`}>
                      <td className="px-6 py-4 text-sm font-medium">{g.name}
                        <p className="text-xs text-gray-500">{(g.classes || []).map(c => c.name).join(", ") || "No classes"}</p>
                      </td>
                      <td className="px-6 py-4 text-right">
                        <div className="flex justify-end gap-1">
                          {canWrite.editGroups && <Button variant="ghost" size="sm" onClick={(e) => { e.stopPropagation(); setEditGroupId(g.id); setGroupForm({ name: g.name, academic_year_id: String(g.academic_year_id), class_ids: (g.classes || []).map(c => String(c.id)) }); setShowGroupModal(true) }}><Pencil className="w-4 h-4" /></Button>}
                          {canWrite.delGroups && <Button variant="ghost" size="sm" onClick={(e) => { e.stopPropagation(); if (confirm("Delete?")) deleteGroup.mutate(g.id) }}><Trash2 className="w-4 h-4 text-red-500" /></Button>}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </CardContent>
          </Card>

          <Card className="lg:col-span-2">
            <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-3">
              <h3 className="font-semibold">{selectedGroup ? `${selectedGroup.name} — Fee Structure` : "Select a fee group"}</h3>
              {selectedGroup && canWrite.structures && (
                <Button size="sm" variant="outline" onClick={() => { setStructureForm({ fee_head_id: "", amount: "", frequency: "monthly", is_optional: false }); setShowStructureModal(true) }}><Plus className="w-4 h-4 mr-1" /> Add Head</Button>
              )}
            </CardHeader>
            <CardContent className="p-0">
              {!selectedGroup && <p className="text-sm text-gray-400 px-6 py-8 text-center">Choose a group to view its amounts</p>}
              {selectedGroup && (
                <div className="overflow-x-auto">
                <table className="w-full">
                  <thead className="bg-gray-50 border-b">
                    <tr>
                      <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Fee Head</th>
                      <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Amount</th>
                      <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Frequency</th>
                      {canWrite.delStructures && <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Actions</th>}
                    </tr>
                  </thead>
                  <tbody className="divide-y">
                    {groupStructures.map(s => (
                      <tr key={s.id} className="hover:bg-gray-50">
                        <td className="px-6 py-4 text-sm font-medium">{s.fee_head_name}</td>
                        <td className="px-6 py-4 text-sm text-right">{formatCurrency(s.amount)}</td>
                        <td className="px-6 py-4 text-sm"><Badge variant={s.frequency === "monthly" ? "info" : "neutral"}>{s.frequency}</Badge></td>
                        <td className="px-6 py-4 text-right">{canWrite.delStructures && <Button variant="ghost" size="sm" onClick={() => { if (confirm("Remove?")) deleteStructure.mutate(s.id) }}><Trash2 className="w-4 h-4 text-red-500" /></Button>}</td>
                      </tr>
                    ))}
                    {groupStructures.length === 0 && <tr><td colSpan={4} className="px-6 py-6 text-sm text-gray-400 text-center">No structure defined</td></tr>}
                  </tbody>
                </table>
                </div>
              )}
            </CardContent>
          </Card>
        </div>
      )}

      {tab === "board" && (
        <Card>
          <CardContent className="p-0 overflow-x-auto">
            <table className="w-full">
              <thead className="bg-gray-50 border-b">
                <tr>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Class</th>
                  <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Amount</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Effective</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Status</th>
                  <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {boardFees?.map(b => (
                  <tr key={b.id} className="hover:bg-gray-50">
                    <td className="px-6 py-4 text-sm font-medium">{b.class_name || b.class_id}</td>
                    <td className="px-6 py-4 text-sm text-right">{formatCurrency(b.amount)}</td>
                    <td className="px-6 py-4 text-sm">{formatDate(b.effective_date)}</td>
                    <td className="px-6 py-4 text-sm">{b.is_active ? <Badge variant="success">Active</Badge> : <Badge variant="neutral">Inactive</Badge>}</td>
                    <td className="px-6 py-4 text-right">
                      <div className="flex justify-end gap-2">
                        {canWrite.generate && <Button variant="outline" size="sm" onClick={() => generateBoard.mutate(b.id)} loading={generateBoard.isPending}>Generate</Button>}
                        {canWrite.editBoard && <Button variant="ghost" size="sm" onClick={() => { setEditBoardId(b.id); setBoardForm({ class_id: String(b.class_id), amount: String(b.amount), effective_date: b.effective_date, is_active: b.is_active }); setShowBoardModal(true) }}><Pencil className="w-4 h-4" /></Button>}
                        {canWrite.delBoard && <Button variant="ghost" size="sm" onClick={() => { if (confirm("Delete?")) deleteBoard.mutate(b.id) }}><Trash2 className="w-4 h-4 text-red-500" /></Button>}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </CardContent>
        </Card>
      )}

      {tab === "concessions" && (
        <Card>
          <CardContent className="p-0 overflow-x-auto">
            <table className="w-full">
              <thead className="bg-gray-50 border-b">
                <tr>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Student</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Fee Head</th>
                  <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Value</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Status</th>
                  <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {concessions?.map(c => (
                  <tr key={c.id} className="hover:bg-gray-50">
                    <td className="px-6 py-4 text-sm font-medium">{c.student_id}</td>
                    <td className="px-6 py-4 text-sm">{c.fee_head_name || "All heads"}</td>
                    <td className="px-6 py-4 text-sm text-right">{c.concession_type === "percent" ? `${c.value}%` : formatCurrency(c.value)}</td>
                    <td className="px-6 py-4 text-sm">{c.is_active ? <Badge variant="success">Active</Badge> : <Badge variant="neutral">Inactive</Badge>}</td>
                    <td className="px-6 py-4 text-right">
                      <div className="flex justify-end gap-2">
                        {canWrite.editConc && <Button variant="ghost" size="sm" onClick={() => { setEditConcId(c.id); setConcForm({ student_id: String(c.student_id), fee_head_id: c.fee_head_id ? String(c.fee_head_id) : "", concession_type: c.concession_type, value: String(c.value) }); setShowConcModal(true) }}><Pencil className="w-4 h-4" /></Button>}
                        {canWrite.delConc && <Button variant="ghost" size="sm" onClick={() => { if (confirm("Delete?")) deleteConc.mutate(c.id) }}><Trash2 className="w-4 h-4 text-red-500" /></Button>}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </CardContent>
        </Card>
      )}

      {/* Fee Head modal */}
      <Modal open={showHeadModal} onClose={() => setShowHeadModal(false)} title={editHeadId ? "Edit Fee Head" : "Add Fee Head"}>
        <form onSubmit={e => { e.preventDefault(); const payload = { name: headForm.name, description: headForm.description || null, is_recurring: headForm.is_recurring, is_optional: headForm.is_optional }; if (editHeadId) updateHead.mutate({ id: editHeadId, d: payload }); else createHead.mutate(payload) }} className="space-y-4">
          <Input label="Name" value={headForm.name} onChange={e => setHeadForm(p => ({ ...p, name: e.target.value }))} required />
          <Input label="Description" value={headForm.description} onChange={e => setHeadForm(p => ({ ...p, description: e.target.value }))} />
          <div className="flex gap-6 flex-wrap">
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={headForm.is_recurring} onChange={e => setHeadForm(p => ({ ...p, is_recurring: e.target.checked }))} /> Recurring</label>
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={headForm.is_optional} onChange={e => setHeadForm(p => ({ ...p, is_optional: e.target.checked }))} /> Optional</label>
          </div>
          <div className="flex justify-end gap-3 pt-2">
            <Button variant="secondary" type="button" onClick={() => setShowHeadModal(false)}>Cancel</Button>
            <Button type="submit">{editHeadId ? "Update" : "Create"}</Button>
          </div>
        </form>
      </Modal>

      {/* Fee Group modal */}
      <Modal open={showGroupModal} onClose={() => setShowGroupModal(false)} title={editGroupId ? "Edit Fee Group" : "Add Fee Group"}>
        <form onSubmit={e => { e.preventDefault(); const payload = { name: groupForm.name, academic_year_id: Number(groupForm.academic_year_id), class_ids: groupForm.class_ids.map(Number) }; if (editGroupId) updateGroup.mutate({ id: editGroupId, d: payload }); else createGroup.mutate(payload) }} className="space-y-4">
          <Input label="Group Name" placeholder="e.g. VI-VII, VIII-X, O Level" value={groupForm.name} onChange={e => setGroupForm(p => ({ ...p, name: e.target.value }))} required />
          <Select label="Academic Year" options={years?.map(y => ({ value: y.id, label: y.name })) || []} value={groupForm.academic_year_id} onChange={e => setGroupForm(p => ({ ...p, academic_year_id: e.target.value }))} required />
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">Classes in Group</label>
            <div className="flex flex-wrap gap-2">
{classList?.map(c => (
                <label key={c.id} className={`px-3 py-1.5 rounded-lg border text-sm cursor-pointer ${groupForm.class_ids.includes(String(c.id)) ? "bg-blue-50 border-blue-500 text-blue-700" : "border-gray-300 text-gray-600"}`}>
                  <input type="checkbox" className="sr-only" checked={groupForm.class_ids.includes(String(c.id))}
                    onChange={e => setGroupForm(p => ({ ...p, class_ids: e.target.checked ? [...p.class_ids, String(c.id)] : p.class_ids.filter(x => x !== String(c.id)) }))} />
                  {c.name}
                </label>
              ))}
            </div>
          </div>
          <div className="flex justify-end gap-3 pt-2">
            <Button variant="secondary" type="button" onClick={() => setShowGroupModal(false)}>Cancel</Button>
            <Button type="submit">{editGroupId ? "Update" : "Create"}</Button>
          </div>
        </form>
      </Modal>

      {/* Structure modal */}
      <Modal open={showStructureModal} onClose={() => setShowStructureModal(false)} title={`Add Fee Head to ${selectedGroup?.name || "Group"}`}>
        <form onSubmit={e => { e.preventDefault(); createStructure.mutate({ fee_group_id: selectedGroup?.id, fee_head_id: Number(structureForm.fee_head_id), amount: Number(structureForm.amount), frequency: structureForm.frequency, is_optional: structureForm.is_optional }) }} className="space-y-4">
          <Select label="Fee Head" options={heads?.map(h => ({ value: h.id, label: h.name })) || []} value={structureForm.fee_head_id} onChange={e => setStructureForm(p => ({ ...p, fee_head_id: e.target.value }))} required />
          <Input label="Amount" type="number" value={structureForm.amount} onChange={e => setStructureForm(p => ({ ...p, amount: e.target.value }))} required />
          <Select label="Frequency" options={[{ value: "once", label: "Once" }, { value: "monthly", label: "Monthly" }, { value: "annual", label: "Annual" }, { value: "term", label: "Term" }]} value={structureForm.frequency} onChange={e => setStructureForm(p => ({ ...p, frequency: e.target.value }))} />
          <div className="flex justify-end gap-3 pt-2">
            <Button variant="secondary" type="button" onClick={() => setShowStructureModal(false)}>Cancel</Button>
            <Button type="submit">Add</Button>
          </div>
        </form>
      </Modal>

      {/* Board fee modal */}
      <Modal open={showBoardModal} onClose={() => setShowBoardModal(false)} title={editBoardId ? "Edit Board Fee" : "Add Board Fee"}>
        <form onSubmit={e => { e.preventDefault(); const payload = { class_id: Number(boardForm.class_id), amount: Number(boardForm.amount), effective_date: boardForm.effective_date, is_active: boardForm.is_active }; if (editBoardId) updateBoard.mutate({ id: editBoardId, d: payload }); else createBoard.mutate(payload) }} className="space-y-4">
          <Select label="Class" options={classList?.map(c => ({ value: c.id, label: c.name })) || []} value={boardForm.class_id} onChange={e => setBoardForm(p => ({ ...p, class_id: e.target.value }))} required />
          <Input label="Amount" type="number" value={boardForm.amount} onChange={e => setBoardForm(p => ({ ...p, amount: e.target.value }))} required />
          <Input label="Effective Date" type="date" value={boardForm.effective_date} onChange={e => setBoardForm(p => ({ ...p, effective_date: e.target.value }))} required />
          <div className="flex justify-end gap-3 pt-2">
            <Button variant="secondary" type="button" onClick={() => setShowBoardModal(false)}>Cancel</Button>
            <Button type="submit">{editBoardId ? "Update" : "Create"}</Button>
          </div>
        </form>
      </Modal>

      {/* Concession modal */}
      <Modal open={showConcModal} onClose={() => setShowConcModal(false)} title={editConcId ? "Edit Concession" : "Add Concession"}>
        <form onSubmit={e => { e.preventDefault(); const payload = { student_id: Number(concForm.student_id), fee_head_id: concForm.fee_head_id ? Number(concForm.fee_head_id) : null, concession_type: concForm.concession_type, value: Number(concForm.value) }; if (editConcId) updateConc.mutate({ id: editConcId, d: payload }); else createConc.mutate(payload) }} className="space-y-4">
          <SearchableSelect
            label="Student"
            options={students?.map(s => ({ value: s.id, label: `${s.first_name} ${s.last_name} (${s.student_id})` })) || []}
            placeholder="Search by name or student ID..."
            emptyText={students?.length ? "No student matches that search" : "No students match the filters"}
            value={concForm.student_id}
            onChange={v => setConcForm(p => ({ ...p, student_id: v }))}
            required
          />
          <Select label="Fee Head (blank = all heads)" options={[{ value: "", label: "All heads" }, ...(heads?.map(h => ({ value: h.id, label: h.name })) || [])]} value={concForm.fee_head_id} onChange={e => setConcForm(p => ({ ...p, fee_head_id: e.target.value }))} />
          <Select label="Type" options={[{ value: "percent", label: "Percent (%)" }, { value: "fixed", label: "Fixed (amount)" }]} value={concForm.concession_type} onChange={e => setConcForm(p => ({ ...p, concession_type: e.target.value }))} />
          <Input label={concForm.concession_type === "percent" ? "Percent (e.g. 10)" : "Amount"} type="number" value={concForm.value} onChange={e => setConcForm(p => ({ ...p, value: e.target.value }))} required />
          <div className="flex justify-end gap-3 pt-2">
            <Button variant="secondary" type="button" onClick={() => setShowConcModal(false)}>Cancel</Button>
            <Button type="submit">{editConcId ? "Update" : "Create"}</Button>
          </div>
        </form>
      </Modal>
    </div>
  )
}

export default function FeeSetupPage() {
  return (
    <PermissionGate codename="view_feeassignment">
      <FeeSetupPageInner />
    </PermissionGate>
  )
}
