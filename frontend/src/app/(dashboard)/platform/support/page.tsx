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
import { apiErrorMessage, formatDate, formatTime } from "@/lib/utils"
import type { School, SupportTicket } from "@/lib/types"
import { LifeBuoy, Pencil, Plus, Trash2, X } from "lucide-react"
import { toast } from "sonner"

const STATUSES = [
  { value: "open", label: "Open" },
  { value: "in_progress", label: "In Progress" },
  { value: "resolved", label: "Resolved" },
  { value: "closed", label: "Closed" },
]

const PRIORITIES = [
  { value: "low", label: "Low" },
  { value: "normal", label: "Normal" },
  { value: "high", label: "High" },
  { value: "urgent", label: "Urgent" },
]

const STATUS_VARIANT: Record<string, "success" | "warning" | "danger" | "info" | "neutral"> = {
  open: "danger",
  in_progress: "warning",
  resolved: "success",
  closed: "neutral",
}

const PRIORITY_VARIANT: Record<string, "success" | "warning" | "danger" | "info" | "neutral"> = {
  low: "neutral",
  normal: "info",
  high: "warning",
  urgent: "danger",
}

type TicketForm = {
  school_id: string
  subject: string
  description: string
  priority: string
}

const emptyForm: TicketForm = { school_id: "", subject: "", description: "", priority: "normal" }

/**
 * The support desk: tickets a school files with the platform, worked from
 * open to resolved. Unlike money, tickets may be deleted (they carry no
 * financial history) - but resolving stamps `resolved_at` and reopening
 * clears it again, so the trail of when it was actually fixed stays.
 */
