# 03 渲染层：手机卡加载 + 整体优化调研

- 调研对象：`out/2026-12-03/2026-12-03.html`（387,734 字节 / 305,017 字符）、`scripts/*.py`、`SOP.md`、`README.md`、`data/README.md`
- 调研时间：2026-12-03
- 环境：macOS，Google Chrome 158.0.8127.89 headless（CDP 移动端仿真，iPhone UA + 390×844 / 320×568 + 4× CPU 降速）
- 约束：未改任何项目代码；探针与测试副本只写 `tmp/research/`

---

## 一、结论摘要

1. **页面本身在现代浏览器上不慢**：file:// + iPhone 仿真 + 4× CPU 降速下，FCP 348–408ms、load 369–427ms、脚本执行 4–5ms、布局 0.2s。桌面正常与这个数据一致。
2. **手机"卡在加载界面"的首要嫌疑不是 DOM/JS/CSS，而是头像外链请求阻塞 `load` 事件**：页面唯一外部资源是 272 个 `pbs.twimg.com` 头像（55 个唯一 URL）。`loading="lazy"` 生效时只有 2 张进入请求；把它去掉（等价于不支持 lazy 的旧 WebView/内置浏览器）后，55 张头像全部请求，3G 仿真下 load 从 382ms 涨到 **4,511ms**；头像域名指向不可达地址时，8 秒后 **`load` 事件仍未触发**，标签页会一直显示加载中。
3. **第二嫌疑是访问方式**：若手机访问 `http://127.0.0.1:8766`，回环地址只指向手机自身，必然连不上；`tmp/serve.log` 里所有请求都来自 `127.0.0.1`，没有任何手机成功访问的记录。
4. **HTML 约 95% 的体积是重复渲染的卡片**：50 个内容项被渲染成 111 个 `<article>`（组卡还嵌套内容卡），因为同一批卡片在「感兴趣 / 必看 / 全部 / 可能有价值 / 已排除」五个视图里各渲染了一遍；272 个 `<img>` 对应仅 55 个唯一头像 URL。
5. 优化优先级：**P0 头像改为进入视口才创建 `<img>`（不依赖 `loading=lazy`）+ 修正访问方式**；**P1 视图卡片只渲染一份 / 非首屏视图模板化**；**P2 滚动恢复、平滑滚动、`content-visibility`**。全部可在不改业务功能的前提下完成。

---

## 二、页面构成实测

### 2.1 体积与 DOM

| 指标 | 数值 | 证据 |
|---|---|---|
| HTML 字节 | 387,734（305,017 字符） | `wc -c` |
| 内联 CSS | 13,090 字节 | `HTML_STYLE`，`scripts/render.py:29-296` |
| 内联 JS | 2,783 字节 | `HTML_SCRIPT`，`scripts/render.py:298-368` |
| DOM 节点 | 5,212；`div` 1,374；`img` 272；`article` 111 | CDP `document.querySelectorAll('*')` |
| CSS 动画/滤镜 | 仅 2 个 `transition`（遮罩 0.2s、抽屉 0.25s），无 `filter`/`backdrop-filter` | `scripts/render.py:83,92` |
| 外部字体 | 无，系统字体栈 | `scripts/render.py:43-45` |
| 外部 CSS/JS | 无（`<link>` 0 次，`<script src>` 0 次） | `scripts/render.py:1565-1572,1645` |
| 同步脚本位置 | body 末尾，单个内联 `<script>` | `scripts/render.py:1643-1646` |

结论：DOM 规模（5,212 节点）与 CSS 体积都不构成移动端瓶颈；页面没有阻塞渲染的外部资源。

### 2.2 重复渲染：111 个 article，卡片区块占全文约 95%

`render_html()` 依次为五个视图各调用一次 `card_html()`：

