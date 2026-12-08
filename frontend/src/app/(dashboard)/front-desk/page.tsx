"use client"

import { useMemo, useState } from "react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { receptionApi } from "@/lib/api"
import { usePermission } from "@/lib/auth"
import { Card, CardContent } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import Select from "@/components/ui/select"
import { Modal } from "@/components/ui/modal"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { VoiceInput } from "@/components/ui/voice-input"
import { PermissionGate } from "@/components/permission-gate"
import { apiErrorMessage, formatDate, formatTime } from "@/lib/utils"
import { toast } from "sonner"
import type { VisitorLog, ReceptionStudentRow } from "@/lib/types"
import { DoorOpen, LogIn, LogOut, Pencil, Plus, Search } from "lucide-react"

const EMPTY_FORM = {
  visitor_name: "",
  phone: "",
  purpose: "",
  person_to_meet: "",
  student_id: "",
  notes: "",
}

/**
 * The gate register: every person who walks in is logged with why they came
 * and who they want to see, and stamped back out on the way home. The desk
 * can edit its own notes at any time - this page reaches nothing else.
 */
function FrontDeskPageInner() {
  const queryClient = useQueryClient()
  const { can } = usePermission()

  const [search, setSearch] = useState("")
  const [onSiteFilter, setOnSiteFilter] = useState("")
  const [showModal, setShowModal] = useState(false)
  const [editId, setEditId] = useState<number | null>(null)
  const [form, setForm] = useState(EMPTY_FORM)

  const { data: visitors, isLoading } = useQuery({
    queryKey: ["reception-visitors"],
    queryFn: () => receptionApi.visitors.list({ limit: 300 }).then((r) => r.data as VisitorLog[]),
  })

  // The optional student link on the form: a compact pick from the register.
  const { data: students } = useQuery({
    queryKey: ["reception-students-pick"],
    queryFn: () => receptionApi.students(undefined, 100).then((r) => r.data as ReceptionStudentRow[]),
  })

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ["reception-visitors"] })
    queryClient.invalidateQueries({ queryKey: ["reception-dashboard"] })
  }

  const saveMutation = useMutation({
    mutationFn: (payload: unknown) =>
      editId ? receptionApi.visitors.update(editId, payload) : receptionApi.visitors.create(payload),
    onSuccess: () => {
      invalidate()
      setShowModal(false)
      setForm(EMPTY_FORM)
      setEditId(null)
      toast.success(editId ? "Visit updated" : "Visitor checked in")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to save the visit")),
  })

  const checkoutMutation = useMutation({
    mutationFn: ({ id, out }: { id: number; out: boolean }) =>
      receptionApi.visitors.update(id, { checked_out_at: out ? new Date().toISOString() : null }),
    onSuccess: (_res, vars) => {
      invalidate()
      toast.success(vars.out ? "Visitor checked out" : "Visit re-opened")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Could not update the visit")),
  })

  const openCreate = () => {
    setEditId(null)
    setForm(EMPTY_FORM)
    setShowModal(true)
  }

  const openEdit = (row: VisitorLog) => {
    setEditId(row.id)
    setForm({
      visitor_name: row.visitor_name,
      phone: row.phone ?? "",
      purpose: row.purpose,
      person_to_meet: row.person_to_meet ?? "",
      student_id: row.student_id ? String(row.student_id) : "",
      notes: row.notes ?? "",
    })
    setShowModal(true)
  }

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    saveMutation.mutate({
      visitor_name: form.visitor_name,
      phone: form.phone || null,
      purpose: form.purpose,
      person_to_meet: form.person_to_meet || null,
      student_id: form.student_id ? Number(form.student_id) : null,
      notes: form.notes || null,
      ...(editId
        ? {}
        : { checked_in_at: new Date().toISOString() }),
    })
  }

  const filtered = useMemo(() => {
    let rows = visitors ?? []
    if (onSiteFilter === "on") rows = rows.filter((r) => !r.checked_out_at)
    if (onSiteFilter === "out") rows = rows.filter((r) => !!r.checked_out_at)
    const q = search.trim().toLowerCase()
    if (q) {
      rows = rows.filter((row) =>
        [row.visitor_name, row.phone, row.purpose, row.person_to_meet, row.student_name]
          .filter(Boolean)
          .some((value) => value!.toLowerCase().includes(q))
      )
    }
    return rows
  }, [visitors, search, onSiteFilter])

  const onSite = (visitors ?? []).filter((r) => !r.checked_out_at).length

  if (isLoading) return <Spinner />

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">Front Desk - Visitors</h1>
          <p className="text-sm text-gray-500 mt-1">{onSite} on site right now · {filtered.length} shown</p>
        </div>
        {can("create_visitorlog") && (
          <Button onClick={openCreate}>
            <Plus className="w-4 h-4 mr-2" /> Check In Visitor
          </Button>
        )}
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <div className="relative flex-1 min-w-[220px] max-w-sm">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
          <input
            className="pl-10 pr-4 py-2 w-full border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
            placeholder="Search by name, phone, purpose..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            aria-label="Search visitors"
          />
        </div>
        <Select
          aria-label="Filter by presence"
          options={[
            { value: "", label: "Everyone" },
            { value: "on", label: "Still on site" },
            { value: "out", label: "Already left" },
          ]}
          value={onSiteFilter}
          onChange={(e) => setOnSiteFilter(e.target.value)}
          className="w-44"
        />
      </div>

      <Card>
        <CardContent className="p-0">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[820px]">
              <thead className="bg-gray-50 border-b">
                <tr>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Visitor</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Purpose</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">To See</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">In / Out</th>
                  <th className="text-left px-6 py-3 text-xs font-medium text-gray-500 uppercase">Status</th>
                  <th className="text-right px-6 py-3 text-xs font-medium text-gray-500 uppercase">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {filtered.map((row) => (
                  <tr key={row.id} className="hover:bg-gray-50">
                    <td className="px-6 py-3">
                      <p className="text-sm font-medium">{row.visitor_name}</p>
                      <p className="text-xs text-gray-500">{row.phone || "no phone"}</p>
                    </td>
                    <td className="px-6 py-3 text-sm text-gray-600">
                      <p>{row.purpose}</p>
                      {row.student_name && <p className="text-xs text-gray-400">about {row.student_name}</p>}
                    </td>
                    <td className="px-6 py-3 text-sm text-gray-600">{row.person_to_meet || "-"}</td>
                    <td className="px-6 py-3 text-sm text-gray-600">
                      <p>{formatDate(row.checked_in_at)} {formatTime(row.checked_in_at)}</p>
                      <p className="text-xs text-gray-400">
                        {row.checked_out_at ? `out ${formatTime(row.checked_out_at)}` : "-"}
                      </p>
                    </td>
                    <td className="px-6 py-3">
                      <Badge variant={row.checked_out_at ? "neutral" : "success"}>
                        {row.checked_out_at ? "left" : "on site"}
                      </Badge>
                    </td>
                    <td className="px-6 py-3">
                      <div className="flex items-center justify-end gap-2">
                        {can("update_visitorlog") && !row.checked_out_at && (
                          <Button
                            variant="outline"
                            size="sm"
                            loading={checkoutMutation.isPending && checkoutMutation.variables?.id === row.id}
                            onClick={() => checkoutMutation.mutate({ id: row.id, out: true })}
                          >
                            <LogOut className="w-3.5 h-3.5 mr-1" /> Check out
                          </Button>
                        )}
                        {can("update_visitorlog") && row.checked_out_at && (
                          <Button
                            variant="ghost"
                            size="sm"
                            loading={checkoutMutation.isPending && checkoutMutation.variables?.id === row.id}
                            onClick={() => checkoutMutation.mutate({ id: row.id, out: false })}
                          >
                            <LogIn className="w-3.5 h-3.5 mr-1" /> Re-open
                          </Button>
                        )}
                        {can("update_visitorlog") && (
                          <Button variant="ghost" size="sm" onClick={() => openEdit(row)}>
                            <Pencil className="w-3.5 h-3.5 mr-1" /> Edit
                          </Button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
                {!filtered.length && (
                  <tr>
                    <td colSpan={6} className="px-6 py-12 text-center text-sm text-gray-400">
                      <DoorOpen className="w-6 h-6 mx-auto mb-2 text-gray-300" />
                      Nobody matches - check the first visitor in to start today&apos;s register
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardContent className="py-4 text-sm text-gray-500">
          A visit stays <span className="font-medium">on site</span> until someone stamps the check-out - the
          dashboard counts whoever is inside right now from that column.
        </CardContent>
      </Card>

      <Modal
        open={showModal}
        onClose={() => setShowModal(false)}
        title={editId ? "Edit Visit" : "Check In a Visitor"}
        size="lg"
      >
        <form onSubmit={handleSubmit} className="space-y-4">
          <div className="grid sm:grid-cols-2 gap-4">
            <Input
              label="Visitor name"
              required
              value={form.visitor_name}
              onChange={(e) => setForm({ ...form, visitor_name: e.target.value })}
            />
            <Input
              label="Phone"
              value={form.phone}
              onChange={(e) => setForm({ ...form, phone: e.target.value })}
            />
            <Input
              label="Purpose of visit"
              required
              value={form.purpose}
              onChange={(e) => setForm({ ...form, purpose: e.target.value })}
              placeholder="Fee slip collection, meeting, delivery..."
            />
            <Input
              label="Person to meet"
              value={form.person_to_meet}
              onChange={(e) => setForm({ ...form, person_to_meet: e.target.value })}
              placeholder="Accountant, teacher, principal..."
            />
            <Select
              label="About a student (optional)"
              options={(students ?? []).map((s) => ({
                value: s.id,
                label: `${s.name} - ${s.class_name ?? "?"}`,
              }))}
              placeholder="No linked student"
              value={form.student_id}
              onChange={(e) => setForm({ ...form, student_id: e.target.value })}
            />
          </div>
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">Notes</label>
            <textarea
              className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm shadow-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
              rows={3}
              value={form.notes}
              onChange={(e) => setForm({ ...form, notes: e.target.value })}
              placeholder="Anything worth remembering about the visit..."
            />
            <VoiceInput
              value={form.notes}
              onChange={(v) => setForm({ ...form, notes: v })}
              label="the visit notes"
              className="mt-1.5"
            />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="secondary" onClick={() => setShowModal(false)}>
              Cancel
            </Button>
            <Button type="submit" loading={saveMutation.isPending}>
              {editId ? "Save changes" : "Check in"}
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  )
}

export default function FrontDeskPage() {
  return (
    <PermissionGate codename="view_visitorlog">
      <FrontDeskPageInner />
    </PermissionGate>
  )
}