function SupportPageInner() {
  const queryClient = useQueryClient()
  const [statusFilter, setStatusFilter] = useState("")
  const [priorityFilter, setPriorityFilter] = useState("")
  const [modal, setModal] = useState<"create" | SupportTicket | null>(null)
  const [form, setForm] = useState<TicketForm>(emptyForm)

  const ticketsQuery = useQuery({
    queryKey: ["platform-tickets", statusFilter, priorityFilter],
    queryFn: () =>
      platformApi.tickets
        .list({
          ...(statusFilter ? { status: statusFilter } : {}),
          ...(priorityFilter ? { priority: priorityFilter } : {}),
        })
        .then((r) => r.data as SupportTicket[]),
  })

  const schoolsQuery = useQuery({
    queryKey: ["schools"],
    queryFn: () => schoolsApi.list({ limit: 200 }).then((r) => r.data as School[]),
  })

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ["platform-tickets"] })
    queryClient.invalidateQueries({ queryKey: ["platform-dashboard"] })
  }

  const saveTicket = useMutation({
    mutationFn: (data: Record<string, unknown>) =>
      modal && modal !== "create"
        ? platformApi.tickets.update(modal.id, data)
        : platformApi.tickets.create(data),
    onSuccess: () => {
      const wasCreate = modal === "create"
      invalidate()
      closeModal()
      toast.success(wasCreate ? "Ticket filed" : "Ticket updated")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to save ticket")),
  })

  const deleteTicket = useMutation({
    mutationFn: (id: number) => platformApi.tickets.remove(id),
    onSuccess: () => {
      invalidate()
      toast.success("Ticket deleted")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to delete ticket")),
  })

  function closeModal() {
    setModal(null)
    setForm(emptyForm)
  }

  function openEdit(ticket: SupportTicket) {
    setForm({
      school_id: String(ticket.school_id),
      subject: ticket.subject,
      description: ticket.description ?? "",
      priority: ticket.priority,
    })
    setModal(ticket)
  }

  function submit(e: React.FormEvent) {
    e.preventDefault()
    if (!form.subject.trim()) {
      toast.error("A subject is required")
      return
    }
    if (modal === "create" && !form.school_id) {
      toast.error("Pick the school this ticket is for")
      return
    }
    const payload: Record<string, unknown> = {
      subject: form.subject.trim(),
      description: form.description.trim() || null,
      priority: form.priority,
    }
    if (modal === "create") payload.school_id = Number(form.school_id)
    saveTicket.mutate(payload)
  }

  /** Advance the workflow: start it, resolve it, reopen it or close it. */
  function setStatus(ticket: SupportTicket, status: string) {
    saveTicket.mutate({ status })
  }

  const tickets = ticketsQuery.data ?? []
  const schools = schoolsQuery.data ?? []

  if (ticketsQuery.isLoading) return <Spinner />

  const schoolName = (id: number) => schools.find((s) => s.id === id)?.name ?? `School #${id}`

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <div>
          <h1 className="text-2xl font-bold">Support Tickets</h1>
          <p className="text-sm text-gray-500 mt-1">
            Help requests from tenants. Resolve them to stamp the fix time; reopen clears it, so the record
            shows when the school was actually helped.
          </p>
        </div>
        <Button
          onClick={() => {
            setForm(emptyForm)
            setModal("create")
          }}
        >
          <Plus className="w-4 h-4 mr-2" /> New Ticket
        </Button>
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <Select
          aria-label="Filter by status"
          options={[{ value: "", label: "All statuses" }, ...STATUSES]}
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="w-48"
        />
        <Select
          aria-label="Filter by priority"
          options={[{ value: "", label: "All priorities" }, ...PRIORITIES]}
          value={priorityFilter}
          onChange={(e) => setPriorityFilter(e.target.value)}
          className="w-48"
        />
      </div>

      {tickets.length === 0 ? (
        <Card>
          <CardContent className="py-12 text-center text-gray-400">
            <LifeBuoy className="w-8 h-8 mx-auto mb-3" />
            No tickets{statusFilter || priorityFilter ? " match these filters" : " yet"}
          </CardContent>
        </Card>
      ) : (
        <div className="space-y-4">
          {tickets.map((ticket) => (
            <Card key={ticket.id}>
              <CardHeader className="flex flex-row items-start justify-between gap-3">
                <div className="min-w-0">
                  <h2 className="font-semibold break-words">
                    <LifeBuoy className="w-4 h-4 inline mr-2 text-blue-600" />
                    {ticket.subject}
                  </h2>
                  <p className="text-xs text-gray-500 mt-1">
                    {schoolName(ticket.school_id)}
                    {ticket.filed_by ? ` · filed by ${ticket.filed_by}` : ""} ·{" "}
                    {formatDate(ticket.created_at)} {formatTime(ticket.created_at)}
                    {ticket.resolved_at && ` · resolved ${formatDate(ticket.resolved_at)}`}
                  </p>
                </div>
                <div className="flex items-center gap-1 shrink-0">
                  <Badge variant={PRIORITY_VARIANT[ticket.priority] ?? "neutral"}>
                    {ticket.priority_label}
                  </Badge>
                  <Badge variant={STATUS_VARIANT[ticket.status] ?? "neutral"}>{ticket.status_label}</Badge>
                </div>
              </CardHeader>
              <CardContent className="space-y-3">
                {ticket.description && (
                  <p className="text-sm text-gray-700 whitespace-pre-wrap">{ticket.description}</p>
                )}
                <div className="flex flex-wrap items-center gap-2 pt-1 border-t border-gray-100">
                  {ticket.status === "open" && (
                    <Button size="sm" variant="secondary" onClick={() => setStatus(ticket, "in_progress")}>
                      Start work
                    </Button>
                  )}
                  {(ticket.status === "open" || ticket.status === "in_progress") && (
                    <Button size="sm" onClick={() => setStatus(ticket, "resolved")}>
                      Mark resolved
                    </Button>
                  )}
                  {ticket.status === "resolved" && (
                    <Button size="sm" variant="secondary" onClick={() => setStatus(ticket, "open")}>
                      Reopen
                    </Button>
                  )}
                  {(ticket.status === "resolved" || ticket.status === "closed") && (
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={() => setStatus(ticket, ticket.status === "closed" ? "resolved" : "closed")}
                    >
                      {ticket.status === "closed" ? "Reopen" : "Close"}
                    </Button>
                  )}
                  <div className="flex-1" />
                  <Button variant="ghost" size="sm" title="Edit ticket" onClick={() => openEdit(ticket)}>
                    <Pencil className="w-4 h-4 text-gray-500" />
                  </Button>
                  <Button
                    variant="ghost"
                    size="sm"
                    title="Delete ticket"
                    disabled={deleteTicket.isPending}
                    onClick={() => {
                      if (confirm(`Delete ticket "${ticket.subject}"?`)) deleteTicket.mutate(ticket.id)
                    }}
                  >
                    <Trash2 className="w-4 h-4 text-red-500" />
                  </Button>
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      )}

      {/* ------------------------------ modal ------------------------------ */}
      <Modal
        open={modal !== null}
        onClose={closeModal}
        title={modal && modal !== "create" ? "Edit Ticket" : "New Ticket"}
      >
        <form onSubmit={submit} className="space-y-4">
          {modal === "create" && (
            <Select
              label="School"
              options={schools.map((s) => ({ value: s.id, label: `${s.name} (${s.code})` }))}
              placeholder="Pick a school"
              value={form.school_id}
              onChange={(e) => setForm((p) => ({ ...p, school_id: e.target.value }))}
              required
            />
          )}
          <Input
            label="Subject"
            value={form.subject}
            onChange={(e) => setForm((p) => ({ ...p, subject: e.target.value }))}
            placeholder="What is wrong"
            required
          />
          <div>
            <label htmlFor="ticket-desc" className="block text-sm font-medium text-gray-700 mb-1">
              Description
            </label>
            <textarea
              id="ticket-desc"
              rows={4}
              value={form.description}
              onChange={(e) => setForm((p) => ({ ...p, description: e.target.value }))}
              placeholder="Details, steps already tried, who to contact"
              className="block w-full rounded-lg border border-gray-300 px-3 py-2 text-sm shadow-sm focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500"
            />
          </div>
          <Select
            label="Priority"
            options={PRIORITIES}
            value={form.priority}
            onChange={(e) => setForm((p) => ({ ...p, priority: e.target.value }))}
          />
          <div className="flex justify-end gap-3 pt-2">
            <Button variant="secondary" type="button" onClick={closeModal}>
              <X className="w-3 h-3 mr-1" /> Cancel
            </Button>
            <Button type="submit" loading={saveTicket.isPending}>
              {modal === "create" ? "File Ticket" : "Save Changes"}
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  )
}

export default function SupportPage() {
  return (
    <PermissionGate superOnly>
      <SupportPageInner />
    </PermissionGate>
  )
}
