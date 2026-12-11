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
| ① 源数据 | `src/data/raw/<date>/page-*.json`（+ `detail-*.json` 长文） | fetch.py |
| ② 结构化 | `src/data/structured/<date>.json` | build.py |
| ②½ 来源包 | `src/work/runs/<date>/<run_id>/prepare.json` | prepare_digest.py（不改 structured） |
| ③ 判断 | `src/data/digest/<date>.json` | assemble_digest.py（按 AI 内容计划组装） |
| 状态 | `src/data/state.json`（水位线） | 各脚本 |
| 规则 | `src/config/judge.json`（根筛 + 内容计划 + 关注方向） | 用户改 |

每次独立运行一个 run 目录 `src/work/runs/<date>/<run_id>/`（run_id 由 prepare 生成，记为 current），
各阶段复用同一 run 目录，不清理历史 tmp 内容：

- `prepare.json` — 根筛输入：每包只给 `root_post_id` + root 正文 + `related_count`（关联数量），**不含关联帖 ID 清单**。
- `triage.json` — 补全文判断留痕：每轮 `need_expand`（待补帖子 ID）与备注；`tmp/ids.txt` 只是它的临时导出，不再是唯一记录。
- `root-decisions.json` — 根筛输出：`root_post_id → continue|discard`。
- `expanded.json` — 展开输入：含且仅含 continue 包的根帖 + 关联帖完整内容。
- `plan-input.md` — 内容计划阅读材料：按包整理根帖/关联帖正文，由 `plan_skeleton.py` 生成。
- `content-plan.draft.json` — 内容计划草稿：每包一个 item 骨架（`plan_id` + `source_roots`），不是合法计划。
- `content-plan.json` — 内容计划：AI 只写决策字段，`root_post_ids` / `post_ids` / `content_id` / `group_id` 由 assemble 推导；**不含译文**。
- `translate-targets.json` — 需要翻译的帖子清单（只含入选内容项的非简体、非纯转推帖）。
- `translations.json` — 翻译子会话的唯一输出：`{tweet_id, text}` 列表。
- `pipeline.json` — 进度板：各阶段 `status` / `at` / `stats`，主会话只读它判断下一步。
- `acceptance.json` — 独立验收子会话的结论（检查项、PASS/FAIL、备注）。

`structured` 每条含：`tweet_id` `url` `author{name,handle,avatar}` `created_at`
`text` `text_full` `truncated` `script` `lang`，以及关系字段
`type` `target_id` `in_timeline`。字段含义见 `src/data/README.md`。
`truncated` 只表示**确定被折叠**：正文以 `…` / `...` 结尾时置 true（不是 X 字段，
也不是 AI 结论）。没有省略号的长文可能完整，也可能被接口硬截断，脚本不用长度猜；
`truncated:false` 不代表一定完整，补全文由 AI 按正文语义判断，见 `src/config/judge.json` 的 `triage`。
`script` 是 `zh-hans` / `zh-hant` / `other`，判断译文看这个字段，不看 `lang`。
顶层有 `window` `stats` `posts`，**不再有 `candidates` / `truncated_candidates`**：
第一阶段只做归一、去重、关系抽取和合并，不做「值不值得看」的取舍。

`build.py` 默认按「前一天（严格更早、最近一个有 `page-*.json` 的 raw 日期）原始 timeline
条目 id」做一次跨天去重，只跳过 `in_timeline` 的原始条目（连同其关系，不 enqueue 目标），
detail 与内层目标快照不受影响；不使用 `src/data/structured/` 数据。统计见 `stats.deduped_prev`，
`--no-dedupe-prev` 可关闭（历史重跑/对比用）。同一天重跑不会把自己当基准。

来源包以唯一 `root_post_id` 为键（没有冗余 package_id）。`A → B → C` 和 `D → C` 归入一个包，
根帖是 C，A、B、D 各出现一次；来源关系可从 structured 确定性重建。

---

## 2. 每日流程（串行子会话链）

主会话只做编排：跑脚本、起子会话、读 `pipeline.json` 与产物统计、验收。判断和翻译各起独立子会话，彼此只通过落盘文件交接；下游只读上游的结论文件，不继承上游的推理过程。

```
fetch.py → build.py → prepare_digest.py → pipeline.py init
→ 子会话 A 补全文判断 ──┬─ 有 ID：fetch --expand-ids → build → prepare → 回 A 复核
                        └─ 无 ID
→ prepare_digest.py --expand
→ 子会话 B 根筛（root-decisions.json）
→ plan_skeleton.py（plan-input.md + content-plan.draft.json）
→ 子会话 C 内容计划（content-plan.json）
→ translations.py extract → 子会话 D 翻译（translations.json）→ translations.py merge
→ assemble --check-plan → assemble → validate → render
→ 子会话 E 独立验收（acceptance.json）
```

