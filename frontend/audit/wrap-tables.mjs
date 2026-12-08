// Wrap bare tables in a scroll container.
//
// Two shapes exist in this codebase:
//   1. <CardContent className="p-0"> immediately followed by <table>
//      -> add `overflow-x-auto` to that CardContent (house style already used
//         by fees/students/etc, so it stays visually identical on desktop)
//   2. a <table> with no scroll ancestor at all (myexams result card)
//      -> wrap it in <div className="overflow-x-auto">
//
// Only touches tables that have NO `overflow-x-auto` anywhere in the file's
// enclosing wrapper, and prints every edit so nothing happens silently.
import { readFileSync, writeFileSync } from "node:fs"

const REPORT = []
const DRY = process.argv.includes("--dry")

// --- shape 1: CardContent p-0 directly followed by <table> -----------------
const cardFiles = [
  "src/app/(dashboard)/families/policies/page.tsx",
  "src/app/(dashboard)/families/[id]/page.tsx",
  "src/app/(dashboard)/exams/[id]/award/page.tsx",
  "src/components/risk-alerts/risk-alerts-page.tsx",
  "src/components/attendance/parent-leave-portal.tsx",
  "src/components/attendance/self-attendance-portal.tsx",
  "src/components/attendance/teacher-leave-manager.tsx",
]

for (const file of cardFiles) {
  let src = readFileSync(file, "utf8")
  const before = src

  // <CardContent className="p-0">  ...whitespace...  <table
  src = src.replace(
    /(<CardContent className="p-0">)(\s*)(<table)/g,
    (m, open, ws, tbl) => {
      if (m.includes("overflow-x-auto")) return m
      REPORT.push(`${file}: CardContent p-0 + overflow-x-auto`)
      return `<CardContent className="p-0 overflow-x-auto">${ws}${tbl}`
    }
  )

  if (src !== before && !DRY) writeFileSync(file, src)
}

// --- shape 2: table with no scroll ancestor -> wrap in a div ---------------
const bare = [
  { file: "src/app/(dashboard)/myexams/[examId]/page.tsx", marker: "{/* subject table */}" },
]

for (const { file, marker } of bare) {
  let src = readFileSync(file, "utf8")
  if (src.includes("overflow-x-auto")) {
    REPORT.push(`${file}: already has overflow-x-auto, skipped`)
    continue
  }
  const idx = src.indexOf(marker)
  if (idx === -1) {
    REPORT.push(`${file}: MARKER NOT FOUND - manual check needed`)
    continue
  }
  const tblStart = src.indexOf("<table", idx)
  const tblEnd = src.indexOf("</table>", tblStart)
  if (tblStart === -1 || tblEnd === -1) {
    REPORT.push(`${file}: table bounds not found - manual check needed`)
    continue
  }
  const close = tblEnd + "</table>".length
  const inner = src.slice(tblStart, close)
  const indentMatch = src.slice(Math.max(0, tblStart - 80), tblStart).match(/(\s*)$/)
  const indent = indentMatch ? indentMatch[1] : "        "
  const wrapped =
    src.slice(0, tblStart) +
    `<div className="overflow-x-auto">\n${indent}  ` +
    inner.replace(/\n/g, `\n${indent}  `) +
    `\n${indent}</div>` +
    src.slice(close)
  REPORT.push(`${file}: wrapped bare <table> in overflow-x-auto div`)
  if (!DRY) writeFileSync(file, wrapped)
}

console.log(DRY ? "=== DRY RUN - no files written ===" : "=== written ===")
for (const r of REPORT) console.log("  " + r)
console.log(`total: ${REPORT.length}`)
