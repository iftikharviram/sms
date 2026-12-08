// Decisive test: inject a full-screen red overlay into the CURRENT dom, shoot,
// then sample the PNG's centre pixel.
//   red   -> the screenshot reflects the live DOM (the image viewer was stale)
//   other -> Chrome is returning a stale frame (screenshot pipeline is broken)
import { readFileSync, writeFileSync } from "node:fs"
import { launchChrome, evalIn, goto } from "./cdp.mjs"

const TOKEN = readFileSync("C:/Users/USER/AppData/Local/Temp/opencode/tok.txt", "utf8").trim()
const BASE = "http://localhost:3000"
const route = process.argv[2] || "/dashboard"
const FILE = "C:/Users/USER/AppData/Local/Temp/opencode/redtest.png"

const { call, close } = await launchChrome()
try {
  await goto(call, `${BASE}/login`, 2500)
  await evalIn(call, `localStorage.setItem("access_token", ${JSON.stringify(TOKEN)}); "ok"`)
  await goto(call, `${BASE}${route}`, 5000)
  const before = await evalIn(call, `location.pathname + " | " + (document.querySelector("h1")?.textContent || "?")`)

  await evalIn(call, `(() => {
    const d = document.createElement("div")
    d.id = "__redtest"
    d.style.cssText = "position:fixed;inset:0;background:#ff0000;z-index:2147483647"
    document.body.appendChild(d)
    return "overlay added"
  })()`)
  await new Promise((r) => setTimeout(r, 800))

  const { data } = await call("Page.captureScreenshot", { format: "png" })
  writeFileSync(FILE, Buffer.from(data, "base64"))
  await evalIn(call, `document.getElementById("__redtest")?.remove(); "removed"`)
  console.log("page:", before)

  await call("Page.navigate", { url: "file:///" + FILE.split("\\").join("/") })
  await new Promise((r) => setTimeout(r, 1500))
  const px = await evalIn(
    call,
    `(async () => {
      const img = document.querySelector("img")
      await img.decode()
      const c = document.createElement("canvas")
      c.width = img.naturalWidth; c.height = img.naturalHeight
      const x = c.getContext("2d"); x.drawImage(img, 0, 0)
      const p = (a, b) => [...x.getImageData(a, b, 1, 1).data].slice(0, 3)
      return { w: img.naturalWidth, h: img.naturalHeight, centre: p(Math.round(c.width/2), Math.round(c.height/2)) }
    })()`
  )
  const [r, g, b] = px.centre
  console.log("centre pixel:", JSON.stringify(px.centre))
  console.log(
    r > 200 && g < 60 && b < 60
      ? "VERDICT: RED -> screenshot matches the live DOM; the image viewer was serving stale images"
      : "VERDICT: NOT RED -> Chrome captured a stale frame"
  )
} finally {
  await close()
}
