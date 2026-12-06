# x-digest 作业规范

每天从 X 列表「值得关注」（`2103886083142660364`）里筛出值得看的帖子，生成中文日报 + 本地 HTML。

```
fetch.py → build.py（与前一天原始 timeline 条目 id 去重）→ prepare_digest.py
→ [AI triage：按 truncated 提示挑待补全文] ─┬─ 有 ID：fetch.py --expand-ids
                                            │        → build.py → prepare_digest.py 重建
                                            │        → 回到 triage 复核（自循环，直到没有待补 ID）
                                            └─ 无 ID / 补全到位
→ [AI root_triage：根筛] → prepare_digest.py --expand
→ [AI select + interest：内容计划] → assemble_digest.py → validate_digest.py
→ render.py（固定模板）
```

抓取、结构化、来源包切分、展开、组装、渲染是脚本；判断（是否补全文、根筛哪些包、内容计划选哪些、写摘要、写译文）只有 AI 能做。
脚本不替 AI 判断，也不伪造翻译。只读，不发帖不点赞不改列表。日期一律北京时间。

---

## 1. 三层数据 + 运行期中间产物

| 层 | 路径 | 谁写 |
|---|---|---|
| ① 源数据 | `data/raw/<date>/page-*.json`（+ `detail-*.json` 长文） | fetch.py |
| ② 结构化 | `data/structured/<date>.json` | build.py |
| ②½ 来源包 | `tmp/runs/<date>/<run_id>/prepare.json` | prepare_digest.py（不改 structured） |
| ③ 判断 | `data/digest/<date>.json` | assemble_digest.py（按 AI 内容计划组装） |
| 状态 | `data/state.json`（水位线） | 各脚本 |
| 规则 | `judge.json`（根筛 + 内容计划 + 关注方向） | 用户改 |

每次独立运行一个 run 目录 `tmp/runs/<date>/<run_id>/`（run_id 由 prepare 生成，记为 current），
各阶段复用同一 run 目录，不清理历史 tmp 内容：

- `prepare.json` — 根筛输入：每包只给 `root_post_id` + root 正文 + `related_count`（关联数量），**不含关联帖 ID 清单**。
- `root-decisions.json` — 根筛输出：`root_post_id → continue|discard`。
- `expanded.json` — 展开输入：含且仅含 continue 包的根帖 + 关联帖完整内容。
- `content-plan.json` — 内容计划：AI 只写决策字段，`root_post_ids` / `post_ids` / `content_id` / `group_id` 由 assemble 推导。

`structured` 每条含：`tweet_id` `url` `author{name,handle,avatar}` `created_at`
`text` `text_full` `truncated` `script` `lang`，以及关系字段
`type` `target_id` `in_timeline`。字段含义见 `data/README.md`。
`truncated` 只表示**确定被折叠**：正文以 `…` / `...` 结尾时置 true（不是 X 字段，
也不是 AI 结论）。没有省略号的长文可能完整，也可能被接口硬截断，脚本不用长度猜；
`truncated:false` 不代表一定完整，补全文由 AI 按正文语义判断，见 `judge.json` 的 `triage`。
`script` 是 `zh-hans` / `zh-hant` / `other`，判断译文看这个字段，不看 `lang`。
顶层有 `window` `stats` `posts`，**不再有 `candidates` / `truncated_candidates`**：
第一阶段只做归一、去重、关系抽取和合并，不做「值不值得看」的取舍。

`build.py` 默认按「前一天（严格更早、最近一个有 `page-*.json` 的 raw 日期）原始 timeline
条目 id」做一次跨天去重，只跳过 `in_timeline` 的原始条目（连同其关系，不 enqueue 目标），
detail 与内层目标快照不受影响；不使用 `data/structured/` 数据。统计见 `stats.deduped_prev`，
`--no-dedupe-prev` 可关闭（历史重跑/对比用）。同一天重跑不会把自己当基准。

