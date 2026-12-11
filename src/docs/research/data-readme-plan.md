# data/README.md 重构方案

> 调研仓库：`/Users/chenkefan/project/x-digest`
> 范围：`data/`、`tmp/runs/` 及写入这些文件的脚本；只做方案，未改代码、`data/README.md` 或已跟踪文件。
> 结论：保留单文件 `data/README.md`，按「数据流水线阶段」组织，阶段内再按文件类型分组；不拆 `docs/` 或 `schema/`。

## 1. 现状盘点

### 1.1 现有 README 覆盖矩阵

`data/README.md` 共 161 行，只详细写了 3 个文件。

| 文件 | 现有覆盖 | 缺口 |
|---|---|---|
| `data/structured/<date>.json` | 完整 JSONC、字段注释、`type` 四值说明 | 缺 value 枚举表；`stats`/`window` 未单列；未标「不要手改」 |
| `data/digest/<date>.json` | v2 主结构 + 部分约束 | `terms`/`translations` 无字段表；旧结构只有一段文字；历史字段未标 |
| `data/state.json` | 一行 JSONC | 未说明旧 `reported`/`feedback` 会被丢弃 |
| `data/raw/<date>/*` | 只有一句「TikHub 原样响应」 | 完全没有 `page`/`detail`/`members`/`followings` 差异、三种包装、实际读取字段 |
| `tmp/runs/<date>/<run_id>/prepare.json` | 无 | 完全缺失 |
| `tmp/runs/<date>/<run_id>/root-decisions.json` | 无 | 完全缺失 |
| `tmp/runs/<date>/<run_id>/expanded.json` | 无 | 完全缺失 |
| `tmp/runs/<date>/<run_id>/content-plan.json` | 无 | 完全缺失 |
| `tmp/runs/<date>/current` | 无 | 纯文本指针，不是 JSON |
| `data/roster/` | 无 | 目录当前不存在；`.gitignore` 有预留 |

补充事实：

- `data/` 实际只有 `raw/`、`structured/`、`digest/`、`state.json`，没有 `roster/`。
- `data/raw/`、`structured/`、`digest/`、`state.json`、`roster/` 都被 `.gitignore` 忽略；`data/README.md` 是 data 目录里唯一被 git 跟踪的文件。
- `tmp/*` 也被忽略，`tmp/runs/` 只在本机保留，README 要标「本机临时产物，不进 git」。
- 当前 12 个 raw 日目录、324 个非 `fetch-` 响应；`load_payload` 实测全部是裸响应，另外两种包装只在历史/测试出现。

### 1.2 按「谁写、谁读、生命周期」分类

| 类别 | 文件 | 谁写 | 谁读 | 生命周期 | 能否手改 |
|---|---|---|---|---|---|
| 第三方原始响应 | `raw/<date>/page-*.json`、`detail-*.json`、`members-*.json`、`followings-*.json` | `fetch.py`（TikHub 返回体原样落盘） | `build.py`、`common.raw_timeline_ids` | 每日，按日期累积 | 不要；要修就重抓 |
| 抓取清单（非第三方） | `raw/<date>/fetch-*.json` | `fetch.py` | 人 / 排障 | 每次 fetch 一份，永久保留 | 不建议 |
| 每日结构化数据 | `structured/<date>.json` | `build.py` | AI、`prepare_digest.py`、`render.py`、`validate_digest.py` | 每日，可由 raw 重建 | 不要；改 raw 后重跑 `build.py` |
| 最终数据 | `digest/<date>.json` | `assemble_digest.py` | `render.py`、`validate_digest.py` | 每日，可由 structured + run 目录重建 | 不要；改 content-plan 后重跑 assemble |
| 长期状态 | `state.json` | `fetch.py` / `common.write_state` | `fetch.py` | 长期，单文件滚动 | 不要 |
| AI 读的中间输入 | `prepare.json` | `prepare_digest.py` | AI 根筛 | 单次 run，临时 | 可读不可改 |
| AI 写的中间产物 | `root-decisions.json` | AI（`prompts.root_triage`） | `prepare_digest.py --expand`、`assemble_digest.py`、`validate_digest.py` | 单次 run，临时 | AI 可写；整文件覆盖 |
| 脚本产出的中间输入 | `expanded.json` | `prepare_digest.py --expand` | AI 内容计划 | 单次 run，临时 | 可读不可改 |
| AI 写的中间产物 | `content-plan.json` | AI（`prompts.select` / `prompts.interest`） | `assemble_digest.py`、`validate_digest.py` | 单次 run，临时 | AI 可写；只写决策字段 |
| 运行指针 | `tmp/runs/<date>/current` | `prepare_digest.py` | 各脚本 `--run` 默认值 | 长期滚动，纯文本 | 不要 |
| 预留目录 | `data/roster/` | 目前无 | 目前无 | 未启用 | 标「预留、当前未使用」 |

### 1.3 主流水线

