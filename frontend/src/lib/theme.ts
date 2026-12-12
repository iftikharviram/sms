import type { CSSProperties } from "react"

/**
 * The page colour system.
 *
 * One hue per page, shared by BOTH halves of the screen:
 *   - the sidebar paints its pills/chips from this hue (class strings, see
 *     `PALETTE` in components/layout/sidebar.tsx)
 *   - the dashboard layout publishes this hue as `--pane-*` CSS variables on
 *     the <main> element, so the right-hand pane, its cards, headings and
 *     primary buttons all pick up the same colour
 *
 * Hue-per-page values are chosen so neighbouring rows in the same portal sit
 * in different families (money pages green, warnings red, people cool
 * tones...). Anything NOT listed here - a page added later - still gets a
 * stable colour from the fallback below, so no entry is ever grey.
 */

export type Hue =
  | "sky" | "blue" | "indigo" | "violet" | "purple" | "fuchsia"
  | "pink" | "rose" | "red" | "orange" | "amber" | "yellow"
  | "lime" | "green" | "emerald" | "teal" | "cyan" | "slate"

export const HUES: Hue[] = [
  "sky", "blue", "indigo", "violet", "purple", "fuchsia",
  "pink", "rose", "red", "orange", "amber", "yellow",
  "lime", "green", "emerald", "teal", "cyan", "slate",
]

export const TINT_BY_HREF: Record<string, Hue> = {
  // shared / admin
  "/dashboard": "sky",
  "/notices": "amber",
  "/schools": "indigo",
  "/students": "orange",
  "/families": "rose",
  "/teachers": "violet",
  "/employees": "fuchsia",
  "/accounts": "yellow",
  "/staff": "purple",
  "/portals": "cyan",
  "/classes": "emerald",
  "/subjects": "fuchsia",
  "/homework": "sky",
  "/attendance": "green",
  "/attendance-overview": "sky",
  "/attendance/leave": "rose",
  "/timetable": "fuchsia",
  "/exams": "red",
  "/final-results": "lime",
  "/promotions": "amber",
  "/fees": "emerald",
  "/fees/ledger": "indigo",
  "/fee-defaulters": "red",
  "/admission-fees": "emerald",
  "/transport": "orange",
  "/inventory": "indigo",
  "/finance": "teal",
  "/transactions": "sky",
  "/vouchers": "lime",
  "/reports": "violet",
  "/risk-alerts": "rose",
  "/ai-assistant": "sky",
  "/settings": "slate",
  "/profile": "indigo",
  // teacher
  "/my-classes": "teal",
  "/lesson-plans": "orange",
  "/performance": "violet",
  "/announcements": "sky",
  "/leave-management": "rose",
  "/salary": "emerald",
  // money
  "/income": "sky",
  "/expenses": "red",
  "/payroll": "amber",
  "/bank": "fuchsia",
  "/cash-book": "indigo",
  "/financial-reports": "violet",
  "/financial-documents": "sky",
  "/approvals": "sky",
  // registrar / admissions
  "/admissions": "fuchsia",
  "/admission-inquiries": "red",
  "/parents": "fuchsia",
  "/parent-inquiries": "violet",
  "/student-search": "blue",
  "/allocations": "violet",
  "/student-documents": "amber",
  "/id-cards": "fuchsia",
  "/transfers": "orange",
  "/leaving-certificates": "rose",
  "/registrar-reports": "sky",
  // examinations
  "/date-sheet": "amber",
  "/roll-numbers": "cyan",
  "/my-date-sheet": "cyan",
  "/question-bank": "violet",
  "/paper-generator": "indigo",
  "/marks-monitor": "orange",
  "/award-sheets": "yellow",
  "/result-compilation": "sky",
  "/result-approval": "green",
  "/grading-policies": "fuchsia",
  "/report-cards": "sky",
  "/myexams": "violet",
  // front desk
  "/front-desk": "indigo",
  "/phone-calls": "sky",
  "/appointments": "teal",
  // fleet
  "/transport/drivers": "violet",
  "/transport/maintenance": "orange",
  "/transport/attendance": "sky",
  "/transport/fees": "emerald",
  // library
  "/library": "orange",
  "/library/issue": "blue",
  "/library/overdue": "rose",
  "/library/fines": "sky",
  // platform
  "/platform/billing": "indigo",
  "/platform/payments": "green",
  "/platform/schools": "emerald",
  "/platform/subscriptions": "sky",
  "/platform/support": "rose",
  "/platform/users": "violet",
}

/** Stable hash so an unlisted href always lands on the same colour. */
function hashToHue(href: string): Hue {
  let hash = 0
  for (let i = 0; i < href.length; i++) hash = (hash * 31 + href.charCodeAt(i)) >>> 0
  return HUES[hash % HUES.length]
}

/**
 * The hue of a pathname: exact match first, then the LONGEST known prefix so
 * detail pages inherit their section (`/admissions/12` -> `/admissions`), and
 * finally the stable hash for pages not in the map.
 */
export function hueFor(pathname: string): Hue {
  const exact = TINT_BY_HREF[pathname]
  if (exact) return exact
  let best: Hue | null = null
  let bestLen = 0
  for (const [href, hue] of Object.entries(TINT_BY_HREF)) {
    if (pathname.startsWith(href + "/") && href.length > bestLen) {
      best = hue
      bestLen = href.length
    }
  }
  return best ?? hashToHue(pathname)
}

/**
 * CSS custom properties published on <main> by the dashboard layout. The
 * values reference Tailwind's own `--color-*` theme variables (defined on
 * :root by the framework), with a `-100` fallback for the few hues that ship
 * no `-50` stop (fuchsia, pink, slate).
 *
 *   wash        page background
 *   head        card header fill
 *   border      card border
 *   accent      primary button / strong accent  (white on *-700 passes AA)
 *   accentDark  primary button hover            (*-800)
 *   title       page heading colour             (*-800)
 */
export function pageThemeVars(hue: Hue): CSSProperties {
  const c = (stop: number, fallbackStop?: number) =>
    fallbackStop
      ? `var(--color-${hue}-${stop}, var(--color-${hue}-${fallbackStop}))`
      : `var(--color-${hue}-${stop})`
  return {
    "--pane-wash": c(50, 100),
    "--pane-head": c(100),
    "--pane-border": c(200),
    "--pane-accent": c(700),
    "--pane-accent-dark": c(800),
    "--pane-title": c(800),
  } as CSSProperties
}
