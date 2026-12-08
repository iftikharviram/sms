"use client"

import Link from "next/link"
import { useQuery } from "@tanstack/react-query"
import { libraryApi } from "@/lib/api"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { formatCurrency, formatDate } from "@/lib/utils"
import type { LibraryDashboard as LibraryDashboardData } from "@/lib/types"
import {
  AlertTriangle,
  ArrowLeftRight,
  Banknote,
  BookOpen,
  CheckCircle2,
  ClipboardCheck,
  Layers,
  Megaphone,
  Timer,
} from "lucide-react"

/** The six jobs the library starts from the dashboard. */
const QUICK_ACTIONS = [
  { key: "book", label: "Add book", href: "/library", icon: BookOpen },
  { key: "category", label: "New category", href: "/library", icon: Layers },
  { key: "issue", label: "Issue a book", href: "/library/issue", icon: ArrowLeftRight },
  { key: "return", label: "Take a return", href: "/library/issue", icon: ClipboardCheck },
  { key: "overdue", label: "Overdue list", href: "/library/overdue", icon: Timer },
  { key: "fines", label: "Fines", href: "/library/fines", icon: Banknote },
]

/**
 * The Librarian's landing page: the library at a glance. What we own, what
 * is out, what is late and what the late returns owe.
 *
 * Everything here is read-only - each number links to the page that does the
 * actual work, and fee collection, users, settings, promotions and exams are
 * not part of this screen at all.
 */
export function LibraryDashboard() {
  const { data, isLoading, isError } = useQuery({
    queryKey: ["library-dashboard"],
    queryFn: () => libraryApi.dashboard().then((r) => r.data as LibraryDashboardData),
    refetchOnWindowFocus: false,
  })

  if (isLoading && !data) return <Spinner />
  if (isError || !data) {
    return (
      <Card>
        <CardContent className="py-10 text-center text-sm text-gray-500">
          The library dashboard could not be loaded yet - try refreshing.
        </CardContent>
      </Card>
    )
  }

  const k = data.kpis
  const copiesOut = Math.max(0, k.copies_total - k.copies_available)
  const stats = [
    { label: "Books", value: k.books, icon: BookOpen, color: "bg-blue-500", href: "/library" },
    { label: "Categories", value: k.categories, icon: Layers, color: "bg-purple-500", href: "/library" },
    { label: "Copies on Shelf", value: k.copies_available, icon: CheckCircle2, color: "bg-emerald-500", href: "/library" },
    { label: "Copies Out", value: copiesOut, icon: ArrowLeftRight, color: "bg-cyan-500", href: "/library/issue" },
    { label: "On Loan Now", value: k.issued_now, icon: ClipboardCheck, color: "bg-indigo-500", href: "/library/issue" },
    { label: "Overdue", value: k.overdue, icon: AlertTriangle, color: "bg-rose-500", href: "/library/overdue" },
    { label: "Returned", value: k.returned_total, icon: BookOpen, color: "bg-green-500", href: "/library/issue" },
    { label: "Fines Pending", value: k.fines_pending, icon: Banknote, color: "bg-amber-500", href: "/library/fines" },
  ]

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-gray-900">Library</h1>
          <p className="text-sm text-gray-500 mt-1">
            {copiesOut > 0
              ? `${copiesOut} cop${copiesOut === 1 ? "y is" : "ies are"} out across ${k.issued_now} loan${k.issued_now === 1 ? "" : "s"}${k.overdue > 0 ? `, ${k.overdue} late` : ""}`
              : "Every copy is on the shelf - issue one to start a loan"}
          </p>
        </div>
        <Badge variant="info">Librarian</Badge>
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
              <Banknote className="w-5 h-5 text-amber-600" />
              <h2 className="font-semibold">Pending Fines</h2>
            </div>
          </CardHeader>
          <CardContent className="space-y-1">
            <p className="text-2xl sm:text-3xl font-bold text-amber-700">{formatCurrency(data.fines_pending_amount)}</p>
            <p className="text-xs text-gray-500">
              {k.fines_pending} fine{k.fines_pending === 1 ? "" : "s"} waiting to be collected or waived - raised
              automatically at 10 per day late
            </p>
            <Link href="/library/fines" className="inline-block text-sm text-blue-600 hover:underline pt-2">
              Open the fine book
            </Link>
          </CardContent>
        </Card>

        <Card className="lg:col-span-2">
          <CardHeader>
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <AlertTriangle className="w-5 h-5 text-rose-600" />
                <h2 className="font-semibold">Overdue Now</h2>
              </div>
              <Link href="/library/overdue" className="text-sm text-blue-600 hover:underline">
                View all
              </Link>
            </div>
          </CardHeader>
          <CardContent>
            {data.overdue.length ? (
              <div className="space-y-2">
                {data.overdue.map((i) => (
                  <div key={i.id} className="flex items-center justify-between gap-3 p-3 rounded-lg border border-gray-100">
                    <div className="min-w-0">
                      <p className="text-sm font-medium truncate">{i.book_title}</p>
                      <p className="text-xs text-gray-500 truncate">
                        {i.borrower_name || "Unknown borrower"} · due {formatDate(i.due_date)}
                      </p>
                    </div>
                    <Badge variant="danger">{i.days_overdue}d late</Badge>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-sm text-gray-400 py-6 text-center">Nothing is overdue - the shelves are calm</p>
            )}
          </CardContent>
        </Card>
      </div>

      <div className="grid lg:grid-cols-3 gap-6">
        <Card className="lg:col-span-2">
          <CardHeader>
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <ClipboardCheck className="w-5 h-5 text-indigo-600" />
                <h2 className="font-semibold">Recent Loans</h2>
              </div>
              <Link href="/library/issue" className="text-sm text-blue-600 hover:underline">
                View all
              </Link>
            </div>
          </CardHeader>
          <CardContent>
            {data.recent_issues.length ? (
              <div className="space-y-2">
                {data.recent_issues.map((i) => (
                  <div key={i.id} className="flex items-center justify-between gap-3 p-3 rounded-lg border border-gray-100">
                    <div className="min-w-0">
                      <p className="text-sm font-medium truncate">{i.book_title}</p>
                      <p className="text-xs text-gray-500 truncate">
                        {i.borrower_name || "Unknown borrower"} · due {formatDate(i.due_date)}
                      </p>
                    </div>
                    <Badge variant={i.status === "returned" ? "success" : i.days_overdue > 0 ? "danger" : "info"}>
                      {i.status}
                    </Badge>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-sm text-gray-400 py-6 text-center">No loans yet - issue a book to start the loan book</p>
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
        Loans and fines are never deleted - returns and settlements are stamped on them, so the borrowing history stays.
        Fee collection, salaries, users and school settings stay with their own desks.
      </p>
    </div>
  )
}
