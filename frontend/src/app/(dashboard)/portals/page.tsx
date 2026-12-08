"use client"

import { useMemo, useState } from "react"
import Link from "next/link"
import { useQuery } from "@tanstack/react-query"
import { portalsApi } from "@/lib/api"
import { hueFor, type Hue } from "@/lib/theme"
import { Card, CardContent } from "@/components/ui/card"
import Button from "@/components/ui/button"
import Input from "@/components/ui/input"
import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { PermissionGate } from "@/components/permission-gate"
import {
  Globe,
  ShieldCheck,
  GraduationCap,
  BookOpen,
  HeartHandshake,
  Banknote,
  Crown,
  IdCard,
  FileSpreadsheet,
  PhoneCall,
  Bus,
  Library,
  Users,
  Search,
  ChevronDown,
  ChevronRight,
  ExternalLink,
  UserX,
} from "lucide-react"
import type { LucideIcon } from "lucide-react"
import type { Portal, PortalDirectory, PortalUser } from "@/lib/types"

/**
 * Portals - the school's front doors and the people behind each one.
 *
 * A read-only directory: every portal of the school, what it does, which
 * roles open it, how broad those roles are, and the actual logins holding
 * them. Handing out and taking back logins stays in Staff Accounts (/staff);
 * this page only reports on the result.
 *
 * The colour of each card is `hueFor(portal.href)` - the same hue its own
 * sidebar pages use - so a portal is always drawn in the colour of the
 * pages it opens rather than a colour chosen twice.
 */

/** lucide icon per portal key (keys come from the backend PORTALS list). */
const ICON_BY_KEY: Record<string, LucideIcon> = {
  school_admin: ShieldCheck,
  teacher: GraduationCap,
  student: BookOpen,
  family: HeartHandshake,
  accountant: Banknote,
  principal: Crown,
  registrar: IdCard,
  examiner: FileSpreadsheet,
  receptionist: PhoneCall,
  transport: Bus,
  librarian: Library,
  platform: Globe,
}

/**
 * Literal Tailwind classes per hue - Tailwind only ships classes it can see
 * written out, so the 18 hues are enumerated here exactly as `PALETTE` does
 * it in the sidebar. Yellow/lime/amber take a `-700` tile so white glyphs
 * keep at least 3:1 against them.
 *
 * `tile` holds ICONS (graphical: 3:1 is enough), `avatar` holds the person
 * initials, which are small TEXT and need 4.5:1 - so every hue uses the
 * darker `-700` stop there. Worst case at `-700` is yellow at 4.9:1.
 */
type HueStyle = { tile: string; avatar: string; soft: string; edge: string; chip: string; strong: string }

