# src/data/

全部是本地 JSON，没有数据库。三层数据：raw 原样响应 → structured 归一后的帖子 →
digest 判断结果。读写统一走 `scripts/common.py`；判断口味见 `src/config/judge.json`。

## 目录总览

| 路径 | 一句话作用 |
|---|---|
| `raw/<date>/*.json` | 抓取原样响应：`page-*` 时间线、`detail-*` 详情、`fetch-*` 清单；`members-*` / `followings-*` 旁路抓取不进 digest |
| `structured/<date>.json` | 清洗归一后的帖子，给 AI 判断 |
| `src/work/runs/<date>/<run_id>/` | 中间产物：`prepare.json` → `triage.json` → `root-decisions.json` → `expanded.json` → `content-plan.json` → `translations.json`，以及进度板 `pipeline.json` |
| `digest/<date>.json` | 脚本组装的最终结果，渲染只认它 |
| `state.json` | 抓取水位线 |

`src/work/runs/` 是 daily 流程的中间层，一并写在这里；全部路径由 `scripts/common.py` 生成。

## raw：抓取原样响应

### `page-*.json`：时间线

`fetch.py` 每抓一页时间线存一个文件。`build.py` 只读 `data.timeline[]`，每条至少用到：

```jsonc
{
  "data": {
    "timeline": [{
      "tweet_id": "2129529457778028678",       // 帖子 id；也兼容 id 字段
      "created_at": "Sun Dec 06 10:52:42 +0000 2026", // X 原生时间格式，build 转 ISO
      "text": "正文…",                          // 时间线返回的正文，可能被折叠
      "lang": "en",                            // X 标的语言，用于判断 script
      "author": {
        "name": "Paul Graham",                 // 显示名
        "screen_name": "paulg",                // @账号；缺失时回退外层 screen_name
        "avatar": "https://…"                  // 头像 URL，可缺
      },
      // quote 与 retweet 目标字段互斥，出现哪个就按哪个判 type：
      "quoted": { "tweet_id": "…" },           // 引用目标对象
      "retweeted_tweet": { "tweet_id": "…" },  // 转推目标对象，优先于 quoted
      "retweeted": { "id": "…" }               // 只有目标 id、无完整对象时的冗余字段
    }]
  }
}
```

缺目标对象时保留已知 id，不伪造目标。

### `detail-*.json`：单帖详情

补全文时按帖子 id 一帖一个文件。`build.py` 只读 `data` 下的：

```jsonc
{
  "data": {
    "id": "2129365250638004630",   // 帖子 id；也兼容 tweet_id
    "text": "完整正文…",            // 优先作为 text_full；仍可能被折叠
    "created_at": "Sun Dec 06 00:00:12 +0000 2026", "lang": "en",
    "author": { "name": "…", "screen_name": "…", "avatar": "…" },
    "quoted": { "tweet_id": "…" },           // 引用目标（与 retweet 字段互斥）
    "retweeted_tweet": { "tweet_id": "…" },  // 转推目标
    "retweeted": { "id": "…" }               // 无完整对象时的兜底目标 id
  }
}
```

### `fetch-*.json`：抓取清单

`fetch.py` 自己写，`build.py` 不读。用于排查抓了几页、窗口覆盖到哪：

```jsonc
{
  "fetched_at": "2026-12-07T00:00:59+00:00", // 本次抓取完成时间，UTC
  "date": "2026-12-07",                       // 归属的日报日期，北京时间自然日
  "what": "timeline",                         // timeline / members / followings
  "since": "2026-12-06T00:00:12+00:00",       // 时间线窗口起点，UTC；members/followings 或未指定时为 null
  "pages": [{
    "page": 1,                                // 第几页，从 1 开始
    "file": "page-000050-01.json",            // 本页原始响应文件名；members/followings 前缀不同
    "params": { "list_id": "…" },             // 请求参数；优先用响应回显的 params，否则用本地请求参数
    "count": 94,                              // 本页解析出的条目数
    "oldest": "…", "newest": "…"              // 本页条目 created_at 的最小 / 最大值，UTC；空页为 null
  }],
  "total_items": 191,                         // 所有页条目数之和（未去重）
  "stop_reason": "已覆盖到窗口起点",            // 停止原因，取值见下
  "hit_page_limit": false,                    // 是否因达到 --max-pages 而停止
  "oldest": "…", "newest": "…"                // 全部页条目 created_at 的最小 / 最大值，UTC
}
```

`stop_reason` 五值：`达到页数上限`（看 `hit_page_limit` 判断是否真没取完）、`空页`、
`已覆盖到窗口起点`、`没有下一页游标`、`游标重复，停止避免重复计费`。`since` 未显式传
`--since` 时取 `state.json` 水位线；`members` / `followings` 为 `null`。`oldest` / `newest`
是本页或全清单的 `created_at` 最小 / 最大值，空页 / 空清单为 `null`。

