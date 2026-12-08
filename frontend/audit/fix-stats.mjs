// Give KPI/stat rows a base column count so they sit 2-up on a phone instead
// of one full-width card per row (the Fees page shipped 4 stacked cards).
//
// Only rows the classifier proved contain `text-2xl`-style numbers are touched;
// chart/panel rows and form grids keep stacking to a single column, because a
// chart squeezed into half a phone is worse than a full-width one.
import { readFileSync, writeFileSync } from "node:fs"

const DRY = process.argv.includes("--dry")

// [file, 1-based line, expected original snippet]
const TARGETS = [
  ["src/app/(dashboard)/fees/page.tsx", 116, "grid lg:grid-cols-4 gap-4"],
  ["src/app/(dashboard)/fees/challans/page.tsx", 141, "grid lg:grid-cols-4 gap-4"],
  ["src/app/(dashboard)/fees/ledger/page.tsx", 119, "grid lg:grid-cols-3 gap-4"],
  ["src/app/(dashboard)/fees/ledger/page.tsx", 83, "grid md:grid-cols-3 gap-4"],
  ["src/components/fees/student-fee-view.tsx", 127, "grid md:grid-cols-3 gap-4"],
  ["src/components/dashboard/accountant-dashboard.tsx", 154, "grid lg:grid-cols-3 gap-6"],
  ["src/components/dashboard/library-dashboard.tsx", 104, "grid lg:grid-cols-3 gap-6"],
  ["src/components/dashboard/transport-dashboard.tsx", 129, "grid lg:grid-cols-3 gap-6"],
]

const report = []
for (const [file, lineNo, expected] of TARGETS) {
  const lines = readFileSync(file, "utf8").split("\n")
  const i = lineNo - 1
  const line = lines[i]
  if (line === undefined) {
    report.push(`MISS ${file}:${lineNo} - no such line`)
    continue
  }
  if (!line.includes(expected)) {
    report.push(`SKIP ${file}:${lineNo} - expected "${expected}" got: ${line.trim().slice(0, 80)}`)
    continue
  }
  if (line.includes("grid-cols-2 ")) {
    report.push(`SKIP ${file}:${lineNo} - already has a base count`)
    continue
  }
  lines[i] = line.replace("grid ", "grid grid-cols-2 ")
  report.push(`OK   ${file}:${lineNo}`)
  if (!DRY) writeFileSync(file, lines.join("\n"))
}

console.log(DRY ? "=== DRY RUN ===" : "=== written ===")
report.forEach((r) => console.log("  " + r))
