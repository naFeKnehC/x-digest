# digest 评价字段 ↔ judge.json 提示词映射与缺口

> 调研日期：2026-12-07　范围：`judge.json`、`SOP.md` 3/4 节、`data/README.md` digest 段、
> `scripts/assemble_digest.py`、`scripts/validate_digest.py`、`data/digest/2026-12-06.json`、`2026-12-07.json`。
> 只读调研，未改代码或已跟踪文件。

## 1. 结论摘要

1. **硬约束基本闭合**：`selected/tier/category/reason/summary/why` 的枚举与必填关系，在提示词、assemble、
   validate 三处大体一致；2026-12-01 至 2026-12-07 七个 v2 digest 均未出现「selected 缺 why」
   「maybe 缺 summary」「落选缺 reason」。
2. **最大缺口是「内容字段被当标签校验」与「标签字段没人校验」同时存在**：`summary/why/terms/translations`
   是自由文本，脚本只验类型和归属，不验语义；而提示词反复要求的「术语必须解释」「译文必须有」
   脚本完全不验。`terms` 在 2026-12-07 的 42 个 item 里一个都没有，却仍通过校验。
3. **第二缺口是 group 的语义约束全是提示词要求、脚本零校验**：至少两个 item、每个 item 最多一个 group
   这两条脚本有；但「不同内容项」「不是大类别」「2–4 句」「说清分歧」脚本无法也不应硬编码。
4. **第三缺口是双向不一致**：`brief` 提示词写「约 3 条」、README 写「可选」，assemble 却强制非空；
   `category` 提示词没说旧值 `工作流与产品`，assemble 却静默接受；`tier` 的 `maybe` 在提示词里
   被描述成「档位」，但实际是 `selected:false` 的一个值。

## 2. 字段 → 提示词 → 合法值 → 脚本校验 → 缺口

### 2.1 逐字段矩阵

