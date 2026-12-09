// Temporary DOM probe: confirms the app ships the merged dataset and that a
// formerly duplicated show now resolves to a single card.
import { spawn } from "node:child_process";

const BASE = process.env.BASE || "http://127.0.0.1:4100/";
const CHROME = "/usr/bin/chromium";
const port = 9500 + Math.floor(Math.random() * 400);

const chrome = spawn(CHROME, [
  "--headless=new", "--no-sandbox", "--disable-gpu",
  `--remote-debugging-port=${port}`, "--window-size=390,844", "about:blank",
]);

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function version() {
  for (let i = 0; i < 60; i++) {
    try {
      const r = await fetch(`http://127.0.0.1:${port}/json/version`);
      if (r.ok) return r.json();
    } catch {}
    await sleep(150);
  }
  throw new Error("chrome did not start");
}

const v = await version();
const ws = new WebSocket(v.webSocketDebuggerUrl);
let id = 0;
const pending = new Map();
ws.addEventListener("message", (e) => {
  const m = JSON.parse(e.data);
  if (m.id && pending.has(m.id)) {
    const { res, rej } = pending.get(m.id);
    pending.delete(m.id);
    m.error ? rej(new Error(JSON.stringify(m.error))) : res(m.result);
  }
});
await new Promise((r) => ws.addEventListener("open", r));
const send = (method, params = {}, sessionId) =>
  new Promise((res, rej) => {
    const mid = ++id;
    pending.set(mid, { res, rej });
    ws.send(JSON.stringify({ id: mid, method, params, sessionId }));
  });

const { targetId } = await send("Target.createTarget", { url: "about:blank" });
const { sessionId } = await send("Target.attachToTarget", { targetId, flatten: true });
const call = (m, p) => send(m, p, sessionId);
await call("Page.enable");
await call("Runtime.enable");
await call("Emulation.setDeviceMetricsOverride", {
  width: 390, height: 844, deviceScaleFactor: 2, mobile: true,
});
await call("Emulation.setTouchEmulationEnabled", { enabled: true, maxTouchPoints: 5 });

async function evalJs(expression) {
  const r = await call("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true });
  if (r.exceptionDetails) throw new Error(JSON.stringify(r.exceptionDetails));
  return r.result.value;
}

const settle = `new Promise(r => {
  const t0 = performance.now();
  const tick = () => {
    const busy = document.querySelector('.card') === null;
    if (!busy || performance.now() - t0 > 4000) r(true); else requestAnimationFrame(tick);
  };
  tick();
})`;

await call("Page.navigate", { url: BASE });
await sleep(1200);
await evalJs(settle);

const summary = await evalJs(`(() => {
  const cards = [...document.querySelectorAll('.card')];
  const total = document.body.innerText.match(/([\\d,]+)\\s+(?:shows|titles|programmes)/i);
  return { cards: cards.length, total: total && total[0], first: cards[0] && cards[0].innerText.replace(/\\n/g, ' | ').slice(0, 80) };
})()`);

const search = async (q) => {
  await evalJs(`(() => { location.hash = '#q=' + encodeURIComponent(${JSON.stringify(q)}); })()`);
  await sleep(700);
  return evalJs(`(() => {
    const cards = [...document.querySelectorAll('.card')];
    return { n: cards.length, titles: cards.slice(0, 3).map(c => (c.querySelector('.card-title') || c).innerText.trim().split('\\n')[0]) };
  })()`);
};

console.log("initial", JSON.stringify(summary));
for (const q of ["fly tales", "untalkative bunny", "spider clash", "wrong coast", "merrie melodies"]) {
  console.log(q, "->", JSON.stringify(await search(q)));
}

ws.close();
chrome.kill("SIGKILL");