### 2.1 主会话（编排者）

1. `python3 scripts/fetch.py` → `python3 scripts/build.py --date <今天>`。
2. `python3 scripts/prepare_digest.py --date <今天>` 创建 run；`python3 scripts/pipeline.py init --date <今天>`。
3. 看 `python3 scripts/pipeline.py status --date <今天>` 的「下一步」，依次起子会话；起之前 `pipeline.py mark --stage <阶段> --status running`。
4. 子会话完成后只读两样东西：`pipeline.py status`（状态/统计）和它产出的结论文件。不读子会话的推理正文；失败按 §7 重派或人工处理，不跳过。
5. 收尾验收：`validate_digest.py` 退出码 0、渲染统计符合预期、子会话 E 的 `acceptance.json` 无 FAIL。

脚本命令由主会话执行，判断与写作交给子会话；同一阶段可以重起子会话，产物文件是唯一交接面。

### 2.2 子会话约定

每个子会话只带四样上下文：run 目录、对应 SOP 小节、`src/config/judge.json` 的相关 prompt、上游产物路径。回报主会话时只给「做了什么、结果统计、异常」，不贴推理。

**A 补全文判断**

- 读：run 的 `prepare.json`（每包 root 正文 + `root_hint` + `related_count`）。
- 判：按 `prompts.triage` 挑正文不完整的根帖，只挑值得进日报的。
- 写：`python3 scripts/triage.py record --date <今天> --need id1,id2 --note "第 N 轮"`。
- 循环：有待补就 `triage.py ids --date <今天>` → `fetch.py --expand-ids tmp/ids.txt` → `build.py` → `prepare_digest.py` 重建 → **新起一个 A 子会话复核**（不复用上一轮上下文）；某轮 `--need ""` 即结束。
- 收尾：`pipeline.py mark --stage triage --status done --stats '{"rounds":N,"expanded":M}'`。

**B 根筛**

- 读：`prepare.json` 的 roots（root 正文 + `root_hint` + `related_count`）；按 `prompts.root_triage` 判 `continue|discard`。
- 写：run 目录 `root-decisions.json`（`schema_version:"2"`、`date`、`decisions` 全覆盖）。
- 收尾：`pipeline.py mark --stage root_triage --status done --stats '{"continue":N,"discard":M}'`。

**C 内容计划**

- 读：`expanded.json`、`plan-input.md`、`content-plan.draft.json`；按 `prompts.select` / `prompts.interest` 和 SOP §3 组织内容项与主题组。
- 写：run 目录 `content-plan.json`（**只写决策字段，不写译文**）。
- 自检：`python3 scripts/assemble_digest.py --date <今天> --check-plan --no-translations` 退出码 0。
- 收尾：`pipeline.py mark --stage plan --status done --stats '{"items":N,"selected":M,"groups":K}'`。

**D 翻译**

- 读：`translate-targets.json`（每条带正文、作者、所属 item 的 title/summary）。
- 写：run 目录 `translations.json`，只翻清单里的 `tweet_id`，不补、不改、不伪造；简体中文和纯转推不在清单里。
- 自检：条数覆盖清单；每条是中文译文，不能拿原文冒充。
- 收尾：`pipeline.py mark --stage translations --status done --stats '{"translated":N}'`。

**E 独立验收**

- 读：`pipeline.json`、`validate_digest.py --quiet` 输出、渲染统计、`content-plan.json` 与 `digest` 的档位/组数。
- 写：run 目录 `acceptance.json`：`{"checks":[{"name":"...","ok":true,"note":"..."}],"ok":true}`。
- 只报告不修改；FAIL 交回主会话重派对应子会话。

### 2.3 命令链

```bash
cd x-digest
python3 scripts/fetch.py
python3 scripts/build.py --date <今天>
python3 scripts/prepare_digest.py --date <今天>
python3 scripts/pipeline.py init --date <今天>
# 子会话 A：triage.py record / ids → fetch --expand-ids → build → prepare → 复核
python3 scripts/prepare_digest.py --date <今天> --expand
# 子会话 B：写 root-decisions.json
python3 scripts/plan_skeleton.py --date <今天>
# 子会话 C：写 content-plan.json
python3 scripts/assemble_digest.py --date <今天> --check-plan --no-translations
python3 scripts/translations.py extract --date <今天>
# 子会话 D：写 translations.json
python3 scripts/translations.py merge --date <今天>
python3 scripts/assemble_digest.py --date <今天> --check-plan
python3 scripts/assemble_digest.py --date <今天>
python3 scripts/validate_digest.py --date <今天>
python3 scripts/render.py --date <今天>
# 子会话 E：写 acceptance.json
```

