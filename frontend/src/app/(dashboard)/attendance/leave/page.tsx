"use client"

import { useAuth } from "@/lib/auth"
import { ParentLeavePortal } from "@/components/attendance/parent-leave-portal"
import { StudentLeavePortal } from "@/components/attendance/student-leave-portal"
import { TeacherLeaveManager } from "@/components/attendance/teacher-leave-manager"
import { Spinner } from "@/components/ui/spinner"

function LeavePageInner() {
  const { user, loading } = useAuth()
  if (loading) return <Spinner />
  if (user?.role?.name === "Student") return <StudentLeavePortal />
  if (user?.role?.name === "Parent") return <ParentLeavePortal />
  return <TeacherLeaveManager />
}

export default function LeavePage() {
  return <LeavePageInner />
}
