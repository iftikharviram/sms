"use client"

import { useState } from "react"
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query"
import { noticesApi, fileUrl } from "@/lib/api"
import { usePermission } from "@/lib/auth"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import { Spinner } from "@/components/ui/spinner"
import { VoiceInput } from "@/components/ui/voice-input"
import { PermissionGate } from "@/components/permission-gate"
import { apiErrorMessage, formatDateTime } from "@/lib/utils"
import type { Notice } from "@/lib/types"
import { Megaphone, Paperclip, Pencil, Plus, Trash2, X } from "lucide-react"
import { toast } from "sonner"

function formatWhen(value: string) {
  return formatDateTime(value)
}

/**
 * The school-wide notification area. The school admin types a notice or
 * uploads a file with it and may update or delete it later; students,
 * teachers and families only read it (their write buttons never render, and
 * the API refuses them anyway).
 */
function NoticesPageInner() {
  const queryClient = useQueryClient()
  const { can } = usePermission()
  const canWrite = can("create_notice")

  const [title, setTitle] = useState("")
  const [message, setMessage] = useState("")
  const [file, setFile] = useState<File | null>(null)
  const [editId, setEditId] = useState<number | null>(null)
  const [editTitle, setEditTitle] = useState("")
  const [editMessage, setEditMessage] = useState("")
  const [editFile, setEditFile] = useState<File | null>(null)

  const query = useQuery({
    queryKey: ["notices"],
    queryFn: () => noticesApi.list().then((r) => r.data as Notice[]),
  })

  const invalidate = () => queryClient.invalidateQueries({ queryKey: ["notices"] })
  const resetComposer = () => {
    setTitle("")
    setMessage("")
    setFile(null)
  }

  const publishMutation = useMutation({
    mutationFn: async () => {
      if (file) {
        const data = new FormData()
        data.append("title", title.trim())
        data.append("message", message.trim())
        data.append("file", file)
        return noticesApi.upload(data)
      }
      return noticesApi.create({ title: title.trim(), message: message.trim() })
    },
    onSuccess: () => {
      invalidate()
      resetComposer()
      toast.success("Notification published")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to publish")),
  })

  const saveEditMutation = useMutation({
    mutationFn: async () => {
      const updated = await noticesApi.update(editId as number, {
        title: editTitle.trim(),
        message: editMessage.trim(),
      })
      if (editFile) {
        const data = new FormData()
        data.append("file", editFile)
        await noticesApi.attach(editId as number, data)
      }
      return updated
    },
    onSuccess: () => {
      invalidate()
      stopEditing()
      toast.success("Notification updated")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to update")),
  })

  const deleteMutation = useMutation({
    mutationFn: (id: number) => noticesApi.remove(id),
    onSuccess: () => {
      invalidate()
      toast.success("Notification deleted")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to delete")),
  })

  const startEditing = (notice: Notice) => {
    setEditId(notice.id)
    setEditTitle(notice.title)
    setEditMessage(notice.message ?? "")
    setEditFile(null)
  }
  const stopEditing = () => {
    setEditId(null)
    setEditFile(null)
  }

  const publish = () => {
    if (!title.trim()) {
      toast.error("Please write a title for the notification")
      return
    }
    publishMutation.mutate()
  }
  const saveEdit = () => {
    if (!editTitle.trim()) {
      toast.error("Please write a title for the notification")
      return
    }
    saveEditMutation.mutate()
  }

  const notices = query.data ?? []

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold">Notifications</h1>
        <p className="text-sm text-gray-500 mt-1">
          {canWrite
            ? "Type a notice or upload a file - students, teachers and families see it right away."
            : "Notifications posted by your school for everyone to read."}
        </p>
      </div>

      {canWrite && (
        <Card>
          <CardHeader>
            <h2 className="font-semibold">
              <Plus className="w-4 h-4 inline mr-2" />
              New notification
            </h2>
          </CardHeader>
          <CardContent className="space-y-4">
            <Input
              label="Title"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="e.g. Parent-Teacher Meeting on Saturday"
            />
            <div>
              <label htmlFor="notice-message" className="block text-sm font-medium text-gray-700 mb-1">
                Message
              </label>
              <textarea
                id="notice-message"
                value={message}
                onChange={(e) => setMessage(e.target.value)}
                rows={4}
                placeholder="Type what everyone should know (optional when you attach a file)"
                className="block w-full rounded-lg border border-gray-300 px-3 py-2 text-sm shadow-sm focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500"
              />
              <VoiceInput
                value={message}
                onChange={setMessage}
                label="the notice"
                className="mt-1.5"
              />
            </div>
            <div>
              <label htmlFor="notice-file" className="block text-sm font-medium text-gray-700 mb-1">
                Attach a file <span className="text-gray-400 font-normal">(optional)</span>
              </label>
              <input
                id="notice-file"
                type="file"
                onChange={(e) => setFile(e.target.files?.[0] ?? null)}
                className="block w-full text-sm text-gray-600 file:mr-3 file:rounded-lg file:border-0 file:bg-blue-50 file:px-4 file:py-2 file:text-blue-700 hover:file:bg-blue-100 file:text-sm file:font-medium cursor-pointer"
              />
              <p className="text-xs text-gray-400 mt-1">PDF, Office or image files up to 10MB.</p>
            </div>
            <Button onClick={publish} loading={publishMutation.isPending}>
              Publish notification
            </Button>
          </CardContent>
        </Card>
      )}

      {query.isLoading ? (
        <Spinner />
      ) : notices.length === 0 ? (
        <Card>
          <CardContent className="py-12 text-center text-gray-400">
            <Megaphone className="w-8 h-8 mx-auto mb-3" />
            No notifications yet
          </CardContent>
        </Card>
      ) : (
        <div className="space-y-4">
          {notices.map((notice) => {
            const editing = editId === notice.id
            return (
              <Card key={notice.id}>
                <CardHeader className="flex flex-row items-start justify-between gap-3">
                  <div className="min-w-0">
                    <h2 className="font-semibold break-words">
                      <Megaphone className="w-4 h-4 inline mr-2 text-blue-600" />
                      {notice.title}
                    </h2>
                    <p className="text-xs text-gray-500 mt-1">
                      {notice.created_by_name ? `Posted by ${notice.created_by_name} • ` : ""}
                      {formatWhen(notice.created_at)}
                    </p>
                  </div>
                  {canWrite && !editing && (
                    <div className="flex items-center gap-1 shrink-0">
                      <Button variant="ghost" size="sm" onClick={() => startEditing(notice)} title="Edit">
                        <Pencil className="w-4 h-4 text-gray-500" />
                      </Button>
                      <Button
                        variant="ghost"
                        size="sm"
                        title="Delete"
                        disabled={deleteMutation.isPending}
                        onClick={() => {
                          if (confirm(`Delete "${notice.title}"? Everyone will stop seeing it.`))
                            deleteMutation.mutate(notice.id)
                        }}
                      >
                        <Trash2 className="w-4 h-4 text-red-500" />
                      </Button>
                    </div>
                  )}
                </CardHeader>
                <CardContent className="space-y-3">
                  {editing ? (
                    <div className="space-y-3">
                      <Input label="Title" value={editTitle} onChange={(e) => setEditTitle(e.target.value)} />
                      <div>
                        <label htmlFor={`notice-edit-${notice.id}`} className="block text-sm font-medium text-gray-700 mb-1">
                          Message
                        </label>
                        <textarea
                          id={`notice-edit-${notice.id}`}
                          value={editMessage}
                          onChange={(e) => setEditMessage(e.target.value)}
                          rows={4}
                          className="block w-full rounded-lg border border-gray-300 px-3 py-2 text-sm shadow-sm focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500"
                        />
                        <VoiceInput
                          value={editMessage}
                          onChange={setEditMessage}
                          label="the notice"
                          className="mt-1.5"
                        />
                      </div>
                      <div>
                        <label htmlFor={`notice-edit-file-${notice.id}`} className="block text-sm font-medium text-gray-700 mb-1">
                          Replace attachment <span className="text-gray-400 font-normal">(optional)</span>
                        </label>
                        <input
                          id={`notice-edit-file-${notice.id}`}
                          type="file"
                          onChange={(e) => setEditFile(e.target.files?.[0] ?? null)}
                          className="block w-full text-sm text-gray-600 file:mr-3 file:rounded-lg file:border-0 file:bg-blue-50 file:px-4 file:py-2 file:text-blue-700 hover:file:bg-blue-100 file:text-sm file:font-medium cursor-pointer"
                        />
                      </div>
                      <div className="flex gap-2">
                        <Button size="sm" onClick={saveEdit} loading={saveEditMutation.isPending}>
                          Save changes
                        </Button>
                        <Button size="sm" variant="secondary" onClick={stopEditing}>
                          <X className="w-3 h-3 mr-1" /> Cancel
                        </Button>
                      </div>
                    </div>
                  ) : (
                    <>
                      {notice.message && (
                        <p className="text-sm text-gray-700 whitespace-pre-wrap">{notice.message}</p>
                      )}
                      {notice.attachment && (
                        <a
                          href={fileUrl(notice.attachment) ?? undefined}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-2 rounded-lg bg-gray-50 hover:bg-gray-100 px-3 py-2 text-sm font-medium text-blue-700"
                        >
                          <Paperclip className="w-4 h-4" />
                          {notice.attachment_name || "Open attachment"}
                        </a>
                      )}
                    </>
                  )}
                </CardContent>
              </Card>
            )
          })}
        </div>
      )}
    </div>
  )
}

export default function NoticesPage() {
  return (
    <PermissionGate codename="view_notice" allowSelfService>
      <NoticesPageInner />
    </PermissionGate>
  )
}
