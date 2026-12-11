// 交互/布局探针：窄屏溢出、切换视图耗时、分类抽屉、滚动后懒加载图片数。
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";

const CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const url = process.argv[2];
const port = 9700 + Math.floor(Math.random() * 200);
const profile = fs.mkdtempSync(`${os.tmpdir()}/xd-int-`);
const chrome = spawn(CHROME, [
  "--headless=new", "--disable-gpu", "--no-first-run", "--disable-background-networking",
  `--remote-debugging-port=${port}`, `--user-data-dir=${profile}`, "about:blank",
], { stdio: ["ignore", "ignore", "ignore"] });
const sleep = ms => new Promise(r => setTimeout(r, ms));

let wsUrl;
for (let i = 0; i < 100 && !wsUrl; i++) {
  try {
    const l = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
    wsUrl = l.find(t => t.type === "page")?.webSocketDebuggerUrl;
  } catch {}
  if (!wsUrl) await sleep(100);
}
const ws = new WebSocket(wsUrl);
await new Promise((res, rej) => { ws.onopen = res; ws.onerror = rej; });
let id = 0; const pending = new Map();
ws.onmessage = e => { const m = JSON.parse(e.data); if (m.id) { const p = pending.get(m.id); if (p) { pending.delete(m.id); m.error ? p.rej(new Error(JSON.stringify(m.error))) : p.res(m.result); } } };
const send = (method, params = {}) => new Promise((res, rej) => { const mid = ++id; pending.set(mid, { res, rej }); ws.send(JSON.stringify({ id: mid, method, params })); });

await send("Page.enable"); await send("Runtime.enable"); await send("Network.enable");
await send("Emulation.setDeviceMetricsOverride", { width: 320, height: 568, deviceScaleFactor: 2, mobile: true });
await send("Emulation.setCPUThrottlingRate", { rate: 4 });
await send("Page.navigate", { url });
await sleep(3000);

const evaluate = async expression => (await send("Runtime.evaluate", { expression, returnByValue: true, awaitPromise: true })).result.value;

const layout = await evaluate(`(() => {
  const de = document.documentElement;
  const wide = [];
  document.querySelectorAll('body *').forEach(el => {
    const r = el.getBoundingClientRect();
    if (r.width && r.right > innerWidth + 1) wide.push(el.tagName + '.' + (el.className||'').toString().slice(0,40) + ' right=' + Math.round(r.right));
  });
  return { innerWidth, scrollWidth: de.scrollWidth, overflowX: de.scrollWidth > innerWidth + 1, widest: wide.slice(0,8), widestCount: wide.length };
})()`);

const switchTime = await evaluate(`(() => {
  const out = {};
  for (const v of ['all','must','maybe','excluded','mine']) {
    const t = performance.now();
    document.querySelector('.tabs button[data-view="' + v + '"]').click();
    void document.body.offsetHeight;
    out[v] = Math.round((performance.now() - t) * 10) / 10;
  }
  return out;
})()`);

const nav = await evaluate(`(() => {
  const t = performance.now();
  document.querySelector('.catfab').click();
  void document.body.offsetHeight;
  const open = document.querySelector('.catnav').classList.contains('open');
  const bodyOverflow = getComputedStyle(document.body).overflow;
  document.querySelector('.catnav-x').click();
  const closed = !document.querySelector('.catnav').classList.contains('open');
  return { open, closed, bodyOverflow, ms: Math.round((performance.now() - t) * 10) / 10, height: document.querySelector('.catnav').getBoundingClientRect().height };
})()`);

await evaluate(`window.scrollTo(0, document.documentElement.scrollHeight)`);
await sleep(4000);
const afterScroll = await evaluate(`(() => {
  const imgs = [...document.images];
  return { loaded: imgs.filter(i => i.complete && i.naturalWidth > 0).length,
           total: imgs.length, scrollY: Math.round(scrollY),
           visibleView: document.querySelector('section.view.on')?.dataset.view };
})()`);

console.log(JSON.stringify({ layout, switchTime, nav, afterScroll }, null, 2));
ws.close(); chrome.kill("SIGKILL"); await sleep(200); fs.rmSync(profile, { recursive: true, force: true });
