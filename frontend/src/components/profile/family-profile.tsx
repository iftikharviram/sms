"use client"

import { useQuery } from "@tanstack/react-query"
import { studentsApi } from "@/lib/api"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import { Spinner } from "@/components/ui/spinner"
import { Badge } from "@/components/ui/badge"
import { ChangePasswordCard, LoginCard } from "@/components/profile/profile-cards"
import type { MyChild } from "@/lib/types"
import { Users } from "lucide-react"

/**
 * The family/parent side of the profile: the family's own login plus every
 * child it can see - one place to check who is linked to this account before
 * jumping into homework, attendance, results, timetable or fees.
 */
export function FamilyProfile() {
  const childrenQ = useQuery({
    queryKey: ["my-children"],
    queryFn: () => studentsApi.myChildren().then((r) => r.data as MyChild[]),
  })

  const children: MyChild[] = childrenQ.data ?? []

  return (
    <div className="space-y-6 max-w-3xl">
      <div>
        <h1 className="text-2xl font-bold">My Profile</h1>
        <p className="text-sm text-gray-500 mt-1">
          One family login opens every child&apos;s records: homework, leave, attendance, results, timetable and fees.
        </p>
      </div>

      <Card>
        <CardHeader className="flex flex-row items-center justify-between">
          <div className="flex items-center gap-2">
            <Users className="w-5 h-5 text-blue-600" />
            <h2 className="font-semibold">My Children</h2>
          </div>
          <span className="text-xs text-gray-500">{children.length} linked</span>
        </CardHeader>
        <CardContent className="p-0">
          {childrenQ.isLoading ? (
            <div className="py-8">
              <Spinner />
            </div>
          ) : children.length === 0 ? (
            <p className="py-8 text-center text-sm text-gray-400">
              No children are linked to this login yet - ask the school admin.
            </p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-left text-gray-500 border-b">
                    <th className="px-4 py-2 font-medium">Student</th>
                    <th className="px-4 py-2 font-medium">Admission No</th>
                    <th className="px-4 py-2 font-medium">Class</th>
                    <th className="px-4 py-2 font-medium">Roll No</th>
                    <th className="px-4 py-2 font-medium">Status</th>
                  </tr>
                </thead>
                <tbody>
                  {children.map((child) => {
                    const photo = studentsApi.photoUrl(child.photo ?? null)
                    return (
                      <tr key={child.id} className="border-b last:border-0 hover:bg-gray-50">
                        <td className="px-4 py-3 whitespace-nowrap">
                          <div className="flex items-center gap-3">
                            {photo ? (
                              // eslint-disable-next-line @next/next/no-img-element
                              <img src={photo} alt="" className="w-8 h-8 rounded-full object-cover border border-gray-200" />
                            ) : (
                              <div className="w-8 h-8 rounded-full bg-blue-100 flex items-center justify-center text-xs font-semibold text-blue-700">
                                {(child.first_name || "?").charAt(0)}
                              </div>
                            )}
                            <span className="font-medium">
                              {child.first_name} {child.last_name}
                            </span>
                          </div>
                        </td>
                        <td className="px-4 py-3">{child.student_id}</td>
                        <td className="px-4 py-3">
                          {child.class_name || "-"}
                          {child.section_name ? ` - ${child.section_name}` : ""}
                        </td>
                        <td className="px-4 py-3">{child.roll_number ?? "-"}</td>
                        <td className="px-4 py-3">
                          <Badge variant={child.enrollment_status === "active" ? "success" : "warning"}>
                            {child.enrollment_status}
                          </Badge>
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>

      <LoginCard />
      <ChangePasswordCard />
    </div>
  )
}