### 2.4 正式重跑与测试

- **正式重跑**：用户说「重新生成」就覆盖同日 `src/data/digest/<今天>.json` 与 `out/<今天>/`，不另存。
- **测试**：用户说「测试」时不动 `src/data/digest/` 和 `out/`：
  ```bash
  python3 scripts/assemble_digest.py --date <今天> \
    --plan src/work/runs/<今天>/<run>/content-plan.json \
    --digest-out src/work/renders/<今天>/test-digest.json
  python3 scripts/validate_digest.py --date <今天> \
    --digest src/work/renders/<今天>/test-digest.json \
    --plan src/work/runs/<今天>/<run>/content-plan.json
  XDIGEST_OUT=src/work/renders python3 scripts/render.py --date <今天> \
    --digest src/work/renders/<今天>/test-digest.json --out <日期>-test
  ```

- 补全文由判断子会话决定，没有自动开关；`truncated:true` 只表示正文确定被折叠
  （以 `…` / `...` 结尾），`truncated:false` 不代表完整，细则见 `src/config/judge.json` 的 `triage`。
- 根筛只看根帖判 `continue|discard`，输入里没有关联帖 ID 清单；`discard` 的包整包不展开。
- 内容计划里每个 continue 来源包恰好归属一个内容项；多个来源包可合并为同一内容项（围绕同一事件/信息锚点，观点可以相反）；同一来源包不拆多个内容项。
- **译文只覆盖入选/暂留内容项**（`tier` 非空）里非简体、非纯转推的帖子；落选项页面只显示作者和原帖链接，不翻译。`--no-translations` 只用于内容计划阶段自检，正式组装必须带译文。
- 抓取默认最多 10 页（`--max-pages`）。如果输出「⚠️ 已达到页数上限」，说明窗口还没取完，交付时必须如实告诉用户，必要时调大上限或缩短窗口重跑。
- 日报模板固定：输出 HTML/CSS/JS 统一由 `scripts/render.py` 生成，日常只写 `content-plan.json` 等数据，不手改 `out/` 输出 HTML、不顺带改模板。只有用户明确要求结构/样式调整时才改 `render.py`。
- 补跑历史 / 对比：`build.py --no-dedupe-prev`（关闭跨天去重），`fetch.py --since <ISO>`。
- 中断恢复：先看 `pipeline.py status`，从「下一步」继续；state 水位线没推进、或当天 `digest` 缺失时，先补跑再继续。

### 2.5 维护后回归（改脚本 / 模板 / 流程之后）

动过 `scripts/`、`render.py` 模板或本 SOP 后，先拿最近一个有完整 run 的日期回归，确认历史日报还能正常生成，再跑当天正式流程：

```bash
python3 scripts/regress.py --date <最近有完整 run 的日期>
```

