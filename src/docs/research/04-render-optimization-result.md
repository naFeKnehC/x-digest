# 04 渲染层移动端优化：实施结果

- 实施时间：2026-12-03
- 改动文件：`scripts/render.py`（头像渲染 + 内联脚本 + 视图 section 组织）、`tests/test_render_html.py`（新增 10 个用例）
- 未改动：`data/`、`judge.json`、SOP、卡片视觉/文案、视图归属与统计口径、输出语义

---

## 一、改了什么

### P0 头像不再阻塞 load（`avatar_html` + `HTML_SCRIPT`）

- 初始 HTML 不再输出 `<img src=... loading=lazy onerror=...>`，改为
  `<span class="avatar-wrap" data-avatar="URL"><span class="fallback">首字母</span></span>`。
- 脚本用 `IntersectionObserver`（`rootMargin: 200px`）在头像进入视口时才创建 `<img>`；
  创建时保留 `referrerpolicy=no-referrer`、`decoding=async`，`onerror` 隐藏图片露出首字母。
- 头像初始化 **等到 `window.load` 之后** 才开始（`bootAvatars`），保证任何头像请求都不进入
  load 前的资源队列。
- 不支持 `IntersectionObserver` 的旧 WebView：不加载头像，直接保留首字母占位（正文优先）。

### P1 非首屏视图模板化（`render_html` + `switchView`/`fillView`）

- 首屏「感兴趣」照旧渲染为真实 DOM（不依赖脚本也能显示）。
- 「必看 / 全部 / 可能有价值 / 已排除」四个视图的卡片内容放进
  `<template class="view-tpl">`；第一次切到该视图时 `fillView()` 克隆一次并标记
  `dataset.filled`，之后不再重复克隆。
- 「全部」视图的分类抽屉（`.catfab` / `.catmask` / `.catnav`）保留在模板外的静态 DOM 中，
  脚本加载时即可绑定事件；分类标题与卡片在模板内，点击导航时目标已存在。
- 视图切换的 `scrollTo` 由 `behavior:'smooth'` 改为瞬间回顶（原 P2-2，低风险）。
- **未采用** P2-3 `content-visibility`：仅在单视图可见后收益有限，且可能与滚动位置恢复互相干扰，
  按“引起回归就放弃”的约定不引入。

### 为什么不是「统一渲染一份 + data-view」

五个视图的**顺序规则不同**（「全部」按分类重排并插 `h2`，其余按 digest 顺序），
且组卡在「已排除」里只渲染落选成员、与正向视图是不同卡片子集；`<details>` 展开状态也按视图各自保存。
统一成一份会改变顺序/状态，违背“逐项一致”，故选择改动更小、可字节级比对的模板方案。

---

## 二、前后指标

### 2.1 HTML / 初始 DOM

| 指标 | 改造前 | 改造后 | 变化 |
|---|---:|---:|---:|
| HTML 字节（`out/2026-12-03/2026-12-03.html`） | 387,734 | 367,449 | −20,285（−5.2%） |
| 初始 document DOM 节点（390×844，4× CPU） | 5,212 | 1,476 | **−71.7%** |
| `article` 数（源码内，五个视图各一份） | 111 | 111 | 0 |
| `img` 数（初始 HTML） | 272 | **0** | 全部改为 `data-avatar` 占位 |
| 头像占位 `data-avatar` 数 | 0 | 272 | 改为视口内懒创建 |
| 访问完五个视图后的 document `article` 总数 | 111 | 111 | 一致 |
| Chrome `Performance.Nodes`（含 template 惰性片段） | 10,487 | 10,225 | −2.5% |

说明：字节下降主要来自去掉 272 个 `<img>` 标签及其 `onerror`。模板方案把解析/布局/渲染树推迟到
切换时，所以 **document 节点 −72%**、首屏样式与布局工作量同步下降；但 `<template>` 内容仍会被浏览器
解析进惰性 DocumentFragment，因此 `Performance.Nodes` 这类“节点对象总数”下降有限。这是模板方案
（低回归风险）与真正跨视图去重（需改变顺序/状态）之间的取舍。