文件名里的 `000026` 是 UTC 抓取时刻 `HHMMSS`（00:00:26），不是页序号；同一秒对同一
`date`、同一 `what` 重复抓取会覆盖同名文件，真正的页序号在 `pages[].page`。

## structured：给 AI 判断的帖子

`build.py` 把 raw 归一成平级帖子，关系用 `type` / `target_id` 表达：

```jsonc
{
  "date": "2026-12-07",                        // 北京时间日报日期
  "window": { "start": "…", "end": "…" },      // timeline 帖子覆盖范围（UTC）
  "stats": {                                   // 只做统计，不参与判断逻辑
    "raw_pages": 2,                            // 读了几页 raw
    "raw_entries": 191,                        // 原始条数
    "deduped_prev": 0,                         // 与前一天原始 timeline 重复而跳过的条数
    "prev_day": null, "unique": 191,           // 跨天去重基准日期 / 去重后条数
    "longtext": 25,                            // 拉过 detail 的帖子数
    "truncated": 12,                           // 仍确定被折叠的帖子数
    "original": 69, "quote": 55, "retweet": 78, "unexpanded_target": 109 // 按 type 计数
  },
  "posts": [{
    "tweet_id": "…",                           // 帖子 id，全局唯一
    "url": "https://x.com/paulg/status/…",     // 原帖链接
    "author": { "name": "…", "handle": "…", "avatar": "…" },
    "created_at": "2026-12-06T10:52:42+00:00", // 发帖时间（UTC ISO）
    "text": "时间线返回的正文",                  // 可能被折叠
    "text_full": "补全后的正文",                // 没补过时等于 text
    "truncated": true,                         // 确定被折叠（以 … 或 ... 结尾，脚本判定）
    "lang": "en",                              // X 标的语言
    "script": "other",                         // zh-hans / zh-hant / other，判断要不要译文
    "type": "quote",                           // original / quote / retweet / unexpanded_target
    "target_id": "…",                          // 直接 quote/retweet 目标 id；无目标为 null
    "in_timeline": true                        // false = 只作为别人的目标被发现
  }]
}
```

`type` 四值：`original`（自身完整且无目标）、`quote`（有 `quoted`）、`retweet`
（有 `retweeted_tweet`）、`unexpanded_target`（只作为别人的目标出现，自身关系未知）。

`target_id` 只表示直接目标，不从 `RT @` 推造；`truncated:false` 不代表完整，补全文由 AI 判断。

## run 中间产物

路径：`src/work/runs/<date>/<run_id>/`，`current` 文件记录当天最新的 `run_id`。

### `prepare.json`：根筛输入

`prepare_digest.py` 写。每包只给根帖正文 + 关联数量，不给关联帖 ID：

```jsonc
{
  "schema_version": 2,
  "date": "2026-12-07",
  "source": "structured",
  "stats": { "posts": 311, "roots": 178, "with_related": 120 },
  "roots": [{
    "root_post_id": "…",                   // 来源包根帖 id
    "root": {                              // 根帖正文，字段同 structured.posts
      "tweet_id": "…", "text_full": "…", "type": "original",
      "root_hint": ""                      // 关系异常时的提示
    },
    "related_count": 3                     // 该包关联帖数量
  }]
}
```

### `root-decisions.json`：根筛结果

AI 读 `prepare.json` 后写。每个根都必须出现，值只能是 `continue` / `discard`：

```jsonc
{ "schema_version": "2", "date": "2026-12-07",
  "decisions": { "…": "continue", "…": "discard" } }
```

`discard` 不是 `selected:false`：它整包不进入 content-plan / digest，不会出现在「可能有价值」
或「已排除」。`selected:false` 只用于已进入内容计划的 item。

### `expanded.json`：展开后的 continue 包

`prepare_digest.py --expand` 写，AI 只读不写。含且仅含 `continue` 包，`related_posts`
带完整正文和 `depth` / `relation`：

```jsonc
{
  "schema_version": 2,
  "date": "2026-12-07",
  "source": "root-decisions",
  "stats": { "continue": 45, "discard": 133, "posts_included": 88 },
  "packages": [{
    "root_post_id": "2129717358893879445",
    "root": { "tweet_id": "…", "text_full": "…" },
    "related_posts": [{
      "tweet_id": "…", "text_full": "…", "type": "retweet", "target_id": "…",
      "depth": 1,                          // 相对根帖的层数
      "relation": "直接转推（retweet）根帖"  // 怎么进入这个包
    }]
  }]
}
```

### `content-plan.json`：AI 写的内容计划

AI 写 `plan_id` / `source_roots` 与全部决策字段；`content_id` / `root_post_ids` /
`post_ids` / `group_id` 由 `assemble_digest.py` 推导，**禁止 AI 写**。枚举与组合约束见
`src/schema/item-labels.json`，用户分类方向见 `src/schema/user-categories.json`，判断规则见 `src/config/judge.json`。
内容计划阶段不写译文：`translations.py extract` 从有 `tier` 的 item 里挑出需要翻译的帖子，
翻译子会话产出 `translations.json`，再由 `translations.py merge` 写回 `translations` 字段。