- 回归复用该日期原 run 的根筛、内容计划与译文，**不重新判断、不伪造翻译**；只重走「计划自检 → 译文清单 → 合并 → 组装 → validate → 渲染」。
- 产物写在 `src/work/regress/<date>-<HHMMSS>/`，通过 `XDIGEST_DATA` / `XDIGEST_WORK` / `XDIGEST_OUT` 隔离；`src/data/digest/` 和 `out/` 不动。
- 退出码 0 且 HTML 非空才算通过；失败会打印卡在哪一步，修完重跑。
- 回归通过之前，不要用新代码生成当天正式日报。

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
      "tier": "must", "category": "AI 工作流",
      "title": "内容项标题/短标签", "summary": "一句中文",
      "why": "为什么值得看", "relevance": "high",
      "translations": [{"tweet_id": "<根帖1>", "text": "中文译文"}],
      "terms": [{ "term": "MCP", "explain": "..." }] },
    { "content_id": "c-<根帖3>", "root_post_ids": ["<根帖3>"], "post_ids": ["<根帖3>"],
      "tier": "maybe", "category": "AI 最新资讯", "summary": "..." },
    { "content_id": "c-<根帖4>", "root_post_ids": ["<根帖4>"], "post_ids": ["<根帖4>"],
      "category": "其他", "reason": "片段或纯链接（可选）" }
  ]
}
```

- `content_id` = `c-<最小根帖ID>`（每个来源包恰好归属一个内容项 → 全局唯一且稳定）；
  `root_post_ids` = 该内容项合并的来源包根帖；`post_ids` = 根帖全部置前、关联帖其后，
  全部由 assemble 从 structured 确定性推导。
- 每个 `post_id` 至多属于一个内容项（避免页面重复来源和统计歧义）；每个 continue 根恰好归入一个内容项。
- `selected` 由脚本按 `tier` 派生，AI 不写：`must` / `watch` → 入选，`maybe` → 暂留，
- 无 `tier` → 落选。`maybe` 必须有 `summary` / `category`，不进「必看」和「全部」，
  单独进入「可能有价值」，也不是根筛 `discard`。落选必须有 `category`，`reason` 可选自由文本。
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
  `translations` 只覆盖入选/暂留（有 `tier`）内容项里非简体、非纯转推的帖子；落选项页面只显示作者和原帖链接，不带译文。

渲染器兼容老版 digest（item 只有 `tweet_id` 的单帖结构），旧 `src/data/digest/*.json` 仍可重渲染。
字段怎么判断见 `src/config/judge.json` 的 `prompts.root_triage` / `prompts.select` / `prompts.interest`。

五个视图由内容项字段决定：

| 视图 | 条件 |
|---|---|
| 感兴趣 | `relevance:"high"`（不限档位） |
| 必看 | `tier:"must"`（每天 3–5 条） |
| 全部 | `tier:"watch"`（渲染层等价于脚本派的 `selected:true`） |
| 可能有价值 | `tier:"maybe"` |
| 已排除 | 无 `tier` |

**可见性规则**：只要主题组值得展示，组内内容都不因筛选档位被隐藏。正向视图
（感兴趣 / 必看 / 全部 / 可能有价值）命中某组时整组进入，组内每个内容项保留自己的档位，
不为显示而升档；组内落选项用紧凑「已排除」+ 原因呈现。「已排除」视图保持原口径，
只展示落选成员，不把已入选内容混进来。

`category` 不固定枚举：优先命中 `src/schema/user-categories.json` 的用户方向（当前为 AI 工作流 /
AI 最新资讯 / 交易），都不命中时 AI 可自定义分类名；形状校验与组合约束由
`scripts/item_rules.py` 执行。`reason` 是可选自由文本，推荐写法见 `src/schema/item-labels.json`，
判别说明见 `src/config/judge.json` 的 `prompts.select`。

历史 digest 里的旧分类不参与新计划校验；历史 digest 不回改、不重新 assemble / render，
渲染时旧分类照常显示。

---

## 4. 判断规则

判断规则就是提示词，放在 `src/config/judge.json`，四块：

| key | 管什么 | 输出 |
|---|---|---|
| `prompts.triage` | 粗筛：哪些 `truncated` 帖子值得补全文 | run 目录 `triage.json`（`tmp/ids.txt` 由它导出） |
| `prompts.root_triage` | 根筛：每个来源包的根帖 continue/discard | run 目录 `root-decisions.json` |
| `prompts.select` | 内容计划：合并、分级、摘要、归类、排除原因 | run 目录 `content-plan.json` |
| `prompts.interest` | 哪些命中关注方向（关注方向也写在这块） | `relevance` |

翻译不在这四块里：其规则就是 `translate-targets.json` 的清单和「不伪造翻译」边界，由翻译子会话执行。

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
| `★ 命中兴趣` | AI 判断命中 `src/config/judge.json` 里的关注方向 |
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
| `translations.py extract` 说缺内容计划 | 内容计划子会话还没产出 `content-plan.json` |
| `translations.py merge` 报「不是入选内容项里需要翻译的帖子」 | 译文清单外多翻了：落选项、简体中文或纯转推不翻译，删掉对应条目 |
| `plan_skeleton.py` 说缺展开包 | 先跑 `prepare_digest.py --expand` |
| `pipeline.py status` 说缺进度板 | 先跑 `pipeline.py init`，或在旧 run 上直接按 §2.3 继续 |
| `validate_digest.py` 报 FAIL | 按打印的条目修 root-decisions / content-plan，改完重跑 assemble，退出码 0 再渲染 |
| 卡片是外文 | 缺 `translations`：入选/暂留的非简体中文来源帖必须给译文 |
| 头像不显示 | pbs.twimg.com 可能被墙，不影响文字 |

TikHub 按次计费：每天时间线 2–3 次，补全文每条 1 次。`--expand-ids` 只补挑出来的，
已补过的不重复拉。不要重复拉同一页。