### 2.2 `load` 事件（关键验收）

探针：`tmp/research/mobile-probe.mjs`，iPhone UA，390×844，4× CPU，等待 8s。

| 场景 | 旧版 | 新版 |
|---|---|---|
| 普通（支持 `loading=lazy`） | load 853ms，3 个请求（2 头像） | load 456ms，2 个请求（load 后 1 头像） |
| 模拟旧 WebView（去掉 `loading=lazy`）+ 头像域名指向黑洞 IP `10.255.255.1` | **load 8 秒内未触发（0）**，55 个头像请求 | **load 442ms 正常触发**，load 后仅 1 个视口内头像请求 |
| 头像域名 `pbs.twimg.com` 指向 NOTFOUND | load 426ms | load 419ms |

结论：新版在任何头像网络状态下 `load` 都能触发；首屏不再请求 55 张头像。

### 2.3 逐视图一致性（字节级）

把新版的 `<template>` 内容模拟克隆后，与旧版各 `section` 比对（头像标记归一化后）：

| 视图 | 旧版字节 | 新版（静态部分 + 模板）字节 | 完全一致 |
|---|---:|---:|---|
| 感兴趣 mine | 98,109 | 98,109 | 是 |
| 必看 must | 47,537 | 47,537 | 是 |
| 全部 all | 122,910 | 122,910 | 是 |
| 可能有价值 maybe | 52,310 | 52,310 | 是 |
| 已排除 excluded | 5,886 | 5,886 | 是 |

运行时检查（headless Chrome 点击切换）：

- 各视图 `article` 数：mine 32 / must 14 / all 41 / maybe 18 / excluded 6，与改造前一致；
- 分类导航 7 个分类、`cat-0..6` id 唯一，点击导航能定位到目标标题；
- 重复切回「全部」不会二次克隆（`article` 仍为 41，DOM 内 article 总数 111）；
- 320px 窄屏无横向溢出；切换耗时与改造前相当（all 首次克隆 46.8ms vs 旧 52ms）。

---

## 三、验证结果

```bash
python3 scripts/validate_digest.py --date 2026-12-03   # 全部 PASS
python3 scripts/render.py --date 2026-12-03            # 成功，扫描 295 · 内容项 50 · 入选 32（必看 5）
python3 -m unittest discover -s tests                  # Ran 85 tests, OK（原 75 + 新增 10）
```

新增 `tests/test_render_html.py` 覆盖：头像无 `<img>` 且保留首字母、`data-avatar` 转义、
首屏内联/其余模板化、模板数量为 4、分类导航在模板外、初始 HTML 无外链 `<img>`、
每个视图卡片只渲染一次、空视图提示、已排除样式、脚本含 IntersectionObserver 与 load 后启动、
视图只填充一次且不再平滑滚动。

---

## 四、回退说明

- 代码回退：`git checkout -- scripts/render.py`，删除 `tests/test_render_html.py`，重新运行
  `python3 scripts/render.py --date 2026-12-03` 即可恢复旧产物。
- 无数据迁移、无产物格式变化（仍是单个自包含 HTML + MD）。
- 若只想关闭头像懒加载而保留模板：把 `avatar_html` 改回输出 `<img>` 即可，模板逻辑不受影响。

---

## 五、遗留问题

1. **未做真机验证**：只有 headless Chrome；iOS Safari / 微信 X5 / Android WebView 的
   `IntersectionObserver` 行为是按标准推断，建议真机确认头像随滚动出现、load 立即结束。
2. **模板内容仍占解析内存**：若后续要求进一步降低内存而非仅首屏 DOM，需要做真正的
   “单份渲染 + 每视图有序引用/移动节点”，会改变各视图独立的 `<details>` 状态，回归风险更高。
3. **JS 关闭时非首屏视图不可用**：与改造前一样切 tab 依赖脚本；首屏正文仍不依赖脚本。
4. **P2-3 未启用**：`content-visibility` 与滚动恢复存在相互影响，按约定不引入。