| 视图 | 字节 | article | img |
|---|---:|---:|---:|
| 感兴趣（初始） | 110,799 | 32 | 80 |
| 必看 | 54,794 | 14 | 46 |
| 全部 | 139,255 | 41 | 103 |
| 可能有价值 | 58,411 | 18 | 37 |
| 已排除 | 6,798 | 6 | 6 |

证据：`scripts/render.py:1586-1631`（五个 `section.view` 分别 `parts.extend(card_html(...))`）；`scripts/render.py:1041-1087`（同一批内容卡被分到多个视图）。

- 数据侧只有 **50 个内容项 / 108 条来源帖**（`data/digest/2026-12-03.json`），HTML 里却有 111 个 `<article>`、272 个 `img`；表格合计 32+14+41+18+6=111，与 `<article ` 标签计数一致（组卡内部嵌套内容卡）。
- 同一 `data-id` 最多出现 6 次。卡片区块（`<article>` 及其内容）约占全文 **95%**（388KB 中约 368KB；按 article 区间粗算，嵌套组卡会让正则区间略有重叠）。
- 首屏「感兴趣」视图只占 110KB，另外 254KB 是隐藏视图（`section.view{display:none}`，`scripts/render.py:71-72`），但浏览器仍要解析、建 DOM、占内存。

---

## 三、逐项排查：哪些机制可能阻塞首屏

| 机制 | 是否阻塞 | 依据 |
|---|---|---|
| 同步 JS | 否（4–5ms） | `Performance.getMetrics`：`ScriptDuration 0.004–0.005s`；脚本仅做 `querySelectorAll`、事件绑定、`sessionStorage`，`scripts/render.py:298-368` |
| 大量 DOM | 否（可接受） | 5,212 节点、`TaskDuration 0.4–0.5s`（4× CPU）；远低于移动端卡死阈值 |
| CSS | 否 | 13KB 内联；无 `@import`、无 `url()`、无滤镜 |
| 字体 | 否 | 系统字体，无网络字体请求 |
| CSS 动画 | 否 | 仅抽屉/遮罩 `transition`，不在首屏关键路径 |
| 滚动监听 | 否（但有写放大） | `window.addEventListener('scroll', saveScroll, {passive:true})`，`scripts/render.py:366`；每 200ms `sessionStorage.setItem`，`scripts/render.py:343-353` |
| `sessionStorage` | 否（有 try/catch） | `scripts/render.py:351,356`；file:// 下失败也只丢滚动记忆 |
| 视图切换 | 否（7–69ms） | 320px + 4× CPU 实测：all 69ms、must 16.8ms、maybe 22.3ms、excluded 7.3ms、mine 9.3ms |
| 图片数量 | **是** | 272 个 `<img>`、55 个唯一 URL，全部外链 `pbs.twimg.com`；`scripts/render.py:1178-1185` |
| `loading=lazy` | **是（关键变量）** | 支持时首屏只请求 2 张；不支持时 55 张全部请求并阻塞 `load`。见第四节 |
| `onerror` 内联处理器 | 否（但有体积） | 272 处 `onerror="this.style.display='none'"`，约 14KB 重复；`scripts/render.py:1183-1184` |

### 3.1 关键实验：`load` 事件被头像请求挂起

| 场景（iPhone 仿真，4× CPU） | FCP | load | 请求数 | 图片完成 |
|---|---:|---:|---:|---:|
| 原始文件（lazy 生效） | 348ms | 369ms | 3（1 文档 + 2 头像） | 4/272 |
| 原始文件 + 3G 仿真 | 372ms | 382ms | 4 | 5/272 |
| 去掉 `loading="lazy"` + 3G | 340ms | **4,511ms** | 56（1 文档 + 55 头像） | 272/272 |
| 去掉 `loading="lazy"` + 头像域名指向黑洞 IP | 352ms | **8 秒内未触发（loadEvent=0）** | 56 | 0/272 |
| 保留 lazy + 头像域名黑洞 | 316ms | 318ms | 3 | 0/272 |