```
fetch.py
  └─ data/raw/<date>/page-*.json        TikHub timeline 原样响应
     data/raw/<date>/detail-*.json      TikHub 单帖详情原样响应
     data/raw/<date>/fetch-*.json       抓取清单
        ↓ build.py
data/structured/<date>.json             清洗、关系抽取后的帖子
        ↓ prepare_digest.py
tmp/runs/<date>/<run_id>/prepare.json   根筛输入（只给根帖）
        ↓ AI 根筛
tmp/runs/<date>/<run_id>/root-decisions.json
        ↓ prepare_digest.py --expand
tmp/runs/<date>/<run_id>/expanded.json  continue 包的完整内容
        ↓ AI 内容计划
tmp/runs/<date>/<run_id>/content-plan.json
        ↓ assemble_digest.py
data/digest/<date>.json                 最终数据，渲染唯一入口
        ↓ render.py
out/<date>/<date>.html / .md
```

`state.json` 是旁路水位线：`fetch.py` 写、`fetch.py` 读，不参与 build/prepare/assemble 的字段校验。

### 1.4 raw 的真实结构与读取边界

raw 是第三方响应，本项目只读少量字段。README 不应为 TikHub 字段编造语义。

#### 包装形态（`common.load_payload`）

```jsonc
// 形态 A：裸响应（当前 324 个文件全部是这种）
{ "code": 200, "data": { "timeline": [] }, "params": {} }

// 形态 B：{ "result": "<JSON 字符串>" }
{ "result": "{\"data\":{\"timeline\":[]}}" }

// 形态 C：双层缓存包装
{ "data": { "code": 200, "data": { "timeline": [] } } }
```

读取顺序：先解 `result` 字符串；若 `raw.data` 是 dict 且同时含 `data` 与 `code`，下钻一层。README 说明「三种形态都兼容，新落盘只写 A」。

#### `page-*.json`（timeline）

项目实际读取：

| 路径 | 用途 | 备注 |
|---|---|---|
| `data.timeline` | build 的 Pass 1 输入 | 数组，每项是时间线条目 |
| `data.cursor` | fetch 翻页 | 仅 fetch 使用 |
| `data.timeline[].tweet_id` | 帖子主键 | 缺失时 build 回退 `id` |
| `data.timeline[].created_at` | 时间 | X 格式字符串，`parse_twitter_time` 解析 |
| `data.timeline[].text` | 时间线正文（可能折叠） | |
| `data.timeline[].lang` | 语言标记 | |
| `data.timeline[].author.name` | 显示名 | 缺失回退 handle |
| `data.timeline[].author.screen_name` | @账号 | 缺失回退 `item.screen_name` |
| `data.timeline[].author.avatar` | 头像 URL | |
| `data.timeline[].quoted` | 引用目标对象 | 存在即 `type=quote`；取 `tweet_id`/`id` |
| `data.timeline[].retweeted_tweet` | 转推目标对象 | 存在即 `type=retweet`；取 `tweet_id`/`id` |
| `data.timeline[].retweeted.id` | 只有 id 的转推目标 | 仅当没有 `retweeted_tweet` 时作为 `target_id` |

其余字段（`bookmarks` / `favorites` / `views` / `quotes` / `replies` / `retweets` / `media` / `source` 等）原样保留，本项目不读取。

#### `detail-*.json`（单帖详情）

项目实际读取：

| 路径 | 用途 | 备注 |
|---|---|---|
| `data.id` | 帖子主键 | detail 用 `id`，不是 `tweet_id` |
| `data.tweet_id` | 兜底主键 | build 在 `id` 缺失时读 |
| `data.text` | 完整正文 | 用于覆盖/补齐 `text_full` |
| `data.created_at` | 时间 | 仅当 detail 单独成记录时需要 |
| `data.lang` | 语言 | |
| `data.author.name` / `screen_name` / `avatar` | 作者信息 | build 只读 `avatar`；实际响应可能给 `image`，此时头像留空，脚本不推导 |
| `data.quoted` / `data.retweeted_tweet` / `data.retweeted` | 关系兜底 | 与 timeline 同规则 |

其余字段原样保留。`display_text`、`entities`、`media` 等本项目不读，不要写进「字段含义」。

#### `members-*.json` / `followings-*.json`

由 `fetch.py --what members|followings` 产生，不在主 digest 流水线里：

| 文件 | 项目读取 | 说明 |
|---|---|---|
| `members-*.json` | 当前无脚本读取 | 列表成员快照；有 `data.members` / `next_cursor` / `status` / `more_users`，但 build/prepare/assemble 不用 |
| `followings-*.json` | 当前无脚本读取 | 关注列表快照；落盘键为 `data.following`，翻页键 `next_cursor` |

README 放在「旁路抓取」小节，注明「只落盘、不进入 digest；字段以 TikHub 为准，本项目不解释」。

#### `fetch-*.json`

