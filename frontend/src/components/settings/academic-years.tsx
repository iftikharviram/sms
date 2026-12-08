"use client"

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { academicYearsApi } from "@/lib/api"
import { usePermission } from "@/lib/auth"
import { apiErrorMessage, formatDate, todayIso } from "@/lib/utils"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import { Badge } from "@/components/ui/badge"
import { Modal } from "@/components/ui/modal"
import type { AcademicYear } from "@/lib/types"
import { CalendarDays, Pencil, Plus, ShieldAlert, Trash2, TriangleAlert } from "lucide-react"
import { toast } from "sonner"

const emptyForm = { name: "", start_date: "", end_date: "", is_current: false }

/**
 * Academic years for THIS school only - the API scopes every query by
 * `school_id`, so Green Valley and Bright Future each carry their own
 * start/end dates and neither can see or touch the other's.
 *
 * Sits above Automatic Monthly Billing on purpose: the scheduler refuses to
 * bill a year that has ended, so the fix for a `blocked` billing run lives in
 * the card directly above it.
 */
export function AcademicYears() {
  const { can, user } = usePermission()
  const queryClient = useQueryClient()

  // The platform superadmin has no school, so there is nothing to list.
  const inSchool = !!user?.school_id
  const canView = can("view_academicyear") && inSchool
  const canCreate = can("create_academicyear")
  const canUpdate = can("update_academicyear")
  const canDelete = can("delete_academicyear")

  const [showModal, setShowModal] = useState(false)
  const [editId, setEditId] = useState<number | null>(null)
  const [form, setForm] = useState(emptyForm)

  const yearsQ = useQuery({
    queryKey: ["academic-years"],
    queryFn: () => academicYearsApi.list({ limit: 200 }).then((r) => r.data as AcademicYear[]),
    enabled: canView,
  })

  const years = [...(yearsQ.data ?? [])].sort((a, b) => b.start_date.localeCompare(a.start_date))
  const current = years.find((y) => y.is_current) ?? null
  // Local date via the shared helper, not toISOString(): the backend compares
  // end_date against date.today() in local time, and toISOString() is UTC -
  // which disagrees between 00:00 and 04:59 in UTC+5 and would flip the
  // Expired badge a few hours early.
  const today = todayIso()
  const expired = !!current?.end_date && current.end_date < today
  // Only claim "none set" when the query actually succeeded - on an error the
  // list is empty too, and we must not tell the user their school has no year.
  const noneSet = !yearsQ.isLoading && !yearsQ.isError && years.length === 0

  const invalidate = () => queryClient.invalidateQueries({ queryKey: ["academic-years"] })

  const saveMutation = useMutation({
    mutationFn: (payload: typeof emptyForm) => {
      const body = {
        name: payload.name.trim(),
        start_date: payload.start_date,
        end_date: payload.end_date,
        is_current: payload.is_current,
      }
      return editId ? academicYearsApi.update(editId, body) : academicYearsApi.create(body)
    },
    onSuccess: () => {
      invalidate()
      setShowModal(false)
      setEditId(null)
      setForm(emptyForm)
      toast.success(editId ? "Academic year updated" : "Academic year created")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to save academic year")),
  })

  const deleteMutation = useMutation({
    mutationFn: (id: number) => academicYearsApi.delete(id),
    onSuccess: () => { invalidate(); toast.success("Academic year deleted") },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to delete academic year")),
  })

  if (!canView) return null

  const openCreate = () => { setEditId(null); setForm(emptyForm); setShowModal(true) }
  const openEdit = (y: AcademicYear) => {
    setEditId(y.id)
    setForm({ name: y.name, start_date: y.start_date, end_date: y.end_date, is_current: y.is_current })
    setShowModal(true)
  }

  // Client-side mirror of the server rule, so the user is told before a round
  // trip: an end date on or before the start would create an already-expired
  // year that automatic billing then refuses to bill.
  const datesBad = !!form.start_date && !!form.end_date && form.end_date <= form.start_date

  return (
    <Card>
      <CardHeader>
        <div className="flex items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <CalendarDays className="w-5 h-5 text-blue-600" />
            <h2 className="font-semibold">Academic Year</h2>
          </div>
          {canCreate && (
            <Button variant="outline" size="sm" onClick={openCreate}>
              <Plus className="w-4 h-4 mr-1" /> New Year
            </Button>
          )}
        </div>
      </CardHeader>
      <CardContent className="space-y-4">
        {yearsQ.isLoading && <p className="text-sm text-gray-500">Loading academic years…</p>}

        {yearsQ.isError && (
          <p className="text-sm text-red-600">Could not load academic years.</p>
        )}

        {noneSet && (
          <div className="flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2.5">
            <TriangleAlert className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
            <p className="text-xs leading-5 text-amber-800">
              <span className="font-semibold">No academic year set for this school.</span>{" "}
              Automatic billing and monthly invoice generation are blocked until one is
              created and marked current.
            </p>
          </div>
        )}

        {expired && (
          <div className="flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 px-3 py-2.5">
            <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-red-600" />
            <p className="text-xs leading-5 text-red-800">
              <span className="font-semibold">
                {current?.name} ended on {formatDate(current?.end_date)}.
              </span>{" "}
              Automatic billing is <span className="font-semibold">blocked</span> until you
              create the new year and mark it current.
            </p>
          </div>
        )}

        {current && !expired && (
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2.5">
            <Badge variant="success">Current</Badge>
            <span className="text-sm font-medium text-gray-900">{current.name}</span>
            <span className="text-xs text-gray-600">
              {formatDate(current.start_date)} → {formatDate(current.end_date)}
            </span>
          </div>
        )}

        {years.length > 0 && (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b text-left text-xs uppercase text-gray-500">
                  <th className="py-2 pr-3 font-medium">Year</th>
                  <th className="py-2 pr-3 font-medium">Starts</th>
                  <th className="py-2 pr-3 font-medium">Ends</th>
                  <th className="py-2 pr-3 font-medium">Status</th>
                  {(canUpdate || canDelete) && <th className="py-2 font-medium" />}
                </tr>
              </thead>
              <tbody>
                {years.map((y) => {
                  const isExpired = !!y.end_date && y.end_date < today
                  return (
                    <tr key={y.id} className="border-b border-gray-100 last:border-0">
                      <td className="py-2.5 pr-3 font-medium">{y.name}</td>
                      <td className="py-2.5 pr-3 text-gray-600">{formatDate(y.start_date)}</td>
                      <td className="py-2.5 pr-3 text-gray-600">{formatDate(y.end_date)}</td>
                      <td className="py-2.5 pr-3">
                        {y.is_current ? (
                          isExpired ? <Badge variant="danger">Expired</Badge> : <Badge variant="success">Current</Badge>
                        ) : isExpired ? (
                          <Badge variant="neutral">Past</Badge>
                        ) : (
                          <Badge variant="info">Not current</Badge>
                        )}
                      </td>
                      {(canUpdate || canDelete) && (
                        <td className="py-2.5 text-right">
                          <div className="flex justify-end gap-1">
                            {canUpdate && (
                              <Button variant="ghost" size="sm" onClick={() => openEdit(y)} title="Edit">
                                <Pencil className="h-4 w-4" />
                              </Button>
                            )}
                            {canDelete && (
                              <Button
                                variant="ghost"
                                size="sm"
                                title="Delete"
                                onClick={() => {
                                  const msg = y.is_current
                                    ? `Delete ${y.name}? It is the current year - billing will stop until another year is set.`
                                    : `Delete ${y.name}?`
                                  if (window.confirm(msg)) deleteMutation.mutate(y.id)
                                }}
                              >
                                <Trash2 className="h-4 w-4 text-red-500" />
                              </Button>
                            )}
                          </div>
                        </td>
                      )}
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}

        <p className="text-xs text-gray-500">
          Each school sets its own academic calendar - these dates apply to this school only.
        </p>
      </CardContent>

      <Modal
        open={showModal}
        onClose={() => setShowModal(false)}
        title={editId ? "Edit Academic Year" : "New Academic Year"}
      >
        <form
          onSubmit={(e) => {
            e.preventDefault()
            if (datesBad) return
            saveMutation.mutate(form)
          }}
          className="space-y-4"
        >
          <Input
            label="Year name"
            placeholder="e.g. 2026-2027"
            value={form.name}
            onChange={(e) => setForm((p) => ({ ...p, name: e.target.value }))}
            required
          />
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <Input
              label="Starts"
              type="date"
              value={form.start_date}
              onChange={(e) => setForm((p) => ({ ...p, start_date: e.target.value }))}
              required
            />
            <Input
              label="Ends"
              type="date"
              value={form.end_date}
              onChange={(e) => setForm((p) => ({ ...p, end_date: e.target.value }))}
              required
              error={datesBad ? "Must be after the start date" : undefined}
            />
          </div>

          <label className="flex cursor-pointer items-start gap-2.5">
            <input
              type="checkbox"
              checked={form.is_current}
              onChange={(e) => setForm((p) => ({ ...p, is_current: e.target.checked }))}
              className="mt-0.5 h-4 w-4 cursor-pointer accent-blue-600"
            />
            <span className="text-sm">
              <span className="font-medium text-gray-900">Mark as current</span>
              <span className="block text-xs text-gray-500">
                Unsets the previous current year for this school. Required before automatic
                billing will run.
              </span>
            </span>
          </label>

          <div className="flex justify-end gap-3 pt-2">
            <Button variant="secondary" type="button" onClick={() => setShowModal(false)}>
              Cancel
            </Button>
            <Button type="submit" loading={saveMutation.isPending} disabled={datesBad}>
              {editId ? "Save" : "Create"}
            </Button>
          </div>
        </form>
      </Modal>
    </Card>
  )
}
