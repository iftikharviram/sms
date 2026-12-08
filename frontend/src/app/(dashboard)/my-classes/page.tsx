"use client"

import { useState } from "react"
import Link from "next/link"
import { useQuery } from "@tanstack/react-query"
import { studentsApi, teachersApi } from "@/lib/api"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { PermissionGate } from "@/components/permission-gate"
import type { MyClasses, Student } from "@/lib/types"
import { BookOpen, School, Users } from "lucide-react"

/**
 * A teacher's home base: the classes and sections they were actually assigned,
 * how strong each one is, which subjects they teach there - and from there the
 * student list (contact details included) with a link to each profile.
 */
function MyClassesView() {
  const [activeSection, setActiveSection] = useState<number | null>(null)

  const myClassesQ = useQuery({
    queryKey: ["teachers", "my-classes"],
    queryFn: () => teachersApi.myClasses().then((r) => r.data as MyClasses),
  })

  const studentsQ = useQuery({
    queryKey: ["students", "section", activeSection],
    queryFn: () => studentsApi.list({ section_id: activeSection!, limit: 200 }).then((r) => r.data as Student[]),
    enabled: activeSection !== null,
  })

  if (myClassesQ.isLoading) return <Spinner />

  const data = myClassesQ.data
  if (!data || data.sections.length === 0) {
    return (
      <Card>
        <CardContent className="py-12 text-center">
          <School className="w-10 h-10 mx-auto text-gray-300" />
          <p className="mt-3 text-sm text-gray-500">
            No classes are assigned to you yet - ask the school admin to assign your subjects.
          </p>
        </CardContent>
      </Card>
    )
  }

  const students = studentsQ.data ?? []

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap gap-4">
        <Card className="flex-1 min-w-[160px]">
          <CardContent className="flex items-center gap-3 py-4">
            <div className="bg-blue-500 p-2.5 rounded-lg">
              <School className="w-4 h-4 text-white" />
            </div>
            <div>
              <p className="text-xl font-bold">{data.total_sections}</p>
              <p className="text-xs text-gray-500">Assigned sections</p>
            </div>
          </CardContent>
        </Card>
        <Card className="flex-1 min-w-[160px]">
          <CardContent className="flex items-center gap-3 py-4">
            <div className="bg-green-500 p-2.5 rounded-lg">
              <Users className="w-4 h-4 text-white" />
            </div>
            <div>
              <p className="text-xl font-bold">{data.total_students}</p>
              <p className="text-xs text-gray-500">Students in those classes</p>
            </div>
          </CardContent>
        </Card>
        <Card className="flex-1 min-w-[160px]">
          <CardContent className="flex items-center gap-3 py-4">
            <div className="bg-purple-500 p-2.5 rounded-lg">
              <BookOpen className="w-4 h-4 text-white" />
            </div>
            <div>
              <p className="text-xl font-bold">
                {new Set(data.sections.flatMap((s) => s.subjects.map((x) => x.subject_id))).size}
              </p>
              <p className="text-xs text-gray-500">Subjects taught</p>
            </div>
          </CardContent>
        </Card>
      </div>

      <div className="grid sm:grid-cols-2 xl:grid-cols-3 gap-4">
        {data.sections.map((section) => (
          <Card
            key={section.section_id}
            className={activeSection === section.section_id ? "border-blue-400 ring-1 ring-blue-200" : ""}
          >
            <CardHeader className="flex flex-row items-start justify-between gap-2">
              <div>
                <h2 className="font-semibold">
                  {section.class_name} - {section.section_name}
                </h2>
                <p className="text-xs text-gray-500 mt-0.5">{section.student_count} students</p>
              </div>
              <Badge variant="info">{section.subjects.length} subject{section.subjects.length === 1 ? "" : "s"}</Badge>
            </CardHeader>
            <CardContent className="space-y-3">
              <div className="flex flex-wrap gap-1.5">
                {section.subjects.length ? (
                  section.subjects.map((subject) => (
                    <span
                      key={subject.subject_id}
                      className="inline-flex items-center rounded-full bg-gray-100 px-2 py-0.5 text-xs text-gray-700"
                    >
                      {subject.subject_name}
                      {subject.periods_per_week ? ` · ${subject.periods_per_week}/wk` : ""}
                    </span>
                  ))
                ) : (
                  <span className="text-xs text-gray-400">No subject attached yet</span>
                )}
              </div>
              <button
                onClick={() => setActiveSection(activeSection === section.section_id ? null : section.section_id)}
                className="w-full rounded-lg border border-gray-300 px-3 py-1.5 text-sm font-medium text-gray-700 hover:bg-gray-50 cursor-pointer"
              >
                {activeSection === section.section_id ? "Hide students" : "View students"}
              </button>
            </CardContent>
          </Card>
        ))}
      </div>

      {activeSection !== null && (
        <Card>
          <CardHeader>
            <div className="flex items-center justify-between">
              <h2 className="font-semibold">
                Students of {data.sections.find((s) => s.section_id === activeSection)?.class_name} -{" "}
                {data.sections.find((s) => s.section_id === activeSection)?.section_name}
              </h2>
              <Link href="/performance" className="text-sm text-blue-600 hover:underline">
                Performance view
              </Link>
            </div>
          </CardHeader>
          <CardContent className="p-0">
            {studentsQ.isLoading ? (
              <div className="py-8">
                <Spinner />
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="text-left text-gray-500 border-b">
                      <th className="px-4 py-2 font-medium">Student</th>
                      <th className="px-4 py-2 font-medium">Admission No</th>
                      <th className="px-4 py-2 font-medium">Roll No</th>
                      <th className="px-4 py-2 font-medium">Father / Contact</th>
                      <th className="px-4 py-2 font-medium">Status</th>
                      <th className="px-4 py-2 font-medium" />
                    </tr>
                  </thead>
                  <tbody>
                    {students.map((student) => (
                      <tr key={student.id} className="border-b last:border-0 hover:bg-gray-50">
                        <td className="px-4 py-2.5 font-medium">
                          {student.first_name} {student.last_name}
                        </td>
                        <td className="px-4 py-2.5">{student.student_id}</td>
                        <td className="px-4 py-2.5">{student.roll_number ?? "-"}</td>
                        <td className="px-4 py-2.5 text-gray-500">
                          {student.father_name || "-"}
                          {student.father_phone ? ` · ${student.father_phone}` : ""}
                        </td>
                        <td className="px-4 py-2.5">
                          <Badge variant={student.enrollment_status === "active" ? "success" : "warning"}>
                            {student.enrollment_status}
                          </Badge>
                        </td>
                        <td className="px-4 py-2.5 text-right">
                          <Link href={`/students/${student.id}`} className="text-blue-600 hover:underline text-xs">
                            View profile
                          </Link>
                        </td>
                      </tr>
                    ))}
                    {students.length === 0 && (
                      <tr>
                        <td colSpan={6} className="px-4 py-6 text-center text-gray-400">
                          No students in this section
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            )}
          </CardContent>
        </Card>
      )}
    </div>
  )
}

export default function MyClassesPage() {
  return (
    <PermissionGate codename="view_teacher">
      <div className="space-y-6">
        <div>
          <h1 className="text-2xl font-bold">My Classes & Students</h1>
          <p className="text-sm text-gray-500 mt-1">
            Only the classes and sections assigned to you - with their strength and your subjects.
          </p>
        </div>
        <MyClassesView />
      </div>
    </PermissionGate>
  )
}