`fetch.py` 自己生成的清单，不是第三方响应。

| 字段 | 含义 |
|---|---|
| `fetched_at` | 抓取完成时间（UTC ISO） |
| `date` | 目标日期（北京时间日期字符串） |
| `what` | `timeline` / `members` / `followings` |
| `since` | 本次窗口起点（ISO）或 null |
| `pages[]` | 每页的 `page` / `file` / `params` / `count` / `oldest` / `newest` |
| `total_items` | 本次累计条目数 |
| `stop_reason` | 停止原因：`空页` / `已覆盖到窗口起点` / `没有下一页游标` / `游标重复，停止避免重复计费` / `达到页数上限` |
| `hit_page_limit` | 是否因页数上限提前停止 |
| `oldest` / `newest` | 本次所有条目的时间范围 |

## 2. 推荐结构

### 2.1 组织方式：按「数据流水线阶段」，阶段内按文件类型

理由：

1. 读者最先问「我现在该改哪个文件、改完谁会读」，这是阶段问题，不是扩展名问题。
2. raw / structured / digest 是三个稳定阶段，`tmp/runs` 是夹在中间的运行期阶段；按阶段排能自然回答「能不能手改」。
3. 每个阶段内部文件类型很少（raw 4 类、run 目录 4 类），二级按文件类型分组足够。
4. 纯按文件类型会把 `prepare.json` 和 `content-plan.json` 归成「JSON 文件」，丢掉「AI 读 / AI 写」的关键区别。

### 2.2 一级 / 二级标题草案

```markdown
# data/

## 0. 先读这一页
### 0.1 一分钟判断：这个文件能不能改
### 0.2 四类数据与颜色约定
### 0.3 全目录速查表

## 1. 数据流水线
### 1.1 一张图看懂阶段与产物
### 1.2 阶段边界与重跑命令

## 2. 第三方原始响应：data/raw/
### 2.1 落盘规则与三种包装形态
### 2.2 page-*.json（timeline）
### 2.3 detail-*.json（单帖详情）
### 2.4 members-*.json / followings-*.json（旁路）
### 2.5 fetch-*.json（抓取清单）

## 3. 每日结构化数据：data/structured/
### 3.1 structured/<date>.json

## 4. 运行期中间产物：tmp/runs/
### 4.1 目录布局与 current 指针
### 4.2 prepare.json（AI 根筛输入）
### 4.3 root-decisions.json（AI 根筛输出）
### 4.4 expanded.json（AI 内容计划输入）
### 4.5 content-plan.json（AI 内容计划）

## 5. 最终数据：data/digest/
### 5.1 digest/<date>.json（v2）
### 5.2 旧版 digest（历史兼容）

## 6. 长期状态
### 6.1 state.json
### 6.2 data/roster/（预留）

## 7. 字段速查
### 7.1 所有 value 枚举总表
### 7.2 推导字段与手写字段对照
### 7.3 常见错误与修复

## 8. 维护约定
### 8.1 新增 JSON 时怎么补文档
### 8.2 哪些内容不要写进本文件
```

不建议加「附录：完整示例」大段复制真实数据；每个文件一个小型 JSONC 示例即可。

## 3. 每类 JSON 的小节模板

统一 7 个小节，按需省略（raw 第三方响应可省 value 表）：

```markdown
### <路径模式>

**作用**：一句话说明它在流水线里干什么。
**谁写**：脚本名 / AI / 人工。
**谁读**：脚本名 / AI / 渲染器。
**生命周期**：临时（单次 run）/ 每日（可按日重建）/ 长期（滚动状态）。
**能否手改**：可以 / 不要 / 只能由脚本重算。

#### 字段
| 字段 | 中文名 | 类型 | 必填 | 合法值 | 含义 | 谁决定 |
|---|---|---|---|---|---|---|

#### value 枚举
| value | 中文名 | 含义 | 使用条件 |
|---|---|---|---|

#### 示例
```jsonc
{ ... }
```

#### 常见错误
- ...
```

### 3.1 各文件的具体内容建议

#### `raw/<date>/page-*.json`

- 作用：TikHub `fetch_list_timeline` 的原样响应，一页一个文件；是 `build.py` 的唯一 timeline 来源。
- 谁写：`fetch.py`；谁读：`build.py`、`common.raw_timeline_ids`。
- 生命周期：每日；保留原始响应以便重放/排障。
- 能否手改：不要；缺页/坏页应重抓。
- 字段表：只列 1.4 节「项目实际读取」的路径；末尾写「其余字段原样保留，本项目不读取也不解释」。
- value 表：不需要；`type` 不在 raw 里，是 build 推导的。
- 常见错误：
  - 把 `data.timeline` 写成顶层 `timeline`。
  - 手改 `tweet_id` 导致跨天去重和 digest 回查失效。
  - 把 detail 的 `id` 当 `tweet_id`。

#### `raw/<date>/detail-*.json`

