# 调研：取消后台静态服务后，日报 HTML 还能否预览？

- 调研对象：`out/2026-12-03/2026-12-03.html`（387,734 字节 / 305,017 字符）与生成器 `scripts/render.py`
- 调研时间：2026-12-03
- 结论一句话：**当前日报是自包含单文件，唯一外部资源是 Twitter 头像图片；`file://` 直接打开完全可用，不需要 `python3 -m http.server`。**

---

## 一、结论摘要

1. 页面没有外部 CSS、外部 JS、网络字体、CDN、fetch/XHR/ES module。CSS 与 JS 全部内联，字体使用系统字体栈。
2. 页面唯一的网络依赖是 272 处头像 `<img src="https://pbs.twimg.com/...">`（55 个唯一 URL）。联网时正常显示；断网或 CDN 不可达时，`onerror` 隐藏图片并露出首字母 fallback，正文、样式、交互均不受影响。
3. 实测 `file://` 打开：渲染正常、tab 切换脚本正常执行、sessionStorage 可用、无控制台错误。不存在相对路径、CORS 或 ES module 失效问题。
4. 取消后台服务后：① 双击 / `open` 直开 file:// **可行且推荐**；② T3 Code 的 `html_preview`/`html_render` 可用，但 `path` 方式要求 full-access 线程，否则需内联 305K 字符；`preview_open` **不支持 file://**（实测拒绝），要进 T3 内置浏览器仍需 http 服务；③ 静态服务仅在必须使用 T3 内置浏览器时才是必要条件。
5. 页面本身不依赖 http 协议，因此**不需要任何最小修复**。若未来新增 fetch 读取本地 JSON 或 ES module，才需要重新评估（见第六节）。

---

## 二、页面自包含性核查

### 2.1 资源类型清单

| 资源类型 | 页面中是否存在 | 证据 |
|---|---|---|
| 外部样式表 `<link rel=stylesheet>` | 无（`<link` 出现 0 次） | `out/2026-12-03/2026-12-03.html:1-268`；样式由 `scripts/render.py:29` 的 `HTML_STYLE` 在 `scripts/render.py:1569` 内联为 `<style>` |
| 外部脚本 `<script src>` | 无，仅 1 个内联 `<script>` | `scripts/render.py:298`（`HTML_SCRIPT` 定义）、`scripts/render.py:1645`（注入 `<script>{HTML_SCRIPT}</script>`）、`out/2026-12-03/2026-12-03.html:268` |
| 网络字体 / `@font-face` | 无；使用系统字体栈 | `scripts/render.py:43`：`-apple-system, BlinkMacSystemFont, "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", system-ui, sans-serif` |
| CSS `url()` / `@import` | 无（两者均 0 次） | 对 HTML 全文检索 `url(`、`@import` 均为 0 |
| `fetch()` / `XMLHttpRequest` / WebSocket | 无（均为 0 次） | 内联 JS 全文见 `scripts/render.py:298` 起；仅做 DOM 操作、`matchMedia`、`scrollIntoView`、`sessionStorage` |
| ES module（`type="module"` / `import`） | 无（0 次） | 同上 |
| `<iframe>` / `<video>` / `<audio>` / `<source>` | 无（均 0 次） | 对 HTML 全文检索 |
| `<base href>` / 根路径绝对资源 | 无（`<base` 0 次；无 `src="/..."` 或 `href="/..."`） | 对 HTML 全文检索 |
| 本地 API（旧版反馈接口） | 无 | 当前 HTML 中 `api/labels`、`feedback`、`serve.py` 均 0 次；`tmp/serve.log` 里的 404 是旧版页面历史记录 |
| 同目录附属资源 | 无，输出目录只有 HTML 与 Markdown | `out/2026-12-03/` 仅 `2026-12-03.html`、`2026-12-03.md` |

### 2.2 图片（唯一外部依赖）

- 272 处 `<img>`，全部为 `https://pbs.twimg.com/...`，共 55 个唯一 URL；无 data URI、无相对路径图片。
- 生成逻辑：`scripts/render.py:1178-1185` 的 `avatar_html()`，标签为
  `<img src="..." alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.style.display='none'">`
- Fallback：`scripts/render.py:130-143` 中 `.avatar-wrap img{z-index:1}` 覆盖在 `.fallback` 首字母圆底之上；图片加载失败或被 `onerror` 隐藏后，露出首字母。
- 外链 `<a href>` 共 224 处，全部指向 `x.com`，是用户点击跳转的目标，不是页面渲染资源。

### 2.3 生成链路

- `render.py:1566-1570` 拼出 `<!doctype html>…<style>{HTML_STYLE}</style></head><body data-date=...>`，所有数据在渲染期写入 HTML，运行时不读 `data/` 或 JSON。
- 因此该 HTML 是可脱离仓库目录单独复制、发送、双击打开的单文件。

