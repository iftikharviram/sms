// Mobile overflow audit: loads each dashboard route at 390x844 (iPhone-ish)
// and reports elements wider than the viewport, plus document scroll width.
import { readFileSync, writeFileSync } from "node:fs"
import { execSync } from "node:child_process"
import { launchChrome, evalIn, goto } from "./cdp.mjs"

const TOKEN = readFileSync("C:/Users/USER/AppData/Local/Temp/opencode/tok.txt", "utf8").trim()
const BASE = "http://localhost:3000"

// Routes pulled straight from the source tree so we never audit a stale list.
const files = execSync(
  'find "src/app/(dashboard)" -name "page.tsx"',
  { cwd: "C:/sms/frontend", encoding: "utf8" }
).trim().split("\n")

const routes = files.map((f) => {
  let r = f
    .replace(/^src\/app/, "")
    .replace(/\/page\.tsx$/, "")
    .replace(/\[([^\]]+)\]/g, (_, name) => (name === "examId" ? "2" : "1"))
  if (r === "" || r === "/(dashboard)") r = "/dashboard"
  return r.replace("/(dashboard)", "")
})

const INTERACTIVE = ["/login", "/register", "/forgot-password"]
const skip = routes.filter((r) => INTERACTIVE.includes(r))

const { call, close } = await launchChrome()
const results = []

try {
  // Seed the auth token on the origin, then land on the dashboard.
  await goto(call, `${BASE}/login`, 2500)
  await evalIn(call, `localStorage.setItem("access_token", ${JSON.stringify(TOKEN)}); "ok"`)
  await goto(call, `${BASE}/dashboard`, 4000)
  const seeded = await evalIn(call, `location.pathname`)
  if (seeded !== "/dashboard") {
    throw new Error(`auth token rejected - landed on ${seeded}. Refresh tok.txt and re-run.`)
  }

  for (const route of skip.length ? routes.filter((r) => !INTERACTIVE.includes(r)) : routes) {
    await goto(call, `${BASE}${route}`, 3200)
    const report = await evalIn(call, `(() => {
      const vw = document.documentElement.clientWidth
      const doc = document.documentElement.scrollWidth
      const bad = []
      const seen = new Set()
      for (const el of document.querySelectorAll("body *")) {
        const r = el.getBoundingClientRect()
        if (r.width === 0 || r.height === 0) continue
        if (r.right > vw + 1) {
          const cls = (el.className && typeof el.className === "string") ? el.className : ""
          const key = el.tagName + "." + cls.slice(0, 70)
          if (seen.has(key)) continue
          seen.add(key)
          bad.push({
            tag: el.tagName,
            cls: cls.slice(0, 90),
            right: Math.round(r.right),
            w: Math.round(r.width),
            text: (el.textContent || "").trim().slice(0, 45),
          })
        }
      }
      bad.sort((a, b) => b.right - a.right)
      return {
        title: (document.querySelector("h1")?.textContent || document.title || "").trim().slice(0, 55),
        vw, doc, overflow: doc - vw, bad: bad.slice(0, 6),
        bodyText: (document.body.innerText || "").slice(0, 60),
      }
    })()`)

    results.push({ route, ...report })
    const flag = report.overflow > 2 ? "OVERFLOW" : "ok"
    console.log(`${flag.padEnd(8)} ${String(report.overflow).padStart(5)}px  ${route}  :: ${report.title}`)
  }
} finally {
  await close()
}

const broken = results.filter((r) => r.overflow > 2)
writeFileSync(
  "C:/sms/frontend/audit/report.json",
  JSON.stringify({ scanned: results.length, brokenCount: broken.length, results }, null, 2)
)
console.log(`\n=== ${broken.length}/${results.length} routes overflow horizontally ===`)
for (const b of broken) {
  console.log(`\n${b.route}  (+${b.overflow}px)  ${b.title}`)
  for (const x of b.bad.slice(0, 4)) console.log(`    ${x.tag} w=${x.w} right=${x.right} :: ${x.cls}`)
}
