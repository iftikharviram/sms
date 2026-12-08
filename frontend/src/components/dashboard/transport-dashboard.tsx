"use client"

import Link from "next/link"
import { useQuery } from "@tanstack/react-query"
import { transportApi } from "@/lib/api"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { formatCurrency, formatDate } from "@/lib/utils"
import type { TransportDashboard as TransportDashboardData } from "@/lib/types"
import {
  AlertTriangle,
  Bus,
  CalendarCheck,
  CheckCircle2,
  IdCard,
  MapPin,
  Megaphone,
  Route,
  Truck,
  Users,
  Wrench,
} from "lucide-react"

/** The six jobs the fleet starts from the dashboard. */
const QUICK_ACTIONS = [
  { key: "route", label: "New route", href: "/transport", icon: Route },
  { key: "vehicle", label: "Add vehicle", href: "/transport", icon: Truck },
  { key: "driver", label: "Add driver", href: "/transport/drivers", icon: IdCard },
  { key: "maintenance", label: "Book maintenance", href: "/transport/maintenance", icon: Wrench },
  { key: "attendance", label: "Mark attendance", href: "/transport/attendance", icon: CalendarCheck },
  { key: "fees", label: "Transport fees", href: "/transport/fees", icon: Bus },
]

/**
 * The Transport Manager's landing page: the fleet at a glance. What runs
 * today, what it earns, what needs work, and which seats are taken.
 *
 * Everything here is read-only - each number links to the page that does the
 * actual work, and money, users, settings, promotions and exams are not part
 * of this screen at all.
 */