---

## 三、断网 / 不联网时缺什么

实测方法：Chrome headless 以 `file://` 打开，并用 `--host-resolver-rules="MAP * ~NOTFOUND"` 模拟断网后截图。

| 内容 | 联网 | 断网 |
|---|---|---|
| 标题、导读、卡片正文、标签、统计 | 正常 | 正常 |
| 全部 CSS（浅色/深色主题） | 正常 | 正常 |
| tab 切换、分类抽屉、滚动位置记忆 | 正常 | 正常 |
| 头像（272 处 / 55 个 URL） | 正常加载 | **缺失，显示首字母 fallback**（C / O 等） |
| 点击帖子外链跳转 x.com | 正常（需联网才能打开目标页） | 无法打开目标页 |

离线截图与联网截图对比：布局、文字、配色完全一致，只有头像位置变成首字母圆圈。没有出现空白页、样式丢失或布局错乱。

---

## 四、`file://` 逐项功能验证

### 4.1 实测结果

用 Chrome 无头模式 + CDP 直接加载 `file:///Users/chenkefan/project/x-digest/out/2026-12-03/2026-12-03.html`：

```json
{
  "target": "file:///.../2026-12-03.html",
  "before": "mine",
  "clicked": "clicked",
  "after": "all",
  "scrollHeight": 14656,
  "sessionStorage": "ok:1",
  "errors": "[]"
}
```

即：初始视图为「感兴趣」，点击「全部 32」按钮后当前 section 切换为 `all`，说明内联 JS 在 `file://` 下正常执行；`sessionStorage` 读写成功；无控制台错误。

### 4.2 逐项清单

| 功能 / 机制 | `file://` 下结果 | 说明 |
|---|---|---|
| 直接打开并渲染 | ✅ 可用 | 实测通过，截图正常 |
| 内联 `<style>` | ✅ 可用 | 与协议无关 |
| 内联 `<script>` | ✅ 可用 | 普通脚本，非 module，无 CSP 限制 |
| tab 视图切换 | ✅ 可用 | CDP 实测 `mine → all` |
| 移动端分类抽屉、`matchMedia` | ✅ 可用 | 纯 DOM / 媒体查询 |
| 滚动位置记忆（`sessionStorage`） | ✅ 可用 | CDP 实测 `ok:1`；代码有 try/catch（`render.py:298` 起），Safari 若抛 `SecurityError` 也只损失该功能 |
| 相对路径资源 | ✅ 不存在，故无风险 | 页面无任何相对路径 CSS/JS/图片 |
| `fetch()` / XHR | ✅ 不存在，故无风险 | 若将来新增，`file://` 下会因 origin 为 `null` 失败 |
| ES module | ✅ 不存在，故无风险 | 若将来新增，`file://` 下模块加载会被拦 |
| 联网加载头像 | ✅ 可用 | 实测截图头像正常；`referrerpolicy="no-referrer"` 对 Twitter CDN 友好 |
| 断网加载头像 | ⚠️ 降级 | 首字母 fallback，不影响其他内容 |
| 外链跳转 | ✅ 可用 | 点击后由浏览器打开 https 页面 |
| 打印 / 另存为 / 发送到手机 | ✅ 可用 | 单文件，无附属依赖 |

---

## 五、取消后台服务后的预览方式对比

| 方式 | 可行性 | 限制 | 适用场景 |
|---|---|---|---|
| ① 双击 / `open out/<date>/<date>.html`（`file://`） | ✅ **可行，推荐** | 头像需联网（断网降级首字母）；个别企业策略会禁用 file://；Safari 的 sessionStorage 可能受限（已 try/catch） | 日常查看、发给别人、离线阅读正文 |
| ② T3 Code `html_preview` / `html_render` | ✅ 可行，有条件 | 本线程实测：`path` 被拒，报 “Pass html instead of path: only full-access threads may pass a path.”；改为内联 HTML 时需传 305,017 字符（低于 512,000 上限，但接近，日报更长可能超限；且每次预览都消耗大量上下文）。`html_render` 同样以 path/inline 为输入 | 在 T3 线程内嵌展示、截图核对 |
| ②' T3 Code `preview_open` | ❌ 不支持 file:// | 实测报错：`Invalid preview URL (unsupported-protocol: file:)`；只接受 http(s) URL、`localhost:5173` 形式，或 `target: {kind:"environment-port"}` | 需要打开本地 http 服务时使用 |
| ③ 常驻静态服务（`python3 -m http.server`） | ✅ 可行，但非必需 | 需要后台进程、端口、可能被占用；页面本身并不需要 http 协议 | 仅在必须用 T3 内置浏览器（`preview_open`）或需要局域网访问时 |

