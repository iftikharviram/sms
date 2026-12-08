// Load a route at phone width and dump console errors + body text.
// Usage: node audit/diag.mjs /fee-defaulters
import { readFileSync } from "node:fs"
import { launchChrome, evalIn, goto } from "./cdp.mjs"

const route = process.argv[2] || "/fee-defaulters"
const BASE = "http://localhost:3000"
const TOKEN = readFileSync("C:/Users/USER/AppData/Local/Temp/opencode/tok.txt", "utf8").trim()

const { call, close, listeners } = await launchChrome()
const errors = []
const warns = []
listeners.push((msg) => {
  if (msg.method === "Runtime.consoleAPICalled") {
    const t = msg.params.type
    const text = (msg.params.args || []).map((a) => a.value ?? a.description ?? "").join(" ")
    if (t === "error") errors.push(text)
    else if (t === "warning") warns.push(text)
  } else if (msg.method === "Runtime.exceptionThrown") {
    const d = msg.params.exceptionDetails
    errors.push(
      "EXCEPTION: " +
        (d?.exception?.description || d?.text || "") +
        (d?.url ? `  @ ${d.url}:${d.lineNumber}` : "")
    )
  }
})

try {
  await goto(call, `${BASE}/login`, 2500)
  await evalIn(call, `localStorage.setItem("access_token", ${JSON.stringify(TOKEN)}); "ok"`)
  await goto(call, `${BASE}${route}`, 5000)

  const info = await evalIn(call, `(() => ({
    title: (document.querySelector("h1")?.textContent || document.title || "").trim().slice(0,70),
    text: document.body.innerText.replace(/\\n{2,}/g,"\\n").slice(0, 1000),
    vw: document.documentElement.clientWidth,
    doc: document.documentElement.scrollWidth,
  }))()`)

  console.log("=== TITLE ===\n" + info.title)
  console.log(`\n=== VIEWPORT ${info.vw} / DOC ${info.doc} ===`)
  console.log("\n=== BODY TEXT ===\n" + info.text)
  console.log("\n=== CONSOLE ERRORS ===")
  errors.slice(0, 8).forEach((e) => console.log("  " + e.slice(0, 400)))
  if (!errors.length) console.log("  (none)")
  console.log("\n=== WARNINGS ===")
  warns.slice(0, 5).forEach((e) => console.log("  " + e.slice(0, 300)))
  if (!warns.length) console.log("  (none)")
} finally {
  await close()
}
