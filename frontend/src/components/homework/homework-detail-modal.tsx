"use client"

import type { ReactNode } from "react"
import { CalendarDays, User as UserIcon, BookOpen } from "lucide-react"
import { Modal } from "@/components/ui/modal"
import { AttachmentList } from "@/components/homework/attachment-list"
import { HomeworkStatusBadge } from "@/components/homework/status"
import { formatDate } from "@/lib/utils"
import type { Homework } from "@/lib/types"

interface HomeworkDetailModalProps {
  homework: Homework
  onClose: () => void
  children?: ReactNode
}

export function HomeworkDetailModal({ homework, onClose, children }: HomeworkDetailModalProps) {
  return (
    <Modal open onClose={onClose} title={homework.subject_name || "Homework"} size="lg">
      <div className="space-y-5">
        <div>
          <div className="flex items-start justify-between gap-3">
            <div>
              <h3 className="text-lg font-semibold text-gray-900">{homework.title}</h3>
              <p className="text-sm text-gray-500 mt-0.5">
                {homework.class_name} - Section {homework.section_name}
              </p>
            </div>
            <HomeworkStatusBadge status={homework.my_status || homework.status} />
          </div>
          {homework.description && (
            <p className="text-sm text-gray-700 mt-3 whitespace-pre-wrap">{homework.description}</p>
          )}
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
          <div className="flex items-center gap-2 text-sm text-gray-600">
            <UserIcon className="w-4 h-4 text-gray-400" />
            <span className="truncate">{homework.teacher_name || "—"}</span>
          </div>
          <div className="flex items-center gap-2 text-sm text-gray-600">
            <BookOpen className="w-4 h-4 text-gray-400" />
            <span>Assigned {formatDate(homework.assigned_date)}</span>
          </div>
          <div className="flex items-center gap-2 text-sm text-gray-600">
            <CalendarDays className="w-4 h-4 text-gray-400" />
            <span>
              Due <span className="font-medium">{formatDate(homework.due_date)}</span>
            </span>
          </div>
        </div>

        {homework.attachments.length > 0 && (
          <div>
            <p className="text-sm font-medium text-gray-700 mb-2">Attachments</p>
            <AttachmentList attachments={homework.attachments} />
          </div>
        )}

        {children}
      </div>
    </Modal>
  )
}