来源包以唯一 `root_post_id` 为键（没有冗余 package_id）。`A → B → C` 和 `D → C` 归入一个包，
根帖是 C，A、B、D 各出现一次；来源关系可从 structured 确定性重建。

---

## 2. 每日流程

```bash
cd x-digest
python3 scripts/fetch.py                                  # 按水位线抓（不补全文）
python3 scripts/build.py --date <今天>                     # → 结构化
python3 scripts/prepare_digest.py --date <今天>            # ① 创建 run，生成根筛输入 prepare.json
# ② 按 judge.json 的 prompts.triage 读截断根帖，挑待补 ID 写入 tmp/ids.txt（一行一个）；无 ID 则清空文件
# ③ 有待补 ID 时才执行下面三行；无 ID 直接进入根筛
python3 scripts/fetch.py --date <今天> --expand-ids tmp/ids.txt
python3 scripts/build.py --date <今天>                     # 重建，text_full 变完整
python3 scripts/prepare_digest.py --date <今天>            # 重建根筛输入
#    回到 ② 复核补全后的正文，仍有待补 ID 就重复 ③（自循环）
# ④ 根筛：只看 roots 的 root（含 root_hint）+ related_count，判 continue/discard
#    → 写 run 目录 root-decisions.json（decisions: root_post_id → continue|discard）
python3 scripts/prepare_digest.py --date <今天> --expand   # → run 目录 expanded.json
# ⑤ 内容计划：读 expanded.json 的 continue 包，围绕同一事件/信息锚点聚合高度相关帖子，写 run 目录 content-plan.json
# 组装：推导 root_post_ids / post_ids / content_id，严格校验后原子写入 data/digest/<今天>.json
python3 scripts/assemble_digest.py --date <今天>
# 自检：来源包稳定、根筛覆盖、展开一致、内容计划、digest 与重算一致、渲染构造正常（退出码 0 才继续）
python3 scripts/validate_digest.py --date <今天>
python3 scripts/render.py --date <今天>                    # → out/<今天>/<今天>.html|md
```

- 补全文由**判断这一步的 AI 决定**，没有自动开关；`truncated:true` 只表示正文确定被折叠
  （以 `…` / `...` 结尾），`truncated:false` 不代表完整，细则见 `judge.json` 的 `triage`。
- 补全文后 `build.py` → `prepare_digest.py` 重建，然后**回到粗筛复核**补全后的文本，
  直到没有待补 ID 再进入根筛（自循环）。
- 根筛只看根帖判 `continue|discard`，输入里没有关联帖 ID 清单；`discard` 的包整包不展开，
  关联帖也不进后续判断。展开阶段读 `continue` 的包。
- 内容计划里每个 continue 来源包恰好归属一个内容项；多个来源包可合并为同一内容项（围绕同一事件/信息锚点，观点可以相反）；
  同一来源包不拆多个内容项（关联帖的不同表达作为同一内容项里的材料/分歧呈现）。
- 抓取默认最多 10 页（`--max-pages`）。如果输出「⚠️ 已达到页数上限」，说明窗口还没取完，
  交付时必须如实告诉用户，必要时调大上限或缩短窗口重跑。
- 同日重跑必须加 `--out <日期>-<HHMM>`，否则覆盖当天主日报。
- 日报模板固定：输出 HTML/CSS/JS 统一由 `scripts/render.py` 生成，日常只写 `content-plan.json`
  等数据，不手改 `out/` 输出 HTML、不顺带改模板。只有用户明确要求结构/样式调整时才改
  `render.py`。固定的是模板与布局约定，卡片数量与显示分支由数据驱动。
- 补跑历史 / 对比：`build.py --no-dedupe-prev`（关闭跨天去重），`fetch.py --since <ISO>`。
- 中断恢复：state 水位线没推进、或当天 `digest` 缺失时，先补跑再继续。

---

## 3. digest 格式

