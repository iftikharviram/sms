// Big currency figures (`text-2xl`/`text-3xl`) overflow a half-width stat card
// at 390px - "Rs 1,143,200" is wider than the 127px of text area left after
// padding. Step them down below `sm` and restore the desktop size from 640px.
//
// Only stat VALUE elements are touched (`<p className="text-2xl font-bold">`),
// never `<h1 className="text-2xl font-bold">` page titles, which are full width.
import { readFileSync, writeFileSync } from "node:fs"

const DRY = process.argv.includes("--dry")

const EDITS = [
  ["src/app/(dashboard)/fees/page.tsx", 4, `<p className="text-2xl font-bold`, `<p className="text-xl sm:text-2xl font-bold`],
  ["src/app/(dashboard)/fees/challans/page.tsx", 4, `<p className="text-2xl font-bold`, `<p className="text-xl sm:text-2xl font-bold`],
  ["src/app/(dashboard)/fees/ledger/page.tsx", 3, `<p className="text-2xl font-bold`, `<p className="text-xl sm:text-2xl font-bold`],
  ["src/components/fees/student-fee-view.tsx", 1, `<div className="text-2xl font-bold mt-1">`, `<div className="text-xl sm:text-2xl font-bold mt-1">`],
  ["src/components/dashboard/library-dashboard.tsx", 1, `<p className="text-3xl font-bold text-amber-700">`, `<p className="text-2xl sm:text-3xl font-bold text-amber-700">`],
  ["src/components/dashboard/transport-dashboard.tsx", 1, `<p className="text-3xl font-bold text-blue-700">`, `<p className="text-2xl sm:text-3xl font-bold text-blue-700">`],
]

const report = []
for (const [file, expectedCount, from, to] of EDITS) {
  const src = readFileSync(file, "utf8")
  const parts = src.split(from)
  const found = parts.length - 1
  if (found === 0) {
    report.push(`MISS ${file} - pattern not found: ${from}`)
    continue
  }
  if (found !== expectedCount) {
    report.push(`WARN ${file} - expected ${expectedCount} occurrences, found ${found}`)
  }
  const out = parts.join(to)
  report.push(`OK   ${file}  x${found}`)
  if (!DRY) writeFileSync(file, out)
}

console.log(DRY ? "=== DRY RUN ===" : "=== written ===")
report.forEach((r) => console.log("  " + r))
