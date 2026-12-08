"use client"

import { useQuery } from "@tanstack/react-query"
import { employeeApi } from "@/lib/api"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { formatCurrency, formatDate } from "@/lib/utils"
import type { EmployeeSalary } from "@/lib/types"
import { Banknote, Lock, ShieldCheck } from "lucide-react"

const MONTHS = [
  "January", "February", "March", "April", "May", "June",
  "July", "August", "September", "October", "November", "December",
]

/**
 * My Salary & Payslips: the teacher's OWN payslips only. The backend forces
 * teacher_id to the login's own profile for non-admin callers, so even a
 * hand-crafted teacher_id query param cannot reach a colleague's salary.
 */
export default function MySalaryPage() {
  const salariesQ = useQuery({
    queryKey: ["my-salaries"],
    queryFn: () => employeeApi.salaries.list({ limit: 120 }).then((r) => r.data as EmployeeSalary[]),
  })

  const salaries = (salariesQ.data ?? []).sort((a, b) =>
    b.year - a.year || b.month - a.month
  )

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold">My Salary & Payslips</h1>
        <p className="text-sm text-gray-500 mt-1">
          Your own salary history - nobody else&apos;s, and no salary controls.
        </p>
      </div>

      <div className="flex items-center gap-2 rounded-lg border border-green-200 bg-green-50 px-4 py-3 text-sm text-green-800">
        <ShieldCheck className="w-4 h-4 shrink-0" />
        <span>Confidential: this view is scoped to your own record on the server.</span>
      </div>

      {salariesQ.isLoading ? (
        <Spinner />
      ) : salaries.length === 0 ? (
        <Card>
          <CardContent className="py-12 text-center">
            <Banknote className="w-10 h-10 mx-auto text-gray-300" />
            <p className="mt-3 text-sm text-gray-500">
              No salary slips have been generated yet - the school admin calculates them monthly.
            </p>
          </CardContent>
        </Card>
      ) : (
        <div className="grid sm:grid-cols-2 xl:grid-cols-3 gap-4">
          {salaries.map((slip) => (
            <Card key={slip.id}>
              <CardHeader className="flex flex-row items-start justify-between gap-2">
                <div>
                  <h2 className="font-semibold">
                    {MONTHS[slip.month - 1]} {slip.year}
                  </h2>
                  <p className="text-xs text-gray-500 mt-0.5">
                    Net pay · {slip.present_days}/{slip.total_working_days} days present
                  </p>
                </div>
                <Badge variant={slip.is_finalized ? "success" : "warning"}>
                  {slip.is_finalized ? "Final" : "Draft"}
                </Badge>
              </CardHeader>
              <CardContent className="space-y-2 text-sm">
                <div className="flex justify-between">
                  <span className="text-gray-500">Gross salary</span>
                  <span className="font-medium">{formatCurrency(slip.gross_salary)}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-gray-500">Allowances</span>
                  <span className="text-green-600">+{formatCurrency(slip.total_allowances)}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-gray-500">Deductions</span>
                  <span className="text-red-600">-{formatCurrency(slip.total_deductions)}</span>
                </div>
                <div className="flex justify-between border-t border-gray-100 pt-2">
                  <span className="font-medium">Net salary</span>
                  <span className="font-bold text-blue-700">{formatCurrency(slip.net_salary)}</span>
                </div>
                <div className="flex items-center gap-1.5 pt-1 text-xs text-gray-400">
                  <Lock className="w-3 h-3" />
                  {slip.is_finalized
                    ? `Finalized · updated ${formatDate(slip.updated_at)}`
                    : "Draft - not yet finalized by admin"}
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      )}
    </div>
  )
}