const HUE_STYLE: Record<Hue, HueStyle> = {
  sky: { tile: "bg-sky-600", avatar: "bg-sky-700", soft: "bg-sky-50", edge: "border-sky-200", chip: "bg-sky-100 text-sky-800", strong: "text-sky-700" },
  blue: { tile: "bg-blue-600", avatar: "bg-blue-700", soft: "bg-blue-50", edge: "border-blue-200", chip: "bg-blue-100 text-blue-800", strong: "text-blue-700" },
  indigo: { tile: "bg-indigo-600", avatar: "bg-indigo-700", soft: "bg-indigo-50", edge: "border-indigo-200", chip: "bg-indigo-100 text-indigo-800", strong: "text-indigo-700" },
  violet: { tile: "bg-violet-600", avatar: "bg-violet-700", soft: "bg-violet-50", edge: "border-violet-200", chip: "bg-violet-100 text-violet-800", strong: "text-violet-700" },
  purple: { tile: "bg-purple-600", avatar: "bg-purple-700", soft: "bg-purple-50", edge: "border-purple-200", chip: "bg-purple-100 text-purple-800", strong: "text-purple-700" },
  fuchsia: { tile: "bg-fuchsia-600", avatar: "bg-fuchsia-700", soft: "bg-fuchsia-50", edge: "border-fuchsia-200", chip: "bg-fuchsia-100 text-fuchsia-800", strong: "text-fuchsia-700" },
  pink: { tile: "bg-pink-600", avatar: "bg-pink-700", soft: "bg-pink-50", edge: "border-pink-200", chip: "bg-pink-100 text-pink-800", strong: "text-pink-700" },
  rose: { tile: "bg-rose-600", avatar: "bg-rose-700", soft: "bg-rose-50", edge: "border-rose-200", chip: "bg-rose-100 text-rose-800", strong: "text-rose-700" },
  red: { tile: "bg-red-600", avatar: "bg-red-700", soft: "bg-red-50", edge: "border-red-200", chip: "bg-red-100 text-red-800", strong: "text-red-700" },
  orange: { tile: "bg-orange-600", avatar: "bg-orange-700", soft: "bg-orange-50", edge: "border-orange-200", chip: "bg-orange-100 text-orange-800", strong: "text-orange-700" },
  amber: { tile: "bg-amber-700", avatar: "bg-amber-700", soft: "bg-amber-50", edge: "border-amber-200", chip: "bg-amber-100 text-amber-800", strong: "text-amber-700" },
  yellow: { tile: "bg-yellow-700", avatar: "bg-yellow-700", soft: "bg-yellow-50", edge: "border-yellow-200", chip: "bg-yellow-100 text-yellow-800", strong: "text-yellow-700" },
  lime: { tile: "bg-lime-700", avatar: "bg-lime-700", soft: "bg-lime-50", edge: "border-lime-200", chip: "bg-lime-100 text-lime-800", strong: "text-lime-700" },
  green: { tile: "bg-green-600", avatar: "bg-green-700", soft: "bg-green-50", edge: "border-green-200", chip: "bg-green-100 text-green-800", strong: "text-green-700" },
  emerald: { tile: "bg-emerald-600", avatar: "bg-emerald-700", soft: "bg-emerald-50", edge: "border-emerald-200", chip: "bg-emerald-100 text-emerald-800", strong: "text-emerald-700" },
  teal: { tile: "bg-teal-600", avatar: "bg-teal-700", soft: "bg-teal-50", edge: "border-teal-200", chip: "bg-teal-100 text-teal-800", strong: "text-teal-700" },
  cyan: { tile: "bg-cyan-600", avatar: "bg-cyan-700", soft: "bg-cyan-50", edge: "border-cyan-200", chip: "bg-cyan-100 text-cyan-800", strong: "text-cyan-700" },
  slate: { tile: "bg-slate-600", avatar: "bg-slate-700", soft: "bg-slate-50", edge: "border-slate-200", chip: "bg-slate-100 text-slate-800", strong: "text-slate-700" },
}

function initials(name: string, username: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean)
  if (parts.length >= 2) return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase()
  return (name || username).slice(0, 2).toUpperCase()
}

function StatCard({ label, value, tone }: { label: string; value: number | string; tone: string }) {
  return (
    <Card className="overflow-hidden">
      <CardContent className="px-5 py-4">
        <p className="text-xs font-medium uppercase tracking-wide text-gray-500">{label}</p>
        <p className={`mt-1 text-2xl font-bold ${tone}`}>{value}</p>
      </CardContent>
    </Card>
  )
}