新结构是「内容包」：一个内容项（item）围绕同一个事件/信息锚点聚合高度相关帖子（可合并多个来源包/多个根帖，观点可以相反）。
`digest` 由 `assemble_digest.py` 从 `content-plan.json` 组装，**AI 不直接写 digest**，
也不填 `root_post_ids` / `post_ids` / `content_id` / `group_id`。

```jsonc
{
  "schema_version": "2",
  "date": "2026-12-01",
  "brief": "第一条重要事件或阅读建议\n第二条重要事件或阅读建议\n第三条重要事件或阅读建议",
  "groups": [
    { "group_id": "g-1", "name": "主题/事件名", "item_ids": ["c-<根帖1>", "c-<根帖2>"],
      "summary": "2–4 句整体总结：发生了什么、关键数字、分歧在哪",
      "terms": [{ "term": "杠杆", "explain": "借钱放大仓位" }] }
  ],
  "items": [
    { "content_id": "c-<最小根帖ID>", "root_post_ids": ["<根帖1>", "<根帖2>"],
      "post_ids": ["<根帖1>", "<根帖2>", "<关联帖>"],
      "selected": true, "tier": "must", "category": "AI 工作流与自动化",
      "title": "内容项标题/短标签", "summary": "一句中文",
      "why": "为什么值得看", "relevance": "high",
      "translations": [{"tweet_id": "<根帖1>", "text": "中文译文"}],
      "terms": [{ "term": "MCP", "explain": "..." }] },
    { "content_id": "c-<根帖3>", "root_post_ids": ["<根帖3>"], "post_ids": ["<根帖3>"],
      "selected": false, "tier": "maybe", "summary": "..." },
    { "content_id": "c-<根帖4>", "root_post_ids": ["<根帖4>"], "post_ids": ["<根帖4>"],
      "selected": false, "reason": "片段或纯链接" }
  ]
}
```

- `content_id` = `c-<最小根帖ID>`（每个来源包恰好归属一个内容项 → 全局唯一且稳定）；
  `root_post_ids` = 该内容项合并的来源包根帖；`post_ids` = 根帖全部置前、关联帖其后，
  全部由 assemble 从 structured 确定性推导。
- 每个 `post_id` 至多属于一个内容项（避免页面重复来源和统计歧义）；每个 continue 根恰好归入一个内容项。
- `selected:true` 的 `tier` 允许 `must` / `watch`；`maybe` 表示暂留不进日报（`selected:false`）；
  落选不写 `tier`、只给 `reason`。
- item 的 `title` 是单个内容项的标题/短标签，`group.name` 是主题组（多个内容项的共同主题）名，
  两者语义不同，不要把内容项包装成主题组。
- `groups` 是主题层，把多个不同内容项按「共同趋势 / 问题 / 发展方向」组织起来，
  并给主题级整体总结，不是大类别，也不限于同一具体事件；可容纳相反证据（如进展与边界），
  不要求同事件、不要求结论一致。只属于同一领域、同一公司，或同属模型/工程/资本这种大类的
  不可组、不强凑组，但也不一刀切禁止跨事件主题，允许 `groups=[]`。
  每个主题组至少包含两个不同内容项（只装一个 item 的 group 会被校验拒绝）；
  `group.item_ids` 引用 `item.content_id`（AI 在 content-plan 里用 plan_id 引用，由 assemble 映射）；
  单个内容项最多属于一个 group。没有真实联系的内容项可省略组，所有 item 也可都不属于任何组。
- 顶层 `items` 必有；`brief` / `groups` 可选。`translations` 中的 `tweet_id` 必须属于该 item 的 `post_ids`。

渲染器兼容老版 digest（item 只有 `tweet_id` 的单帖结构），旧 `data/digest/*.json` 仍可重渲染。
字段怎么判断见 `judge.json` 的 `prompts.root_triage` / `prompts.select` / `prompts.interest`。

五个视图由内容项字段决定：

