"use client"

import { useState } from "react"
import Link from "next/link"
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query"
import { announcementsApi, homeworkApi, noticesApi } from "@/lib/api"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import Select from "@/components/ui/select"
import { Badge } from "@/components/ui/badge"
import { Modal } from "@/components/ui/modal"
import { Spinner } from "@/components/ui/spinner"
import { VoiceInput } from "@/components/ui/voice-input"
import { PermissionGate } from "@/components/permission-gate"
import { apiErrorMessage, formatDate } from "@/lib/utils"
import type { ClassAnnouncement, HomeworkAssignment, Notice } from "@/lib/types"
import { Megaphone, MessagesSquare, Plus, Trash2, Users } from "lucide-react"
import { toast } from "sonner"

const AUDIENCES = [
  { value: "both", label: "Students & parents" },
  { value: "students", label: "Students only" },
  { value: "parents", label: "Parents only" },
]

/**
 * The teacher's Communication corner: send an announcement to one of their
 * classes (it fans out a bell notification to that section's students and
 * parents), read the school-wide notices from the principal, and jump to the
 * internal messaging/notification feeds.
 */
function CommunicationWorkspace() {
  const queryClient = useQueryClient()
  const [tab, setTab] = useState<"class" | "school">("class")
  const [showCompose, setShowCompose] = useState(false)
  const [form, setForm] = useState({ combo: "", title: "", message: "", audience: "both" })

  const combosQ = useQuery({
    queryKey: ["homework", "assigned"],
    queryFn: () => homeworkApi.assigned().then((r) => r.data as HomeworkAssignment[]),
  })

  const announcementsQ = useQuery({
    queryKey: ["announcements"],
    queryFn: () => announcementsApi.list({ limit: 100 }).then((r) => r.data as ClassAnnouncement[]),
  })

  const noticesQ = useQuery({
    queryKey: ["notices"],
    queryFn: () => noticesApi.list(20).then((r) => r.data as Notice[]),
    enabled: tab === "school",
  })

  const createMutation = useMutation({
    mutationFn: (data: Record<string, unknown>) => announcementsApi.create(data as never),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["announcements"] })
      toast.success("Announcement sent to the class")
      setShowCompose(false)
      setForm({ combo: "", title: "", message: "", audience: "both" })
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to send announcement")),
  })

  const deleteMutation = useMutation({
    mutationFn: (id: number) => announcementsApi.delete(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["announcements"] })
      toast.success("Announcement deleted")
    },
    onError: (err) => toast.error(apiErrorMessage(err, "Failed to delete")),
  })

  const send = () => {
    const [classId, sectionId, subjectId] = form.combo.split(":")
    if (!classId || !sectionId) {
      toast.error("Pick a class and section first")
      return
    }
    if (!form.title.trim() || !form.message.trim()) {
      toast.error("Title and message are required")
      return
    }
    createMutation.mutate({
      class_id: Number(classId),
      section_id: Number(sectionId),
      subject_id: subjectId ? Number(subjectId) : null,
      title: form.title.trim(),
      message: form.message.trim(),
      audience: form.audience,
    })
  }

  const combos = combosQ.data ?? []

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">Communication</h1>
          <p className="text-sm text-gray-500 mt-1">
            Announcements to your classes, plus the school notices from the principal.
          </p>
        </div>
        <div className="flex gap-2">
          <Link href="/notices">
            <Button variant="outline">
              <Megaphone className="w-4 h-4 mr-2" /> All Notifications
            </Button>
          </Link>
          <Button onClick={() => setShowCompose(true)}>
            <Plus className="w-4 h-4 mr-2" /> Class Announcement
          </Button>
        </div>
      </div>

      <div className="flex gap-2 border-b">
        {(
          [
            { key: "class", label: "My Class Announcements" },
            { key: "school", label: "School Announcements" },
          ] as const
        ).map((t) => (
          <button
            key={t.key}
            onClick={() => setTab(t.key)}
            className={`px-4 py-2 text-sm font-medium border-b-2 -mb-px cursor-pointer ${
              tab === t.key
                ? "border-blue-600 text-blue-600"
                : "border-transparent text-gray-500 hover:text-gray-700"
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {tab === "class" && (
        <Card>
          <CardHeader>
            <div className="flex items-center gap-2">
              <MessagesSquare className="w-5 h-5 text-blue-600" />
              <h2 className="font-semibold">Sent to my classes</h2>
            </div>
          </CardHeader>
          <CardContent className="p-0">
            {announcementsQ.isLoading ? (
              <div className="py-8">
                <Spinner />
              </div>
            ) : (
              <div className="divide-y">
                {(announcementsQ.data ?? []).map((row) => (
                  <div key={row.id} className="px-4 py-3 flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <p className="font-medium text-sm">{row.title}</p>
                        <Badge variant="info">
                          {row.class_name}-{row.section_name}
                        </Badge>
                        <Badge variant="neutral">{row.audience}</Badge>
                      </div>
                      <p className="text-sm text-gray-600 mt-1 whitespace-pre-wrap">{row.message}</p>
                      <p className="text-xs text-gray-400 mt-1">
                        {row.teacher_name ? `${row.teacher_name} · ` : ""}
                        {formatDate(row.created_at)}
                      </p>
                    </div>
                    <button
                      onClick={() => deleteMutation.mutate(row.id)}
                      className="text-red-500 hover:text-red-700 shrink-0 cursor-pointer"
                      title="Delete announcement"
                    >
                      <Trash2 className="w-4 h-4" />
                    </button>
                  </div>
                ))}
                {(announcementsQ.data ?? []).length === 0 && (
                  <p className="px-4 py-8 text-center text-sm text-gray-400">
                    No class announcements yet.
                  </p>
                )}
              </div>
            )}
          </CardContent>
        </Card>
      )}

      {tab === "school" && (
        <Card>
          <CardHeader>
            <div className="flex items-center gap-2">
              <Megaphone className="w-5 h-5 text-pink-600" />
              <h2 className="font-semibold">School announcements</h2>
            </div>
          </CardHeader>
          <CardContent className="p-0">
            {noticesQ.isLoading ? (
              <div className="py-8">
                <Spinner />
              </div>
            ) : (
              <div className="divide-y">
                {(noticesQ.data ?? []).map((notice) => (
                  <div key={notice.id} className="px-4 py-3">
                    <div className="flex items-center justify-between gap-2">
                      <p className="font-medium text-sm">{notice.title}</p>
                      <span className="text-xs text-gray-400 shrink-0">
                        {formatDate(notice.created_at)}
                      </span>
                    </div>
                    {notice.message && (
                      <p className="text-sm text-gray-600 mt-1 whitespace-pre-wrap">{notice.message}</p>
                    )}
                  </div>
                ))}
                {(noticesQ.data ?? []).length === 0 && (
                  <p className="px-4 py-8 text-center text-sm text-gray-400">
                    No school announcements yet.
                  </p>
                )}
              </div>
            )}
          </CardContent>
        </Card>
      )}

      <Card>
        <CardContent className="flex flex-wrap items-center gap-4 py-4 text-sm text-gray-500">
          <Users className="w-4 h-4" />
          <span>
            Parent contact details are on each student&apos;s profile in{" "}
            <Link href="/my-classes" className="text-blue-600 hover:underline">
              My Classes
            </Link>
            .
          </span>
        </CardContent>
      </Card>

      <Modal open={showCompose} onClose={() => setShowCompose(false)} title="Send Class Announcement">
        <div className="space-y-4">
          <Select
            label="Class · Section · Subject"
            placeholder="Select one of your assigned classes"
            value={form.combo}
            onChange={(e) => setForm((p) => ({ ...p, combo: e.target.value }))}
            options={combos.map((c) => ({
              value: `${c.class_id}:${c.section_id}:${c.subject_id}`,
              label: `${c.class_name}-${c.section_name} · ${c.subject_name ?? "General"}`,
            }))}
          />
          <Input
            label="Title *"
            value={form.title}
            onChange={(e) => setForm((p) => ({ ...p, title: e.target.value }))}
            placeholder="e.g. Test on Friday"
          />
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">Message *</label>
            <textarea
              value={form.message}
              onChange={(e) => setForm((p) => ({ ...p, message: e.target.value }))}
              rows={4}
              placeholder="What should the class know?"
              className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
            />
            <VoiceInput
              value={form.message}
              onChange={(v) => setForm((p) => ({ ...p, message: v }))}
              label="the announcement"
              className="mt-1.5"
            />
          </div>
          <Select
            label="Audience"
            value={form.audience}
            onChange={(e) => setForm((p) => ({ ...p, audience: e.target.value }))}
            options={AUDIENCES}
          />
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={() => setShowCompose(false)}>
              Cancel
            </Button>
            <Button onClick={send} loading={createMutation.isPending}>
              Send announcement
            </Button>
          </div>
        </div>
      </Modal>
    </div>
  )
}

export default function AnnouncementsPage() {
  return (
    <PermissionGate codename="view_announcement">
      <CommunicationWorkspace />
    </PermissionGate>
  )
}