**结论**：正文首屏（FCP）在任何场景都正常，差异全在 `load` 是否完成。旧 iOS（<15.4）、部分 Android WebView、微信/QQ 内置浏览器的 X5 内核、以及一些文件预览器不支持 `loading="lazy"`，会把 272 个 `<img>` 全部插入请求队列；当 `pbs.twimg.com` 在手机网络下不可达（国内网络常见）时，TCP 连接长时间挂起，`load` 永不触发，浏览器标签一直转圈——与"卡在加载界面"的现象吻合。桌面 Chrome/Safari 支持 lazy，只请求首屏附近的 2 张，所以桌面正常。

### 3.2 其他已确认的非阻塞项

- 初始视图是「感兴趣」（`class="view on"`，`scripts/render.py:1586`），不依赖 JS 就能显示；JS 失效只会失去切换能力，不会白屏。
- `restoreScroll()` 在页面加载时执行（`scripts/render.py:367`），如果 `sessionStorage` 里有上次的滚动位置，会在 6 次 × 250ms 内反复 `scrollTo`（`scripts/render.py:354-365`）。这不会阻塞加载，但会让"打开后直接跳到底部"并触发底部图片请求，容易被误认为卡住。
- `switchView()` 每次切换都调用 `window.scrollTo({behavior:'smooth'})`（`scripts/render.py:306`）；在 14,439px 高的页面上平滑滚动本身耗时，但不影响加载。

---

## 四、访问方式判断

三种可能的手机访问路径，判断依据不同：

| 路径 | 现象 | 判断依据 |
|---|---|---|
| **A. `http://127.0.0.1:8766`** | 连不上 / 长时间转圈 | `127.0.0.1` 是回环地址，在手机上指向手机自身；除非 `8766` 服务也在手机上跑，否则必然失败。当前 Mac 上 `lsof -nP -iTCP:8766 -sTCP:LISTEN` 无监听；`tmp/serve.log` 的所有请求客户端都是 `127.0.0.1`，没有手机网段记录 |
| **B. `http://<Mac局域网IP>:8766`** | 能加载，但可能仍转圈 | `python3 -m http.server` 默认绑定 `0.0.0.0`，局域网可达；若启动时加了 `--bind 127.0.0.1`，手机连接会被拒。页面到达手机后，头像问题（第三节）照旧 |
| **C. 文件传输后本地打开（AirDrop / 微信 / 文件 App）** | 正文可能已显示，标签仍转圈 | 页面自包含，无 HTTP 依赖；但外链头像仍按第三节逻辑阻塞 `load`。iOS「文件」App 的 HTML 预览与微信内置浏览器对 `loading=lazy`、`sessionStorage` 的支持不一致，是高风险组合 |

**给用户的 1 分钟判别清单**（不用改代码）：

1. 看手机地址栏：如果是 `127.0.0.1` 或 `localhost`，可直接判定为路径 A，换成 Mac 的局域网 IP（`ipconfig getifaddr en0`）或改用文件传输。
2. 打开后正文（「感兴趣」卡片）是否已经出现：
   - 已出现、只是标签转圈 → 头像请求阻塞 `load`（第三节），与页面内容无关。
   - 白屏、什么都没有 → 连接/资源未到达，优先查路径 A/B 与服务绑定地址。
3. 手机开飞行模式后再打开同一个文件：若正文正常、头像变首字母 → 证实是外链头像；若仍卡 → 查访问方式。
4. 用 Mac 的 Chrome DevTools 远程调试手机 Safari/WebView（iOS 16+ 可在 Mac Safari「开发」菜单看到手机页面），看 Network 里 `pbs.twimg.com` 是否长期 pending。

---

## 五、优化方案（按优先级）

> 业务功能不变的判定标准：卡片内容、视图归属、判断规则、统计口径、交互入口都不变；只改变"何时创建 DOM / 何时请求图片 / 如何切换显示"。

### P0：决定能否打开、能否结束加载

