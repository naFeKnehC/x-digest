# 微信公众号版日报：最小实现调研

日期：2026-12-07
范围：只读调研；除本文件外不修改仓库文件。

## 1. 结论

推荐方案 A：新增独立脚本 `scripts/render_wechat.py`，只读：

- `data/digest/<date>.json`
- `data/structured/<date>.json`（仅用于来源作者、链接、帖子正文）

输出：

- `out/<date>/wechat/<date>.html`
- `out/<date>/wechat/<date>.md`
- `out/<date>/wechat/status.json`

不改 `scripts/render.py`、不改现有日报模板、不改 digest 字段和校验口径。
公众号步骤是日报之后的独立消费者，不是日报流程的一部分。

## 2. 现有数据与视图

### 2.1 digest v2

`data/README.md:91-147` 定义了 v2：

- `brief`：当天导读，通常 2–3 行。
- `groups[]`：主题层，`group_id`、`name`、`summary`、`terms`、`item_ids`。
- `items[]`：内容项，`content_id`、`root_post_ids`、`post_ids`、
  `selected`、`tier`、`category`、`title`、`summary`、`why`、
  `relevance`、`translations`、`terms`。
- `selected:true` 的 `tier` 只能是 `must` / `watch`；`maybe` 是
  `selected:false` 的暂留项；落选项没有 `tier`，只有 `reason`。
- `post_ids` 由 `assemble_digest.py` 从 structured 推导，根帖在前、
  关联帖在后（`scripts/assemble_digest.py:110-119`）。
- `content_id = c-<最小根帖ID>`，稳定且唯一
  （`scripts/assemble_digest.py:64-66`）。

`relevance:"high"` 只是“命中关注方向”的标记，不是 `category`。
公众号版可以完全不展示它，但不能把 digest 里的字段删掉。

### 2.2 五个网页视图

`scripts/render.py:1177-1292` 的 `build_view_content()` 派生：

| 视图 | 条件 | 公众号是否使用 |
|---|---|---|
| 感兴趣 | `relevance == "high"` | 不使用，不设栏目 |
| 必看 | `selected:true` + `tier:"must"` | 使用，全收进主文 |
| 全部 | `selected:true` | 使用，作为选稿池 |
| 可能有价值 | `selected:false` + `tier:"maybe"` | 不进正文 |
| 已排除 | `selected:false` 且无 `tier` | 不进正文 |

网页版的“整组展开”规则（组内任一成员命中，整组进入视图，
`scripts/render.py:1232-1243`）是为交互浏览服务的。公众号版不应照搬：
它会因为一个 watch 命中而带出整组，导致主文过长。

网页版的 Tab、分类筛选、分类导航和 `localStorage` 状态在
`scripts/render.py:402-462`、`1782-1789`、`1823-1843`；
这些是浏览器交互，不适合公众号。

网页版正文把来源树、原文、译文折叠在 `<details>` 中
（`scripts/render.py:1622-1637`），公众号编辑器不支持这种交互，
也不应该把全部来源正文粘进正文。

### 2.3 可复用与不可复用

可复用：

- `digest.brief`、`item.title`、`item.summary`、`item.why`、`item.terms`。
- `group.name`、`group.summary`、`group.terms`、`group.item_ids`。
- `structured.posts` 的作者名、`@handle`、原帖 URL，用于来源行。
- `common.load_json()`、`common.save_json()` 的原子写习惯
  （`scripts/common.py:111-116`）。

不复用：

- `render.build_view_content()` 的五视图与整组展开。
- `render.render_html()` 的完整页面、Tab、分类抽屉、头像懒加载、JS。
- `render.render_markdown()` 的“全部视图”结构；它的卡片仍偏网页阅读。
- 网页的 `relevance` 标签“★ 命中兴趣”。

## 3. 方案对比

| 方案 | 改动面 | 可测试性 | 对日报影响 | 失败隔离 | 后续接草稿 API | 结论 |
|---|---|---|---|---|---|---|
| A. 独立 `scripts/render_wechat.py` | 新增 1 个脚本 + 1 个测试 | 纯函数选稿 + 渲染，易测 | 零 | 独立进程，失败不影响日报 | 直接消费 digest/structured，易加 API | 推荐 |
| B. `render.py --wechat` | 改现有 2000 行渲染器 | 要同时回归网页测试 | 可能误改模板/视图 | 与日报同一脚本，失败面扩大 | 可复用部分函数，但耦合高 | 不推荐 |
| C. 先生成 `wechat-plan.json` 再渲染 | 新增中间层 + 两个阶段 | 可人工校对，但多一层状态 | 零 | 多一个可能过期的文件 | 方便人工改稿，但增加熵 | 暂不推荐 |

推荐 A 的理由：