- 作用：单帖详情原样响应，给 timeline 正文补全文。
- 谁写：`fetch.py --expand-ids`（或手工补抓）；谁读：`build.load_details`。
- 生命周期：每日，可重抓。
- 字段表：`data.id`、`data.tweet_id`（兜底）、`data.text`、`data.created_at`、`data.lang`、`data.author.*`、关系字段。
- 特别标注：detail 主键是 `data.id`；正文是 `data.text`；`display_text` / `entities` 不读；作者头像字段可能叫 `image`，而 `build.author_of` 只认 `avatar`，因此 detail 单独成记录时头像可能为空。
- 常见错误：把 `data.tweet_id` 当唯一主键；把 `text_full` 当 raw 字段（它是 build 产物）。

#### `raw/<date>/fetch-*.json`

- 作用：抓取清单，不是 API 响应；用于排障和判断窗口是否取完。
- 谁写：`fetch.py`；谁读：人，脚本不读。
- 生命周期：永久保留。
- 字段表：1.4 节最后一张表。
- value 表：`stop_reason` 五值 + `what` 三值。
- 常见错误：把它当数据源喂给 build；把 `hit_page_limit:true` 当抓取成功。

#### `structured/<date>.json`

- 保留现有内容，但补成结构化小节：
  - 顶层 `date` / `window` / `stats` / `posts` 字段表。
  - `posts[]` 字段表：`tweet_id`、`url`、`author{name,handle,avatar}`、`created_at`、`text`、`text_full`、`truncated`、`lang`、`script`、`type`、`target_id`、`in_timeline`。
  - value 表：`type` 四值、`script` 三值、`truncated` 判定口径、`in_timeline` 的 true/false；`lang` 是 X 原值，不枚举。
  - 常见错误：手改 `type`/`target_id` 后不重跑 prepare；把 `truncated:false` 当「一定完整」；把 `stats` 当逻辑输入。

#### `tmp/runs/<date>/<run_id>/prepare.json`

- 作用：根筛输入；每个来源包只给根帖正文 + `related_count`，故意不给关联帖 ID 清单。
- 谁写：`prepare_digest.py`；谁读：AI 根筛、`validate_digest.py`、`assemble_digest.py` 的一致性校验。
- 生命周期：单次 run，临时；`tmp/` 不进 git。
- 字段表：
  - 顶层：`schema_version`（整数 2）、`date`、`source`（固定 `structured`）、`stats`、`roots`、`warnings`（可选）。
  - `stats`：`posts`、`roots`、`packages`、`with_related`、`single`。
  - `roots[]`：`root_post_id`、`root`（与 structured post 同构 + `root_hint`）、`related_count`。
- value 表：`source` 固定值；`root_hint` 是自由文本，不枚举。
- 常见错误：往 `roots[]` 加 `related_posts`/`related_post_ids`（校验会 FAIL）；把 `related_count` 当关联帖数量以外的含义；改 `prepare.json` 后不重跑 assemble。

#### `tmp/runs/<date>/<run_id>/root-decisions.json`

- 作用：AI 根筛结果，决定哪些来源包进入展开。
- 谁写：AI；谁读：`prepare_digest.py --expand`、`assemble_digest.py`、`validate_digest.py`。
- 生命周期：单次 run，临时。
- 字段表：`schema_version`（字符串 `"2"`）、`date`、`decisions`（对象：`root_post_id → continue|discard`）。
- value 表：`continue` / `discard` 两值 + 使用条件。
- 常见错误：漏根（必须覆盖全部 `prepare.roots[].root_post_id`）、多根、值写成 `yes/no`、`schema_version` 写成数字 2。

#### `tmp/runs/<date>/<run_id>/expanded.json`

- 作用：内容计划输入；只含 continue 包的根帖 + 关联帖完整内容。
- 谁写：`prepare_digest.py --expand`；谁读：AI 内容计划、`validate_digest.py`、`assemble_digest.py`。
- 生命周期：单次 run，临时。
- 字段表：顶层同 `prepare`，但 `source` 为 `root-decisions`，`stats` 为 `continue/discard/packages/posts_included`，`packages[]` 含 `root_post_id` / `root` / `related_posts[]`。
- `related_posts[]` 字段：structured 的 brief 字段 + `depth`（整数，1 = 直接关联）+ `relation`（中文描述字符串）。
- 常见错误：把 discard 包混进来；手改 `depth`/`relation`（脚本推导）；把 `expanded.json` 当最终数据。

#### `tmp/runs/<date>/<run_id>/content-plan.json`

- 作用：AI 的唯一写作入口；只写决策字段，不写推导 ID。
- 谁写：AI；谁读：`assemble_digest.py`、`validate_digest.py`。
- 生命周期：单次 run，临时。
- 字段表（顶层）：`schema_version`（字符串 `"2"`）、`date`、`brief`、`items`、`groups`。
- `items[]` 字段表：

