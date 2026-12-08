"use client"

import Link from "next/link"
import { useQuery } from "@tanstack/react-query"
import { receptionApi } from "@/lib/api"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { formatDate, formatTime } from "@/lib/utils"
import type { ReceptionDashboard } from "@/lib/types"
import {
  Building2,
  CalendarClock,
  CheckCircle2,
  ClipboardCheck,
  DoorOpen,
  HeartHandshake,
  Megaphone,
  PhoneCall,
  PhoneIncoming,
  PhoneOutgoing,
  UserPlus,
  Users,
} from "lucide-react"

/** The six jobs the front desk starts from the dashboard. */
const QUICK_ACTIONS = [
  { key: "visitor", label: "Log a visitor", href: "/front-desk", icon: DoorOpen },
  { key: "call", label: "Log a phone call", href: "/phone-calls", icon: PhoneCall },
  { key: "appointment", label: "Book an appointment", href: "/appointments", icon: CalendarClock },
  { key: "parent-inquiry", label: "Record a parent inquiry", href: "/parent-inquiries", icon: HeartHandshake },
  { key: "student", label: "Look up a student", href: "/student-search", icon: Users },
  { key: "lead", label: "Record an admission inquiry", href: "/admission-inquiries", icon: UserPlus },
]

/**
 * The receptionist's landing page: the desk at a glance. Who is standing in
 * the lobby right now, what the phone did today, what was promised for the
 * days ahead, and the queues of parent and admission inquiries still open.
 *
 * Everything here is read-only - each number links to the page that does the
 * actual logging, and money, users, settings, promotions and exams are not
 * part of this screen at all.
 */