1. 日报模板边界明确写在 `README.md:63-66` 和 `SOP.md:94-97`：
   日常不改 `render.py`。
2. 公众号版需要“删掉网页交互、限制条数、限制正文长度”，
   这与网页版目标相反；放同一函数会不断加条件分支。
3. 独立脚本可以单独 dry-run、单独重跑、单独记录 `status.json`。
4. 第一版不需要人工改稿；`digest` 已经是 AI 判断结果，
   再引入 `wechat-plan.json` 只会让“哪份是事实源”变模糊。

## 4. 选稿规则

### 4.1 推荐规则

主文规则 C：

1. `must` 全收。
2. 每个 `group` 最多收 2 条 `watch`，按 digest 中 `groups` 顺序。
3. 无组的 `watch` 最多收 2 条，按 digest 中 `items` 顺序。
4. 主文总上限 10–12 条；达到上限后停止收 watch。
5. `maybe` 和 excluded 不进主文。
6. 剩余 `selected` 项进入文末“今日速览”索引，只保留标题、一句摘要、
   来源账号，不再展开原文。

重要：`must` 全收优先于组上限。若 must 本身已超过 12 条，
仍然全部保留，并把 watch 全部降为索引；不要为了条数丢掉 must。

### 4.2 2026-12-06 实际核算

采用主会话已完成的核算，不重复统计：

- digest：25 items，19 selected（4 must + 15 watch），6 maybe，6 groups。
- 规则 A（must only）：4 条，摘要 + why 约 837 字。
- 规则 B（must + watch）：19 条，摘要 + why 约 3638 字；
  再加原文/译文会超过 3 万字符，超过微信正文 2 万字符上限。
- 规则 C：10 条（4 must + 6 watch），覆盖 4 个组，
  摘要 + why 约 1766 字；加标题、组总结、来源行后正文约 3100 字。

规则 C 的 10 条主文落在 8–12 条目标区间内，正文也远低于 2 万字符。
样例见 `tmp/research/wechat-sample-2026-12-06.md`。

### 4.3 分组映射

按 `group` 映射成章节：

- 章节标题：`group.name`。
- 章节导语：`group.summary`。
- 组内内容项：主文中的 items，按 digest 的 `item_ids` 顺序。
- 组内 `maybe/excluded`：不展示，不写“已排除”。
- 没有 group 的 item：放到“其他值得看”章节，按 digest `items` 顺序。
- 组内没有任何主文 item：该 group 不出现在主文，不生成空章节。

“感兴趣”不生成章节、不生成标签、不生成导航。`relevance` 仍保留在
digest 中，供以后筛选或数据分析使用。

### 4.4 降级

- must 少于 3 条：照常输出；主文可能只有 1–2 条，不要凑 watch。
- must 为 0：输出“今天没有必看内容”，主文只收规则允许的 watch；
  若 watch 也为 0，仍生成一个只有导读和索引的页面。
- must 超过 12 条：全部保留，watch 全部进索引。
- 某个 group 只有 1 条主文：仍可成章节；不要为了“至少两条”硬拉 watch。
- group.summary 为空：用第一条 item.summary 兜底，并标记
  `status.warnings`。
- item.title 为空：用 `summary` 前 32 字兜底；不要用原文标题。
- item.summary 为空：只输出 title + why；不要抓取原文补写。

## 5. 输出格式

### 5.1 HTML

输出 `out/<date>/wechat/<date>.html`，是可直接粘贴进公众号编辑器的
HTML 片段或完整 HTML 片段：

- 只用简单标签：`<section>`、`<h1>`、`<h2>`、`<h3>`、`<p>`、
  `<ul>`、`<li>`、`<a>`、`<strong>`、`<hr>`。
- 所有样式内联：`style="..."`。
- 不使用 `class`、`id`、`<script>`、`<style>`、`<details>`、`<template>`。
- 不嵌入头像、封面图、外链图片；不生成 `<img>`。
- 外链只放在文末“来源”或“阅读原文”位置：
  - 每个内容项只列作者 `@handle` 与原帖 URL；
  - 不把 URL 塞进每段正文；
  - 若后续接草稿 API，可用 `content_source_url` 指向当天网页版。

建议结构：

```html
<section style="...">
  <h1>12月6日 AI 精选：……</h1>
  <p>今天最值得关注的两条线：……</p>
  <h2>今天看什么</h2>
  <ul><li>……</li></ul>
  <h2>后量子：从联合声明到工程迁移</h2>
  <p>组总结……</p>
  <h3>1. OpenAI 与 Anthropic 罕见联合声明</h3>
  <p>摘要……</p>
  <p><strong>为什么值得读</strong>：……</p>
  <p>来源：@OpenAI、@AnthropicAI（3 条原帖）</p>
  ...
  <h2>今日速览</h2>
  <ul><li><strong>标题</strong>：一句摘要（@作者）</li></ul>
  <hr>
  <p>本期由 AI 辅助整理，观点归原作者；不构成投资建议。</p>
</section>
```