| 字段 | 中文名 | 类型 | 必填 | 合法值 | 含义 | 谁决定 |
|---|---|---|---|---|---|---|
| `plan_id` | 计划内 ID | string | 是 | 本文件内唯一 | AI 内部引用键，不进入 digest | AI |
| `source_roots` | 来源包根帖 | string[] | 是 | 必须是 continue 根、非空、不重复 | 该内容项合并哪些来源包 | AI |
| `selected` | 是否入选 | bool | 是 | `true` / `false` | 是否进日报 | AI |
| `tier` | 阅读档位 | string | 条件 | `must` / `watch` / `maybe` / 省略 | selected:true 用 must/watch；selected:false 暂留用 maybe；落选省略 | AI |
| `category` | 类别 | string | selected:true 必填 | 11 个新枚举；历史 `工作流与产品` 仅兼容 | 日报分类 | AI |
| `title` | 内容项标题 | string | 否 | 自由文本 | 单条内容的短标题 | AI |
| `summary` | 综合观点 | string | selected:true / maybe 必填 | 非空 | 内容项摘要 | AI |
| `why` | 为什么值得读 | string | selected:true 必填 | 非空 | 推荐理由 | AI |
| `reason` | 落选原因 | string | 落选必填 | 6 个固定枚举 | 为什么没选 | AI |
| `relevance` | 兴趣命中 | string | 否 | `high` 或省略 | 是否命中关注方向 | AI |
| `translations` | 译文 | object[] | 否 | `{tweet_id,text}`，tweet_id 必须在推导出的 post_ids 内 | 帖子中译 | AI |
| `terms` | 名词解释 | object[] | 否 | `{term,explain}` 两项且非空 | 术语解释 | AI |

- `groups[]` 字段表：`name`（必填，非空）、`summary`（必填，非空）、`terms`（可选，同结构）、`item_ids`（必填，≥2 个不同 `plan_id`，且每个 plan_id 最多属于一个 group）。
- value 表：`tier` 三值 + 是否入选的组合；`category` 11 值；`reason` 6 值；`relevance` 1 值。
- 常见错误：写 `root_post_ids` / `post_ids` / `content_id` / `group_id`（会被「未定义字段」拒绝）；`source_roots` 引用 discard 根；同一根归两个 item；group 只装 1 个 item；`translations.tweet_id` 不在该 item 的 post_ids。

#### `data/digest/<date>.json`（v2）

- 作用：最终数据；渲染器唯一入口。
- 谁写：`assemble_digest.py`（原子写）；谁读：`render.py`、`validate_digest.py`。
- 生命周期：每日；可由 structured + run 目录重建。
- 顶层字段表：`schema_version`（字符串 `"2"`）、`date`、`brief`、`groups`、`items`。
- `items[]` 字段表：`content_id`、`root_post_ids`、`post_ids`、`selected`、`tier`、`category`、`title`、`summary`、`why`、`reason`、`relevance`、`translations`、`terms`。
- 必须明确「推导字段」：`content_id`（`c-<最小根帖ID>`）、`root_post_ids`（= source_roots）、`post_ids`（根帖在前，关联帖在后）、`group_id`（`g-<序号>`）。README 要把这四个标成「脚本写，人/AI 不要写」。
- 常见错误：手改 digest 后 validate 报「与 assemble 重算结果不一致」；只改 digest 不改 content-plan，第二天无法复现。

#### `data/state.json`

- 作用：跨天水位线；下一次 fetch 从这里开始。
- 谁写：`fetch.py`，通过 `common.write_state`；谁读：`fetch.py`。
- 生命周期：长期，单文件滚动。
- 字段表：`last_window_end`（string | null，UTC ISO）。
- 历史兼容：旧 `reported` / `feedback` 字段读到就丢弃，不写回；README 标注「历史字段，不要新写」。
- 常见错误：手改水位线导致重复/漏抓；把它当去重清单（去重基准是前一天的 raw timeline）。

#### `data/roster/`（预留）

- 当前目录不存在；`.gitignore` 已预留。
- README 只写一句：「预留目录，当前流水线未使用；如启用，请在此补充文件级说明。」
- 不要为它编造 schema。

## 4. 字段表与 value 表规范

### 4.1 字段表列定义

统一 7 列，顺序固定：

| 列 | 写法 | 示例 |
|---|---|---|
| 字段 | 代码格式，嵌套用 `a.b` 或 `items[].field` | `posts[].type` |
| 中文名 | 简短名词，不用句子 | 帖子类型 |
| 类型 | `string` / `int` / `bool` / `object` / `string[]` / `object[]` / `string \| null` | `string` |
| 必填 | `是` / `否` / `条件`，条件写清 | `selected:true 时必填` |
| 合法值 | 枚举写全；自由文本写「自由文本」；有校验写「见 §7.1」 | `original / quote / retweet / unexpanded_target` |
| 含义 | 一句话，说明它影响什么 | 该帖子自身的关系类型 |
| 谁决定 | `脚本` / `AI` / `用户` / `第三方` | `脚本（build.py）` |