export function ReceptionistDashboard() {
  const { data, isLoading, isError } = useQuery({
    queryKey: ["reception-dashboard"],
    queryFn: () => receptionApi.dashboard().then((r) => r.data as ReceptionDashboard),
    refetchOnWindowFocus: false,
  })

  if (isLoading && !data) return <Spinner />
  if (isError || !data) {
    return (
      <Card>
        <CardContent className="py-10 text-center text-sm text-gray-500">
          The front-desk dashboard could not be loaded yet - try refreshing.
        </CardContent>
      </Card>
    )
  }

  const k = data.kpis
  const stats = [
    { label: "Visitors Today", value: k.visitors_today, icon: Building2, color: "bg-blue-500", href: "/front-desk" },
    { label: "Still On Site", value: k.visitors_on_site, icon: DoorOpen, color: "bg-cyan-500", href: "/front-desk" },
    { label: "Calls Today", value: k.calls_today, icon: PhoneCall, color: "bg-green-500", href: "/phone-calls" },
    { label: "Appointments Today", value: k.appointments_today, icon: CalendarClock, color: "bg-purple-500", href: "/appointments" },
    { label: "Upcoming Appointments", value: k.appointments_pending, icon: ClipboardCheck, color: "bg-amber-500", href: "/appointments" },
    { label: "Open Parent Inquiries", value: k.parent_inquiries_open, icon: HeartHandshake, color: "bg-rose-500", href: "/parent-inquiries" },
    { label: "Open Admission Inquiries", value: k.admission_inquiries_open, icon: UserPlus, color: "bg-indigo-500", href: "/admission-inquiries" },
    { label: "Incoming Calls Today", value: k.calls_incoming, icon: PhoneIncoming, color: "bg-emerald-500", href: "/phone-calls" },
  ]

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-gray-900">Front Desk</h1>
          <p className="text-sm text-gray-500 mt-1">
            {k.visitors_on_site > 0
              ? `${k.visitors_on_site} visitor${k.visitors_on_site === 1 ? "" : "s"} on site right now`
              : k.appointments_pending > 0
                ? `${k.appointments_pending} appointment${k.appointments_pending === 1 ? "" : "s"} still to come`
                : "The lobby is clear - log the next walk-in as they arrive"}
          </p>
        </div>
        <Badge variant="info">Receptionist</Badge>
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

      <div className="grid lg:grid-cols-3 gap-6">
        <Card className="lg:col-span-2">
          <CardHeader>
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <DoorOpen className="w-5 h-5 text-blue-600" />
                <h2 className="font-semibold">Latest Visitors</h2>
              </div>
              <Link href="/front-desk" className="text-sm text-blue-600 hover:underline">
                View all
              </Link>
            </div>
          </CardHeader>
          <CardContent>
            {data.recent_visitors.length ? (
              <div className="space-y-2">
                {data.recent_visitors.map((v) => (
                  <div
                    key={v.id}
                    className="flex items-center justify-between gap-3 p-3 rounded-lg border border-gray-100"
                  >
                    <div className="min-w-0">
                      <p className="text-sm font-medium truncate">{v.visitor_name}</p>
                      <p className="text-xs text-gray-500 truncate">
                        {v.purpose}
                        {v.person_to_meet ? ` · to see ${v.person_to_meet}` : ""}
                        {v.student_name ? ` · ${v.student_name}` : ""}
                      </p>
                    </div>
                    <div className="flex items-center gap-2 shrink-0">
                      <span className="text-xs text-gray-400">{formatTime(v.checked_in_at)}</span>
                      <Badge variant={v.checked_out_at ? "neutral" : "success"}>
                        {v.checked_out_at ? "left" : "on site"}
                      </Badge>
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-sm text-gray-400 py-6 text-center">Nobody has checked in yet today</p>
            )}
          </CardContent>
        </Card>

        <div className="space-y-6">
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

          <Card>
            <CardHeader>
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <CalendarClock className="w-5 h-5 text-amber-600" />
                  <h2 className="font-semibold">Upcoming Appointments</h2>
                </div>
                <Link href="/appointments" className="text-sm text-blue-600 hover:underline">
                  View all
                </Link>
              </div>
            </CardHeader>
            <CardContent>
              {data.upcoming_appointments.length ? (
                <div className="space-y-2">
                  {data.upcoming_appointments.map((a) => (
                    <div key={a.id} className="flex items-center justify-between gap-3 p-2 rounded-lg hover:bg-gray-50">
                      <div className="min-w-0">
                        <p className="text-sm font-medium truncate">{a.title}</p>
                        <p className="text-xs text-gray-500 truncate">
                          {a.person_name} · {formatDate(a.appointment_date)}
                          {a.start_time ? ` · ${a.start_time}` : ""}
                        </p>
                      </div>
                      <Badge variant="warning">scheduled</Badge>
                    </div>
                  ))}
                </div>
              ) : (
                <p className="text-sm text-gray-400 py-4 text-center">No appointments booked</p>
              )}
            </CardContent>
          </Card>
        </div>
      </div>

      <div className="grid lg:grid-cols-3 gap-6">
        <Card>
          <CardHeader>
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <PhoneCall className="w-5 h-5 text-green-600" />
                <h2 className="font-semibold">Latest Calls</h2>
              </div>
              <Link href="/phone-calls" className="text-sm text-blue-600 hover:underline">
                View all
              </Link>
            </div>
          </CardHeader>
          <CardContent>
            {data.recent_calls.length ? (
              <div className="space-y-2">
                {data.recent_calls.map((c) => (
                  <div key={c.id} className="flex items-center justify-between gap-3 p-2 rounded-lg hover:bg-gray-50">
                    <div className="flex items-center gap-2 min-w-0">
                      {c.direction === "incoming" ? (
                        <PhoneIncoming className="w-4 h-4 text-green-600 shrink-0" />
                      ) : (
                        <PhoneOutgoing className="w-4 h-4 text-blue-600 shrink-0" />
                      )}
                      <div className="min-w-0">
                        <p className="text-sm font-medium truncate">{c.caller_name || c.phone}</p>
                        <p className="text-xs text-gray-500 truncate">{c.topic || c.phone}</p>
                      </div>
                    </div>
                    <span className="text-xs text-gray-400 shrink-0">{formatTime(c.called_at)}</span>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-sm text-gray-400 py-6 text-center">No calls logged yet</p>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <HeartHandshake className="w-5 h-5 text-rose-600" />
                <h2 className="font-semibold">Open Parent Inquiries</h2>
              </div>
              <Link href="/parent-inquiries" className="text-sm text-blue-600 hover:underline">
                View all
              </Link>
            </div>
          </CardHeader>
          <CardContent>
            {data.open_parent_inquiries.length ? (
              <div className="space-y-2">
                {data.open_parent_inquiries.map((i) => (
                  <div key={i.id} className="flex items-center justify-between gap-3 p-2 rounded-lg hover:bg-gray-50">
                    <div className="min-w-0">
                      <p className="text-sm font-medium truncate">{i.subject}</p>
                      <p className="text-xs text-gray-500 truncate">
                        {i.parent_name || i.student_name || i.phone || "walk-in"}
                      </p>
                    </div>
                    <Badge variant={i.status === "follow_up" ? "warning" : "info"}>{i.status.replace("_", " ")}</Badge>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-sm text-gray-400 py-6 text-center">No open parent inquiries</p>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <UserPlus className="w-5 h-5 text-indigo-600" />
                <h2 className="font-semibold">Open Admission Inquiries</h2>
              </div>
              <Link href="/admission-inquiries" className="text-sm text-blue-600 hover:underline">
                View all
              </Link>
            </div>
          </CardHeader>
          <CardContent>
            {data.open_admission_inquiries.length ? (
              <div className="space-y-2">
                {data.open_admission_inquiries.map((i) => (
                  <div key={i.id} className="flex items-center justify-between gap-3 p-2 rounded-lg hover:bg-gray-50">
                    <div className="min-w-0">
                      <p className="text-sm font-medium truncate">{i.student_name}</p>
                      <p className="text-xs text-gray-500 truncate">
                        {i.guardian_name || i.contact_number || "lead"}
                      </p>
                    </div>
                    <Badge variant={i.status === "new" ? "info" : "warning"}>{i.status.replace("_", " ")}</Badge>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-sm text-gray-400 py-6 text-center">No open admission inquiries</p>
            )}
          </CardContent>
        </Card>
      </div>

      <p className="flex items-center gap-2 text-xs text-gray-400">
        <CheckCircle2 className="w-3.5 h-3.5" />
        Notices and announcements are readable from this desk; fees, salaries, users, school settings and admission
        approvals stay with their own desks.
      </p>
    </div>
  )
}