| 视图 | 条件 |
|---|---|
| 感兴趣 | `relevance:"high"`（不限档位） |
| 必看 | `selected:true` + `tier:"must"`（每天 3–5 条） |
| 全部 | `selected:true`（其余 `tier:"watch"`） |
| 可能有价值 | `selected:false` + `tier:"maybe"` |
| 已排除 | `selected:false` 且无 `tier` |

**可见性规则**：只要主题组值得展示，组内内容都不因筛选档位被隐藏。正向视图
（感兴趣 / 必看 / 全部 / 可能有价值）命中某组时整组进入，组内每个内容项保留自己的档位，
不为显示而升档；组内落选项用紧凑「已排除」+ 原因呈现。「已排除」视图保持原口径，
只展示落选成员，不把已入选内容混进来。

`category` 十一选一、`reason` 六选一，取值与判别说明见 `judge.json` 的 `prompts.select`。

分类枚举（2026-12-04 起）：

| category | 装什么 |
|---|---|
| 模型与能力 | 模型发布/上线、规格参数、能力评测与榜单 |
| 编码工具与技巧 | Claude Code / Codex / Hermes 等工具的新命令、插件、配置、用法与作品 |
| AI 工作流与自动化 | 工作流搭建、agent 编排、定时与无人值守自动化、提示词工程、上下文与权限围栏设计 |
| 产品与行业动态 | 既非模型也非编码工具的第三方产品发布、公司与行业动态、创作者工具 |
| 研究与方法 | 论文、评测与对齐方法论、学习方法 |
| 市场观察 | 估值、营收、股价、销量、融资、监管对市场的影响 |
| 人事与组织 | 人事变动、团队与组织文化 |
| 安全 | 漏洞、攻击链、加密与后量子、安全工具与评测 |
| 基建与平台 | 云、运行时、数据库、芯片、网络等底层工程 |
| AI 官方速览 | AI 厂商官方渠道的自家产品/政策/活动公告 |
| 其他 | 以上都不沾 |

旧枚举里的「工作流与产品」已拆成「编码工具与技巧」「AI 工作流与自动化」「产品与行业动态」三类，
历史 digest 不回改：渲染时旧分类照常显示，`assemble_digest.py` 仍接受旧分类（只提示），
保证历史 run 目录能重算与校验。

---

## 4. 判断规则

判断规则就是提示词，放在根目录 `judge.json`，四块：

| key | 管什么 | 输出 |
|---|---|---|
| `prompts.triage` | 粗筛：哪些 `truncated` 帖子值得补全文 | `tmp/ids.txt` |
| `prompts.root_triage` | 根筛：每个来源包的根帖 continue/discard | run 目录 `root-decisions.json` |
| `prompts.select` | 内容计划：合并、分级、摘要、归类、排除原因 | run 目录 `content-plan.json` |
| `prompts.interest` | 哪些命中关注方向（关注方向也写在这块） | `relevance` |

`assemble_digest.py` 读 `content-plan.json` 组装最终 `digest`。每轮判断前读对应的那一段；
只想改口味时只改它，不要动脚本和本文件。

---

## 5. 卡片上放什么

页面标题下是 `brief` 导读（每条一行，约 3 条，直接点出重要事件），页脚是扫描 / 内容项 / 入选的统计。

| 元素 | 作用 |
|---|---|
| 头像 / 名字 / handle | 判断信源，小号和官方号要看得出差别 |
| 时间 | 新鲜度，同一事件里谁先说 |
| 正文（短帖） | ≤90 字直接铺开，一眼读完，不写总结 |
| `summary`（内容项） | 这一条是什么，一句话（多来源合并时必写） |
| `展开原文`（长帖） | 原文/译文折叠在总结下方 |
| `why` | 为什么值得花这 30 秒，只有入选的才有 |
| `★ 命中兴趣` | AI 判断命中 `judge.json` 里的关注方向 |
| 内容项卡 | 一个内容项 = 标题 + 摘要 + 全部来源帖子（根帖/关联各标标签、各带原帖链接） |
| 主题组卡 | 一个 group = 整体总结 + 组内多个内容项（各保留自己的档位，落选项紧凑展示） |
| 原帖 | 深挖入口 |

