"use client"

import { useState } from "react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { BookOpen, Plus, Trash2 } from "lucide-react"
import { gradesApi } from "@/lib/api"
import { usePermission } from "@/lib/auth"
import { apiErrorMessage } from "@/lib/utils"
import type { Grade } from "@/lib/types"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import { Spinner } from "@/components/ui/spinner"
import { PermissionGate } from "@/components/permission-gate"
import { toast } from "sonner"

interface GradeForm {
  name: string
  min_percentage: string
  max_percentage: string
  grade_point: string
}

const EMPTY_FORM: GradeForm = { name: "", min_percentage: "", max_percentage: "", grade_point: "" }

/**
 * The grading policy: the per-school percentage bands (A+, A, B+ ... F) that
 * every report card is graded against. Bands are edited in place and can be
 * added or removed; the scale is shared by exams, final results and report
 * cards the moment it changes.
 */
function GradingPoliciesPageInner() {
  const queryClient = useQueryClient()
  const { can } = usePermission()
  const canWrite = can("create_grade")
  const canDelete = can("delete_grade")

  const [form, setForm] = useState<GradeForm>(EMPTY_FORM)
  const [editingId, setEditingId] = useState<number | null>(null)
  const [editForm, setEditForm] = useState<GradeForm>(EMPTY_FORM)

  const { data: grades, isLoading } = useQuery({
    queryKey: ["grades"],
    queryFn: () => gradesApi.list().then((r) => r.data as Grade[]),
  })

  const invalidate = () => queryClient.invalidateQueries({ queryKey: ["grades"] })

  const createMutation = useMutation({
    mutationFn: (data: GradeForm) =>
      gradesApi.create({
        name: data.name,
        min_percentage: Number(data.min_percentage),
        max_percentage: Number(data.max_percentage),
        grade_point: Number(data.grade_point),
      }),
    onSuccess: () => {
      invalidate()
      setForm(EMPTY_FORM)
      toast.success("Grade band added")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Add failed")),
  })

  const updateMutation = useMutation({
    mutationFn: ({ id, data }: { id: number; data: GradeForm }) =>
      gradesApi.update(id, {
        name: data.name,
        min_percentage: Number(data.min_percentage),
        max_percentage: Number(data.max_percentage),
        grade_point: Number(data.grade_point),
      }),
    onSuccess: () => {
      invalidate()
      setEditingId(null)
      toast.success("Grade band updated")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Update failed")),
  })

  const deleteMutation = useMutation({
    mutationFn: (id: number) => gradesApi.remove(id),
    onSuccess: () => {
      invalidate()
      toast.success("Grade band removed")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Delete failed")),
  })

  const formValid = (data: GradeForm) =>
    data.name.trim().length > 0 &&
    data.min_percentage !== "" &&
    data.max_percentage !== "" &&
    data.grade_point !== "" &&
    Number(data.min_percentage) <= Number(data.max_percentage)

  if (isLoading) return <Spinner />

  const sorted = [...(grades ?? [])].sort((a, b) => b.min_percentage - a.min_percentage)
  const lowest = sorted.length ? Math.min(...sorted.map((g) => g.min_percentage)) : null
  const highest = sorted.length ? Math.max(...sorted.map((g) => g.max_percentage)) : null

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">Grading Policies</h1>
          <p className="text-sm text-gray-500 mt-1">
            The percentage bands every exam result and report card is graded against
          </p>
        </div>
        <span className="text-sm text-gray-500">
          {sorted.length} bands{lowest !== null ? ` · ${lowest}% - ${highest}%` : ""}
        </span>
      </div>

      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <BookOpen className="w-5 h-5 text-blue-600" />
            <h2 className="font-semibold">Bands (highest first)</h2>
          </div>
        </CardHeader>
        <CardContent className="p-0">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[680px] text-sm">
              <thead className="bg-gray-50 border-b text-xs text-gray-500 uppercase">
                <tr>
                  <th className="text-left px-5 py-3">Grade</th>
                  <th className="text-right px-3 py-3">From %</th>
                  <th className="text-right px-3 py-3">To %</th>
                  <th className="text-right px-3 py-3">Grade point</th>
                  <th className="text-right px-5 py-3"></th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {sorted.map((band) => (
                  <tr key={band.id} className="hover:bg-gray-50">
                    {editingId === band.id ? (
                      <>
                        <td className="px-5 py-2.5">
                          <Input value={editForm.name} onChange={(e) => setEditForm((p) => ({ ...p, name: e.target.value }))} className="w-28" />
                        </td>
                        <td className="px-3 py-2.5 text-right">
                          <Input
                            type="number"
                            value={editForm.min_percentage}
                            onChange={(e) => setEditForm((p) => ({ ...p, min_percentage: e.target.value }))}
                            className="w-24 text-right"
                          />
                        </td>
                        <td className="px-3 py-2.5 text-right">
                          <Input
                            type="number"
                            value={editForm.max_percentage}
                            onChange={(e) => setEditForm((p) => ({ ...p, max_percentage: e.target.value }))}
                            className="w-24 text-right"
                          />
                        </td>
                        <td className="px-3 py-2.5 text-right">
                          <Input
                            type="number"
                            step="0.1"
                            value={editForm.grade_point}
                            onChange={(e) => setEditForm((p) => ({ ...p, grade_point: e.target.value }))}
                            className="w-24 text-right"
                          />
                        </td>
                        <td className="px-5 py-2.5 text-right">
                          <div className="inline-flex gap-2">
                            <Button
                              size="sm"
                              onClick={() => updateMutation.mutate({ id: band.id, data: editForm })}
                              loading={updateMutation.isPending}
                              disabled={!formValid(editForm)}
                            >
                              Save
                            </Button>
                            <Button size="sm" variant="ghost" onClick={() => setEditingId(null)}>
                              Cancel
                            </Button>
                          </div>
                        </td>
                      </>
                    ) : (
                      <>
                        <td className="px-5 py-2.5 font-semibold">{band.name}</td>
                        <td className="px-3 py-2.5 text-right">{band.min_percentage}%</td>
                        <td className="px-3 py-2.5 text-right">{band.max_percentage}%</td>
                        <td className="px-3 py-2.5 text-right">{band.grade_point}</td>
                        <td className="px-5 py-2.5 text-right">
                          <div className="inline-flex gap-2">
                            {canWrite && (
                              <Button
                                size="sm"
                                variant="outline"
                                onClick={() => {
                                  setEditingId(band.id)
                                  setEditForm({
                                    name: band.name,
                                    min_percentage: String(band.min_percentage),
                                    max_percentage: String(band.max_percentage),
                                    grade_point: String(band.grade_point),
                                  })
                                }}
                              >
                                Edit
                              </Button>
                            )}
                            {canDelete && (
                              <button
                                className="text-gray-400 hover:text-red-600"
                                aria-label={`Delete ${band.name}`}
                                onClick={() => {
                                  if (confirm(`Delete the ${band.name} band?`)) deleteMutation.mutate(band.id)
                                }}
                              >
                                <Trash2 className="w-4 h-4" />
                              </button>
                            )}
                          </div>
                        </td>
                      </>
                    )}
                  </tr>
                ))}
                {!sorted.length && (
                  <tr>
                    <td colSpan={5} className="px-6 py-10 text-center text-sm text-gray-400">
                      No grade bands yet - add the first one below
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </CardContent>
      </Card>

      {canWrite && (
        <Card>
          <CardHeader>
            <h2 className="font-semibold">Add a band</h2>
          </CardHeader>
          <CardContent>
            <div className="flex flex-wrap items-end gap-3">
              <Input
                label="Grade"
                value={form.name}
                placeholder="A+"
                onChange={(e) => setForm((p) => ({ ...p, name: e.target.value }))}
                className="w-28"
              />
              <Input
                label="From %"
                type="number"
                value={form.min_percentage}
                onChange={(e) => setForm((p) => ({ ...p, min_percentage: e.target.value }))}
                className="w-28"
              />
              <Input
                label="To %"
                type="number"
                value={form.max_percentage}
                onChange={(e) => setForm((p) => ({ ...p, max_percentage: e.target.value }))}
                className="w-28"
              />
              <Input
                label="Grade point"
                type="number"
                step="0.1"
                value={form.grade_point}
                onChange={(e) => setForm((p) => ({ ...p, grade_point: e.target.value }))}
                className="w-28"
              />
              <Button
                onClick={() => createMutation.mutate(form)}
                loading={createMutation.isPending}
                disabled={!formValid(form)}
              >
                <Plus className="w-4 h-4 mr-2" /> Add band
              </Button>
            </div>
            {form.min_percentage && form.max_percentage && Number(form.min_percentage) > Number(form.max_percentage) && (
              <p className="text-xs text-red-600 mt-2">The lower bound cannot be above the upper bound.</p>
            )}
          </CardContent>
        </Card>
      )}
    </div>
  )
}

export default function GradingPoliciesPage() {
  return (
    <PermissionGate codename="view_grade">
      <GradingPoliciesPageInner />
    </PermissionGate>
  )
}