**P0-1 头像改为「进入视口才创建 `<img>`」，不依赖 `loading=lazy`**

- 现状：`avatar_html()` 直接输出 `<img src=... loading="lazy" onerror=...>`，`scripts/render.py:1178-1185`。
- 建议：输出 `<span class="avatar-wrap" data-avatar="URL"><span class="fallback">C</span></span>`，用 `IntersectionObserver` 在进入视口（rootMargin 200px）时才创建 `img`；不支持 IO 的浏览器回退为直接创建（或保持首字母）。
- 效果：初始 DOM 中 **0 个外链 `<img>`**，`load` 不再被 55 个域名请求挂起；无论 lazy 是否支持都成立。头像最终仍会显示，业务不变。
- 成本：`render.py` 约 10 行 + JS 约 20 行；风险低。
- 业务影响：无（头像加载时机变化，原本就是 lazy）。

**P0-2 修正访问方式（非代码）**

- 不要用 `127.0.0.1`；用 `ipconfig getifaddr en0` 得到的局域网 IP，并确认服务绑定 `0.0.0.0`（默认即是）。
- 或在 Mac 上生成后直接 AirDrop 文件；手机端优先用 Safari/Chrome 打开，避免微信内置浏览器。

**P0-3 兜底：给头像 `<img>` 加 `decoding="async"`、`fetchpriority="low"`**

- 即使保留现有 lazy 写法，也能降低头像与正文争抢带宽的优先级。`scripts/render.py:1183-1184` 一行改动。
- 业务影响：无。

### P1：首屏与内存

**P1-1 每个内容项只渲染一份 DOM，视图切换用 `data-view` + JS 控制显示**

- 现状：五个视图各渲染一遍，111 个 article / 388KB，`scripts/render.py:1586-1631`。
- 建议：按"内容项 → 卡片"渲染一次，给每张卡标记其所属视图集合（`data-views="mine must all"`）；组卡按组标记。`switchView()` 改为切换 `hidden`/class，而不是切换两个完整 section 树。
- 注意：各视图的"整组展开"规则不同（`scripts/render.py:1028-1039`），需要把每个视图的命中集合在渲染期算好并写进 `data-views`，不能在 JS 里重新判断业务。
- 效果：article 111 → 约 55–60（50 个内容项 + 7 个组卡），HTML 388KB → 约 180–220KB，DOM 与内存同步下降；首屏解析量约减半。
- 成本：中（重写 `render_html` 的 section 拼接与 `HTML_SCRIPT.switchView`）；风险中（分类导航、滚动位置、组卡层级需要回归）。
- 业务影响：无（同一份卡片，显示条件不变）。

**P1-2 非首屏视图放进 `<template>`，切换时再克隆**

- 只渲染「感兴趣」为真实 DOM，其余四个视图序列化进 `<template>`；首次切换时 `template.content.cloneNode(true)` 挂载。
- 效果：首屏 DOM 从 5,212 节点降到约 1,500；HTML 字节仍在，但解析/布局/内存显著下降。
- 成本：中；风险中（模板内 `<details>`、图片懒加载、事件委托需要处理）。
- 业务影响：无。
- 与 P1-1 二选一即可；P1-1 更彻底，P1-2 改动更局部。

**P1-3 头像本地化（可选，归档/离线场景）**

- 把 55 个唯一头像下载到 `out/<date>/avatars/`，HTML 用相对路径；file:// 下可用（图片不受 CORS 限制）。
- 效果：彻底摆脱 `pbs.twimg.com`，手机离线也能显示头像；`load` 不受外网影响。
- 成本：中（fetch 增加下载步骤、产物目录变化、跨日期缓存/去重）；风险低。
- 业务影响：产物从"单文件"变成"HTML + 资源目录"，影响"双击单个 HTML 发给别人"的使用方式，需要用户确认。
- 若不接受多文件，可改为 P0-1 的首字母优先策略。