export function TransportDashboard() {
  const { data, isLoading, isError } = useQuery({
    queryKey: ["transport-dashboard"],
    queryFn: () => transportApi.dashboard().then((r) => r.data as TransportDashboardData),
    refetchOnWindowFocus: false,
  })

  if (isLoading && !data) return <Spinner />
  if (isError || !data) {
    return (
      <Card>
        <CardContent className="py-10 text-center text-sm text-gray-500">
          The fleet dashboard could not be loaded yet - try refreshing.
        </CardContent>
      </Card>
    )
  }

  const k = data.kpis
  const stats = [
    { label: "Routes", value: k.routes, icon: Route, color: "bg-blue-500", href: "/transport" },
    { label: "Stops", value: k.stops, icon: MapPin, color: "bg-cyan-500", href: "/transport" },
    { label: "Vehicles", value: k.vehicles, icon: Truck, color: "bg-purple-500", href: "/transport" },
    { label: "Active Drivers", value: k.drivers_active, icon: IdCard, color: "bg-emerald-500", href: "/transport/drivers" },
    {
      label: "Students Riding",
      value: k.students_on_transport,
      icon: Users,
      color: "bg-indigo-500",
      href: "/transport/fees",
    },
    {
      label: "Open Maintenance",
      value: k.maintenance_open,
      icon: Wrench,
      color: "bg-amber-500",
      href: "/transport/maintenance",
    },
    {
      label: "Maintenance Due",
      value: k.maintenance_due,
      icon: AlertTriangle,
      color: "bg-rose-500",
      href: "/transport/maintenance",
    },
    {
      label: "Marked Today",
      value: k.attendance_today,
      icon: CalendarCheck,
      color: "bg-green-500",
      href: "/transport/attendance",
    },
  ]

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-gray-900">Transport</h1>
          <p className="text-sm text-gray-500 mt-1">
            {k.assignments_active > 0
              ? `${k.assignments_active} active assignment${k.assignments_active === 1 ? "" : "s"} across ${k.routes} route${k.routes === 1 ? "" : "s"}`
              : "No students are riding yet - assign a route to start the bus sheet"}
          </p>
        </div>
        <Badge variant="info">Transport Manager</Badge>
      </div>

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        {stats.map((s) => (
          <Link key={s.label} href={s.href}>
            <Card className="hover:shadow-sm transition-shadow h-full">
              <CardContent className="flex items-center gap-3 py-4">
                <div className={`${s.color} p-2.5 rounded-lg shrink-0`}>
                  <s.icon className="w-4 h-4 text-white" />
                </div>
                <div className="min-w-0">
                  <p className="text-lg font-bold leading-tight">{s.value}</p>
                  <p className="text-xs text-gray-500">{s.label}</p>
                </div>
              </CardContent>
            </Card>
          </Link>
        ))}
      </div>

      <div className="grid grid-cols-2 lg:grid-cols-3 gap-6">
        <Card>
          <CardHeader>
            <div className="flex items-center gap-2">
              <Bus className="w-5 h-5 text-blue-600" />
              <h2 className="font-semibold">Monthly Transport Revenue</h2>
            </div>
          </CardHeader>
          <CardContent className="space-y-1">
            <p className="text-2xl sm:text-3xl font-bold text-blue-700">{formatCurrency(data.monthly_fee_total)}</p>
            <p className="text-xs text-gray-500">
              Scheduled across {k.students_on_transport} rider{k.students_on_transport === 1 ? "" : "s"} - written into
              each student&apos;s fee challan
            </p>
            <Link href="/transport/fees" className="inline-block text-sm text-blue-600 hover:underline pt-2">
              Review fee assignments
            </Link>
          </CardContent>
        </Card>

        <Card className="lg:col-span-2">
          <CardHeader>
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Truck className="w-5 h-5 text-purple-600" />
                <h2 className="font-semibold">Vehicle Load</h2>
              </div>
              <Link href="/transport" className="text-sm text-blue-600 hover:underline">
                View fleet
              </Link>
            </div>
          </CardHeader>
          <CardContent>
            {data.vehicle_load.length ? (
              <div className="space-y-3">
                {data.vehicle_load.map((v) => {
                  const pct = Math.min(100, Math.round(((v.capacity ? v.assigned / v.capacity : 0) as number) * 100))
                  const full = !!v.capacity && v.assigned >= v.capacity
                  return (
                    <div key={v.vehicle_id} className="flex items-center gap-3">
                      <span className="text-sm font-mono font-medium w-28 shrink-0">{v.registration_no}</span>
                      <div className="flex-1 bg-gray-100 rounded-full h-2.5 overflow-hidden">
                        <div
                          className={`h-2.5 rounded-full ${full ? "bg-rose-500" : "bg-blue-500"}`}
                          style={{ width: `${v.capacity ? pct : Math.min(100, v.assigned * 10)}%` }}
                        />
                      </div>
                      <span className="text-xs text-gray-500 w-20 text-right shrink-0">
                        {v.assigned}/{v.capacity ?? "∞"} seats
                      </span>
                    </div>
                  )
                })}
              </div>
            ) : (
              <p className="text-sm text-gray-400 py-6 text-center">No vehicles registered yet</p>
            )}
            <p className="text-xs text-gray-400 pt-2 flex items-center gap-1">
              <span className="w-2 h-2 rounded-full bg-rose-500 inline-block" /> full bus
              <span className="w-2 h-2 rounded-full bg-blue-500 inline-block ml-2" /> seats free
            </p>
          </CardContent>
        </Card>
      </div>

      <div className="grid lg:grid-cols-3 gap-6">
        <Card>
          <CardHeader>
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Wrench className="w-5 h-5 text-amber-600" />
                <h2 className="font-semibold">Maintenance Due</h2>
              </div>
              <Link href="/transport/maintenance" className="text-sm text-blue-600 hover:underline">
                View all
              </Link>
            </div>
          </CardHeader>
          <CardContent>
            {data.due_maintenance.length ? (
              <div className="space-y-2">
                {data.due_maintenance.map((m) => (
                  <div key={m.id} className="flex items-center justify-between gap-3 p-3 rounded-lg border border-gray-100">
                    <div className="min-w-0">
                      <p className="text-sm font-medium truncate">
                        {m.vehicle_registration || "Vehicle"} · {m.maintenance_type.replace("_", " ")}
                      </p>
                      <p className="text-xs text-gray-500 truncate">
                        {m.vendor || m.description || "workshop"} · due {formatDate(m.next_due_date)}
                      </p>
                    </div>
                    <Badge variant={m.status === "in_progress" ? "warning" : "info"}>{m.status.replace("_", " ")}</Badge>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-sm text-gray-400 py-6 text-center">Nothing due - the fleet is healthy</p>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Users className="w-5 h-5 text-indigo-600" />
                <h2 className="font-semibold">Recent Assignments</h2>
              </div>
              <Link href="/transport" className="text-sm text-blue-600 hover:underline">
                View all
              </Link>
            </div>
          </CardHeader>
          <CardContent>
            {data.recent_assignments.length ? (
              <div className="space-y-2">
                {data.recent_assignments.map((a) => (
                  <div key={a.id} className="flex items-center justify-between gap-3 p-3 rounded-lg border border-gray-100">
                    <div className="min-w-0">
                      <p className="text-sm font-medium truncate">{a.student_name}</p>
                      <p className="text-xs text-gray-500 truncate">
                        {a.route_name}
                        {a.stop_name ? ` · ${a.stop_name}` : ""}
                        {a.vehicle_registration ? ` · ${a.vehicle_registration}` : ""}
                      </p>
                    </div>
                    <span className="text-sm font-medium shrink-0">{formatCurrency(a.monthly_fee)}</span>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-sm text-gray-400 py-6 text-center">No students assigned yet</p>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <div className="flex items-center gap-2">
              <Megaphone className="w-5 h-5 text-purple-600" />
              <h2 className="font-semibold">Quick Actions</h2>
            </div>
          </CardHeader>
          <CardContent className="flex flex-col gap-2">
            {QUICK_ACTIONS.map((a) => (
              <Link
                key={a.key}
                href={a.href}
                className="flex items-center gap-2 rounded-lg border border-gray-300 bg-white px-3 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50 transition-colors"
              >
                <a.icon className="w-4 h-4 text-gray-500" />
                {a.label}
              </Link>
            ))}
          </CardContent>
        </Card>
      </div>

      <p className="flex items-center gap-2 text-xs text-gray-400">
        <CheckCircle2 className="w-3.5 h-3.5" />
        Notices are readable from this desk; salaries, fees collection, users, school settings and admission approvals
        stay with their own desks.
      </p>
    </div>
  )
}
