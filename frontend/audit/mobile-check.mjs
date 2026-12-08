// Objective mobile QA at 390x844 across every dashboard route.
//
// Checks the things that actually make a phone experience bad, and prints
// counts rather than screenshots (screenshots need a human; these do not):
//   1. horizontal document overflow
//   2. tap targets shorter than 40px (buttons / clickable rows)
//   3. form controls under 16px (iOS Safari zooms the viewport on focus)
//   4. clipped text (element scrolls but is cut off with no scroll container)
//   5. KPI/stat grids that collapsed to ONE column on a phone
//   6. wide tables with no horizontal scroll container
import { readFileSync, writeFileSync } from "node:fs"
import { execSync } from "node:child_process"
import { launchChrome, evalIn, goto } from "./cdp.mjs"

const TOKEN = readFileSync("C:/Users/USER/AppData/Local/Temp/opencode/tok.txt", "utf8").trim()
const BASE = "http://localhost:3000"

const files = execSync('find "src/app/(dashboard)" -name "page.tsx"', {
  cwd: "C:/sms/frontend",
  encoding: "utf8",
}).trim().split("\n")

const routes = files
  .map((f) => {
    let r = f.replace(/^src\/app/, "").replace(/\/page\.tsx$/, "").replace(/\[([^\]]+)\]/g, () => "1")
    if (r === "" || r === "/(dashboard)") r = "/dashboard"
    return r.replace("/(dashboard)", "")
  })
  .filter((r) => !["/login", "/register", "/forgot-password"].includes(r))

const PROBE = `(() => {
  const vw = document.documentElement.clientWidth
  const out = { overflow: document.documentElement.scrollWidth - vw, small: [], tiny: [], clipped: [], stat1: [], wide: [] }

  for (const el of document.querySelectorAll("button, a[href], [role=button]")) {
    const r = el.getBoundingClientRect()
    if (r.width === 0 || r.height === 0) continue
    if (el.closest("[aria-hidden=true]") || el.className.includes("lg:hidden")) continue
    if (r.height < 40) out.small.push((el.textContent || el.getAttribute("aria-label") || "?").trim().slice(0, 24) + " h=" + Math.round(r.height))
  }

  for (const el of document.querySelectorAll("input, select, textarea")) {
    if (["checkbox", "radio", "hidden", "button", "submit", "range", "file"].includes(el.type)) continue
    const r = el.getBoundingClientRect()
    if (r.width === 0) continue
    const fs = parseFloat(getComputedStyle(el).fontSize)
    if (fs < 16) out.tiny.push(el.type + " fs=" + fs)
  }

  for (const el of document.querySelectorAll("p, span, td, th, h1, h2, h3, label, div")) {
    const r = el.getBoundingClientRect()
    if (r.width === 0 || r.height === 0) continue
    if (el.children.length) continue
    if (el.scrollWidth > el.clientWidth + 2 && getComputedStyle(el).overflowX === "hidden") {
      out.clipped.push((el.textContent || "").trim().slice(0, 30) + " cut " + el.scrollWidth + ">" + el.clientWidth)
    }
  }

  for (const g of document.querySelectorAll(".grid")) {
    const cols = getComputedStyle(g).gridTemplateColumns.split(" ").filter(Boolean)
    const kids = [...g.children].filter((k) => k.getBoundingClientRect().height > 0)
    if (!kids.length) continue
    const text = g.textContent || ""
    const looksStat = /\\d/.test(text) && text.length < 400 && kids.length >= 3
    if (looksStat && cols.length === 1 && kids.length > 1) out.stat1.push(kids.length + " items -> 1 col")
  }

  for (const box of document.querySelectorAll(".overflow-x-auto")) {
    const t = box.querySelector(":scope > table")
    if (!t) continue
    if (t.scrollWidth > box.clientWidth + 4 && box.clientWidth >= vw - 8) {
      out.wide.push(t.querySelectorAll("thead th").length + " cols " + t.scrollWidth + "px no-scroll")
    }
  }
  return out
})()`

const { call, close } = await launchChrome()
const issues = []
try {
  await goto(call, `${BASE}/login`, 2500)
  await evalIn(call, `localStorage.setItem("access_token", ${JSON.stringify(TOKEN)}); "ok"`)
  await goto(call, `${BASE}/dashboard`, 4000)
  const seeded = await evalIn(call, `location.pathname`)
  if (seeded !== "/dashboard") {
    throw new Error(`auth token rejected - landed on ${seeded}. Refresh tok.txt and re-run.`)
  }

  for (const route of routes) {
    await goto(call, `${BASE}${route}`, 3000)
    const r = await evalIn(call, PROBE)
    const flags = []
    if (r.overflow > 2) flags.push(`OVERFLOW +${r.overflow}px`)
    if (r.small.length) flags.push(`${r.small.length} small taps`)
    if (r.tiny.length) flags.push(`${r.tiny.length} inputs <16px`)
    if (r.clipped.length) flags.push(`${r.clipped.length} clipped text`)
    if (r.stat1.length) flags.push(`${r.stat1.length} stat grids 1-col`)
    if (r.wide.length) flags.push(`${r.wide.length} wide tables unscrollable`)
    if (flags.length) issues.push({ route, flags, r })
    console.log(`${flags.length ? "ISSUE" : "ok   "} ${route.padEnd(34)} ${flags.join(" · ")}`)
  }
} finally {
  await close()
}

writeFileSync("C:/sms/frontend/audit/mobile.json", JSON.stringify(issues, null, 2))
const tally = {}
for (const i of issues) for (const f of i.flags) tally[f.replace(/^\d+ /, "N ")] = (tally[f.replace(/^\d+ /, "N ")] || 0) + 1
console.log(`\n=== ${issues.length}/${routes.length} routes with at least one flag ===`)
console.log("flag tally:", JSON.stringify(tally, null, 1))
