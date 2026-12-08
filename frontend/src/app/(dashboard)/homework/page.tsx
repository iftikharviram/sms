"use client"

import { useAuth } from "@/lib/auth"
import { TeacherHomeworks } from "@/components/homework/teacher-homeworks"
import { StudentHomeworks } from "@/components/homework/student-homeworks"
import { ParentHomeworks } from "@/components/homework/parent-homeworks"
import { Spinner } from "@/components/ui/spinner"
import { PermissionGate } from "@/components/permission-gate"

function HomeworkPageInner() {
  const { user, loading } = useAuth()
  if (loading) return <Spinner />
  const role = user?.role?.name
  if (role === "Parent") return <ParentHomeworks />
  // Students get their own homework, grouped subject by subject.
  if (role === "Student") return <StudentHomeworks />
  return <TeacherHomeworks />
}

export default function HomeworkPage() {
  return (
    <PermissionGate codename="view_homework" allowSelfService>
      <HomeworkPageInner />
    </PermissionGate>
  )
}
