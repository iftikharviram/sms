// Static pass over every <table> in src/ to count its column count and report
// which ones have neither a min-width nor (per-file) a scroll wrapper.
import { readFileSync, readdirSync, statSync } from "node:fs"
import { join } from "node:path"

const ROOT = "C:/sms/frontend/src"
const out = []

function walk(dir) {
  for (const name of readdirSync(dir)) {
    const p = join(dir, name)
    const s = statSync(p)
    if (s.isDirectory()) walk(p)
    else if (/\.tsx?$/.test(name)) out.push(p)
  }
}
walk(ROOT)

const rows = []
for (const file of out) {
  const src = readFileSync(file, "utf8")
  if (!src.includes("<table")) continue
  const hasScroll = src.includes("overflow-x-auto")
  const hasMinW = /min-w-\[/.test(src)

  // Split on <table ...> and inspect each block's header row.
  const blocks = src.split(/<table[\s>]/).slice(1)
  blocks.forEach((b, i) => {
    const head = b.slice(0, b.indexOf("</thead>") > 0 ? b.indexOf("</thead>") : 4000)
    const firstTr = head.match(/<tr[\s\S]*?<\/tr>/)
    const cols = firstTr ? (firstTr[0].match(/<th[\s>]/g) || []).length : 0
    if (cols === 0) return
    rows.push({ file: file.replace(/\\/g, "/").replace("C:/sms/frontend/", ""), i, cols, hasScroll, hasMinW })
  })
}

const byFile = new Map()
for (const r of rows) {
  const e = byFile.get(r.file) || { cols: [], hasScroll: r.hasScroll, hasMinW: r.hasMinW }
  e.cols.push(r.cols)
  byFile.set(r.file, e)
}

const need = [...byFile.entries()].filter(([, v]) => !v.hasMinW)
console.log(`tables analysed: ${rows.length}  in ${byFile.size} files`)
console.log(`files whose tables have NO min-w: ${need.length}\n`)

const noScroll = need.filter(([, v]) => !v.hasScroll)
const scrolls = need.filter(([, v]) => v.hasScroll)

console.log(`--- NO scroll + NO min-w  (true crush, ${noScroll.length} files) ---`)
for (const [f, v] of noScroll) console.log(`  ${v.cols.join(",")}  ${f}`)

console.log(`\n--- scrolls but NO min-w (${scrolls.length} files) ---`)
for (const [f, v] of scrolls) console.log(`  cols=[${v.cols.join(",")}]  ${f}`)

const wide = scrolls.filter(([, v]) => Math.max(...v.cols) >= 7)
console.log(`\n--- scrolls, no min-w, and >=7 columns (definitely mush on 390px): ${wide.length} files ---`)
for (const [f, v] of wide) console.log(`  cols=[${v.cols.join(",")}]  ${f}`)
