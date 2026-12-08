// Find `grid <something>:grid-cols-N` rows that declare NO base column count.
// Tailwind then falls back to a single implicit column, so a 4-up KPI row
// becomes four full-width cards stacked on a phone (the Fees stats bug).
import { readFileSync, readdirSync, statSync } from "node:fs"
import { join } from "node:path"

const files = []
;(function walk(d) {
  for (const n of readdirSync(d)) {
    const p = join(d, n)
    statSync(p).isDirectory() ? walk(p) : /\.tsx?$/.test(n) && files.push(p)
  }
})("src")

const hits = []
for (const f of files) {
  const lines = readFileSync(f, "utf8").split("\n")
  lines.forEach((line, i) => {
    if (!/className="[^"]*\bgrid\b/.test(line)) return
    const cols = [...line.matchAll(/(?:^|[\s"])((?:sm|md|lg|xl):)?grid-cols-(\d+)/g)]
    if (!cols.length) return
    const hasBase = cols.some((m) => !m[1])
    if (hasBase) return
    const bp = cols.map((m) => (m[1] || "base:") + m[2]).join(" ")
    hits.push(`${f}:${i + 1}  ${bp}   ${line.trim().slice(0, 110)}`)
  })
}
console.log(`=== grids with a breakpoint but NO base column count: ${hits.length} ===`)
hits.forEach((h) => console.log("  " + h))
