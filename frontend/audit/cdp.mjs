// Minimal Chrome DevTools Protocol client (Node 24 native WebSocket, no deps).
// Used to measure real horizontal overflow at phone width across dashboard pages.
import { spawn } from "node:child_process"
import { setTimeout as sleep } from "node:timers/promises"
import { mkdirSync, rmSync } from "node:fs"

const CHROME = "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe"
const PORT = 9333
const PROFILE = "C:\\Users\\USER\\AppData\\Local\\Temp\\opencode\\cdp-profile"

export async function launchChrome() {
  rmSync(PROFILE, { recursive: true, force: true })
  mkdirSync(PROFILE, { recursive: true })
  const proc = spawn(
    CHROME,
    [
      "--headless=new",
      `--remote-debugging-port=${PORT}`,
      `--user-data-dir=${PROFILE}`,
      "--no-first-run",
      "--no-default-browser-check",
      "--disable-gpu",
      "--window-size=390,844",
      "about:blank",
    ],
    { stdio: "ignore" }
  )

  let list = null
  for (let i = 0; i < 60; i++) {
    try {
      const r = await fetch(`http://127.0.0.1:${PORT}/json/version`)
      if (r.ok) { list = await r.json(); break }
    } catch { /* not up yet */ }
    await sleep(250)
  }
  if (!list) throw new Error("Chrome CDP never came up")

  const ws = new WebSocket(list.webSocketDebuggerUrl)
  await new Promise((res, rej) => { ws.onopen = res; ws.onerror = rej })

  let id = 0
  const pending = new Map()
  const listeners = []
  ws.onmessage = (ev) => {
    const msg = JSON.parse(ev.data)
    if (msg.id && pending.has(msg.id)) {
      const { res, rej } = pending.get(msg.id)
      pending.delete(msg.id)
      msg.error ? rej(new Error(msg.error.message)) : res(msg.result)
    } else if (msg.method) {
      for (const fn of listeners) fn(msg)
    }
  }
  const send = (method, params = {}, sessionId) =>
    new Promise((res, rej) => {
      const mid = ++id
      pending.set(mid, { res, rej })
      ws.send(JSON.stringify({ id: mid, method, params, ...(sessionId ? { sessionId } : {}) }))
    })

  // New tab for our audit run.
  const { targetId } = await send("Target.createTarget", { url: "about:blank" })
  const { sessionId } = await send("Target.attachToTarget", { targetId, flatten: true })
  const call = (m, p) => send(m, p, sessionId)

  await call("Page.enable")
  await call("Runtime.enable")
  await call("Emulation.setDeviceMetricsOverride", {
    width: 390, height: 844, deviceScaleFactor: 3, mobile: true,
    screenWidth: 390, screenHeight: 844,
  })

  const close = async () => {
    try { ws.close() } catch { /* ignore */ }
    try { proc.kill() } catch { /* ignore */ }
  }
  return { call, close, listeners }
}

export async function evalIn(call, expression) {
  const r = await call("Runtime.evaluate", {
    expression, returnByValue: true, awaitPromise: true,
  })
  if (r.exceptionDetails) throw new Error(r.exceptionDetails.text || "eval failed")
  return r.result.value
}

export async function goto(call, url, waitMs = 3500) {
  await call("Page.navigate", { url })
  await sleep(waitMs)
}