```jsonc
{
  "schema_version": "2",                   // 字符串 "2"
  "date": "2026-12-07",
  "brief": "第一条重要事件\n第二条重要事件\n第三条重要事件", // 必填，1–5 行，推荐 3 行
  "items": [{
    "plan_id": "p1",                       // 本计划内唯一
    "source_roots": ["2129717358893879445"], // 合并进来的来源包根帖
    "tier": "must",                        // must / watch / maybe；落选不写
    "category": "交易",                     // 用户方向优先；不命中可自定义；有 tier 时必填
    "title": "23 小时交易制留下的对冲盲区",   // 可选，内容项短标签
    "summary": "一句话说清这一条是什么",      // 入选及 maybe 必填
    "why": "为什么值得读",                  // 入选（must/watch）必填
    "relevance": "high",                   // 只在命中关注方向时写 high；否则省略
    "translations": [{
      "tweet_id": "2129717358893879445",   // 必须属于该 item 的 post_ids
      "text": "中文译文"                    // 不能等于原文；纯转推可沿用根帖译文
    }],                                    // 落选项（无 tier）不写译文
    "terms": [{ "term": "MCP", "explain": "…" }] // 可选，解释专业名词
  }, {
    "plan_id": "p2",
    "source_roots": ["2128820499367289015"],
    "tier": null,                          // 省略即落选
    "category": "其他",                     // 落选也必须分类
    "reason": "闲聊或生活日常"              // 落选可选自由文本
  }],
  "groups": [{                             // 可选，主题层
    "name": "主题/事件名",
    "summary": "2–4 句：为什么这些内容应连读",
    "item_ids": ["p1", "p2"],              // 至少 2 个不同 plan_id
    "terms": [{ "term": "…", "explain": "…" }]
  }]
}
```

`selected` 不再由 AI 写：脚本按 `tier` 派生（must/watch → true，其余 → false），digest 里保留
该字段供渲染。`tier` 是 must/watch 时必须有 `summary` / `why` / `category`；`maybe` 必须有
`summary` / `category`，不进「必看」和「全部」，单独进「可能有价值」；落选不写 `tier`，
`category` 仍必填，`reason` 可选自由文本。digest 只包含根筛为 `continue` 的来源包。

`brief` 行数 / `must` 数量越界只打 stderr 警告，不阻断。

## digest：最终判断结果

`assemble_digest.py` 从 `content-plan.json` 组装，AI 不直接写。内容项围绕同一事件/信息锚点
聚合多个来源包，正文 / 作者 / URL 从 structured 回查：

```jsonc
{
  "schema_version": "2",
  "date": "2026-12-07",
  "brief": "第一条\n第二条\n第三条",          // 必填，1–5 行
  "groups": [{
    "group_id": "g-1",                     // 按 groups 顺序推导
    "name": "主题/事件名",
    "summary": "整体总结",
    "terms": [{ "term": "杠杆", "explain": "借钱放大仓位" }],
    "item_ids": ["c-…", "c-…"]             // 对应的 content_id
  }],
  "items": [{
    "content_id": "c-2129717358893879445", // c-<最小根帖ID>，脚本推导
    "root_post_ids": ["2129717358893879445"], // 来源包根帖，脚本推导
    "post_ids": ["2129717358893879445", "…"],  // 根帖在前、关联帖在后，脚本推导
    "selected": true,                      // 脚本按 tier 派生，不是 AI 字段
    "tier": "must",                        // must / watch / maybe
    "category": "交易",                     // 用户方向或 AI 自定义分类
    "title": "23 小时交易制留下的对冲盲区",
    "summary": "…",
    "why": "…",
    "relevance": "high",                   // 只在命中关注方向时出现
    "translations": [{ "tweet_id": "…", "text": "…" }],
    "terms": [{ "term": "…", "explain": "…" }]
  }, {
    "content_id": "c-…",
    "root_post_ids": ["…"], "post_ids": ["…"],
    "selected": false,                     // 脚本派生
    "tier": "maybe",
    "summary": "…"                         // maybe 必填；该条仍进「可能有价值」
  }, {
    "content_id": "c-…",
    "root_post_ids": ["…"], "post_ids": ["…"],
    "selected": false,                     // 脚本派生
    "category": "其他",
    "reason": "片段或纯链接"                // 可选；省略时显示未说明原因
  }]
}
```

约束：`root_post_ids` 非空且是 `post_ids` 前缀，所有 id 都在 structured posts 里；每个
`post_id` 至多属于一个内容项，每个 continue 来源包根恰好归入一个；`group.item_ids` 引用
存在的 `content_id`，至少 2 个不同内容项，单个内容项最多属于一个组；
`translations[].tweet_id` 必须属于该 item 的 `post_ids`。

## `state.json`：跨天水位线

```jsonc
{ "last_window_end": "2026-12-06T23:39:12+00:00" } // 下次 fetch 从这里开始；首次为 null
```