### 推荐做法

- **默认取消后台服务**：生成后直接 `open out/<date>/<date>.html`（macOS），或双击文件。页面自包含、交互完整。
- **需要在 T3 线程里看**：优先用 `html_render` 传 `path`（若当前线程是 full-access）；否则不要为预览启动服务，直接在系统浏览器打开 file://，或临时用 `preview_open` + 端口服务。
- 不建议把“常驻 http.server”作为日报流程的固定步骤；它只解决 T3 内置浏览器不接受 file:// 这一件事。

---

## 六、若未来页面确实依赖 http，最小修复方向（仅方向，不改代码）

当前**不需要修复**。以下仅作为未来新增功能时的判断依据：

1. **保持单文件内联（推荐，与现有架构一致）**：若需要额外数据（如反馈、标签），在 `render.py` 渲染期把 JSON 直接写进 `<script type="application/json">` 或 JS 常量，运行时不再 fetch。这样 `file://` 继续可用。
2. **fetch 失败回退**：若必须 `fetch('data/xxx.json')`，在 catch 中回退到内联数据；否则 file:// 与断网都会失败。
3. **避免 ES module 相对导入**：`file://` 下 `import './x.js'` 会被 CORS 拦截；改用内联普通脚本。
4. **多文件资源**：图片若改为本地缓存，使用相对路径 `<img src="./assets/...">` 在 file:// 下可用（图片不受 CORS 限制）；但 `fetch` 读取本地文件仍不可用。
5. **确实需要 http 时**：在仓库提供明确的预览脚本（如 `scripts/serve.py`）并写入 README/SOP，把“http 预览”作为显式可选项，而不是默认后台进程。

> 历史背景：`tmp/serve.log` 显示旧版页面曾请求 `/api/labels?date=...`（反馈接口，404）。当前版本已在 commit `914c449`「移除页面反馈」中去掉，当前 HTML 中已无该调用。

---

## 七、可复现的验证命令

```bash
cd /Users/chenkefan/project/x-digest

# 1) 资源清单
grep -oE '<script|<link|fetch\(|XMLHttpRequest|type="module"|@import|url\(' out/2026-12-03/2026-12-03.html | sort | uniq -c
# 输出：仅 1 个 <script>，其余均为 0

# 2) 联网 file:// 截图
"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" \
  --headless=new --disable-gpu --user-data-dir=/tmp/xd-chrome-online \
  --screenshot=/tmp/xd-online.png --window-size=820,2200 --virtual-time-budget=6000 \
  "file:///Users/chenkefan/project/x-digest/out/2026-12-03/2026-12-03.html"

# 3) 模拟断网 file:// 截图（头像应降级为首字母）
"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" \
  --headless=new --disable-gpu --user-data-dir=/tmp/xd-chrome-offline \
  --host-resolver-rules="MAP * ~NOTFOUND" \
  --screenshot=/tmp/xd-offline.png --window-size=820,2200 --virtual-time-budget=6000 \
  "file:///Users/chenkefan/project/x-digest/out/2026-12-03/2026-12-03.html"

# 4) CDP 验证脚本与 sessionStorage：见 /tmp/xd-cdp-test.mjs（本次实测 tab 切换成功、errors=[]）
```

T3 工具实测记录：

- `preview_open(url="file:///.../2026-12-03.html")` → `Preview automation open failed: Invalid preview URL (unsupported-protocol: file: ...)`
- `html_preview(path=".../2026-12-03.html")` → `Pass html instead of path: only full-access threads may pass a path.`

---

## 八、遗留问题

1. **`out/README.md` 已过时**：仍描述 ↑/↓ 反馈按钮和 `serve.py` 写回 `data/state.json`，与当前渲染（已移除反馈、无 API 调用）不一致；建议另行更新（本次未改）。
2. **T3 `html_preview`/`html_render` 的 `path` 权限**：取决于线程是否 full-access；主会话若非 full-access，只能传内联 HTML，305K 字符接近 512K 上限，日报继续变长后可能超限。
3. **头像外链依赖 Twitter CDN**：断网、CDN 变更或链接失效时只影响头像（首字母降级），不影响内容；若要做长期归档/完全离线，需要下载头像到本地并改相对路径（会新增产物与抓取逻辑）。
4. **验证范围**：本次以 `2026-12-03` 样例为准；`render.py` 是单一模板，其他日期结构应一致，但未逐日验证。
5. **T3 `preview_open` 仍只认 http**：如果坚持在 T3 内置浏览器里看，就仍需 `http.server` 或等价的静态服务；这与页面本身无关，是工具限制。