### 4.2 value 表列定义

统一 4 列：

| 列 | 说明 |
|---|---|
| value | 实际写入的字符串/布尔值 |
| 中文名 | 页面或文档里的中文叫法 |
| 含义 | 这个值代表什么 |
| 使用条件 | 什么时候会出现/允许出现 |

只对闭合枚举建表：`type`、`script`、`tier`、`category`、`reason`、`relevance`、`selected`、`continue/discard`、`stop_reason`、`what`、`source`。`lang`、`root_hint`、`summary` 等自由文本不建 value 表。

### 4.3 枚举清单（供 README 直接引用）

**`posts[].type`（build 推导）**

| value | 中文名 | 含义 | 使用条件 |
|---|---|---|---|
| `original` | 原创/独立帖 | 自身记录没有 quote/retweet 目标字段 | timeline 或 detail 自身记录 |
| `quote` | 引用帖 | 自身数据提供 `quoted` 关系 | 有引用目标对象 |
| `retweet` | 转推 | 自身数据提供 `retweeted_tweet` 或 `retweeted.id` | 有转推目标 |
| `unexpanded_target` | 未展开目标 | 只作为别人的目标出现，无法判断自身类型 | 没有自身记录 |

**`posts[].script`（build 推导）**

| value | 中文名 | 含义 | 使用条件 |
|---|---|---|---|
| `zh-hans` | 简体中文 | 文本是中文且简体特征占优 | `lang` 以 zh 开头，繁体提示字 < 3 |
| `zh-hant` | 繁体中文 | 文本是中文且繁体特征明显 | `lang` 以 zh 开头，繁体提示字 ≥ 3 |
| `other` | 其他语言 | 非中文，或 lang 不是 zh | 其余情况 |

**`tier`（content-plan / digest）**

| value | 中文名 | 含义 | 使用条件 |
|---|---|---|---|
| `must` | 必看 | 当日最值得读 | `selected:true` |
| `watch` | 观察 | 值得看但优先级低 | `selected:true` |
| `maybe` | 可能有价值 | 暂留，不进日报 | `selected:false` |
| 省略 | 落选 | 不展示 | `selected:false` 且写 `reason` |

**`category`（11 个新值 + 1 个历史值）**

| value | 中文名 | 含义 | 使用条件 |
|---|---|---|---|
| `模型与能力` | 模型与能力 | 模型发布、能力评测、能力边界 | 新计划可用 |
| `编码工具与技巧` | 编码工具与技巧 | IDE/CLI/agent 编码工具与实践 | 新计划可用 |
| `AI 工作流与自动化` | AI 工作流与自动化 | 多步流程、自动化、agent 编排 | 新计划可用 |
| `产品与行业动态` | 产品与行业动态 | 产品发布、公司动作、行业新闻 | 新计划可用 |
| `研究与方法` | 研究与方法 | 论文、方法论、实验 | 新计划可用 |
| `市场观察` | 市场观察 | 市场、交易、资本、产业链 | 新计划可用 |
| `人事与组织` | 人事与组织 | 人事变动、组织调整 | 新计划可用 |
| `安全` | 安全 | 安全漏洞、对齐、风险 | 新计划可用 |
| `基建与平台` | 基建与平台 | 算力、云、基础设施、平台 | 新计划可用 |
| `AI 官方速览` | AI 官方速览 | 官方账号/官方公告的短讯 | 新计划可用 |
| `其他` | 其他 | 无法归入以上类别 | 新计划可用 |
| `工作流与产品` | 工作流与产品 | 旧分类，仅为历史 run 兼容 | 不要新写；assemble 只提示不报错 |

**`reason`（落选原因，6 选 1）**

| value | 中文名 | 含义 | 使用条件 |
|---|---|---|---|
| `纯情绪或玩梗，没有可用信息` | 纯情绪/玩梗 | 只有情绪表达，没有信息 | `selected:false` 且无 tier |
| `同一事件的重复表达，已由代表帖覆盖` | 重复表达 | 同事件已有代表帖 | 同上 |
| `推广、引流或促销内容` | 推广/引流 | 广告、涨粉、促销 | 同上 |
| `个股交易细节，对非持仓者没有普适价值` | 个股交易细节 | 只对持仓者有意义的交易细节 | 同上 |
| `闲聊或生活日常` | 闲聊/日常 | 与主题无关的生活内容 | 同上 |
| `片段或纯链接，信息量不足以单独成条` | 片段/纯链接 | 信息量不足 | 同上 |

**`relevance`**

| value | 中文名 | 含义 | 使用条件 |
|---|---|---|---|
| `high` | 命中兴趣 | 命中 `judge.json` 的关注方向 | 可选；只有 `high` 合法 |

**`root-decisions.decisions` 的值**

