"use client"

import { Download, FileText } from "lucide-react"
import { fileUrl } from "@/lib/api"
import type { HomeworkAttachment } from "@/lib/types"

export function AttachmentList({ attachments }: { attachments: HomeworkAttachment[] }) {
  if (!attachments.length) return null
  return (
    <div className="space-y-2">
      {attachments.map((a) => {
        const url = fileUrl(a.file_path)
        return (
          <a
            key={a.id}
            href={url || "#"}
            target={url ? "_blank" : undefined}
            rel="noreferrer"
            className="flex items-center justify-between gap-2 rounded-lg border border-gray-200 px-3 py-2 text-sm hover:bg-gray-50"
          >
            <span className="flex items-center gap-2 min-w-0">
              <FileText className="w-4 h-4 text-blue-600 shrink-0" />
              <span className="truncate">{a.file_name}</span>
            </span>
            <Download className="w-4 h-4 text-gray-400 shrink-0" />
          </a>
        )
      })}
    </div>
  )
}