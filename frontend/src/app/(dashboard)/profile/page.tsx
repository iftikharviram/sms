"use client"

import { useQuery } from "@tanstack/react-query"
import { studentsApi, teachersApi } from "@/lib/api"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import { Spinner } from "@/components/ui/spinner"
import { useAuth } from "@/lib/auth"
import { ChangePasswordCard, LoginCard } from "@/components/profile/profile-cards"
import { FamilyProfile } from "@/components/profile/family-profile"
import type { MyChild, MyClasses, Teacher } from "@/lib/types"
import { Briefcase, GraduationCap, User } from "lucide-react"

/**
 * The self-service corner of the app: your record plus the one thing such a
 * login may always change - its password. Students see their own record,
 * families see every child linked to their login (FamilyProfile), and staff
 * who wander in here still get their account card. Replaces Settings, which
 * students no longer see.
 */
function StudentProfile() {
  const meQ = useQuery({
    queryKey: ["my-student-profile"],
    queryFn: () => studentsApi.me().then((r) => r.data as MyChild),
  })

  const me = meQ.data
  const photo = studentsApi.photoUrl(me?.photo ?? null)

  const rows: Array<{ label: string; value: string }> = [
    { label: "Admission No", value: me?.student_id || "-" },
    { label: "Class", value: me?.class_name || "-" },
    { label: "Section", value: me?.section_name || "-" },
    { label: "Roll No", value: me?.roll_number != null ? String(me.roll_number) : "-" },
    { label: "Status", value: me?.enrollment_status || "-" },
  ]

  return (
    <div className="space-y-6 max-w-3xl">
      <h1 className="text-2xl font-bold">My Profile</h1>

      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <GraduationCap className="w-5 h-5 text-blue-600" />
            <h2 className="font-semibold">Student Record</h2>
          </div>
        </CardHeader>
        <CardContent>
          {meQ.isLoading ? (
            <Spinner />
          ) : (
            <div className="flex flex-col sm:flex-row gap-6">
              <div className="shrink-0">
                {photo ? (
                  // eslint-disable-next-line @next/next/no-img-element
                  <img src={photo} alt="My photo" className="w-24 h-24 rounded-full object-cover border border-gray-200" />
                ) : (
                  <div className="w-24 h-24 rounded-full bg-blue-100 flex items-center justify-center">
                    <User className="w-10 h-10 text-blue-600" />
                  </div>
                )}
              </div>
              <div className="flex-1 space-y-2">
                <p className="text-lg font-semibold text-gray-900">
                  {me ? `${me.first_name} ${me.last_name}` : "-"}
                </p>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-x-6 gap-y-2">
                  {rows.map((r) => (
                    <div key={r.label} className="flex justify-between text-sm border-b border-gray-50 py-1">
                      <span className="text-gray-500">{r.label}</span>
                      <span className="font-medium">{r.value}</span>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          )}
        </CardContent>
      </Card>

      <LoginCard />
      <ChangePasswordCard />
    </div>
  )
}

/**
 * The teacher's own employment record: contact details, joining info and the
 * classes/subjects actually assigned to them. Read-only - staff management
 * stays with the school admin.
 */
function TeacherProfile() {
  const meQ = useQuery({
    queryKey: ["teachers", "me"],
    queryFn: () => teachersApi.me().then((r) => r.data as Teacher),
  })
  const classesQ = useQuery({
    queryKey: ["teachers", "my-classes"],
    queryFn: () => teachersApi.myClasses().then((r) => r.data as MyClasses),
  })

  const me = meQ.data
  const rows: Array<{ label: string; value: string }> = [
    { label: "Employee ID", value: me?.employee_id || "-" },
    { label: "Phone", value: me?.phone || "-" },
    { label: "WhatsApp", value: me?.whatsapp || "-" },
    { label: "Email", value: me?.email || "-" },
    { label: "Qualification", value: me?.qualification || "-" },
    { label: "Experience", value: me?.experience || "-" },
    { label: "Joined", value: me?.joining_date || "-" },
    { label: "Employment status", value: me?.employment_status || "-" },
  ]

  return (
    <div className="space-y-6 max-w-3xl">
      <h1 className="text-2xl font-bold">My Profile</h1>

      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <User className="w-5 h-5 text-blue-600" />
            <h2 className="font-semibold">Employment Details</h2>
          </div>
        </CardHeader>
        <CardContent>
          {meQ.isLoading ? (
            <Spinner />
          ) : (
            <div className="space-y-2">
              <p className="text-lg font-semibold text-gray-900">
                {me ? `${me.first_name} ${me.last_name}` : "-"}
              </p>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-x-6 gap-y-2">
                {rows.map((r) => (
                  <div key={r.label} className="flex justify-between text-sm border-b border-gray-50 py-1">
                    <span className="text-gray-500">{r.label}</span>
                    <span className="font-medium">{r.value}</span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <Briefcase className="w-5 h-5 text-indigo-600" />
            <h2 className="font-semibold">Assigned Classes & Subjects</h2>
          </div>
        </CardHeader>
        <CardContent>
          {classesQ.isLoading ? (
            <Spinner />
          ) : classesQ.data && classesQ.data.sections.length ? (
            <div className="space-y-3">
              {classesQ.data.sections.map((section) => (
                <div key={section.section_id} className="flex flex-wrap items-center gap-2 text-sm border-b border-gray-50 pb-2">
                  <span className="font-medium">
                    {section.class_name} - {section.section_name}
                  </span>
                  <span className="text-gray-400">· {section.student_count} students</span>
                  <span className="text-gray-500">
                    · {section.subjects.map((s) => s.subject_name).join(", ") || "no subjects"}
                  </span>
                </div>
              ))}
            </div>
          ) : (
            <p className="text-sm text-gray-400">No classes assigned yet.</p>
          )}
        </CardContent>
      </Card>

      <LoginCard />
      <ChangePasswordCard />
    </div>
  )
}

export default function ProfilePage() {
  const { user, loading } = useAuth()
  if (loading) return <Spinner />

  const role = user?.role?.name
  if (role === "Parent") return <FamilyProfile />
  if (role === "Teacher") return <TeacherProfile />
  if (role !== "Student") {
    return (
      <div className="space-y-6 max-w-3xl">
        <h1 className="text-2xl font-bold">My Profile</h1>
        <LoginCard />
        <ChangePasswordCard />
      </div>
    )
  }
  return <StudentProfile />
}