| 字段 | 控制提示词（judge.json 行号） | 合法值 / 中文含义 | 脚本校验（文件:行号） | 缺口 |
|---|---|---|---|---|
| `selected` | `select` L30：`item 字段：… selected …`；L31：`selected:true 的 tier …`；L32：`入选或暂留（maybe）…` | 布尔。`true`=入选日报；`false`=不入日报（再分 maybe / 落选） | `assemble_digest.py:218-221` 必须为 bool；`:224-242` 按值分支 | 提示词没有一句话直接定义 `selected:false` 的两种子态；只靠 L31 间接表达。**建议 judge.json 明确「selected:false + tier:maybe = 暂留；selected:false + 无 tier = 落选」**。 |
| `tier` | L31：`selected:true 的 tier 用 must（当天最值得看 3–5 条，错过会后悔）或 watch（值得看进全部）；maybe 表示暂留不进日报（selected:false，需 summary）；落选不写 tier、只给 reason。` | `must`=必看（3–5 条）；`watch`=值得看，进全部；`maybe`=暂留不进日报；缺省=落选 | `assemble_digest.py:33-34` 枚举；`:224-242`：selected 必须 must/watch；selected:false 只允许 maybe 或缺省 | **`must` 的 3–5 条没有校验**（只提示）；`maybe` 被当成 tier 值但语义是 selected:false，提示词与代码的「档位」概念不完全对齐。**建议 assemble 增加 must 数量 3–5 的软警告（历史 v2 均满足，可安全加）**。 |
| `category` | L40：`category 十一选一：模型与能力 / 编码工具与技巧 / AI 工作流与自动化 / 产品与行业动态 / 研究与方法 / 市场观察 / 人事与组织 / 安全 / 基建与平台 / AI 官方速览 / 其他。`；L41-53 判别规则 | 11 个新值，含义见 L42-53：模型发布/规格/评测→模型与能力；编码/agent 工具命令插件→编码工具与技巧；流程编排/提示词/权限围栏→AI 工作流与自动化；第三方产品与公司动态→产品与行业动态；论文/评测方法→研究与方法；估值营收股价融资监管→市场观察；人事团队文化→人事与组织；漏洞攻击链密码→安全；云运行时数据库芯片网络→基建与平台；厂商官方自家公告→AI 官方速览；其余→其他 | `assemble_digest.py:37-39` 新 11 值；`:42` `LEGACY_CATEGORIES=("工作流与产品",)`；`:231-232` **只对 selected:true 校验 category**；`:233-236` maybe 分支不校验 category | **三处不一致**：① 提示词只给 11 值，脚本还接受旧值「工作流与产品」，且只提示不报错（`:349-353`、`:493-495`）；② `maybe` 的 category 不校验，可为空/非法；③ README 示例 L114 仍用旧值「工作流与产品」。**建议 judge.json 加一句历史兼容说明；assemble 把 category 校验提到 selected 分支之外，maybe 也必填**。 |
| `relevance` | `interest` L59：`命中就标 relevance:"high" … 它们进「感兴趣」视图`；L60 关注方向；L62：`没有命中就省略 relevance，不要滥标` | 只允许 `high` 或省略。`high`=命中关注方向（投资交易 / AI 产品工作流 / 模型研究） | `assemble_digest.py:244-246` 只允许 `high`/None；`render.py:1211、1422` 只认 `== "high"` | 提示词与脚本一致。**唯一缺口：没有「已标 high 但内容明显不相关」的语义校验**（不应硬编码，可放人工抽检）。 |
| `reason` | L54：`reason 六选一（selected:false 且落选才写）：纯情绪或玩梗，没有可用信息 / 同一事件的重复表达，已由代表帖覆盖 / 推广、引流或促销内容 / 个股交易细节，对非持仓者没有普适价值 / 闲聊或生活日常 / 片段或纯链接，信息量不足以单独成条。`；L31：`落选不写 tier、只给 reason` | 6 个精确字符串（见左） | `assemble_digest.py:43-50` 枚举；`:237-240` 仅 `tier is None` 时校验必须在六值内；`:233-236` maybe 分支**不要求也不禁止 reason** | **提示词没写「maybe 不能带 reason」，脚本也没禁止**；`selected:true` 带 reason 也不报错（`:224-232` 不检查 reason）。**建议 assemble 补两条：selected:true 禁止 reason；maybe 禁止 reason（或明确允许并写进提示词）**。 |
| `summary` | L32：`summary：内容项需要归纳（多来源合并、或要说清观点）时写，一句话说清这一条是什么；入选或暂留（maybe）的内容项必须填写摘要。不要逐帖复述。` | 自由文本，中文一句话；selected:true 和 maybe 必填；落选可不填 | `assemble_digest.py:208-216` 必须是字符串；`:227-228` selected 缺 summary 报错；`:234-236` maybe 缺 summary 报错；落选不要求 | 内容字段，脚本只验「非空」不验「一句话/不逐帖复述」。**这是应有的边界，不建议把语义写成硬校验**；可加长度软警告。 |
| `why` | L33：`why：selected:true 才写，写价值或风险，可以写「需要警惕什么」，不要重复 summary。` | 自由文本，中文；selected:true 必填，其余不写 | `assemble_digest.py:208-216` 字符串；`:229-230` selected 缺 why 报错；非 selected 不检查 | **脚本不禁止 selected:false 带 why**；也不检查「不要重复 summary」。**建议 assemble 补「selected:false 不应有 why」**；重复判断放人工/软警告。 |
| `title` | L30：`title（可选，内容项标题/短标签）`；L37：`title 是单个内容项的短标签（叫什么），不要和高层主题组的 name 混淆` | 自由文本，可选；内容项短标签 | `assemble_digest.py:208-216` 仅类型校验；无必填/长度校验 | 内容字段，合理。**提示词与脚本一致**；2026-12-07 有 2 个落选项无 title，符合预期。 |
| `terms`（item） | L30：`terms（可选）`；L35：`专业名词（MCP、CEX、杠杆、PoW、矩阵乘法指数之类）要么在 terms 里解释，要么在 summary 里用一句白话带过；不要假设读者知道缩写、行话和圈内梗。` | `[{term, explain}]` 对象数组；`term`=术语，`explain`=中文解释 | `assemble_digest.py:274-286`：必须是数组；每项**仅含** `term`/`explain`；两者非空字符串 | **最大内容缺口**：提示词要求「专业名词要么 terms 要么 summary 白话」，脚本完全不验。2026-12-07 的 42 个 item `terms` 全为空，多个未归组 item 的 summary 含 `CME/NVDA/NX/CPU` 等缩写却仍通过。**建议先补提示词（明确「至少解释首次出现的缩写」），再加软警告统计「含全大写缩写但无 terms」；硬校验会误伤，不建议**。 |
| `translations`（item） | L34：`translations 是含 tweet_id 和 text 的对象数组，tweet_id 必须属于该 item 来源包里的帖子；需要展示的非简体中文来源给出译文，纯转推可沿用根帖翻译。英文、日文、繁体都算，繁体不算已经是中文；不要用原文冒充译文。` | `[{tweet_id, text}]`；`tweet_id` 必须是该 item 的 post；`text`=简体中文译文；非简体来源（英/日/繁）需要；纯转推可沿用根帖 | `assemble_digest.py:250-272`：数组；每项有 tweet_id/text；tweet_id 在推导 post_ids 内；text 非空；不重复 | **脚本完全不验「哪些帖子需要译文」**：不检查 `script != zh-hans`、不检查 `text` 是否等于原文、不检查繁体是否真翻译。2026-12-06 的 `c-2129032547690774922` 是 `zh-hant` 原帖，`translations[0].text` 与原文逐字相同，仍通过。**建议 assemble 增加：① `script != zh-hans` 且非纯 retweet 的 post 必须有译文（可用现有 `post_ids`/structured 推导）；② `text.strip() == 原文.strip()` 时报错；③ 纯转推允许沿用根帖译文，需在提示词写明匹配规则**。 |
| `brief` | L29：`content-plan.json 顶层：… brief（每行一条的导读字符串，约 3 条）`；L55：`brief：digest 顶层导读，每行一条（约 3 条），直接点出当天重要事件，不要强行制造竞争主线或预测性断言。` | 字符串，换行分隔，约 3 条；每条一句当天重要事件 | `assemble_digest.py:140-142` **必须是非空字符串**；`render.py:621-640` 新格式按行拆、历史单段按中文句号拆 | **提示词 vs 脚本 vs README 三方不一致**：提示词「约 3 条」非强制；README L98 说「brief 可选」；assemble 强制非空；`must`/`brief` 的条数都不校验。**建议：明确 brief 是否必填（推荐必填但允许 1–5 行），assemble 加行数软警告；README 改成「必填」**。 |
| `group`（聚合） | L36：`groups：主题层，把多个不同内容项按「共同趋势 / 问题 / 发展方向」组织起来 … group 用 name、summary、terms（可选）、item_ids（引用 item 的 plan_id）。… 单个内容项最多属于一个 group；没有真实联系的内容项可省略组或给空数组。` | `groups` 数组；每个 group：`name`、`summary`（2–4 句）、`terms`（可选）、`item_ids`（≥2 个不同 plan_id）；单个 item 至多一个 group | `assemble_digest.py:290-342`：groups 必须数组；name/summary 非空；terms 结构；item_ids 非空、无重复、**≥2 个不同**（`:331-333`）；引用存在（`:335-336`）；**每个 plan_id 只能属于一个 group**（`:337-341`） | 硬约束齐全。**语义不校验**：「不同内容项」只按 plan_id 去重，不验是否真的不同事件；「不是大类别」「2–4 句」「说清分歧」无法硬编码。**建议保持脚本只验结构，语义放提示词 + 抽检**。 |
| `post` 归属 | L28：`每个 continue 来源包恰好归属一个内容项；多个来源包可合并为同一内容项；同一来源包中即使关联帖有不同表达，也不拆为多个内容项` | 每个来源包根帖恰好一次；一个 item 可含多个根帖；一个来源包不可拆多个 item | `assemble_digest.py:167-187`：source_roots 非空、无重复、必须是 continue、不能是 discard；`:184-187` 同一根不能归两个 plan_id；`:193-196` 所有 continue 根必须被覆盖 | **「每个 post 至多属于一个 item」在 assemble 层只靠「来源包根唯一 + 包内 post 不跨包」保证，没有显式检查 post_ids 交集**。由于 `build_packages` 把每个 post 只分到一个包，实际成立；但这是隐式不变量，建议加注释或测试锁定。 |

