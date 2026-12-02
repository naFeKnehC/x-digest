# data/

全部本地 JSON，没有数据库。三层数据靠文件串起来，每层都能单独重跑。

| 目录 / 文件 | 一句话 |
|---|---|
| `raw/<date>/` | ① 源数据。TikHub 原样响应，一页一个文件，不加工 |
| `structured/<date>.json` | ② 结构化。清洗归一后的帖子，交给 AI 判断 |
| `digest/<date>.json` | ③ 判断结果。由 AI 内容计划经脚本校验、组装，渲染只认它 |
| `state.json` | 水位线 |

读写全部走 `scripts/common.py`，不要手改 `state.json`。

## 字段

### `structured/<date>.json` — 给 AI 读的数据

```jsonc
{
  "date": "2026-11-24",                        // 北京时间日期
  "window": { "start": "...", "end": "..." },  // 时间线帖子覆盖范围（UTC），页面头部显示
  "stats": {                                   // 只用于统计，没有逻辑依赖
    "raw_pages": 3,                            // 抓了几页
    "raw_entries": 270,                        // 原始条数
    "deduped_prev": 12,                        // 因与前一天原始 timeline 条目重复而跳过
    "prev_day": "2026-11-23",                  // 跨天去重的基准 raw 日期；没有则为 null
    "unique": 262,                             // 去重后
    "longtext": 26,                            // 补过全文的
    "truncated": 18,                           // 仍确定被折叠（正文以 … 结尾）
    "original": 71,                            // 下面四个是按 type 归类的条数
    "quote": 50,
    "retweet": 58,
    "unexpanded_target": 92
  },
  "posts": [{
    "tweet_id": "...",                         // 帖子 id，一条只保留一份
    "url": "...",                              // 原帖链接
    "author": {
      "name": "...",                           // 显示名
      "handle": "...",                         // @账号
      "avatar": "..."                          // 头像 URL
    },
    "created_at": "...",                       // 发帖时间（UTC ISO）
    "text": "...",                             // 时间线返回的正文，可能被折叠
    "text_full": "...",                        // 补全后的正文；没补过时等于 text
    "truncated": true,                         // 正文确定被折叠（以 … 结尾，脚本判定；不是 X 字段）
    "lang": "en",                              // X 标的语言
    "script": "other",                         // zh-hans / zh-hant / other，要不要翻译看它
    "type": "quote",                           // original / quote / retweet / unexpanded_target
    "target_id": "...",                        // 直接 quote/retweet 的目标 id；无目标为 null
    "in_timeline": true                        // 是否直接出现在列表时间线；false 表示只作为别人的目标被发现
  }]
}
```

顶层不再有 `candidates` / `truncated_candidates`。第一阶段只做归一、去重、关系抽取和
信息合并，不做「值不值得看」的取舍——该判断由下一步 AI 逐条对 `posts` 完成。

`truncated` 只表示**确定被折叠**：正文以 `…` / `...` 结尾时置 true。没有省略号的长文
可能是完整长帖，也可能被接口硬截断，脚本不用长度猜（避免误标完整长帖）；`truncated:false`
不代表一定完整，补全文由 AI 按正文语义判断。

跨天去重：`build.py` 默认取 `date` 之前最近一个有 `page-*.json` 的 raw 日期，用它的原始
timeline 条目 id 跳过当天重复条目（只跳过 `in_timeline` 原始条目及其关系，detail 与内层
目标快照不受影响）。去重基准是接口层原始数据，不是 structured——同一原贴隔天被转发/评论
是新内容，按 structured 去重会误删。`--no-dedupe-prev` 可关闭。

`type` 四个取值：

- `original`：自身有完整记录（timeline 项或 detail），且自身数据没有 quote/retweet 目标字段。
- `quote`：自身数据明确提供 `quoted` 关系。
- `retweet`：自身数据明确提供 `retweeted_tweet` 关系。
- `unexpanded_target`：只在别的帖子作为目标出现，数据不足以判定它自身类型。同 ID 后续以
  timeline/detail 自身记录出现时，按自身关系重新定 type，不会固化成 `unexpanded_target`。

`target_id` 只表示该帖子**直接** quote/retweet 的目标 id，不从 `RT @` 文本推造。目标 id
已知但完整目标对象缺失时，外层保留 `target_id`、不伪造目标实体；目标对象无 id 时不建空 id 实体。
合并规则：同 ID 多来源（多页重复、多个父帖指向同一目标、timeline 与内层快照并存）时，
timeline 自身记录优先确定 `type` / `target_id` / 字段值，内层快照只补缺失信息。

