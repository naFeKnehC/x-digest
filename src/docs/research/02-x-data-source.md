# X 数据源调研：TikHub 替代方案

- 调研日期：**2026-12-03**
- 项目：`/Users/chenkefan/project/x-digest`
- 现状：`scripts/fetch.py` 通过 TikHub 的 `tikhub-twitter` 接口抓取 X 列表「值得关注」（`list_id=2103886083142660364`）的时间线分页，并用 `--expand-ids` 按推文 ID 补单帖全文；按请求计费。
- 本文只做调研与方案对比，**没有修改任何代码**。

> 说明：X 在 2026 年把 API 从固定订阅档改成了按量付费，价格和档位仍在变动。下文把「官方文档原文」和「第三方报道/待验证」分开标注；涉及金额的方案上线前建议以开发者控制台的实际报价为准。

---

## 1. X 官方 API 现状

### 1.1 免费额度：新开发者基本没有

| 项目 | 现状（2026-12-03） | 依据 |
|---|---|---|
| 通用 Free 层 | **不再向新开发者提供**。官方 2026-02-06 changelog 只保留「Public Utility Apps 继续获得免费 scaled access」；历史 Free 层用户获一次性 **$10 代金券**并迁到按量付费 | [X changelog 2026-02-06](https://docs.x.com/changelog) |
| 新账户优惠 | 首次绑定合格支付卡并完成首次充值，送 **$20** X API credits；首次自动充值可等额匹配，最高 **$50** | [X pricing](https://docs.x.com/x-api/getting-started/pricing) |
| 持续免费读额度 | **没有**。按量付费，余额为零/为负时请求会被暂停 | 同上 |
| 公益类应用 | Public Utility Apps 可继续免费 scaled access，需申请 | [X changelog 2026-02-06](https://docs.x.com/changelog) |

结论：个人开发者**没有可长期依赖的免费读写额度**；只有一次性 $20 促销 credit（以及历史 Free 用户的 $10 代金券）。

### 1.2 计费单价与上限

官方 pricing 页面（2026-12-03）的核心费率：

| 资源 | 单价 |
|---|---|
| Post 读取 | **$0.005 / 个资源** |
| User 读取 | **$0.010 / 个资源** |
| Owned Reads（读自己账号/自己应用的数据） | **$0.001 / 个资源** |
| Like / Mute / Block | $0.001 / 个 |
| Post 创建 | $0.015 / 次 |
| 含 URL 的 Post 创建 | $0.200 / 次 |

关键规则：

- **按返回的资源计费，不是按请求计费**。一次 list 时间线请求返回 100 条 Post，就按 100 个 Post 计费。
- **24 小时 UTC 窗口内同一资源去重**，但官方称这是「soft guarantee」，故障或边缘情况可能重复计费。
- 官方 pricing 页写 **每月 300 万 Post reads 上限**，超过需 Enterprise；但 2026-02-06 changelog 又说「no fixed subscription fees and no monthly object caps」，两处表述有冲突。按 300 万/月理解即可，本项目约 1 万/月，远不触顶。
- **User 展开是否单独计费**：官方费率表把 User 单列为 $0.010/资源。若请求带 `expansions=author`，作者对象很可能按 User 资源另计；本文成本估算按「另计」处理，实际以控制台账单为准。

### 1.3 Basic / Pro 还在不在？

| 档位 | 情况 |
|---|---|
| Free | 新开发者已无通用 Free；仅公益类 + 历史用户代金券 |
| Basic | 官方 2026-02-06 changelog 称「Basic and Pro plans remain available」；但 2026-12-03 的官方 pricing 页只列按量付费与 Enterprise，**未见 Basic/Pro 价格**。第三方报道称 2026 年中前后停售/迁移，日期与细节互相矛盾，**无法从官方页确认是否还能新购** |
| Pro | 同上。历史公开价 **$5,000/月**，含约 **100 万条推文读取 + 30 万条发帖/月**，含 full-archive search |
| Enterprise | 定制报价；官方只说明超过 300 万 Post reads/月需 Enterprise，未公开价格 |

历史价格参考（2025-10 TechCrunch）：Basic 已从 $100/月涨到 **$200/月**；Pro **$5,000/月**；Enterprise 约 **$42,000/月**起。Basic 的具体读写额度该文未写。  
来源：[TechCrunch 2025-10-21](https://techcrunch.com/2025/10/21/x-is-testing-a-pay-per-use-pricing-model-for-its-api/)

### 1.4 与本项目相关的端点

| 需求 | 官方端点 | 认证 | 分页 | 全文 |
|---|---|---|---|---|
| 列表时间线 | `GET /2/lists/{id}/tweets` | OAuth2 用户令牌（`list.read`、`tweet.read`、`users.read`），也支持 UserToken / BearerToken | `max_results` 1–100（默认 100）；`pagination_token`；响应 `meta.next_token` | `post.fields=note_post` 才返回长文全文；默认 `text` 会截断 |
| 单帖详情 | `GET /2/tweets/{id}` | OAuth2（`tweet.read`、`users.read`），也支持 UserToken / BearerToken | 无 | `post.fields=note_post`；长文章还有 `article` 字段 |
| 批量详情 | `GET /2/tweets?ids=...` | 同上 | 单次最多 100 个 ID | 同上 |

速率限制（官方 rate-limits 页）：

| 端点 | Per App | Per User |
|---|---|---|
| `GET /2/lists/:id/tweets` | 900 / 15min | 900 / 15min |
| `GET /2/tweets/:id` | 450 / 15min | 900 / 15min |
| `GET /2/tweets`（批量） | 3,500 / 15min | 5,000 / 15min |

官方明确「rate limits and billing are separate」：在限额内也照常扣费。

来源：
- [Get List Posts](https://docs.x.com/x-api/lists/get-list-posts.md)
- [Get Post by ID](https://docs.x.com/x-api/posts/get-post-by-id.md)
- [Rate limits](https://docs.x.com/x-api/fundamentals/rate-limits.md)
- [Pricing](https://docs.x.com/x-api/getting-started/pricing.md)

### 1.5 官方 API 对个人开发者的判断

- 能读 list timeline，也能按 ID 补全文（`note_post`），能力上完全覆盖本项目。
- 没有免费额度；按本项目量级约 **$50–80/月**（详见第 4 节），比历史 Basic $200/月便宜，但远高于 TikHub/第三方。
- 合规性与稳定性最好；缺点是账号/应用申请、OAuth/Bearer 配置、字段映射和计费监控都要自己处理。

---

## 2. 可替代 TikHub 的方案对比

### 2.1 总表

| 方案 | 认证 / 是否需 X 账号 cookie | 按 `list_id` 拉时间线 | 补单帖全文 | 价格 / 免费额度 | 稳定性 | 合规风险 | 备注 |
|---|---|---|---|---|---|---|---|
| **X 官方 API** | Bearer 或 OAuth2；不需要用户 cookie | ✅ `GET /2/lists/{id}/tweets` | ✅ `note_post` | 按量：$0.005/Post、$0.010/User；新卡首充送 $20；无持续免费 | 最高 | 最低（官方） | 端点全、字段规范；月费最高 |
| **TwitterAPI.io** | `X-API-Key`；不需要 cookie | ✅ `GET /twitter/list/tweets_timeline` | ✅/⚠️ `GET /twitter/tweets?tweet_ids=`，长文需实测；Article 端点另计 | $0.15/1k tweets（15 credits/条）；新账户 $0.10–$1 starter；无月费 | 中高 | 中（第三方非官方） | 最便宜；支持批量 50 个 ID；20 QPS 默认 |
| **SocialData** | `Authorization: Bearer <key>`；不需要 cookie | ✅ `GET /twitter/list/{list_id}/tweets` | ✅ `full_text` | $0.0002/条或/请求；每分钟 3 次免费；无月费 | 中高 | 中（第三方非官方） | 定价最简单；list 每页条数文档未写明 |
| **Apify：X List Timeline Scraper** | Apify token；不需要 cookie | ✅ `listId` 或 list URL，自动翻页 | ⚠️ 时间线含全文；单帖需另配 actor | $1.50/1k list tweets；免费账户 25 条/次、3 次/天、30 分钟冷却 | 中高（托管） | 中（第三方抓取） | 托管省心；单帖补全文成本高 |
| **twscrape（自建）** | **必须** X 账号 cookie（`auth_token`、`ct0`）或账号密码登录 | ✅ `list_timeline(list_id, limit=...)` | ✅ `tweet_details(tweet_id)` | 软件免费；需账号/代理成本 | 中（依赖账号池） | **高**（违反 X ToS 风险、账号可能被限流/封禁） | 活跃维护（2026-12-01 仍有提交）；适合有账号资源的人 |
| **Nitter / RSS 桥** | 无（guest） | ❌ 无可靠 list 时间线 | ⚠️ 单帖页面理论可行 | 免费 | **不可用** | 高（2026-08 收到 X 停止函） | 仓库 2026-10-09 已归档；公共实例大量 451/超时 |
| **TikHub（现状，基线）** | `Authorization: Bearer`；不需要 cookie | ✅ `fetch_list_timeline` | ✅ `fetch_tweet_detail` | $0.001–0.01/请求；最低充值 $5；送 $0.05；10 QPS | 中高 | 中（第三方聚合） | 现方案；单接口单价未公开 |

### 2.2 各方案细节

#### X 官方 API

- **接口形态**：标准 REST v2，JSON；`data` + `includes` + `meta`。
- **时间线**：`GET https://api.x.com/2/lists/{id}/tweets?max_results=100&pagination_token=...&post.fields=note_post,created_at,public_metrics&expansions=author&user.fields=name,username,profile_image_url`
- **详情**：`GET https://api.x.com/2/tweets/{id}?post.fields=note_post,...&expansions=author`
- **批量详情**：`GET https://api.x.com/2/tweets?ids=id1,id2,...`，单次最多 100 个。
- **分页**：`pagination_token` → 响应 `meta.next_token`；`max_results` 最大 100。
- **计费**：按返回 Post/User 资源计费，24h 去重。
- **优点**：官方字段、`note_post` 全文、限流清晰、合规。
- **缺点**：贵；User 展开可能另计；需要开发者账号和应用审核（读公开数据一般较容易）。

#### TwitterAPI.io

- **接口形态**：REST，`X-API-Key` header，无 OAuth。
- **时间线**：
  `GET https://api.twitterapi.io/twitter/list/tweets_timeline?listId=2103886083142660364&cursor=`
  第一页 `cursor` 留空；响应含 `tweets[]`、`has_next_page`、`next_cursor`、`status`、`msg`。
- **详情**：
  `GET https://api.twitterapi.io/twitter/tweets?tweet_ids=id1,id2,...`
  单次最多 **50 个 ID**；响应 `tweets[]`、`status`、`msg`。
- **长文**：文档只承诺 `text`，并用 `displayTextRange` 标可见范围；**没有明确承诺长文全文**。若遇到截断，官方另有 `/twitter/article` 端点，**100 credits/篇**。上线前应用本项目已知长文 ID 实测。
- **计费**：每返回一条 tweet **15 credits**；$1 = 100,000 credits，即 **$0.00015/条（$0.15/1k）**；每次调用最低 15 credits（$0.00015），返回 0 条也收。
- **限额**：默认 **20 QPS**，可申请提高到 1,000。
- **免费额度**：新账户 starter credits 约 **$0.10–$1**（官方落地页口径不一），31 天过期，无需绑卡。
- **优点**：极便宜；批量详情把 20 次请求压成 1 次；接入手工成本低。
- **缺点**：第三方非官方，服务可能随 X 内部接口变化而中断；长文全文需验证；ToS 灰色。

来源：
- [List Tweet TimeLine](https://docs.twitterapi.io/api-reference/endpoint/list_timeline.md)
- [Get Tweets by IDs](https://docs.twitterapi.io/api-reference/endpoint/get_tweet_by_ids.md)
- [Pricing](https://twitterapi.io/pricing)
- [Docs 首页](https://docs.twitterapi.io/)

#### SocialData

- **接口形态**：REST，`Authorization: Bearer YOUR_API_KEY`。
- **时间线**：
  `GET https://api.socialdata.tools/twitter/list/{list_id}/tweets?cursor=...`
  响应 `tweets[]`、`next_cursor`；每条含 **`full_text`**（示例中 `text` 为 null，正文看 `full_text`）。
- **详情**：
  `GET https://api.socialdata.tools/twitter/tweets/{id}`
  返回 `full_text`、`user`、互动数、引用/转推等。
- **计费**：**$0.0002/条 tweet 或/个 user profile**；单条 tweet、list 详情等按 **$0.0002/请求**；失败的请求不扣费。
- **免费额度**：每个账户 **每分钟 3 次请求免费**，超出按 $0.0002/请求；无月费、无最低消费。
- **限额**：文档只写 3 次/分钟免费，未给硬性上限；建议实测。
- **优点**：定价极简、全文友好、无需 cookie、适合做备用源。
- **缺点**：第三方非官方；list 每页条数文档未写明；厂商规模小于 Apify/TwitterAPI.io。

来源：
- [Get List Tweets](https://docs.socialdata.tools/reference/get-list-tweets.md)
- [Get Tweet](https://docs.socialdata.tools/reference/get-tweet.md)
- [Pricing](https://docs.socialdata.tools/getting-started/pricing.md)
- [Authentication](https://docs.socialdata.tools/getting-started/authentication.md)

#### Apify：X List Timeline Scraper（seemuapps）

- **接口形态**：Apify Actor，提交 input 后读 dataset；用 Apify API token。
- **时间线**：input `listId` 支持数字 ID 或完整 list URL；actor 自动翻页；一次没拉完时把上一轮 `NEXT_PAGE_ID` 传给 `pageId` 续跑。
- **输出**：`tweetId`、`url`、`text`（页面称 full text）、`createdAt`、`lang`、转推/回复/点赞/引用/浏览/书签计数、作者用户名/ID/显示名/蓝标/粉丝数/头像。
- **计费**：**from $1.50 / 1,000 list tweet results**；按事件计费，通常含平台费。
- **免费额度**：免费 Apify 账户每次最多 25 条、每天最多 3 次、两次运行间隔 30 分钟；付费计划取消这三项限制。Apify 免费计划每月含 **$5** 用量；Starter $19/月，Business $999/月。
- **单帖补全文**：该 actor 只做 list 时间线。单帖需用 `apidojo/twitter-scraper-lite`：支持 tweet URL（不支持纯数字 ID 的示例），单条查询 **$0.05/次** + 数据费（Tier 1 约 $0.0004/条起），免费用户 5 次/月、每次 10 条。
- **优点**：托管、无需 cookie、输出字段全。
- **缺点**：单帖补全文单价高（20 条/天约 $30/月）；actor 可能因 X 改版失效；托管层增加一层依赖。

来源：
- [X List Timeline Scraper](https://apify.com/seemuapps/x-list-timeline-scraper)
- [Twitter Scraper Lite](https://apify.com/apidojo/twitter-scraper-lite)
- [Apify Pricing](https://apify.com/pricing)

#### twscrape（自建）

- **接口形态**：Python 异步库 + CLI，直接调 X 内部 GraphQL，不是 REST 服务。
- **能力**：
  - `api.list_timeline(list_id, limit=20)`
  - `api.tweet_details(tweet_id)`
  - CLI：`twscrape list_timeline LIST_ID --limit=20`、`twscrape tweet_details TWEET_ID`
- **认证**：必须用已授权 X 账号。推荐从浏览器导出含 `auth_token`、`ct0` 的 cookie，`twscrape add_cookie` 导入；也支持用户名/密码批量登录（可配 IMAP 收验证码）。
- **限流**：按账号、按端点分别追踪；触发限流后锁定到重置时间，并轮换到其他账号；没有可用账号时默认一直等待，可设 `raise_when_no_account=True`。
- **封禁风险**：X 会把部分账号限制为只读，`SearchTimeline`、`UsersByRestIds`、`ListLatestTweetsTimeline` 返回 404；连续 3 次 404 后 twscrape 会核实并标记 `restricted`。文档明确提示 X ToS 不鼓励多账号。
- **维护状态**：GitHub 3.0k stars、333 commits；最近 push 为 **2026-12-01**，仍在维护。
- **成本**：软件免费；成本在账号（可自备）和代理（可选）。
- **适合**：有闲置 X 账号、能接受账号被限流/封禁、愿意自己维护账号池的人。
- **不适合**：无人值守的每日流水线（账号失效会导致抓取中断）。

来源：
- [vladkens/twscrape](https://github.com/vladkens/twscrape)
- GitHub API 仓库状态（2026-12-03 查询：`pushed_at=2026-12-01`，未归档）

#### Nitter / RSS 桥

- **状态**：Nitter 仓库已于 **2026-10-09 被作者归档**；2026 年 8 月 X Corp. 发停止函要求永久下架实例和仓库；作者称在寻求资金和法律帮助。
- **公共实例**：大量实例超时、拒绝连接或返回 HTTP 451；RSS 功能经常因滥用被禁用。
- **list 时间线**：Nitter 功能列表未承诺 list 时间线；即使个别 fork 支持，也不具备生产可靠性。
- **结论**：**不建议**作为本项目数据源；合规和稳定性都不可接受。

来源：
- [zedeus/nitter（已归档）](https://github.com/zedeus/nitter)
- [Nitter 替代方案综述（第三方，2026-10）](https://unifapi.com/blog/nitter-alternatives-2026)

#### 其他候选（未深入验证）

| 方案 | 价格 | 是否适配 | 备注 |
|---|---|---|---|
| StableSocial | $0.06/请求，36 个端点 | list 支持未确认 | 按本项目 23 请求/天约 $41/月，不划算 |
| GetXAPI | 约 $0.001/次（约 $0.05/1k tweets，来源为目录站） | 未确认 | 价格低，但资料少，需实测 |
| xAI X Search | $5/1k posts、$10/1k profiles | ❌ 搜索型，不是 list 时间线 | 不适合直接替换 |

来源：[StableSocial](https://stablesocial.dev/)、[xAI Pricing](https://docs.x.ai/developers/pricing)

#### TikHub（现状基线）

- 计费：**$0.001–0.01/请求**，按端点定价，无订阅、无月最低；最低充值 **$5**；新账户送 **$0.05**；默认 **10 QPS**（按接口）。
- 端点：`/api/v1/twitter/web/fetch_list_timeline`、`/api/v1/twitter/web/fetch_tweet_detail`。
- 单价未在公开文档逐条列出，需在控制台或 `get_endpoint_info` 查询。
- 本项目当前 3 页 + 20 条详情 ≈ 23 请求/天 ≈ 690 请求/月，按 $0.001–0.01 估算 **$0.7–6.9/月**。

来源：[TikHub Pricing](https://tikhub.io/pricing)、[TikHub Docs](https://docs.tikhub.io/)

---

## 3. 针对 `fetch.py` 两类需求的推荐与改造点

> 本节只描述改造点，**不实现**。

### 3.1 两类需求

| 需求 | 当前实现 | 关键约束 |
|---|---|---|
| 列表时间线分页 | `fetch_list_timeline` + `list_id` + `cursor`，写 `page-*.json` | 需要稳定游标、每页约 100 条、能按时间窗口停止 |
| 指定 ID 补全文 | `fetch_tweet_detail` 逐 ID 请求，写 `detail-<id>.json` | 需要长文全文、可缓存、失败可重试 |

### 3.2 推荐 A（成本优先、改造最小）：TwitterAPI.io

**适用**：个人日报、预算敏感、能接受第三方非官方源。

- **认证**：`X-API-Key: <token>`，不需要 X 账号 cookie。
- **时间线**：
  - `GET https://api.twitterapi.io/twitter/list/tweets_timeline`
  - 参数：`listId`、`cursor`（第一页空字符串）
  - 响应：`tweets[]`、`has_next_page`、`next_cursor`、`status`、`msg`
- **补全文**：
  - `GET https://api.twitterapi.io/twitter/tweets?tweet_ids=id1,id2,...`
  - 单次最多 **50 个 ID**，20 条补全文可一次请求完成
  - 长文若 `text` 截断，再走 `/twitter/article`（100 credits/篇）
- **分页/游标**：用 `next_cursor`；`has_next_page=false` 或 `next_cursor` 为空时停止；保留现有的「游标重复则停止」保护。
- **计费**：15 credits/条，约 **$0.00015/条**；每次调用最低 15 credits。

**改造点（描述）**：

1. `common.py` 增加 provider 配置：base URL、auth header 名、时间线路径、详情路径。
2. `fetch.py` 的 `resolve_auth` 增加 `TWITTERAPI_IO_KEY` 读取；`api_get` 的 header 从 `Authorization: Bearer` 改为 `X-API-Key`。
3. `ENDPOINTS` 的时间线路径改为 `/twitter/list/tweets_timeline`，参数名 `list_id` → `listId`，游标键 `cursor` → `next_cursor`。
4. 响应解析从 `body["data"]["timeline"]` 改为 `body["tweets"]`；成功判断从 `code == 200` 改为 `status == "success"`（或 HTTP 200 + `status`）。
5. `expand_ids` 从逐 ID 改成按 50 个一批调用 `/twitter/tweets`；仍按 `detail-<id>.json` 缓存，命中缓存跳过。
6. 保留 `FetchError`/重试/落盘结构；新增对 429 和 `msg` 的错误信息。
7. 长文兜底：若 `text` 以省略号结尾或明显截断，记录待补 ID，必要时调用 Article 端点（会改变计费，需单独开关）。

### 3.3 推荐 B（合规/稳定优先）：X 官方 API

**适用**：不希望依赖第三方、能接受约 $80/月、需要长期稳定。

- **认证**：Bearer Token（app-only，读公开 list 足够）或 OAuth2 用户令牌；不需要用户 cookie。
- **时间线**：
  - `GET https://api.x.com/2/lists/{id}/tweets`
  - 参数：`max_results=100`、`pagination_token`、`post.fields=note_post,created_at,public_metrics,entities,lang`、`expansions=author`、`user.fields=name,username,profile_image_url`
  - 响应：`data[]`、`includes.users[]`、`meta.next_token`
- **补全文**：
  - 单条：`GET https://api.x.com/2/tweets/{id}?post.fields=note_post,...&expansions=author`
  - 批量：`GET https://api.x.com/2/tweets?ids=...`，最多 100 个 ID
- **分页/游标**：`pagination_token` → `meta.next_token`；没有 `next_token` 即结束。
- **计费**：按返回 Post/User 资源；24h 去重；注意 author 展开可能按 User 资源计费。

**改造点（描述）**：

1. `common.py` 增加 `X_API_BASE=https://api.x.com/2` 和 Bearer token 读取。
2. `ENDPOINTS` 时间线改为 `/lists/{list_id}/tweets`（路径参数，不是 query）；详情改为 `/tweets/{id}`。
3. 参数从 `cursor` 改为 `pagination_token`；`max_results=100`；增加 `post.fields`、`expansions`、`user.fields`。
4. 响应解析：`data` 数组；作者从 `includes.users` 按 `author_id` 关联，映射到现有 `author{name,handle,avatar}`。
5. `text_full` 从 `note_post.text` 取；没有 `note_post` 时回退 `text`；`truncated` 逻辑保持。
6. 批量详情用 `ids=` 一次最多 100 个；仍按 `detail-<id>.json` 缓存。
7. 错误处理：429 读 `retry-after`；402/余额不足要单独提示；计费统计可按返回资源数估算。
8. 申请开发者账号、创建 App、拿 Bearer Token；若读 protected 内容再考虑 OAuth2 用户令牌。

### 3.4 推荐 C（便宜备用）：SocialData

**适用**：想要比 TwitterAPI.io 更简单的计价、或作为第二数据源做故障切换。

- **认证**：`Authorization: Bearer <SOCIALDATA_API_KEY>`。
- **时间线**：`GET https://api.socialdata.tools/twitter/list/{list_id}/tweets?cursor=...`；响应 `tweets[]`、`next_cursor`；正文取 `full_text`。
- **补全文**：`GET https://api.socialdata.tools/twitter/tweets/{id}`；返回 `full_text`、`user`。
- **分页**：`cursor` → `next_cursor`；`next_cursor` 为空停止。
- **计费**：$0.0002/条或/请求；每分钟 3 次免费；失败不扣费。

**改造点**：与 TwitterAPI.io 类似，但 auth 用 Bearer、时间线路径带 `{list_id}`、响应字段 `full_text`；每页条数需实测后决定 `max_pages`。

### 3.5 自建方案：twscrape

**适用**：有闲置 X 账号、能接受账号风险、希望零 API 费用。

- **认证**：X 账号 cookie（`auth_token`、`ct0`）或账号密码；需要账号池。
- **时间线**：`await api.list_timeline(list_id, limit=100)`；内部自动处理游标。
- **补全文**：`await api.tweet_details(tweet_id)`。
- **限流**：按账号/端点自动轮换；404 连续 3 次会标记账号 restricted。
- **改造点**：`fetch.py` 不能再走 curl+REST，需要引入 Python 依赖和异步调用；增加账号池配置、cookie 管理、失败重试/切换账号；落盘结构可保持。改造量最大，且不适合无人值守。

### 3.6 Apify

**适用**：想要托管、不想自己维护抓取逻辑，且能接受较高单帖成本。

- **认证**：Apify API token。
- **时间线**：调用 `seemuapps/x-list-timeline-scraper`，input `{"listId": "..."}`；自动翻页，未拉完时用 `NEXT_PAGE_ID` → `pageId` 续跑；读 dataset。
- **补全文**：`apidojo/twitter-scraper-lite`，input `startUrls` 放 tweet URL（纯 ID 需先拼 URL）；单条 $0.05/次。
- **计费**：$1.50/1k list tweets + 单帖查询费；Apify 免费计划每月 $5 用量。

**改造点**：从 REST 拉取改为「创建 actor run → 轮询状态 → 读 dataset」；需要处理 run 失败/超时、dataset 分页、`NEXT_PAGE_ID` 续跑；详情需把 ID 拼成 `https://x.com/i/status/<id>`。

### 3.7 不建议：Nitter / RSS 桥

- 仓库已归档、X 发停止函、公共实例大量不可用；没有可靠 list 时间线。无法满足每日稳定抓取。

---

## 4. 成本量级估算

### 4.1 用量假设

| 项 | 假设 |
|---|---|
| 时间线 | 2–3 页/天 × 约 100 条/页 = **200–300 条/天**（按需求上限 400 条/天做区间） |
| 补全文 | **20 条/天** |
| 每月 | 约 **6,600–12,600 条**，中位按 **9,600 条/月** 估算 |
| 列表作者数 | 约 100 位/天（用于官方 API 的 User 展开估算） |

### 4.2 各方案月费

| 方案 | 时间线费用 | 补全文费用 | 估算月费 | 备注 |
|---|---|---|---|---|
| **X 官方 API** | 9,600 × $0.005 ≈ **$48** | 已含在 Post 读取；批量/单条不再按请求加价 | **约 $78/月**（Post $48 + User 展开约 $30） | 若 User 展开不另计，约 **$48/月**；区间约 $55–110 |
| **TwitterAPI.io** | 9,600 × $0.00015 ≈ **$1.44** | 批量 50 ID/次，按条计费，已含 | **约 $1.5–2/月** | 最低消费按调用计，可忽略；长文 Article 另计 |
| **SocialData** | 9,600 × $0.0002 ≈ **$1.92** | 600 × $0.0002 ≈ **$0.12** | **约 $2/月** | 每分钟 3 次免费，本项目远低于 |
| **Apify** | 9,000–12,000 × $1.50/1k ≈ **$13.5–18** | 600 × $0.05 ≈ **$30** | **约 $44–48/月** | 另需 Apify 计划（免费 $5 用量；Starter $19/月） |
| **twscrape** | $0 软件 | $0 软件 | **$0 + 账号/代理成本** | 账号可能被封；隐性维护成本高 |
| **Nitter** | $0 | $0 | **$0，但不可用** | 不纳入选型 |
| **TikHub（现状）** | 90 请求/月 | 600 请求/月 | **约 $0.7–6.9/月** | 690 请求 × $0.001–0.01；单价以控制台为准 |

### 4.3 成本结论

- **最便宜**：TwitterAPI.io（约 $2/月）和 SocialData（约 $2/月），比 TikHub 现方案略低或持平。
- **官方 API 约 $78/月**，是第三方的 30–40 倍；但换来合规、字段稳定和长期可维护。
- **Apify 约 $45/月**，主要贵在单帖补全文（$0.05/次）；如果只做时间线，约 $15/月。
- **twscrape 名义免费**，但账号/代理/维护/封禁风险是隐性成本。
- **TikHub 现方案约 $1–7/月**，其实已经很便宜；替换的主要动机应是稳定性/字段质量，而不是省钱。

---

## 5. 推荐结论

1. **默认推荐：TwitterAPI.io**。  
   - 同时覆盖「list 时间线分页」和「按 ID 补全文」；批量 50 ID 能把 20 次补全文压成 1 次请求。  
   - 成本约 **$2/月**，接入只需改 base URL、auth header、路径和响应映射。  
   - 风险：第三方非官方、长文全文需实测、ToS 灰色；建议保留 TikHub 或 SocialData 作为故障备用。

2. **合规/长期稳定优先：X 官方 API**。  
   - 能力完整（`note_post` 全文、100 条/页、批量 100 ID），限流充足。  
   - 成本约 **$78/月**（含作者展开）；若只算 Post 读取约 $48/月。  
   - 适合把日报当作长期基础设施、且不想依赖第三方的情况。

3. **低成本备用：SocialData**。  
   - 约 **$2/月**，`full_text` 直接可用，Bearer 认证简单；适合做第二源或 TwitterAPI.io 的 fallback。

4. **自建零成本：twscrape**。  
   - 只有在你已有闲置 X 账号、能接受账号被限流/封禁、愿意维护账号池时考虑；不建议作为无人值守主链路。

5. **不推荐：Nitter / RSS 桥**。  
   - 项目已归档、法律风险高、公共实例不可用，无法满足每日稳定抓取。

6. **Apify**：  
   - 托管省心，但单帖补全文 $0.05/次，整体约 $45/月；除非团队更看重「不自己维护抓取」，否则性价比不如 TwitterAPI.io/SocialData。

7. **TikHub**：  
   - 现方案成本最低（约 $1–7/月），如果当前稳定性可接受，**没有必须替换的硬理由**；建议先量化近期的失败率/字段缺失，再决定是否迁移。

---

## 6. 遗留与不确定项

1. **X Basic/Pro 是否仍可新购**：官方 2026-02-06 changelog 说保留，但 2026-12-03 的官方 pricing 页只列按量付费与 Enterprise；第三方报道的停售日期互相矛盾。需以 Developer Console 实际开通报价为准。
2. **官方 API 的 User 展开是否单独计费**：费率表单列 User $0.010/资源，但未明确说明 `expansions=author` 是否必然产生 User 读取费用；本文按「另计」估算，实际以账单为准。
3. **TwitterAPI.io 长文全文**：文档只承诺 `text`，未明确长文是否完整；需用本项目已知长文 ID 实测，必要时启用 `/twitter/article`（100 credits/篇）。
4. **SocialData list 每页条数**：文档未写明，需实测后调整 `max_pages` 和游标停止条件。
5. **Apify 单帖 actor 的纯 ID 支持**：`twitter-scraper-lite` 示例只给 tweet URL，纯数字 ID 需拼 URL；实际可用性需小规模验证。
6. **TikHub 单接口单价**：公开文档未逐条列出，只能用控制台或 `get_endpoint_info` 查询；本文的 $0.001–0.01 是官方价格区间。
7. **第三方合规风险**：TwitterAPI.io、SocialData、Apify、TikHub 均为非官方抓取/聚合服务，X ToS 对自动化抓取有限制；用于个人只读日报风险相对可控，但不建议公开分发抓取数据或大规模商用。
8. **价格时效性**：X 在 2026 年多次调整 API 政策，本文价格以 2026-12-03 页面为准，后续可能变化。

---

## 7. 来源链接

### 官方 X
- [X API Pricing](https://docs.x.com/x-api/getting-started/pricing)
- [X API Changelog（2026-02-06 pay-per-use）](https://docs.x.com/changelog)
- [Get List Posts](https://docs.x.com/x-api/lists/get-list-posts.md)
- [Get Post by ID](https://docs.x.com/x-api/posts/get-post-by-id.md)
- [Rate limits](https://docs.x.com/x-api/fundamentals/rate-limits.md)
- [X API Introduction](https://docs.x.com/x-api/introduction)

### 第三方数据源
- [TwitterAPI.io Pricing](https://twitterapi.io/pricing)
- [TwitterAPI.io List Tweet TimeLine](https://docs.twitterapi.io/api-reference/endpoint/list_timeline.md)
- [TwitterAPI.io Get Tweets by IDs](https://docs.twitterapi.io/api-reference/endpoint/get_tweet_by_ids.md)
- [TwitterAPI.io Docs](https://docs.twitterapi.io/)
- [SocialData Pricing](https://docs.socialdata.tools/getting-started/pricing.md)
- [SocialData Get List Tweets](https://docs.socialdata.tools/reference/get-list-tweets.md)
- [SocialData Get Tweet](https://docs.socialdata.tools/reference/get-tweet.md)
- [SocialData Authentication](https://docs.socialdata.tools/getting-started/authentication.md)
- [Apify X List Timeline Scraper](https://apify.com/seemuapps/x-list-timeline-scraper)
- [Apify Twitter Scraper Lite](https://apify.com/apidojo/twitter-scraper-lite)
- [Apify Pricing](https://apify.com/pricing)
- [twscrape GitHub](https://github.com/vladkens/twscrape)
- [Nitter GitHub（已归档）](https://github.com/zedeus/nitter)
- [TikHub Pricing](https://tikhub.io/pricing)
- [TikHub Docs](https://docs.tikhub.io/)

### 背景/第三方报道
- [TechCrunch：X 测试 pay-per-use（2025-10-21）](https://techcrunch.com/2025/10/21/x-is-testing-a-pay-per-use-pricing-model-for-its-api/)
- [Nitter 替代方案综述（第三方，2026-10）](https://unifapi.com/blog/nitter-alternatives-2026)
- [StableSocial](https://stablesocial.dev/)
- [xAI Pricing](https://docs.x.ai/developers/pricing)

---

*本文为调研产物，未修改项目代码。价格与政策以各服务商页面为准。*