### 2.2 合法值速查

| 字段 | 合法值 | 中文含义 |
|---|---|---|
| `selected` | `true` / `false` | 入选日报 / 不入日报 |
| `tier` | `must` / `watch` / `maybe` / 缺省 | 必看 3–5 条 / 值得看进全部 / 暂留不进日报 / 落选 |
| `category` | 模型与能力 / 编码工具与技巧 / AI 工作流与自动化 / 产品与行业动态 / 研究与方法 / 市场观察 / 人事与组织 / 安全 / 基建与平台 / AI 官方速览 / 其他 | 见 L42-53；旧值「工作流与产品」仅历史兼容 |
| `relevance` | `high` / 缺省 | 命中关注方向 / 未命中 |
| `reason` | 纯情绪或玩梗，没有可用信息 / 同一事件的重复表达，已由代表帖覆盖 / 推广、引流或促销内容 / 个股交易细节，对非持仓者没有普适价值 / 闲聊或生活日常 / 片段或纯链接，信息量不足以单独成条 | 六种落选原因 |

## 3. 缺口分类汇总

### A. 提示词说了、脚本没校验（语义层为主）

| # | 提示词原句 | 脚本现状 | 建议补哪边 |
|---|---|---|---|
| A1 | L35「专业名词要么在 terms 里解释，要么在 summary 里用一句白话带过」 | 完全不验；2026-12-07 全部 42 个 item 无 terms | **judge.json 先明确可执行标准**（首次出现的缩写必须解释）；assemble 加软警告，不要硬校验 |
| A2 | L34「需要展示的非简体中文来源给出译文 … 不要用原文冒充译文」 | 只验 tweet_id 属于 post_ids、text 非空；不验 script、不验是否原文 | **assemble_digest.py 加硬校验**：非 `zh-hans` 且非纯 retweet 必须有译文；`text == 原文` 报错。validate 复用 assemble 即可 |
| A3 | L31「must（当天最值得看 3–5 条）」 | 不验数量 | **assemble 软警告**：must <3 或 >5 提示；不要阻断历史 |
| A4 | L33「why… 不要重复 summary」 | 不验重复 | 人工/抽检；可加字符串相似度软警告 |
| A5 | L36「2–4 句」「说清各自进展与分歧」「不是大类别」 | 只验非空 | 保持提示词，不硬编码 |