| value | 中文名 | 含义 | 使用条件 |
|---|---|---|---|
| `continue` | 继续 | 该来源包进入展开与内容计划 | 必须覆盖全部根 |
| `discard` | 丢弃 | 该来源包不进入后续 | 必须覆盖全部根 |

## 5. content-plan 与 digest 的字段差异

### 5.1 对照表

| 概念 | content-plan 里 | digest 里 | 谁写 |
|---|---|---|---|
| 计划内引用键 | `plan_id` | 不存在 | AI |
| 来源包根帖 | `source_roots` | `root_post_ids` | AI 写 `source_roots`；脚本映射为 `root_post_ids` |
| 内容项 ID | 不存在 | `content_id` | 脚本：`c-<最小根帖ID>` |
| 全部帖子 | 不存在 | `post_ids` | 脚本：根帖在前 + 关联帖在后 |
| 主题组 ID | 不存在 | `group_id` | 脚本：`g-<序号>` |
| 组内引用 | `item_ids`（引用 `plan_id`） | `item_ids`（引用 `content_id`） | AI 写 plan_id；脚本映射 |
| 决策字段 | `selected/tier/category/title/summary/why/reason/relevance/translations/terms` | 同名保留 | AI |
| 顶层 | `schema_version` / `date` / `brief` / `items` / `groups` | 同 | AI 写内容；脚本加 `schema_version` |

### 5.2 README 如何避免误写推导字段

推荐三处硬约束：

1. 在 content-plan 字段表里只列 AI 可写字段，并在表头写：「本表没有的字段一律不要写；尤其不要写 `content_id`、`post_ids`、`root_post_ids`、`group_id`。」
2. 在 digest 字段表里给推导字段加「脚本」标记，并在「谁决定」列写 `脚本（assemble_digest.py）`；在「能否手改」写「不要，改 content-plan 后重跑」。
3. 在常见错误里给一个反例 JSONC：

```jsonc
// 错误：AI 把 digest 的推导字段抄进 content-plan
{
  "plan_id": "p1",
  "source_roots": ["R1"],
  "content_id": "c-R1",        // 不要写：assemble 会报「未定义字段」
  "post_ids": ["R1", "Q1"]     // 不要写：由 structured 推导
}
```

再给一个正确的最小示例：

```jsonc
// 正确：只写决策字段
{
  "schema_version": "2",
  "date": "2026-12-07",
  "brief": "……",
  "items": [{
    "plan_id": "p1",
    "source_roots": ["R1", "R2"],
    "selected": true,
    "tier": "must",
    "category": "编码工具与技巧",
    "title": "……",
    "summary": "……",
    "why": "……",
    "relevance": "high",
    "translations": [{ "tweet_id": "R1", "text": "……" }],
    "terms": [{ "term": "hook", "explain": "……" }]
  }],
  "groups": []
}
```

### 5.3 为什么不能让 AI 写 digest

README 用一句话解释：`content_id` / `post_ids` / `group_id` 是从 structured 确定性推导的；AI 手写会与 `assemble_digest.py` 的重算结果不一致，`validate_digest.py` 会直接 FAIL。这样读者能理解「不是规定，而是可验证的一致性」。

## 6. 旧格式兼容标注

### 6.1 digest 老版单帖结构

识别方式：没有 `schema_version`，或 `items[]` 只有 `tweet_id` 而没有 `content_id`/`post_ids`。

历史字段（README 集中放一张「历史兼容，不要新写」表）：

| 字段 | 出现在 | 现在怎么处理 | 新写？ |
|---|---|---|---|
| `items[].tweet_id` | 旧 digest | 渲染器仍可读；单帖卡 | 不要 |
| `items[].translation` | 旧 digest | 渲染器仍读单字符串译文 | 不要；新结构用 `translations[]` |
| `items[].event` / `topic` / `thread` | 旧 digest | 渲染器归组用；新结构不再写 | 不要 |
| `items[].terms` | 旧 digest | 渲染器仍读 | 新结构也可写，但旧 digest 不要求 |
| `groups[].kind` | 旧 digest | 渲染器用 `kind` 归组 | 不要；新结构用 `group_id` |
| `judged_at` | 旧 digest 顶层 | 渲染器不读 | 不要 |
| `tier: "none"` | 个别历史数据 | 渲染器不认，按未入选处理 | 不要；落选省略 tier |
| `category: "工作流与产品"` | 旧 digest / 旧 plan | 渲染器保留展示；assemble 只提示不报错 | 不要 |

建议写法：在 §5.2 用「历史兼容」小标题 + 一张表，明确「只为重渲染旧文件；新写一律用 v2」。不要把这些字段混进 v2 主字段表。

### 6.2 raw 的三种包装形态

在 §2.1 用一张 3 行表 + 一句「新落盘只写形态 A」。不要为 B/C 写完整字段表；它们只是读取层兼容。

### 6.3 state 的历史字段

