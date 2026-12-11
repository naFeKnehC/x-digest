// 移动端加载探针：启动 headless Chrome，用 CDP 模拟手机视口/CPU/网络，测量首屏与资源。
// 用法：node mobile-probe.mjs <file-url> <scenario-json>
// scenario: {name, width, height, dpr, cpu, net:"none"|"3g", blockImagesHost, noImages}
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";

const CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const url = process.argv[2];
const cfg = JSON.parse(process.argv[3] || "{}");
const name = cfg.name || "default";
const port = 9300 + Math.floor(Math.random() * 400);
const profile = fs.mkdtempSync(`${os.tmpdir()}/xd-probe-`);

const args = [
  "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
  "--disable-background-networking", "--disable-component-update", "--disable-sync",
  `--remote-debugging-port=${port}`, `--user-data-dir=${profile}`,
  "--window-size=390,844", "about:blank",
];
if (cfg.blockImagesHost) args.unshift(`--host-resolver-rules=MAP ${cfg.blockImagesHost} ~NOTFOUND`);
if (cfg.noImages) args.unshift("--blink-settings=imagesEnabled=false");

const chrome = spawn(CHROME, args, { stdio: ["ignore", "ignore", "pipe"] });
let chromeErr = "";
chrome.stderr.on("data", d => { chromeErr += d.toString(); });

const sleep = ms => new Promise(r => setTimeout(r, ms));

async function getWs() {
  for (let i = 0; i < 100; i++) {
    try {
      const r = await fetch(`http://127.0.0.1:${port}/json/list`);
      const list = await r.json();
      const page = list.find(t => t.type === "page");
      if (page) return page.webSocketDebuggerUrl;
    } catch {}
    await sleep(100);
  }
  throw new Error("chrome devtools not ready: " + chromeErr.slice(-500));
}

const wsUrl = await getWs();
const ws = new WebSocket(wsUrl);
await new Promise((res, rej) => { ws.onopen = res; ws.onerror = rej; });

let id = 0;
const pending = new Map();
const events = [];
ws.onmessage = ev => {
  const msg = JSON.parse(ev.data);
  if (msg.id !== undefined) {
    const p = pending.get(msg.id);
    if (p) { pending.delete(msg.id); msg.error ? p.reject(new Error(JSON.stringify(msg.error))) : p.resolve(msg.result); }
  } else {
    events.push(msg);
  }
};
function send(method, params = {}) {
  return new Promise((resolve, reject) => {
    const mid = ++id;
    pending.set(mid, { resolve, reject });
    ws.send(JSON.stringify({ id: mid, method, params }));
  });
}

await send("Page.enable");
await send("Network.enable");
await send("Runtime.enable");
await send("Performance.enable");
await send("Page.setLifecycleEventsEnabled", { enabled: true });
await send("Emulation.setDeviceMetricsOverride", {
  width: cfg.width || 390, height: cfg.height || 844,
  deviceScaleFactor: cfg.dpr || 3, mobile: true,
});
await send("Emulation.setUserAgentOverride", {
  userAgent: "Mozilla/5.0 (iPhone; CPU iPhone OS 18_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.5 Mobile/15E148 Safari/604.1",
});
if (cfg.cpu) await send("Emulation.setCPUThrottlingRate", { rate: cfg.cpu });
if (cfg.net === "3g") {
  await send("Network.emulateNetworkConditions", {
    offline: false, latency: 400, downloadThroughput: 400 * 1024 / 8, uploadThroughput: 400 * 1024 / 8,
  });
}

const t0 = Date.now();
const reqs = new Map();
let failed = 0;
const marks = {};
ws.addEventListener("message", ev => {
  const msg = JSON.parse(ev.data);
  if (msg.id !== undefined) return;
  const p = msg.params || {};
  const m = msg.method;
  if (m === "Network.requestWillBeSent") {
    reqs.set(p.requestId, { url: p.request.url, type: p.type, t: Date.now() - t0 });
  } else if (m === "Network.responseReceived") {
    const r = reqs.get(p.requestId);
    if (r) { r.status = p.response.status; r.ttfb = Date.now() - t0; }
  } else if (m === "Network.loadingFailed") {
    failed++;
    const r = reqs.get(p.requestId);
    if (r) { r.failed = p.errorText; r.canceled = p.canceled; }
  } else if (m === "Page.lifecycleEvent") {
    if (!(p.name in marks)) marks[p.name] = Date.now() - t0;
  }
});

await send("Page.navigate", { url });
// 等 load + 6 秒静置，收集图片加载行为
await sleep(8000);

const evalRes = await send("Runtime.evaluate", {
  returnByValue: true,
  expression: `(() => {
    const nav = performance.getEntriesByType('navigation')[0] || {};
    const paints = Object.fromEntries(performance.getEntriesByType('paint').map(p => [p.name, Math.round(p.startTime)]));
    const imgs = [...document.images];
    const withSrc = imgs.filter(i => i.getAttribute('src'));
    return {
      domNodes: document.querySelectorAll('*').length,
      divs: document.querySelectorAll('div').length,
      imgs: imgs.length,
      imgUniqueSrc: new Set(withSrc.map(i => i.getAttribute('src'))).size,
      imgComplete: withSrc.filter(i => i.complete && i.naturalWidth > 0).length,
      imgBrokenOrPending: withSrc.filter(i => !(i.complete && i.naturalWidth > 0)).length,
      htmlBytes: document.documentElement.outerHTML.length,
      paints,
      domContentLoaded: Math.round(nav.domContentLoadedEventEnd || 0),
      loadEvent: Math.round(nav.loadEventEnd || 0),
      transferSize: nav.transferSize || 0,
      visibleView: document.querySelector('section.view.on')?.dataset.view,
      scrollHeight: document.documentElement.scrollHeight,
      activeImgsInView: [...document.images].filter(i => { const r = i.getBoundingClientRect(); return r.top < innerHeight && r.bottom > 0 && r.width > 0; }).length,
    };
  })()`,
});
const perf = await send("Performance.getMetrics");
const metrics = Object.fromEntries(perf.metrics.map(m => [m.name, Math.round(m.value * 1000) / 1000]));
const byType = {};
for (const r of reqs.values()) byType[r.type || "other"] = (byType[r.type || "other"] || 0) + 1;
const byHost = {};
for (const r of reqs.values()) {
  let h = "file"; try { h = new URL(r.url).host || "file"; } catch {}
  byHost[h] = (byHost[h] || 0) + 1;
}
const slowest = [...reqs.values()].filter(r => r.status).sort((a, b) => (b.ttfb || 0) - (a.ttfb || 0)).slice(0, 5);

console.log(JSON.stringify({
  scenario: name, config: cfg, marks, requests: reqs.size, failed, byType, byHost,
  slowest, metrics: {
    TaskDuration: metrics.TaskDuration, ScriptDuration: metrics.ScriptDuration,
    LayoutDuration: metrics.LayoutDuration, RecalcStyleDuration: metrics.RecalcStyleDuration,
    JSHeapUsedSize: metrics.JSHeapUsedSize, Nodes: metrics.Nodes,
  },
  page: evalRes.result.value,
}, null, 2));

ws.close();
chrome.kill("SIGKILL");
await sleep(300);
fs.rmSync(profile, { recursive: true, force: true });
