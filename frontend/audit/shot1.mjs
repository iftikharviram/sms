// Screenshot one route, optionally running a JS snippet first (e.g. open a modal).
// Usage: node audit/shot1.mjs <route> <outName> ["<js to run>"]
import { readFileSync, mkdirSync, writeFileSync } from "node:fs"
import { launchChrome, evalIn, goto } from "./cdp.mjs"

const TOKEN = readFileSync("C:/Users/USER/AppData/Local/Temp/opencode/tok.txt", "utf8").trim()
const BASE = "http://localhost:3000"
const OUT = "C:/sms/frontend/audit/shots"
mkdirSync(OUT, { recursive: true })

const [route, outName, js] = process.argv.slice(2)
if (!route || !outName) {
  console.error("usage: node audit/shot1.mjs <route> <outName> [js]")
  process.exit(1)
}

const { call, close } = await launchChrome()
try {
  await goto(call, `${BASE}/login`, 2500)
  await evalIn(call, `localStorage.setItem("access_token", ${JSON.stringify(TOKEN)}); "ok"`)
  await goto(call, `${BASE}${route}`, 4500)
  if (js) {
    const r = await evalIn(call, `(async () => { ${js} ; await new Promise(r => setTimeout(r, 1200)); return "ran" })()`)
    console.log("js ->", r)
  }
  const full = process.argv.includes("--full")
  const { data } = await call("Page.captureScreenshot", {
    format: "png",
    ...(full ? { captureBeyondViewport: true } : {}),
  })
  writeFileSync(`${OUT}/${outName}.png`, Buffer.from(data, "base64"))
  const info = await evalIn(call, `(() => ({
    vw: document.documentElement.clientWidth,
    doc: document.documentElement.scrollWidth,
    path: location.pathname,
    h1: document.querySelector("h1")?.textContent || "(no h1)",
    tokLen: (localStorage.getItem("access_token") || "").length,
    bodyHead: document.body.innerText.slice(0, 60).replace(/\\n/g, " / "),
  }))()`)
  console.log(
    `shot ${route} -> ${outName}.png  vw=${info.vw} doc=${info.doc}  path=${info.path}  tokLen=${info.tokLen}\n` +
      `   h1=${info.h1}  body=${info.bodyHead}`
  )
} finally {
  await close()
}