**P1-4 减少重复的 `onerror` 内联处理器**

- 272 处相同 `onerror` 约 14KB；改为一个全局 `error` 捕获（`window.addEventListener('error', ..., true)`）或统一在 P0-1 的 JS 里处理。
- 成本低；业务不变。

### P2：体验

**P2-1 滚动位置恢复只在"同一会话返回"时生效**

- 现状：每次打开都读 `sessionStorage` 并跳转，`scripts/render.py:354-367`；首次打开若残留旧位置会直接跳到底部，触发底部头像请求。
- 建议：只在 `performance.navigation.type === 'reload'` 或用户从视图切换返回时恢复；或恢复一次后清除。业务不变（滚动记忆本来就是辅助功能）。

**P2-2 视图切换不要平滑滚动 14,000px**

- `switchView` 的 `behavior:'smooth'`（`scripts/render.py:306`）在长页面上会产生长时间动画；改为 `behavior:'auto'` 或只在短距离内平滑。业务不变。

**P2-3 给卡片加 `content-visibility:auto` + `contain-intrinsic-size`**

- 现代浏览器跳过屏外卡片的布局/绘制；对 50 个内容项有收益，老浏览器自动忽略。纯 CSS，业务不变，风险低。

**P2-4 分片 / 虚拟列表：不建议**

- 50 个内容项、108 条来源帖、5,212 节点，规模远未到需要虚拟列表的程度；引入会显著增加复杂度与回归风险。P1 之后若单日内容项超过 200 再评估。

---

## 六、整体优化清单（任务 B，10 条以内）

按「收益 / 改动成本 / 风险」排序。均不改变用户可见业务行为。

| # | 优化点 | 问题（证据） | 建议做法（一句话） | 收益 | 成本 | 风险 |
|---|---|---|---|---|---|---|
| 1 | 枚举三处重复 | `CATEGORIES`/`REASONS` 在 `assemble_digest.py:37-46`，`CATEGORY_ORDER` 在 `render.py:23-24`，同一套取值又写在 `judge.json:40-41` | 提取到 `common.py` 单一常量（或从 `judge.json` 读取并缓存），三处引用同一来源 | 高（避免校验通过但排序/提示不一致） | 低 | 低 |
| 2 | 重复工具函数 | `resolve_run_id` 在 `prepare_digest.py:354-358` 与 `assemble_digest.py:431-434`；`_load_structured` 在 `prepare_digest.py:297-303` 与 `assemble_digest.py:403-409` 完全重复；`is_content_digest` 在 `validate_digest.py:49-53` 又包了一层 `common.is_content_digest` | 收敛到 `common.py` 或 `prepare_digest`，其余模块引用 | 中 | 低 | 低 |
| 3 | JSON 读取吞异常 | `common.load_json` 把 `OSError` 与 `JSONDecodeError` 都返回 `default`（`common.py:31-36`），文件损坏会被当成"缺失"，报错指向错误阶段 | 区分两类错误：损坏时打印路径与解析位置并抛出，缺失才返回默认 | 中（可诊断性） | 低 | 低 |
| 4 | 抓取计费保护 | `fetch()` 每次用新 `stamp` 落新 `page-*.json`（`fetch.py:104-108,148`），同日重复运行会重新请求并计费；没有"窗口已覆盖"检查 | 运行前检查当天已有 page 文件的 `oldest/newest`（`fetch-*.json` 已记录），窗口已覆盖则跳过或要求显式 `--force` | 中（省钱、减少重复数据） | 中 | 中（判断错误会漏抓） |
| 5 | 可观测性 | 各阶段只有 `print` 摘要，无耗时/失败结构；排查"卡在哪一步"要靠翻终端 | 每阶段向 run 目录写一份 `run-summary.json`（阶段、耗时、输入/输出计数、失败列表） | 中 | 低 | 低 |
| 6 | `render.py` 单文件 1,788 行 | 数据构建、CSS、JS、HTML、Markdown 全在一个文件（`render.py:29-368` + 1,555-1,737） | 拆为 `render_view.py`（构建视图）/`render_html.py`（HTML+CSS+JS）/`render_md.py`，`render.py` 只做入口；纯搬运 | 中（可维护性） | 中 | 低 |
| 7 | 测试覆盖偏结构、缺渲染视图 | `tests/` 有 5 个文件（1,213 行），但无"视图归属/组展开/移动端关键结构"的断言，也无 `validate` 失败路径 | 补 `test_render_views.py`（给定 digest 断言各视图卡片集合）与 `test_validate_failures.py` | 中 | 中 | 低 |
| 8 | 老结构兼容代码 | `build_view` 老路径（`render.py:1092-1175`）、`card_html` 老分支（1,497-1543）、`_md_card` 老分支仍有约 200 行，仅服务旧 digest 重渲染 | 标注 deprecated + 用测试锁定行为；确认旧 digest 不再需要后再删，不要顺手删 | 低 | 低 | 中（删错会破坏历史重渲染） |
| 9 | 配置硬编码 | `LIST_ID` 写死在 `common.py:25`，README 要求改代码（`README.md:99-101`） | 支持 `XDIGEST_LIST_ID` 环境变量或 `.env`，默认值保持现状 | 低 | 低 | 低 |
| 10 | 断点续跑检查 | run 目录已有原子写与阶段产物，但缺少"这次 run 缺哪一步"的统一检查 | 增加 `prepare_digest.py --status` 或独立小命令，列出 prepare/decisions/expanded/plan/digest 的缺失项 | 低-中 | 低 | 低 |

