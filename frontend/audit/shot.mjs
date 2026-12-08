// Capture phone-width (390x844) screenshots of key routes for visual review.
import { readFileSync, mkdirSync } from "node:fs"
import { launchChrome, evalIn, goto } from "./cdp.mjs"

const TOKEN = readFileSync("C:/Users/USER/AppData/Local/Temp/opencode/tok.txt", "utf8").trim()
const BASE = "http://localhost:3000"
const OUT = "C:/sms/frontend/audit/shots"
mkdirSync(OUT, { recursive: true })

const routes = process.argv.slice(2).length
  ? process.argv.slice(2)
  : ["/dashboard", "/students", "/fees", "/exams", "/attendance", "/homework"]

const { call, close } = await launchChrome()
try {
  await goto(call, `${BASE}/login`, 2500)
  await evalIn(call, `localStorage.setItem("access_token", ${JSON.stringify(TOKEN)}); "ok"`)

  for (const route of routes) {
    await goto(call, `${BASE}${route}`, 4200)
    const { data } = await call("Page.captureScreenshot", { format: "png" })
    const name = route.replace(/\//g, "_") || "_root"
    const { writeFileSync } = await import("node:fs")
    writeFileSync(`${OUT}/${name}.png`, Buffer.from(data, "base64"))
    console.log(`shot ${route} -> ${name}.png`)
  }
} finally {
  await close()
}