有 `summary` 就一定把原文折起来——总结说清楚值不值得点开，原文留给想深挖的人。

**三层结构**：主题组（外层主题容器，标题突出 + 左侧 accent 边线 + 低对比底色）→ 内容项
（独立实底卡片，`title` 存在时升为内容项主要标题，作者与来源条数作元信息）→ 来源帖子
（第三层，更轻底色 + 紧凑字号，按 `target_id` 关系渲染**来源树**——根帖为顶层节点，
引用/转推帖作为子节点递进缩进，左侧纵向连接线 + 分叉端点；多条根帖渲染成多个并列根分支）。
每条来源标「根帖 / 引用 / 转推」并带原帖链接。有共同趋势/问题/发展方向的多个内容项由 group 的 `item_ids`
聚成**主题组卡**；组内落选项不铺正文，只给「已排除」原因 + 紧凑来源链接。单独内容项与组内
内容项渲染一致。

**观点组卡 / 观点串卡**（老结构，兼容保留）：多作者同一个 `topic` 合成一张卡，同一作者
多条合成观点串。顺序是「整体总结 → 名词解释 → 各方观点」。

---

## 6. 交付

- 聊天里发中文摘要：必看全部列出，观察档挑重点，总条数不超过 25 条。
- 说清扫描 / 内容项 / 入选的真实数字，给出 HTML 绝对路径。没值得报的就直说，不要凑数。
- 本机页面服务：

  ```bash
  curl -s "http://127.0.0.1:8766/" >/dev/null && echo 复用
  nohup python3 scripts/serve.py --date <date> --no-open --idle-timeout 14400 \
    > tmp/serve.log 2>&1 & disown
  ```

  端口 8766 被占时会自动向后找，并在 `tmp/serve.log` 里写明实际端口；
  `--idle-timeout` 按「最后一次请求」计时，连续 4 小时没人访问会自行退出并清理 pid。
  页面状态（Tab / 分类 / 滚动位置）存在浏览器 localStorage，按日期分 key，只保留最近 7 天；
  跨浏览器或跨端口不共享，属于预期行为。
- 可选：要在手机上直接看，本地跑 `python3 scripts/preview.py --date <date>`，手机连同一 Wi-Fi 打开
  打印出的局域网地址（不要用 `127.0.0.1`）；直接把 HTML 传过去打开也可以。预览是临时进程，看完 `Ctrl-C` 结束。

---

## 7. 故障

| 现象 | 处理 |
|---|---|
| 400 / 401 | 检查 `--since`、list_id；凭据写在项目根 `.env` 的 `TIKHUB_TOKEN=...` |
| `Error 1010` | Cloudflare 拦非 curl 客户端，脚本固定走 curl，别改回 urllib |
| 游标重复告警 | 正常保护，停止以免重复计费 |
| 「达到页数上限」警告 | 窗口没覆盖完；调大 `--max-pages` 或缩短 `--since` 后重跑 |
| `build.py` 说没有 page-*.json | 先跑 fetch.py，或检查 `--date` |
| `prepare_digest.py` 说没有结构化数据 | 先跑 build.py |
| `assemble_digest.py` 说没有内容计划 | 内容计划那步还没做，或 plan 校验失败按提示修 |
| `render.py` 说没有 digest | assemble 那步还没做 |
| `validate_digest.py` 报 FAIL | 按打印的条目修 root-decisions / content-plan，改完重跑 assemble，退出码 0 再渲染 |
| 卡片是外文 | 缺 `translations`：非简体中文的来源帖必须给译文 |
| 头像不显示 | pbs.twimg.com 可能被墙，不影响文字 |

TikHub 按次计费：每天时间线 2–3 次，补全文每条 1 次。`--expand-ids` 只补挑出来的，
已补过的不重复拉。不要重复拉同一页。
