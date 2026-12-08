// Classify every `grid grid-cols-2` that has NO responsive prefix:
//   FORM  -> contains <Input>/<Select>/<Textarea> as a direct child: two fields
//            side by side at 390px is ~170px each, unusable. Must stack.
//   DATA  -> label/value rows only: tight but legible; still stack for comfort.
//   KEEP  -> signature blocks / KPI-style rows where 2-up is the design.
import { readFileSync, readdirSync, statSync } from "node:fs"
import { join } from "node:path"

const files = []
;(function walk(d) {
  for (const n of readdirSync(d)) {
    const p = join(d, n)
    statSync(p).isDirectory() ? walk(p) : /\.tsx?$/.test(n) && files.push(p)
  }
})("src")

const form = []
const data = []
const keep = []

for (const f of files) {
  const src = readFileSync(f, "utf8")
  const lines = src.split("\n")
  lines.forEach((line, i) => {
    if (!/grid-cols-2/.test(line)) return
    // already responsive if it carries any sm:/md:/lg:/xl: prefix on grid-cols
    if (/(sm|md|lg|xl):grid-cols-2/.test(line)) return
    if (/(sm|md|lg|xl):grid-cols-\d/.test(line)) return // e.g. grid-cols-2 lg:grid-cols-4

    // Grab the enclosing element's body: from here to the matching close is
    // approximated by taking the next ~14 lines (form pairs are short).
    const body = lines.slice(i, i + 14).join("\n")
    const entry = `${f}:${i + 1}  ${line.trim().slice(0, 90)}`

    if (/<(Input|Select|Textarea)\b/.test(body)) form.push(entry)
    else if (/flex justify-between|<Field\b|text-center/.test(body)) data.push(entry)
    else keep.push(entry)
  })
}

console.log(`=== FORM pairs - MUST stack on mobile (${form.length}) ===`)
form.forEach((e) => console.log("  " + e))
console.log(`\n=== DATA/label pairs - stack for comfort (${data.length}) ===`)
data.forEach((e) => console.log("  " + e))
console.log(`\n=== KEEP 2-up (${keep.length}) ===`)
keep.forEach((e) => console.log("  " + e))
