// For every grid that lacks a base column count, print what is INSIDE it so we
// can tell a KPI/stat row (wants 2-up on a phone) from a panel/form grid
// (correctly stacks to one column).
import { readFileSync, readdirSync, statSync } from "node:fs"
import { join } from "node:path"

const files = []
;(function walk(d) {
  for (const n of readdirSync(d)) {
    const p = join(d, n)
    statSync(p).isDirectory() ? walk(p) : /\.tsx?$/.test(n) && files.push(p)
  }
})("src")

const rows = []
for (const f of files) {
  const src = readFileSync(f, "utf8")
  const lines = src.split("\n")
  lines.forEach((line, i) => {
    if (!/className="[^"]*\bgrid\b/.test(line)) return
    const cols = [...line.matchAll(/(?:^|[\s"])((?:sm|md|lg|xl):)?grid-cols-(\d+)/g)]
    if (!cols.length || cols.some((m) => !m[1])) return
    const smallest = cols.some((m) => m[1] === "sm:")
      ? "sm"
      : cols.some((m) => m[1] === "md:")
        ? "md"
        : "lg"
    const body = lines.slice(i, i + 40).join("\n").slice(0, 1400)
    const stat = /text-(2xl|3xl|4xl)|text-xl font-bold|font-bold text-2xl/.test(body)
    const form = /<(Input|Select|Textarea|Field)\b|label=/.test(body)
    const charts = /recharts|<ResponsiveContainer|<Bar |<Line |<Pie /.test(body)
    const kind = stat ? "STAT" : form ? "FORM" : charts ? "CHART" : "PANEL"
    const bps = cols.map((m) => m[1] + m[2]).join(",")
    rows.push({ f: f.split(/[\\/]/).slice(-2).join("/"), line: i + 1, smallest, bps, kind, snippet: line.trim().slice(0, 95) })
  })
}

const order = { lg: 0, md: 1, sm: 2 }
rows.sort((a, b) => order[a.smallest] - order[b.smallest] || a.kind.localeCompare(b.kind))
for (const r of rows) console.log(`${r.smallest.padEnd(3)} ${r.kind.padEnd(6)} ${r.f}:${r.line}  ${r.snippet}`)

const stat = rows.filter((r) => r.kind === "STAT" && r.smallest !== "sm")
console.log(`\n=== STAT rows that are single-column below md/lg (best 2-up candidates): ${stat.length} ===`)
stat.forEach((r) => console.log(`  ${r.smallest} ${r.bps}  ${r.f}:${r.line}`))
