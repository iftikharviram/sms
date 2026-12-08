// Mobile-first grid fix.
//
// `grid grid-cols-2` with no responsive prefix puts two form inputs side by
// side at 390px -> ~170px each, which is unusable (and worse once inputs are
// forced to 16px to stop iOS zoom). Below `sm` these must stack; from 640px up
// the original two-up layout returns, so desktop is byte-for-byte unchanged.
//
// Only FORM and DATA grids are touched. Deliberately skipped:
//   - KPI/stat rows (`grid-cols-2 lg:grid-cols-4`) -> 2-up IS the mobile design
//   - marksheet signature block (myexams)          -> must stay side by side
import { readFileSync, writeFileSync } from "node:fs"

const DRY = process.argv.includes("--dry")

// FORM: two inputs/selects side by side.
const FORM = [
  ["src/app/(dashboard)/bank/page.tsx", [356]],
  ["src/app/(dashboard)/expenses/page.tsx", [322, 335]],
  ["src/app/(dashboard)/families/policies/page.tsx", [273]],
  ["src/app/(dashboard)/fee-defaulters/page.tsx", [451, 457]],
  ["src/app/(dashboard)/income/page.tsx", [297, 302]],
  ["src/app/(dashboard)/lesson-plans/page.tsx", [377]],
  ["src/app/(dashboard)/timetable/page.tsx", [1262]],
  ["src/app/(dashboard)/vouchers/page.tsx", [468]],
  ["src/components/settings/academic-years.tsx", [247]],
  ["src/components/timetable/assignments-tab.tsx", [731, 843]],
  ["src/components/timetable/setup-tab.tsx", [270, 301]],
]

// DATA: label/value pairs that read badly when squeezed.
const DATA = [
  ["src/app/(dashboard)/admissions/[id]/page.tsx", [223, 241, 261]],
  ["src/app/(dashboard)/exams/[id]/award/page.tsx", [549, 565]],
]

const report = []

function patch(file, lineNos, kind) {
  const lines = readFileSync(file, "utf8").split("\n")
  for (const n of lineNos) {
    const i = n - 1
    const line = lines[i]
    if (line === undefined) {
      report.push(`MISS ${file}:${n} - line absent`)
      continue
    }
    if (!/grid-cols-2/.test(line)) {
      report.push(`SKIP ${file}:${n} - no grid-cols-2: ${line.trim().slice(0, 70)}`)
      continue
    }
    if (/(sm|md|lg|xl):grid-cols-/.test(line)) {
      report.push(`SKIP ${file}:${n} - already responsive`)
      continue
    }
    const before = line
    // Only the bare `grid-cols-2` token is replaced; gap and the rest of the
    // className are left exactly as they were.
    lines[i] = line.replace(/grid-cols-2/, "grid-cols-1 sm:grid-cols-2")
    if (lines[i] === before) {
      report.push(`MISS ${file}:${n} - replace had no effect`)
      continue
    }
    report.push(`OK   [${kind}] ${file}:${n}`)
  }
  if (!DRY) writeFileSync(file, lines.join("\n"))
}

for (const [f, ls] of FORM) patch(f, ls, "FORM")
for (const [f, ls] of DATA) patch(f, ls, "DATA")

console.log(DRY ? "=== DRY RUN - nothing written ===" : "=== written ===")
for (const r of report) console.log("  " + r)
console.log(`total: ${report.filter((r) => r.startsWith("OK")).length} patched, ${report.filter((r) => !r.startsWith("OK")).length} not`)
