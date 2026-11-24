# data/

全部本地 JSON，没有数据库。三层数据靠文件串起来，每层都能单独重跑。

| 目录 / 文件 | 一句话 |
|---|---|
| `raw/<date>/` | ① 源数据。TikHub 原样响应，一页一个文件，不加工 |
| `structured/<date>.json` | ② 结构化。清洗归一后的帖子，交给 AI 判断 |
| `digest/<date>.json` | ③ 判断结果。AI 的取舍、摘要、中文译文，渲染只认它 |
| `state.json` | 水位线、已报告过的帖子 id、本地反馈 |

读写全部走 `scripts/common.py`，不要手改 `state.json`。

## 字段

### `structured/<date>.json` — 给 AI 读的数据

```jsonc
{
  "date": "2026-11-24",                        // 北京时间日期
  "window": { "start": "...", "end": "..." },  // 本次覆盖的时间范围（UTC），页面头部显示
  "stats": {                                   // 只用于页脚统计，没有逻辑依赖
    "raw_pages": 3,                            // 抓了几页
    "raw_entries": 270,                        // 原始条数
    "unique": 262,                             // 去重后
    "retweets": 60,                            // 转推数（不进候选）
    "replies": 10,                             // 回复数（不进候选）
    "already_reported": 30,                    // 已报过的（默认不进候选）
    "longtext": 26,                            // 补过全文的
    "truncated": 105,                          // 仍可能没给全的
    "candidates": 192                          // 交给 AI 的条数
  },
  "candidates": ["..."],                       // 交给 AI 判断的 tweet_id
  "truncated_candidates": ["..."],             // 候选里可能被截断的 id，triage 用
  "posts": [{
    "tweet_id": "...",                         // 帖子 id
    "url": "...",                              // 原帖链接
    "author": {
      "name": "...",                           // 显示名
      "handle": "...",                         // @账号
      "avatar": "..."                          // 头像 URL
    },
    "created_at": "...",                       // 发帖时间（UTC ISO）
    "text": "...",                             // 时间线返回的正文，可能被折叠
    "text_full": "...",                        // 补全后的正文；没补过时等于 text
    "truncated": true,                         // 正文可能没给全（启发式，不是 X 的字段）
    "lang": "en",                              // X 标的语言
    "script": "other",                         // zh-hans / zh-hant / other，要不要翻译看它
    "is_retweet": false,                       // 转推，不进候选
    "is_reply": false,                         // 以 @ 开头，不进候选
    "already_reported": false                  // 已出现在 state.reported
  }]
}
```

### `digest/<date>.json` — AI 的判断结果

```jsonc
{
  "items": [{
    "tweet_id": "...",       // 必有，关联帖子
    "selected": true,        // 必有，true 入选日报
    "tier": "must",          // 必有：must 必看 / watch 全部 / maybe 可能有价值
    "category": "...",       // 入选时必有，九选一，取值见 judge.json
    "summary": "...",        // 长帖一句话；≤90 字的短帖留空
    "why": "...",            // 为什么值得看，只有入选才有
    "translation": "...",    // 简体中文译文；中文原帖留空
    "event": "...",          // 同一事件的簇名，跨作者对齐
    "thread": "...",         // 同作者同论点的组名，渲染时合成观点串卡
    "relevance": "high",     // 命中关注方向；没命中就省略
    "reason": "..."          // 落选才写，六选一，取值见 judge.json
  }]
}
```

硬要求只有 `tweet_id`、`selected`、`tier`；其余字段缺了只是对应元素不显示，不会报错。
顶层只需要 `items`，`date` / `judged_at` 之类的元数据可写可不写，渲染不读。

### `state.json` — 跨天状态

```jsonc
{
  "last_window_end": "...",       // 水位线（UTC ISO），下次 fetch 从这里开始
  "reported": {                   // 已报过的帖子 → 报告日期，build 默认跳过
    "<tweet_id>": "2026-11-24"
  },
  "feedback": {                   // 页面上的 ★ / ↑ / ↓
    "<tweet_id>": {
      "verdict": 1,               // 1 = ↑ 该看但没进；-1 = ↓ 不值得看
      "interest": 1,              // 1 = ★ 标记感兴趣（两态开关）
      "date": "2026-11-24",       // 属于哪天的日报
      "area": "all",              // 在哪个视图点的
      "at": "...",                // 操作时间
      "reason": "..."             // verdict = -1 时可选的原因
    }
  }
}
```

AI 的判断规则（提示词）和我的关注方向都不在 data 里，合并放在根目录的 `judge.json`。

`roster/` 是旧版关注名单快照，已停用，不再生成；新增关注由我自己判断。