### B. 脚本校验了、提示词没说清

| # | 脚本行为 | 提示词现状 | 建议补哪边 |
|---|---|---|---|
| B1 | `brief` 必须非空（assemble L140-142） | L29/L55 说「约 3 条」，README L150 说「brief 可选」 | **统一为必填**；judge.json 写「brief 必填，1–5 行，推荐 3 行」；README 改「必填」 |
| B2 | `category` 接受旧值「工作流与产品」并只提示（L42、L231、L349-353） | L40 只列 11 个新值，未提旧值 | **judge.json 加历史兼容说明**；SOP 已有 L188-190，可引用 |
| B3 | `selected:false + tier:maybe` 不要求 category（assemble L234-236） | L30 把 category 列为 item 字段，未说 maybe 可省 | **assemble 补 maybe 的 category 必填**；judge.json 明确「maybe 也要分类」 |
| B4 | `selected:false + 无 tier` 不校验 summary/why/category；落选项可只留 reason | L30-33 未明确落选项只允许 reason | **judge.json 明确落选项字段白名单**：`plan_id/source_roots/selected/reason` 四个，其余不写 |
| B5 | `group.item_ids` 至少 2 个不同 plan_id（L331-333） | L36 说「多个不同内容项」，未说「≥2」 | judge.json 补「至少两个」；SOP L147、README L144 已写，提示词应对齐 |

### C. 两边枚举/口径不一致

| # | 位置 | 不一致 | 建议 |
|---|---|---|---|
| C1 | `tier` | 提示词把 maybe 叫「档位」，代码里 maybe 是 `selected:false` 的子态；README L111「暂留可用 maybe」 | 统一措辞：「selected:true 的 tier 是 must/watch；selected:false 的 tier 只允许 maybe 或缺省」 |
| C2 | `category` | 提示词 11 值；assemble 11+1 旧值；README 示例仍用旧值「工作流与产品」 | README L114 改成新值；judge.json 注明旧值仅兼容 |
| C3 | `brief` | 提示词「约 3 条」；README「可选」；assemble「必填」 | 见 B1 |
| C4 | `reason` | 提示词「selected:false 且落选才写」；assemble 允许 maybe 带 reason、selected:true 带 reason 也不报错 | 见 D1/D2 |

### D. 历史兼容值/结构未在提示词说明

