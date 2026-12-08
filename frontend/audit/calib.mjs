// Calibrate: for tables that ALREADY declare min-w, print cols -> px so new
// values match the house style rather than inventing numbers.
import { readFileSync, readdirSync, statSync } from "node:fs"
import { join } from "node:path"

const ROOT = "C:/sms/frontend/src"
const files = []
;(function walk(d) {
  for (const n of readdirSync(d)) {
    const p = join(d, n)
    statSync(p).isDirectory() ? walk(p) : /\.tsx?$/.test(n) && files.push(p)
  }
})(ROOT)

const pairs = []
for (const f of files) {
  const src = readFileSync(f, "utf8")
  if (!src.includes("<table")) continue
  for (const b of src.split(/<table[\s>]/).slice(1)) {
    const m = b.match(/^className="([^"]*)"/)
    if (!m) continue
    const mw = m[1].match(/min-w-\[(\d+)px\]/)
    if (!mw) continue
    const cut = b.indexOf("</thead>")
    const head = b.slice(0, cut > 0 ? cut : 4000)
    const tr = head.match(/<tr[\s\S]*?<\/tr>/)
    const cols = tr ? (tr[0].match(/<th[\s>]/g) || []).length : 0
    if (cols) pairs.push({ cols, px: Number(mw[1]), file: f.split(/[\\/]/).pop() })
  }
}

pairs.sort((a, b) => a.cols - b.cols || a.px - b.px)
console.log("cols -> min-w px  (existing house style)")
for (const p of pairs) console.log(`  ${String(p.cols).padStart(2)} -> ${String(p.px).padStart(4)}px   ${p.file}`)

const byCols = new Map()
for (const p of pairs) {
  const a = byCols.get(p.cols) || []
  a.push(p.px)
  byCols.set(p.cols, a)
}
console.log("\nmedian per column count:")
for (const [c, arr] of [...byCols].sort((a, b) => a[0] - b[0])) {
  arr.sort((x, y) => x - y)
  const med = arr[Math.floor(arr.length / 2)]
  console.log(`  ${c} cols -> ${med}px  (${(med / c).toFixed(0)}/col)  n=${arr.length}`)
}