### 5.2 Markdown

输出 `out/<date>/wechat/<date>.md`，作为人工校对与复制源：

- 标题、导语、章节、条目、来源行。
- 与 HTML 使用同一份 `WechatDoc` 数据结构，避免两套选稿逻辑。
- Markdown 不包含网页 Tab、分类导航、原文折叠。

### 5.3 是否需要 `wechat.json`

第一版不需要。

`digest` 是唯一事实源；选稿规则是确定性的，重复运行应得到同一结果。
额外生成 `wechat-plan.json` 会带来“digest 更新了但 plan 没更新”的
状态不一致，增加人工校对成本。

只写 `status.json` 记录生成状态；未来若要接草稿 API，可把
`WechatDoc` 序列化成 `wechat.json` 作为 API 请求体，但那一步再加。

## 6. 调度

### 6.1 推荐：独立 T3 `schedule_task`

新建一个独立定时任务，例如每天 09:00：

```text
执行 x-digest 微信公众号版生成（北京时间）。

独立任务，不要修改或运行「每日精选」08:00 任务。
只读 data/digest/<今天>.json 和 data/structured/<今天>.json，
不要重新抓取、不要重新判断、不要改日报 HTML。

先检查 data/digest/<今天>.json 是否存在，且 digest.date 等于今天。
不存在或日期不对：输出「日报未完成」，写 status=skipped，退出，不重试抓取。

运行：
python3 scripts/render_wechat.py --date <今天>

默认同日已成功生成时跳过；只有显式 --force 才覆盖。
失败只写 out/<date>/wechat/status.json，不影响日报。
交付只写：主文条数、索引条数、HTML 路径、status 路径、遗留问题。
```

为什么 09:00：

- 现有 08:00 任务不变，公众号步骤不进入日报 prompt。
- 留 1 小时给日报偶尔跑超时；09:00 仍没完成就跳过，不抢跑。
- 独立任务失败不会让日报任务失败。

### 6.2 其他方案

| 方案 | 优点 | 问题 | 结论 |
|---|---|---|---|
| 原任务后文件/状态标记轮询 | 不新增调度 | 依赖 mtime/轮询，日报重跑、失败、`--out <date>-<HHMM>` 都会让标记失真；容易和 08:00 任务互踩 | 不推荐 |
| 外部 cron/launchd | 不依赖 T3 | 需要额外安装、日志、凭证和环境变量；与现有 T3 任务体系分裂 | 备选 |
| 同一 T3 会话收尾 | 少一个任务 | 用户明确要求不要合进当前任务；日报失败会连带公众号失败 | 不推荐 |

### 6.3 同日重跑与 `--out`

日报允许同日重跑 `render.py --out <date>-<HHMM>`，但 digest 仍是
`data/digest/<date>.json`。公众号版只认 digest，不认网页文件名，
因此：

- 日报重渲染不会自动触发公众号重生成。
- 公众号需要更新时，显式运行 `--force`。
- `status.json` 记录 `digest_sha256`；只有默认跳过时比较它。
- 如果 digest 内容变化但 status 仍是 ok，默认应重新生成，
  因为输入变了；`--force` 用于输入没变但想强制覆盖。

## 7. 幂等与失败

### 7.1 目录

```text
out/<date>/wechat/
  <date>.html
  <date>.md
  status.json
```

`out/` 已被 `.gitignore:5-13` 忽略，属于运行产物；不进入 git。

### 7.2 原子写

使用 `common.save_json()` 或同目录临时文件 + `os.replace()`：

- 先写临时文件，再替换。
- status 最后写；只有 html/md 都成功后才写 `ok`。
- 任一步失败写 `failed`，保留旧 html/md 不覆盖。

### 7.3 status.json

```json
{
  "schema_version": "1",
  "date": "2026-12-06",
  "status": "ok",
  "reason": "",
  "generated_at": "2026-12-07T09:00:03+08:00",
  "digest_sha256": "…",
  "main_items": 10,
  "index_items": 9,
  "html": "out/2026-12-06/wechat/2026-12-06.html",
  "md": "out/2026-12-06/wechat/2026-12-06.md",
  "warnings": []
}
```

`status` 取值：

- `ok`：生成成功。
- `skipped`：日报未完成、日期不符、或同日已成功且输入未变。
- `failed`：读取/校验/渲染/写入失败。

失败时 `reason` 写可读原因，退出码非 0；但不写日报文件。

### 7.4 不自动群发

