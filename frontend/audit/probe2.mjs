import { readFileSync, writeFileSync } from "node:fs"
import { launchChrome, evalIn, goto } from "./cdp.mjs"
const TOKEN = readFileSync("C:/Users/USER/AppData/Local/Temp/opencode/tok.txt", "utf8").trim()
const BASE = "http://localhost:3000"
const { call, close } = await launchChrome()
try {
  await goto(call, `${BASE}/login`, 2500)
  await evalIn(call, `localStorage.setItem("access_token", ${JSON.stringify(TOKEN)}); "ok"`)
  await goto(call, `${BASE}/homework`, 5000)
  const before = await evalIn(call, `({href: location.href, title: document.title, h1: document.querySelector('h1')?.textContent, dialogs: document.querySelectorAll('[role=dialog]').length, fixed: [...document.querySelectorAll('.fixed')].filter(e=>getComputedStyle(e).display!=='none').length, body: document.body.innerText.slice(0,80)})`)
  console.log("BEFORE SHOT:", JSON.stringify(before, null, 1))
  const { data } = await call("Page.captureScreenshot", { format: "png", captureBeyondViewport: false })
  writeFileSync("C:/sms/frontend/audit/shots/_probe2.png", Buffer.from(data, "base64"))
  const after = await evalIn(call, `({href: location.href, title: document.title, h1: document.querySelector('h1')?.textContent})`)
  console.log("AFTER SHOT:", JSON.stringify(after))
} finally { await close() }