使用 `build.py --since/--until` 时，时间窗口筛选 timeline 帖子；为这些帖子提供上下文的目标帖子即使发布时间早于窗口也会保留。`window` 仍只描述筛选后的 timeline 时间范围。

### `digest/<date>.json` — AI 的判断结果（由 assemble_digest.py 组装）

新结构是「内容包」：一个内容项（item）围绕同一个事件/信息锚点聚合高度相关帖子，合并一个或多个来源包（根帖），
观点可以相反，帖子正文 / 作者 / url 从 structured 以 ID 回查，不塞进 digest。AI 只写 run 目录的
`content-plan.json`（决策字段），`root_post_ids` / `post_ids` / `content_id` / `group_id`
由 `assemble_digest.py` 从 structured 确定性推导。组装时还会核对同一 run 的 prepare、根筛、
展开结果和内容计划与当前 structured 一致，全部严格校验通过后才原子替换最终文件。

```jsonc
{
  // 内容项协议版本
  "schema_version": "2",
  // 与输入 structured 相同的日报日期
  "date": "2026-12-01",
  // 当天导读（每行一条，约 3 条，直接点出重要事件）
  "brief": "……",
  // 多个内容项围绕共同趋势/问题/发展方向时，用 item_ids 组织成主题组；此例没有主题组
  "groups": [],
  // 通过根筛的来源包经过归纳后的内容项
  "items": [{
    // 当日唯一的内容标识，脚本推导为 c-<最小根帖ID>
    "content_id": "c-<R1>",
    // 围绕同一事件/信息锚点的两个来源包的根帖（脚本从 content-plan 的 source_roots 推导）
    "root_post_ids": ["R1", "R2"],
    // 根帖全部在前，实际用于归纳的关联帖在后（脚本推导）
    "post_ids": ["R1", "R2", "Q1"],
    // 整份内容是否入选
    "selected": true,
    // 阅读档位，入选可用 must、watch；暂留可用 maybe
    "tier": "watch",
    // 内容所属类别
    "category": "工作流与产品",
    // 内容项标题/短标签（可选，这一条叫什么）
    "title": "Cursor 更名 Grok Build",
    // 综合观点。入选及暂留内容都要填写
    "summary": "……",
    // 为什么值得读
    "why": "……",
    // 命中用户关注方向时填写
    "relevance": "high",
    // 需要译文的来源帖子，可选
    "translations": [{
      // 该内容项中的帖子 ID
      "tweet_id": "R1",
      // 简体中文译文
      "text": "……"
    }]
  }]
}
```

约束：
- `root_post_ids` 非空且是 `post_ids` 的前缀；`post_ids` 非空、所有 id 都在 structured posts 里。
- 每个 `post_id` 至多属于一个内容项，避免页面重复来源和统计歧义；每个 continue 来源包根帖
  恰好归入一个内容项（不漏、不重复）。
- `selected:true` 的 tier 用 `must` / `watch`；`maybe` 是暂留（selected:false）；
  落选不写 tier、只给 reason。
- `groups.item_ids` 引用存在的 `content_id`，单个内容项最多属于一个 group。
- `groups` 把多个不同内容项按「共同趋势 / 问题 / 发展方向」组织起来，不是大类别，也不限于
  同一具体事件；可容纳相反证据（如进展与边界），不要求同事件、不要求结论一致。只属于同一领域、
  同一公司，或同属模型/工程/资本大类的不可组、不强凑组，但也不一刀切禁止跨事件主题，允许 `groups=[]`。
- 每个主题组（group）至少包含两个不同内容项，只装一个 item 的 group 会被校验拒绝；
  所有 item 也可都不属于任何主题组。
- item 的 `title` 是单个内容项的标题/短标签，`group.name` 是主题组名，两者语义不同。
- `translations[].tweet_id` 必须属于该 item 的 `post_ids`。

渲染器同时兼容老版 digest（item 只有 `tweet_id` 的单帖结构、`translation` 是单字符串、
group 用 `kind`/`name` + item 的 `topic` 归组），旧 `data/digest/*.json` 仍可重渲染；
对 v2 内容项，渲染器读 `title`，并回退兼容早期 v2 曾用过的 `topic` 字段。

### `state.json` — 跨天状态

```jsonc
{
  "last_window_end": "..."        // 水位线（UTC ISO），下次 fetch 从这里开始
}
```

AI 的判断规则（提示词）和我的关注方向都不在 data 里，合并放在根目录的 `judge.json`。
