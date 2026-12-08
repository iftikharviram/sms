// Ground truth for screenshots: shoot a route, then decode the PNG in-browser
// and sample its colours. Tells us whether the captured pixels match the DOM
// without trusting any image viewer.
import { readFileSync, writeFileSync } from "node:fs"
import { launchChrome, evalIn, goto } from "./cdp.mjs"

const TOKEN = readFileSync("C:/Users/USER/AppData/Local/Temp/opencode/tok.txt", "utf8").trim()
const BASE = "http://localhost:3000"
const route = process.argv[2] || "/homework"
const FILE = "C:/Users/USER/AppData/Local/Temp/opencode/verify.png"

const { call, close } = await launchChrome()
try {
  await goto(call, `${BASE}/login`, 2500)
  await evalIn(call, `localStorage.setItem("access_token", ${JSON.stringify(TOKEN)}); "ok"`)
  await goto(call, `${BASE}${route}`, 5000)
  const dom = await evalIn(
    call,
    `document.querySelector("h1")?.textContent + " | dialogs=" + document.querySelectorAll("[role=dialog]").length`
  )
  const { data } = await call("Page.captureScreenshot", { format: "png" })
  writeFileSync(FILE, Buffer.from(data, "base64"))
  console.log("DOM before shot:", dom)

  const url = "file:///" + FILE.split("\\").join("/")
  await call("Page.navigate", { url })
  await new Promise((r) => setTimeout(r, 1500))
  const sample = await evalIn(
    call,
    `(async () => {
      const img = document.querySelector("img")
      if (!img) return { error: "no img: " + document.body.innerText.slice(0, 120) }
      await img.decode()
      const c = document.createElement("canvas")
      c.width = img.naturalWidth; c.height = img.naturalHeight
      const x = c.getContext("2d"); x.drawImage(img, 0, 0)
      const px = (a, b) => [...x.getImageData(a, b, 1, 1).data].slice(0, 3)
      return { w: img.naturalWidth, h: img.naturalHeight,
        corner: px(60, 60), upperMid: px(600, 700), midLeft: px(60, 1400) }
    })()`
  )
  console.log("PNG sample:", JSON.stringify(sample))
  if (sample.error) console.log("VERDICT: could not decode")
  else {
    const [r, g, b] = sample.upperMid
    console.log(`VERDICT: rgb(${r},${g},${b}) -> ` + (r > 240 && g < 245 && b < 245 ? "PINK/MODAL (mismatch)" : "LIGHT (matches page)"))
  }
} finally {
  await close()
}
