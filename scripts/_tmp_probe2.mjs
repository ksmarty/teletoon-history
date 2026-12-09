// Inspect what a search result actually renders: one .card per record, or more?
import { spawn } from "node:child_process";
const BASE = process.env.BASE || "http://127.0.0.1:4100/preview/5026f008fd8a/";
const CHROME = "/usr/bin/chromium";
const port = 9500 + Math.floor(Math.random() * 400);
const chrome = spawn(CHROME, ["--headless=new", "--no-sandbox", "--disable-gpu",
  `--remote-debugging-port=${port}`, "--window-size=390,844", "about:blank"]);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function version() {
  for (let i = 0; i < 60; i++) {
    try { const r = await fetch(`http://127.0.0.1:${port}/json/version`); if (r.ok) return r.json(); } catch {}
    await sleep(150);
  }
  throw new Error("chrome did not start");
}
const v = await version();
const ws = new WebSocket(v.webSocketDebuggerUrl);
let id = 0; const pending = new Map();
ws.addEventListener("message", (e) => {
  const m = JSON.parse(e.data);
  if (m.id && pending.has(m.id)) { const { res, rej } = pending.get(m.id); pending.delete(m.id); m.error ? rej(new Error(JSON.stringify(m.error))) : res(m.result); }
});
await new Promise((r) => ws.addEventListener("open", r));
const send = (method, params = {}, sessionId) => new Promise((res, rej) => { const mid = ++id; pending.set(mid, { res, rej }); ws.send(JSON.stringify({ id: mid, method, params, sessionId })); });
const { targetId } = await send("Target.createTarget", { url: "about:blank" });
const { sessionId } = await send("Target.attachToTarget", { targetId, flatten: true });
const call = (m, p) => send(m, p, sessionId);
await call("Page.enable"); await call("Runtime.enable");
await call("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 2, mobile: true });
async function evalJs(expression) {
  const r = await call("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true });
  if (r.exceptionDetails) throw new Error(JSON.stringify(r.exceptionDetails));
  return r.result.value;
}
await call("Page.navigate", { url: BASE + "#q=untalkative%20bunny" });
await sleep(2500);
console.log(JSON.stringify(await evalJs(`(() => {
  const cards = [...document.querySelectorAll('.card')];
  return cards.map(c => ({ cls: c.className, id: c.dataset.id || c.getAttribute('data-id'), text: c.innerText.replace(/\\n/g, ' | ').slice(0, 60), parent: c.parentElement.className }));
})()`), null, 1));
console.log("count line:", await evalJs(`(document.body.innerText.match(/[\\d,]+\\s+MATCHES?/i) || ['none'])[0]`));
ws.close(); chrome.kill("SIGKILL");