| # | 历史值/结构 | 脚本如何处理 | 缺口 |
|---|---|---|---|
| D1 | 旧 category `工作流与产品` | `assemble_digest.py:42` 接受；`:349-353` 只提示；`render.py:27` 排序兼容 | judge.json 未提；新计划不应再用，但提示词没警告 |
| D2 | 旧单帖 item（只有 `tweet_id`，无 `content_id`） | `common.py:228-239` 用 `schema_version=="2"` 或 `content_id` 判定；`validate_digest.py:170-172` 走 `check_legacy_digest`；`render.py:1350-1356` 老视图 | **validate 的 legacy 只校验 tweet_id 存在/不重复**，不校验 selected/tier/category/reason；老 digest 字段问题不会被发现。提示词也不覆盖老结构。建议在报告/文档标注「legacy 仅保证可渲染，不保证评价契约」 |
| D3 | 旧 `translation` 单字符串（老结构） | `render.py:646` 读 `translation`；v2 用 `translations` 数组 | v2 校验不认 `translation`，老结构校验也不验译文；提示词只讲 `translations`。可接受，但 README L149 应明确「v2 不再接受 translation」 |
| D4 | 旧 group `kind`/`name` + item `topic` | `render.py:747-759` 兼容 `kind`；`:1129` title 回退 `topic` | v2 的 `content-plan` 不允许 `topic`（assemble L56 白名单会报未定义字段）；提示词未说明这是历史字段 |

## 4. 真实数据核对

### 4.1 2026-12-06

- 25 个 item，19 入选（must 4 / watch 15），maybe 6，落选 0；6 个 group，每组 2–4 个 item。
- item 字段：`content_id/root_post_ids/post_ids/selected/tier/category/title/summary` 全部 25 个都有；
  `why` 19 个（正好等于入选数）；`relevance` 9 个；`translations` 25 个；`terms` 20 个；`reason` 0 个。
- **无 selected 缺 why、无 maybe 缺 summary、无落选缺 reason**。
- **真实问题 1**：`c-2129032547690774922` 的来源帖 `script=zh-hant`，`translations[0].text` 与原文逐字相同
  （`data/digest/2026-12-06.json:149` 起），违反 judge.json L34「不要用原文冒充译文」；assemble 不报。
- **真实问题 2**：7 条非简体帖子没有译文，全部是 `type=retweet`（纯转推），按 L34「纯转推可沿用根帖翻译」
  可解释；但脚本没有「纯转推可豁免」的显式规则，当前是「完全不验」而非「按规则豁免」。
- **真实问题 3**：6 个未归组 item 中 5 个有 `terms`，只有 `c-2129302748898484386`（samwise，maybe）
  没有 `terms`；`c-2128883383258239007` 属于 g-3，不是未归组。这说明当时 item terms 的使用还不稳定，
  但没有出现「未归组且含术语且无 terms」的普遍缺失。

### 4.2 2026-12-07

- 42 个 item，31 入选（must 5 / watch 26），maybe 9，落选 2；4 个 group，每组 2–6 个 item。
- item 字段：`content_id/root_post_ids/post_ids/selected` 全部 42 个；`tier/category/title/summary` 40 个
  （2 个落选没有）；`why` 31 个（等于入选数）；`relevance` 7 个；`translations` 37 个；**`terms` 0 个**；
  `reason` 2 个（两个落选项）。
- **无 selected 缺 why、无 maybe 缺 summary、无落选缺 reason**。
- **与 README 不一致**：README digest 示例（`data/README.md:102-130`）没有 item `terms` 字段，
  但 SOP L126 和 judge.json L30/L35 都有；2026-12-07 全部 42 个 item 无 terms，说明该字段在真实运行中
  已事实停用，但提示词仍要求「专业名词要么 terms 要么 summary 白话」。
- **真实问题 4**：`c-2129391417890058665` 是 `zh-hant` 原帖，落选、无译文、reason「片段或纯链接」；
  落选项不展示正文，可接受，但若未来落选项要显示译文，脚本没有约束。
- **真实问题 5**：`c-2129717358893879445`（must）summary 含 `CME`、`c-2129622815192105429` 含 `NVDA`、
  `c-2129406809777783207` 含 `NX`、`c-2129325009298473395` 含 `CPU`，均无 item `terms` 且未归组；
  违反 L35 的「缩写要么解释」只有靠 summary 是否白话兜底，脚本不验。

### 4.3 历史 digest 与校验器兼容

- **旧单帖结构**：2026-11-24 至 2026-11-30 的 digest 没有 `schema_version`，item 只有
  `tweet_id/selected/reason`（部分有 `translation`），`validate_digest.py:170-172` 走
  `check_legacy_digest`（`:188-203`），只验 `tweet_id` 在 structured 且不重复；`render.py:1350-1356`
  用老视图渲染。**旧结构不校验评价字段**，这是设计上的兼容，不是 bug，但意味着历史 digest 不能作为
  「评价契约」的样本。
