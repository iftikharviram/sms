// Measure every horizontally scrollable table at phone width: column count,
// rendered table width, and the longest single cell text. Flags tables whose
// width looks driven by an unbreakable long string rather than by columns.
import { readFileSync } from "node:fs"
import { launchChrome, evalIn, goto } from "./cdp.mjs"

const TOKEN = readFileSync("C:/Users/USER/AppData/Local/Temp/opencode/tok.txt", "utf8").trim()
const BASE = "http://localhost:3000"
const routes = process.argv.slice(2)

const { call, close } = await launchChrome()
const out = []
try {
  await goto(call, `${BASE}/login`, 2500)
  await evalIn(call, `localStorage.setItem("access_token", ${JSON.stringify(TOKEN)}); "ok"`)
  await goto(call, `${BASE}/dashboard`, 3500)

  for (const route of routes) {
    await goto(call, `${BASE}${route}`, 4000)
    const rows = await evalIn(call, `(() => {
      const res = []
      for (const box of document.querySelectorAll(".overflow-x-auto")) {
        const t = box.querySelector(":scope > table")
        if (!t) continue
        const ths = t.querySelectorAll("thead th")
        const cells = [...t.querySelectorAll("tbody td")]
        let longest = 0, longestText = ""
        for (const c of cells) {
          const len = (c.textContent || "").trim().length
          if (len > longest) { longest = len; longestText = (c.textContent||"").trim().slice(0, 40) }
        }
        res.push({
          cols: ths.length,
          tableW: Math.round(t.getBoundingClientRect().width),
          boxW: Math.round(box.clientWidth),
          scrolls: t.scrollWidth > box.clientWidth + 1,
          longest,
          longestText,
        })
      }
      return res
    })()`)
    for (const r of rows) out.push({ route, ...r })
  }
} finally {
  await close()
}

out.sort((a, b) => b.tableW - a.tableW)
console.log("route".padEnd(28), "cols tableW boxW  scroll  longest-cell")
for (const r of out) {
  console.log(
    r.route.padEnd(28),
    String(r.cols).padEnd(5),
    String(r.tableW).padEnd(6),
    String(r.boxW).padEnd(5),
    (r.scrolls ? "Y" : "-").padEnd(6),
    `${r.longest}  ${r.longestText}`
  )
}
const wide = out.filter((r) => r.tableW > 1400)
console.log(`\n=== tables wider than 1400px on a 390px screen: ${wide.length} ===`)
wide.forEach((r) => console.log(`  ${r.route}  ${r.cols} cols  ${r.tableW}px  longest=${r.longest} :: ${r.longestText}`))
