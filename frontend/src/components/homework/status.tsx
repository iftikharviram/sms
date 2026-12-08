import { Badge } from "@/components/ui/badge"

const statusMap: Record<string, "success" | "warning" | "danger" | "info" | "neutral"> = {
  pending: "neutral",
  active: "info",
  submitted: "info",
  late: "danger",
  checked: "success",
  completed: "success",
  archived: "neutral",
}

export function HomeworkStatusBadge({ status }: { status: string | null | undefined }) {
  if (!status) return null
  const label = status.charAt(0).toUpperCase() + status.slice(1)
  return <Badge variant={statusMap[status] || "neutral"}>{label}</Badge>
}

export function dueLabel(dueDate: string): { text: string; tone: "danger" | "warning" | "success" | "neutral" } {
  const today = new Date()
  today.setHours(0, 0, 0, 0)
  const due = new Date(dueDate)
  due.setHours(0, 0, 0, 0)
  const diff = Math.round((due.getTime() - today.getTime()) / 86400000)
  if (diff < 0) return { text: `Overdue by ${-diff}d`, tone: "danger" }
  if (diff === 0) return { text: "Due Today", tone: "danger" }
  if (diff === 1) return { text: "Due Tomorrow", tone: "warning" }
  return { text: `Due in ${diff} days`, tone: "success" }
}