- **v2 旧分类**：2026-12-01 至 2026-12-03 仍大量使用 `工作流与产品`；`assemble_digest.py:42/231`
  接受并只提示，`render.py:27` 排序兼容。2026-12-04 起切换新 11 类；2026-12-04 和 2026-12-05
  各有 3 个落选项 `category` 为空（落选项本就不要求 category），未再出现旧分类值。
- **v2 校验兼容**：`validate_digest.py:259-265` 对 v2 强制 prepare/decisions/expanded/plan 四个输入；
  2026-12-02 的 `prepare.json` 与当前 `build_packages` 重算不一致（244 个 root 全量 diff），
  首个差异是旧 `prepare.json` 的 `root` 多了一个现在已不存在的 `already_reported` 字段
  （`scripts/prepare_digest.py` 当前已无此字段），导致 `[FAIL] 来源包/展开包`，但 digest 本身 `[PASS]`。
  **这是中间产物 schema 版本漂移，不是评价字段缺口**；若要重算历史 run，需要保留当时的 prepare 生成逻辑或
  放宽 prepare 的逐字段相等校验。
- **must 数量**：2026-12-01 至 2026-12-07 分别为 4/5/5/5/4/4/5，均满足 3–5；脚本不校验，纯靠提示词。
- **brief 行数**：2026-12-01 为 1 行（191 字）、2026-12-05 为 1 行（240 字），其余 3 行；
  提示词「约 3 条」未被脚本约束，历史存在 1 行单段导读，`render.py:621-640` 会按中文句号拆成多条。

## 5. 建议的固化顺序

1. **先改 judge.json**（不改代码，风险最低）：
   - 明确 `selected:false` 的两种子态（maybe / 落选）及各自允许字段；
   - 明确 `brief` 必填、1–5 行；
   - 明确 `category` 旧值「工作流与产品」仅历史兼容、新计划禁用；
   - 把 `terms` 从「可选」改成「出现读者可能不懂的缩写时必须解释，可放 item terms 或 summary 白话」；
   - 把 `translations` 的「纯转推可沿用根帖翻译」写成可执行规则（同 item 内根帖已有译文即可）。
2. **再改 assemble_digest.py**（硬约束，影响新 run）：
   - `translations`：非 `zh-hans` 且非纯 retweet 必须有译文；`text == 原文` 报错；
   - `selected:false` 禁止 `why`；`selected:true`/`maybe` 禁止 `reason`（或按第 1 步口径）；
   - `maybe` 补 `category` 必填；
   - `must` 数量 3–5、`brief` 行数 1–5 做软警告（打印但不阻断）。
3. **最后补 tests**：
   - `test_digest_flow.py` 增加「译文等于原文」「非简体缺译文」「selected+reason」「maybe 缺 category」用例；
   - `test_category.py` 增加旧值只提示、不阻断的回归；
   - 增加 legacy digest 只验 tweet_id 的显式测试，防止未来误把 v2 契约套到老结构。
4. **validate_digest.py 不需要重复实现字段校验**：它已通过 `check_content_digest` 调用
   `assemble_digest.assemble` 做逐字段重算；改 assemble 即可同步生效。唯一可加的是
   `check_legacy_digest` 的注释/文档，说明「legacy 不校验评价契约」。

## 6. 待确认问题

1. `brief` 到底是否必填？当前 assemble 强制非空，但 README 写「可选」、提示词写「约 3 条」。建议统一为必填。
2. `maybe` 是否必须写 `category`？当前不要求，2026-12-07 的 9 个 maybe 都有 category，历史数据未暴露问题。
3. `maybe` 是否允许 `reason`？当前允许但不要求，提示词说「落选才写」，语义上 maybe 不是落选。
4. `terms` 是否还要继续用？2026-12-07 全部 42 个 item 为零，可能已被 group terms / summary 白话替代；
   若确认停用，应从 judge.json/SOP/README 删除或标为 deprecated，而不是保留「可选但要求解释」的矛盾状态。
5. 纯转推的译文豁免：是「同 item 根帖有译文即可」，还是「任何 retweet 都可无译文」？当前数据两类都有。
6. 历史 v2 run 的 prepare 漂移（2026-12-02）是否需要修？这会影响 `validate_digest.py --date 2026-12-02`
   的可重跑性，但与评价字段契约无关。