/** One portal: its colour, its roles, its size - and, opened, its people. */
function PortalCard({
  portal,
  open,
  query,
  onToggle,
}: {
  portal: Portal
  open: boolean
  /** The search box, so a person-match can reveal itself without a click. */
  query: string
  onToggle: () => void
}) {
  const Icon = ICON_BY_KEY[portal.key] ?? Globe
  const hue = hueFor(portal.href)
  const s = HUE_STYLE[hue]

  const q = query.trim().toLowerCase()
  // A match on a PERSON opens the card and narrows to those rows. A match
  // on the portal itself (name / role / description) keeps the full list,
  // so the card never opens onto an empty box.
  const matched = q
    ? portal.users.filter(
        (u) =>
          u.username.toLowerCase().includes(q) ||
          u.name.toLowerCase().includes(q) ||
          u.roles.some((r) => r.toLowerCase().includes(q))
      )
    : portal.users
  const shown = q && matched.length === 0 ? portal.users : matched
  const autoOpen = !!q && matched.length > 0

  // Folding is remembered against the search that caused it, so a NEW search
  // opens every match again. Derived from `q` rather than reset in an effect,
  // which would only add a cascading render.
  const [foldedFor, setFoldedFor] = useState<string | null>(null)
  const hidden = foldedFor !== null && foldedFor === q

  const isOpen = hidden ? false : open || autoOpen
  const toggle = () =>
    autoOpen || hidden ? setFoldedFor(hidden ? null : q) : onToggle()

  return (
    <Card className={`overflow-hidden ${s.edge} hover:shadow-md transition-shadow`}>
      {/* Header strip in the portal's own hue - the colour of its pages. */}
      <div className={`${s.soft} ${s.edge} border-b px-5 py-4`}>
        <div className="flex items-start gap-3">
          <span
            className={`inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-xl ${s.tile} text-white shadow-sm`}
          >
            <Icon className="h-5 w-5" aria-hidden />
          </span>
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-base font-semibold text-gray-900">{portal.name}</h2>
              {portal.platform_only && <Badge variant="info">Platform</Badge>}
            </div>
            <p className="mt-0.5 text-sm text-gray-600">{portal.description}</p>
          </div>
          <div className="shrink-0 text-right">
            <p className={`text-xl font-bold ${s.strong}`}>{portal.user_count}</p>
            <p className="text-[11px] uppercase tracking-wide text-gray-500">logins</p>
          </div>
        </div>

        {/* Roles that open this portal. */}
        <div className="mt-3 flex flex-wrap items-center gap-1.5">
          {portal.roles.length > 0 ? (
            portal.roles.map((r) => (
              <span
                key={r}
                className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-medium ${s.chip}`}
              >
                {r}
              </span>
            ))
          ) : (
            <span className="text-xs text-gray-500">
              No school role - the platform login above the schools
            </span>
          )}
          <span className="ml-auto text-xs text-gray-500">
            {portal.permission_count} permission{portal.permission_count === 1 ? "" : "s"}
          </span>
        </div>
      </div>

      <div className="flex items-center gap-2 px-5 py-3">
        <Button variant="secondary" size="sm" onClick={toggle} aria-expanded={isOpen}>
          {isOpen ? (
            <ChevronDown className="mr-1.5 h-4 w-4" />
          ) : (
            <ChevronRight className="mr-1.5 h-4 w-4" />
          )}
          {isOpen ? "Hide people" : "See who opens it"}
          <span className={`ml-1.5 rounded-full px-1.5 text-xs ${s.chip}`}>
            {q ? `${shown.length} of ${portal.user_count}` : `${portal.active_count}/${portal.user_count}`}
          </span>
        </Button>
        <Link
          href={portal.href}
          className="ml-auto inline-flex items-center gap-1 py-2 sm:py-0 text-sm font-medium text-blue-600 hover:text-blue-800 hover:underline"
        >
          Open portal <ExternalLink className="h-3.5 w-3.5" />
        </Link>
      </div>

      {isOpen && (
        <div className="border-t border-gray-100">
          {shown.length === 0 ? (
            <p className="px-5 py-6 text-center text-sm text-gray-500">
              No login holds a {portal.roles[0] ?? "matching"} role in this school yet.
            </p>
          ) : (
            // Scroll instead of grow: a portal with 25 logins must not make
            // its half of the two-column grid twice as tall as its neighbour.
            <ul className="max-h-80 divide-y divide-gray-50 overflow-y-auto">
              {shown.map((u) => (
                <UserRow key={`${portal.key}-${u.id}`} user={u} s={s} />
              ))}
            </ul>
          )}
        </div>
      )}
    </Card>
  )
}

/** One login under a portal it can open. */
function UserRow({ user, s }: { user: PortalUser; s: HueStyle }) {
  return (
    <li className="flex items-center gap-3 px-5 py-2.5">
      <span
        className={`inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-xs font-bold text-white ${s.avatar}`}
        aria-hidden
      >
        {initials(user.name, user.username)}
      </span>
      <div className="min-w-0 flex-1">
        <p className="truncate text-sm font-medium text-gray-900">
          {user.name || user.username}
          {user.is_school_admin && (
            <span className="ml-1.5 text-xs font-normal text-gray-400">(school admin)</span>
          )}
          {user.is_superuser && (
            <span className="ml-1.5 text-xs font-normal text-gray-400">(superuser)</span>
          )}
        </p>
        <p className="truncate text-xs text-gray-500">
          @{user.username}
          {user.school_name ? ` · ${user.school_name}` : ""}
        </p>
      </div>

      {/* Every role this login holds - the union model made visible. */}
      <div className="hidden shrink-0 flex-wrap justify-end gap-1 sm:flex">
        {user.roles.map((r) => (
          <span
            key={r}
            className={`inline-flex items-center rounded-full px-2 py-0.5 text-[11px] font-medium ${s.chip}`}
          >
            {r}
          </span>
        ))}
      </div>

      {user.is_active ? (
        <Badge variant="success">Active</Badge>
      ) : (
        <Badge variant="danger">
          <UserX className="mr-1 h-3 w-3" /> Locked
        </Badge>
      )}
    </li>
  )
}

function PortalsPageInner() {
  const [search, setSearch] = useState("")
  const [expanded, setExpanded] = useState<string | null>(null)

  const { data, isLoading, error, refetch, isFetching } = useQuery({
    queryKey: ["portals"],
    queryFn: () => portalsApi.list().then((r) => r.data as PortalDirectory),
  })

  const q = search.trim().toLowerCase()

  // Filter on the portal itself AND on the people inside it, so searching a
  // name finds the portals that person can open.
  const visible = useMemo(() => {
    const list = data?.portals ?? []
    if (!q) return list
    return list.filter(
      (p) =>
        p.name.toLowerCase().includes(q) ||
        p.description.toLowerCase().includes(q) ||
        p.roles.some((r) => r.toLowerCase().includes(q)) ||
        p.users.some(
          (u) =>
            u.username.toLowerCase().includes(q) || u.name.toLowerCase().includes(q)
        )
    )
  }, [data, q])

  if (isLoading) return <Spinner />

  if (error) {
    return (
      <div className="space-y-6">
        <h1 className="text-2xl font-bold flex items-center gap-2">
          <Globe className="w-6 h-6 text-cyan-600" /> Portals
        </h1>
        <Card>
          <CardContent className="py-10 text-center">
            <p className="text-sm text-gray-500">
              Could not load the portal directory.
            </p>
            <Button
              variant="secondary"
              className="mt-4"
              loading={isFetching}
              onClick={() => refetch()}
            >
              Try again
            </Button>
          </CardContent>
        </Card>
      </div>
    )
  }

  const d = data!

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold flex items-center gap-2">
            <Globe className="w-6 h-6 text-cyan-600" /> Portals
          </h1>
          <p className="text-sm text-gray-500 mt-1">
            {d.scope_school_name
              ? `${d.scope_school_name} - every front door of the school and the people behind it.`
              : "Every school's front doors and the people behind them."}
          </p>
        </div>
        <div className="relative w-full sm:w-72">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-gray-400" />
          <Input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search portals, roles or people"
            className="pl-9"
            aria-label="Search portals, roles or people"
          />
        </div>
      </div>

      {/* The scope in one glance: how many logins, how many are usable. */}
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <StatCard label="Total logins" value={d.total_users} tone="text-gray-900" />
        <StatCard label="Active" value={d.active_users} tone="text-green-700" />
        <StatCard label="Locked" value={d.locked_users} tone="text-red-700" />
        <StatCard label="Multi-role" value={d.multi_role_users} tone="text-purple-700" />
      </div>

      <div className="flex items-center gap-2 text-sm text-gray-500">
        <Users className="h-4 w-4" />
        <span>
          {visible.length} of {d.portals.length} portal{d.portals.length === 1 ? "" : "s"}
          {q ? ` matching "${search.trim()}"` : ""}
        </span>
      </div>

      {visible.length === 0 ? (
        <Card>
          <CardContent className="py-12 text-center">
            <Globe className="mx-auto h-8 w-8 text-gray-300" />
            <p className="mt-3 text-sm text-gray-500">
              Nothing matches that. Try a portal name, a role like{" "}
              <span className="font-medium text-gray-700">Librarian</span>, or a login.
            </p>
          </CardContent>
        </Card>
      ) : (
        <div className="grid grid-cols-1 gap-5 xl:grid-cols-2">
          {visible.map((p) => (
            <PortalCard
              key={p.key}
              portal={p}
              open={expanded === p.key}
              query={search}
              onToggle={() => setExpanded((cur) => (cur === p.key ? null : p.key))}
            />
          ))}
        </div>
      )}

      <p className="text-xs text-gray-400">
        Read-only. To hand out, reset or deactivate a login, use{" "}
        <Link href="/staff" className="font-medium text-blue-600 hover:underline">
          Staff Accounts
        </Link>
        .
      </p>
    </div>
  )
}

export default function PortalsPage() {
  return (
    <PermissionGate codename="view_user">
      <PortalsPageInner />
    </PermissionGate>
  )
}