补充（与任务 A 重叠，不重复计数）：头像外链是当前**唯一**外部依赖，P0-1 的首字母 + IO 方案同时解决"加载阻塞"和"断网体验"。

---

## 七、明确不能动的地方

以下"看起来能优化"但属于业务契约或用户约束，后续不要误改：

1. **模板固定**：输出 HTML/CSS/JS 统一由 `render.py` 生成，日常不改模板；只有用户明确要求结构/样式调整才动（`README.md:28-31`、`SOP.md:95-97`）。本报告的 P0/P1 属于"用户要求优化移动端"后的模板改动，需用户确认后再实施。
2. **判断只能由 AI 做**：不得在脚本里加启发式规则代替 triage/root_triage/select/interest（`README.md:5`、`SOP.md:16-17`）。优化不能"顺手"加自动筛选。
3. **内容项字段推导**：`root_post_ids` / `post_ids` / `content_id` / `group_id` 由 `assemble_digest.py` 推导，AI 与渲染层都不能自行填写或改写（`assemble_digest.py:1-13`、`data/README.md:83-89`）。
4. **视图定义与"整组展开"可见性规则**：五个视图的 tier 条件、组内成员不因筛选被隐藏、已排除视图只展示落选成员，是业务语义（`SOP.md:155-168`、`render.py:973-1089`）。性能优化只能改变渲染方式，不能改变命中集合。
5. **`truncated` 语义**：只按正文以 `…`/`...` 结尾判定，不按长度猜（`common.py:166-175`、`data/README.md:59-61`）。
6. **同日重跑不覆盖主日报**：必须 `--out <date>-<HHMM>`（`SOP.md:94`、`README.md:66`）；不要为了"简化输出"改默认文件名。
7. **分类/原因枚举不能放宽**：`judge.json:40-41` 与 `assemble_digest.py:37-46` 的九选一/六选一是校验契约；为了少报错而放宽会破坏数据质量。
8. **三阶段 run 产物契约**：`prepare.json` 只给根帖 + `related_count`，不暴露关联帖 ID 清单；`expanded.json` 只含 continue 包（`SOP.md:35-38`、`validate_digest.py:88-92`）。不能为了"让 AI 少跑一轮"把关联帖提前塞进 prepare。

---