第一版只生成本地 HTML/Markdown，不调用公众号发布接口。
后续最多自动创建草稿，不自动群发；群发必须人工确认。

## 8. 测试

新增 `tests/test_render_wechat.py`，全部用合成数据，不依赖真实文件。

覆盖：

1. `select_items()`：
   - must 全收；
   - 每组最多 2 条 watch；
   - 无组最多 2 条 watch；
   - 总上限 12；
   - must > 12 时仍全收；
   - maybe/excluded 不进主文。
2. 标题：
   - `title` 不超过 32 个字符；
   - 超长截断并加 `…`。
3. 摘要：
   - `summary` 不超过 120 个字符；
   - 超长截断并加 `…`。
4. 正文：
   - 渲染后正文字符数 `< 20000`；
   - 超过时降级：watch 进索引，不丢 must。
5. 版式：
   - HTML 不含“感兴趣”；
   - 不含 `<script>`、`class=`、`<img`；
   - 不含 `http` 图片 URL；
   - 外链只在文末来源区。
6. 幂等：
   - 同 digest 第二次默认 `skipped`；
   - `--force` 覆盖；
   - digest 变化后默认重新生成。
7. 隔离：
   - digest 缺失/日期不符时 `skipped`，不抛异常；
   - 不读写 `data/digest` 以外的日报文件。

命令：

```bash
python3 -m unittest tests.test_render_wechat -v
python3 scripts/render_wechat.py --date 2026-12-06 --dry-run
python3 scripts/render_wechat.py --date 2026-12-06 --force
python3 scripts/render_wechat.py --date 2026-12-06
```

真实 dry-run 验收：

```bash
python3 scripts/render_wechat.py --date 2026-12-06 --dry-run
# 期望：main_items=10，index_items=9，正文 < 20000 字符
python3 scripts/render_wechat.py --date 2026-12-06 --force
ls -l out/2026-12-06/wechat/
python3 - <<'PY'
import json
p='out/2026-12-06/wechat/status.json'
s=json.load(open(p,encoding='utf-8'))
assert s['status']=='ok', s
assert s['main_items']<=12, s
print(s['main_items'], s['index_items'])
PY
```

## 9. 文件清单与改动量

新增：

| 文件 | 职责 | 预计行数 |
|---|---|---|
| `scripts/render_wechat.py` | 读取 digest/structured；选稿；生成 HTML/Markdown/status | 350–450 |
| `tests/test_render_wechat.py` | 纯合成数据单测 | 180–260 |

修改：

| 文件 | 改动 |
|---|---|
| `README.md` | 可选：加一段“公众号版”命令与输出路径，约 10–20 行 |
| `scripts/README.md` | 可选：脚本表加一行，约 1–3 行 |
| `SOP.md` | 可选：加“公众号版是独立后处理，不改日报流程”，约 5–10 行 |

不建议修改：

- `scripts/render.py`
- `scripts/assemble_digest.py`
- `scripts/validate_digest.py`
- `data/digest/*.json` 的字段与校验

## 10. 验收标准

1. 现有日报不受影响：
   - `python3 scripts/render.py --date 2026-12-06` 输出不变；
   - `python3 scripts/validate_digest.py --date 2026-12-06` 仍退出 0；
   - `git diff` 不包含 `scripts/render.py` 的改动。
2. 公众号版可独立生成：
   - `python3 scripts/render_wechat.py --date 2026-12-06 --force`
   - 生成 `out/2026-12-06/wechat/2026-12-06.html`、`.md`、`status.json`。
3. 选稿符合规则：
   - 2026-12-06 主文 10 条（4 must + 6 watch）；
   - 索引 9 条 selected；
   - maybe/excluded 不在主文。
4. 版式符合公众号：
   - 无“感兴趣”栏目；
   - 无 JS、无 class、无头像、无外链图片；
   - 正文 < 20000 字符。
5. 失败隔离：
   - digest 缺失或日期不符时 status=skipped；
   - 公众号失败不改变日报文件、不影响日报任务。
6. 调度隔离：
   - 新建 09:00 独立任务；
   - 现有 08:00「每日精选」任务不改、不删。

## 11. 待确认

1. 公众号主文条数上限用 10 还是 12？建议先 10，足够覆盖 4 个主题组。
2. 索引中的 selected 条目是否保留一句摘要？建议保留，便于读者判断是否点原文。
3. 文末“阅读原文”是否固定指向当天网页版 `out/<date>/<date>.html`？这需要先把网页版发布到可访问 URL，否则只能放本机路径。
4. 是否需要封面图/首图？第一版建议不生成，避免引入图片托管。
5. 未来接草稿 API 时，是否允许自动建草稿？建议允许建草稿，不自动群发。