`reported` / `feedback` 在 `common.read_state` 里被 `pop` 掉。README 写：「历史字段，读到即丢弃；不要新写。」

### 6.4 旧 category

单独在 value 表最后一行标「历史兼容，不要新写」，并在常见错误里写「新计划写 `工作流与产品` 会收到提示，且不应再出现」。

## 7. 是否拆分 docs/ 或 schema/

### 7.1 方案对比

| 方案 | 优点 | 缺点 | 维护成本 |
|---|---|---|---|
| A. 单文件 `data/README.md`（推荐） | 一处可读；与现有 README/SOP 的链接不变；AI 一次读完 | 文件会到 500–650 行 | 低 |
| B. `data/README.md` + `docs/data-*.md` | 单页短 | 两处跳转；SOP/README 要改链接；容易只更新一处 | 中 |
| C. `data/README.md` + `schema/*.json` | 可机器校验 | 要维护 JSON Schema 与脚本双份真相；当前脚本是手写校验，没有 schema 加载 | 高 |

### 7.2 推荐

选 A：只改 `data/README.md`，不拆 `docs/`，不建 `schema/`。

理由：

1. 当前 `README.md` 和 `SOP.md` 已经链接到 `data/README.md`；拆文件要改两处链接，收益低。
2. 脚本里的校验是命令式代码（`validate_plan` / `_check_item_fields`），没有 JSON Schema 加载器；新增 `schema/` 会制造第二份真相，违反「最小化可用」。
3. 目标读者是接手的 AI agent 和人；单文件一次读完，比在三个文件间跳转更可靠。
4. 如果未来要机器校验，再单独提案从 `validate_digest.py` 抽出 schema；不要在这次 README 重构里做。

### 7.3 篇幅控制

- 不复制 `judge.json` 的大段提示词；只在 §8.2 写「判断规则见根目录 `judge.json`，本文件只定义数据结构」。
- 每个文件示例控制在 10–25 行；raw 只给最小形态。
- 枚举表只在 §7.1 出现一次，各文件小节用「见 §7.1」引用，避免重复。

## 8. 预计改动量与验收标准

### 8.1 预计行数

| 部分 | 预计行数 |
|---|---|
| §0 先读这一页 + 全目录速查 | 45–55 |
| §1 流水线图 + 阶段边界 | 35–45 |
| §2 raw（4 类 + 包装形态） | 90–120 |
| §3 structured | 45–55 |
| §4 run 目录（4 文件 + current） | 110–140 |
| §5 digest v2 + 旧版 | 70–90 |
| §6 state + roster | 25–35 |
| §7 枚举总表 | 90–110 |
| §8 维护约定 + 常见错误 | 40–50 |
| 合计 | 约 550–700 行 |

当前 161 行，净增约 390–540 行。若想控制在 500 行内，可把 §7 枚举表压缩成「字段表内联枚举」，但会牺牲速查性；建议保留独立枚举总表。

### 8.2 验收标准

新接手的人/AI 只看 `data/README.md`，应能回答：

1. 这个 JSON 是干什么的：每个路径都有「作用 / 谁写 / 谁读 / 生命周期」四行。
2. 能不能改：每个路径都有「能否手改」；raw / structured / digest / state 明确「不要手改」，run 目录区分「AI 可写」与「脚本写」。
3. 该谁改：字段表「谁决定」列覆盖每个字段；推导字段标 `脚本`。
4. 合法值是什么：所有闭合枚举都能在 §7 找到 value 表；自由文本标明「自由文本」。
5. 写错了会怎样：每个文件至少 2 条「常见错误」，且能对应 `validate_digest.py` 的真实报错语义。
6. 旧数据怎么办：旧 digest / 旧 category / raw 包装 / state 历史字段都有「历史兼容，不要新写」标注。
7. 不越界：raw 第三方响应只解释本项目实际读取的字段，并注明「其余字段原样保留」；不复制 `judge.json` 提示词。

### 8.3 建议的落地顺序（本次不做）

1. 先写 §0 + §1 + 全目录表，建立骨架。
2. 再写 §2 raw + §3 structured（现有内容迁移）。
3. 再写 §4 run 目录（新增内容最多）。
4. 再写 §5 digest + §6 state（现有内容迁移 + 历史兼容）。
5. 最后写 §7 枚举总表 + §8 维护约定，做一次交叉引用检查。

## 9. 待确认问题

1. `data/roster/` 是否计划启用？当前无目录、无脚本、无 git 历史，只能标「预留」。
2. `members-*.json` / `followings-*.json` 是否还要保留在 `data/raw/`？它们不在主流水线，README 是否要把它们标成「旁路、可清理」？
3. 旧 digest 的 `judged_at`、`tier:"none"` 是否要作为正式兼容项写进 README，还是只在「历史兼容」一笔带过？
4. 是否接受 README 到 550–700 行？如果希望更短，可以砍掉 §7 独立枚举总表，改为字段表内联。