## 八、可复现命令

```bash
cd /Users/chenkefan/project/x-digest

# 1) 体积 / DOM / 重复渲染统计
python3 - <<'PY'
import re, collections
s = open('out/2026-12-03/2026-12-03.html', encoding='utf-8').read()
print('bytes', len(s.encode()))
for tag in ['div','img','article','section']:
    print(tag, len(re.findall(r'<'+tag+r'[\s>]', s)))
print('unique img src', len(set(re.findall(r'<img src="([^"]+)"', s))))
for m in re.finditer(r'<section class="view[^"]*" data-view="([^"]+)">', s):
    a, b = m.end(), s.find('</section>', m.end())
    print(m.group(1), 'bytes', len(s[a:b].encode()), 'articles', s[a:b].count('<article '))
PY

# 2) 移动端加载探针（依赖 tmp/research/mobile-probe.mjs）
node tmp/research/mobile-probe.mjs \
  "file:///Users/chenkefan/project/x-digest/out/2026-12-03/2026-12-03.html" \
  '{"name":"baseline","cpu":4}'

# 3) 模拟不支持 loading=lazy 的旧 WebView（3G + 4x CPU）
mkdir -p tmp/research/lazy-off
sed 's/ loading="lazy"//g' out/2026-12-03/2026-12-03.html \
  > tmp/research/lazy-off/2026-12-03-no-lazy.html
node tmp/research/mobile-probe.mjs \
  "file:///Users/chenkefan/project/x-digest/tmp/research/lazy-off/2026-12-03-no-lazy.html" \
  '{"name":"no-lazy-3g-4x","cpu":4,"net":"3g"}'

# 4) 模拟头像域名不可达（黑洞 IP），且不支持 lazy：load 事件不会触发
sed 's/pbs.twimg.com/10.255.255.1/g' tmp/research/lazy-off/2026-12-03-no-lazy.html \
  > tmp/research/lazy-off/2026-12-03-blackhole.html
node tmp/research/mobile-probe.mjs \
  "file:///Users/chenkefan/project/x-digest/tmp/research/lazy-off/2026-12-03-blackhole.html" \
  '{"name":"no-lazy-blackhole-4x","cpu":4}'

# 5) 320px 窄屏溢出 / 视图切换 / 抽屉
node tmp/research/interaction-probe.mjs \
  "file:///Users/chenkefan/project/x-digest/out/2026-12-03/2026-12-03.html"

# 6) 访问方式核查
lsof -nP -iTCP:8766 -sTCP:LISTEN || echo "8766 无监听"
ipconfig getifaddr en0        # 手机应访问这个 IP，而不是 127.0.0.1
grep -c "127.0.0.1" tmp/serve.log
```

---

## 九、遗留问题

1. **未做真机验证**：本机只有 Chrome headless，iOS Safari、微信内置浏览器、Android WebView 的 `loading=lazy` 行为是依据公开支持范围推断，建议用 iPhone + Mac Safari 远程调试确认 Network 中 `pbs.twimg.com` 是否 pending。
2. **未测真实运营商网络**：3G 仿真使用 400ms RTT / 400kbps，真实弱网与 DNS 解析失败时的超时时长可能更长（Chrome 对不可达主机可挂起数十秒）。
3. **未确认用户当时的访问路径**：`tmp/serve.log` 只有 `127.0.0.1` 记录，无法证明手机是通过文件、局域网 IP 还是回环地址打开；需要用户按第四节判别清单自查。
4. **P1-1/P1-2 未实现**：本报告只给方案与预估，实际 DOM/字节下降幅度需实现后复测；两者对分类导航、`<details>` 展开状态、滚动恢复的回归点不同，实施时需分别验证。
5. **头像本地化改变产物形态**：若采用 P1-3，`out/<date>/` 会从"单 HTML"变成"HTML + avatars 目录"，与 README 的"双击单个文件"约定冲突，需要用户先确认。
