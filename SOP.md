# x-digest 作业规范

每天从 X 列表「值得关注」（`2103886083142660364`）里筛出值得看的帖子，生成中文日报 + 本地 HTML。

```
fetch.py ──► build.py ──► [AI 判断] ──► render.py ──► serve.py（可选）
```

抓取、结构化、渲染是脚本；判断（选哪些、写摘要、写译文）只有 AI 能做。
脚本不替 AI 判断，也不伪造翻译。只读，不发帖不点赞不改列表。日期一律北京时间。

---

## 1. 三层数据

| 层 | 路径 | 谁写 |
|---|---|---|
| ① 源数据 | `data/raw/<date>/page-*.json`（+ `detail-*.json` 长文） | fetch.py |
| ② 结构化 | `data/structured/<date>.json` | build.py |
| ③ 判断 | `data/digest/<date>.json` | AI |
| 状态 | `data/state.json`（水位线 / 已报 id / 反馈） | 各脚本 |
| 规则 | `judge.json`（判断提示词 + 关注方向） | 用户改 |

`structured` 每条含：`tweet_id` `url` `author{name,handle,avatar}` `created_at`
`text` `text_full` `truncated` `script` `lang` `is_retweet` `is_reply` `already_reported`。
字段含义见 `data/README.md`。
`script` 是 `zh-hans` / `zh-hant` / `other`，判断译文看这个字段，不看 `lang`。
顶层还有 `window` `stats` `candidates`（交给 AI 的 id，已去掉转推/回复/已报）
和 `truncated_candidates`（正文可能没给全的，只作提示，补不补由 AI 定）。

---

## 2. 每日流程

```bash
cd x-digest
mkdir -p tmp
python3 scripts/fetch.py                                  # 按水位线抓（不补全文）
python3 scripts/build.py --date <今天>                     # → 结构化
# ① 粗筛：扫一遍候选，划掉明确不要的，挑出「看着可能有用、但 truncated:true」的
# ② 补全文：只把上一步挑出来的 id 存成文件，一行一个
python3 scripts/fetch.py --date <今天> --expand-ids tmp/ids.txt
python3 scripts/build.py --date <今天>                     # 重建，text_full 变完整
# ③ 正式判断，写 data/digest/<今天>.json
# 自检：每条候选都要有结论，漏判或多出为 0 才继续
python3 -c "import json;c=set(json.load(open('data/structured/<今天>.json'))['candidates']);i={x['tweet_id'] for x in json.load(open('data/digest/<今天>.json'))['items']};print('漏判',len(c-i),'多出',len(i-c))"
python3 scripts/render.py --date <今天>                    # → out/<今天>.html|md
```

- 补全文由**判断这一步的 AI 决定**，没有自动开关；`truncated:true` 只是提示，不是结论，
  细则见 `judge.json` 的 `triage`。
- 抓取默认最多 10 页（`--max-pages`）。如果输出「⚠️ 已达到页数上限」，说明窗口还没取完，
  交付时必须如实告诉用户，必要时调大上限或缩短窗口重跑。
- 同日重跑必须加 `--out <日期>-<HHMM>`，否则覆盖当天主日报。
- 只测渲染不写已报：`render.py --no-mark-reported`。
- 补跑历史：`build.py --include-reported`，`fetch.py --since <ISO>`。
- 中断恢复：state 水位线没推进、或当天 `digest` 缺失时，先补跑再继续。
- 页面反馈：`serve.py --date <今天> --no-open`（127.0.0.1:8766）；`file://` 打开时用
  `serve.py --import` 贴反馈码，`--show` 看统计。

---

## 3. digest 格式

```json
{
  "items": [
    { "tweet_id": "...", "selected": true, "category": "工作流与产品", "tier": "must",
      "event": "事件簇名", "thread": "同一论点的组名", "summary": "一句中文",
      "why": "为什么值得看", "translation": "中文译文", "relevance": "high" },
    { "tweet_id": "...", "selected": false, "tier": "maybe", "reason": "...",
      "summary": "一句中文", "translation": "..." },
    { "tweet_id": "...", "selected": false, "reason": "...",
      "summary": "一句中文", "translation": "..." }
  ]
}
```

顶层只需要 `items`；`date` / `judged_at` 之类可写可不写，渲染不读。
硬要求只有 `tweet_id`、`selected`、`tier`，其余缺了只是对应元素不显示。

字段怎么判断（摘要、译文、相关性、`thread`）见 `judge.json` 的 `prompts.select` / `prompts.interest`。
这里只保留渲染契约。

五个视图由字段决定：

| 视图 | 条件 |
|---|---|
| 感兴趣 | `relevance:"high"`（不限档位） |
| 必看 | `selected:true` + `tier:"must"`（每天 3–5 条） |
| 全部 | `selected:true`（其余 `tier:"watch"`） |
| 可能有价值 | `selected:false` + `tier:"maybe"` |
| 已排除 | `selected:false` 且无 `tier` |

`category` 九选一、`reason` 六选一，取值见 `judge.json` 的 `prompts.select`。

---

## 4. 判断规则

判断规则就是提示词，放在根目录 `judge.json`，只有三块：

| key | 管什么 | 输出 |
|---|---|---|
| `prompts.triage` | 粗筛：哪些 `truncated` 帖子值得补全文 | `tmp/ids.txt` |
| `prompts.select` | 哪些帖子值得看、分级、摘要、归簇、分类、排除原因 | `digest.items` |
| `prompts.interest` | 哪些命中关注方向（关注方向也写在这块） | `relevance` |

每轮判断前读对应的那一段；只想改口味时只改它，不要动脚本和本文件。

---

## 5. 卡片上放什么

| 元素 | 作用 |
|---|---|
| 头像 / 名字 / handle | 判断信源，小号和官方号要看得出差别 |
| 时间 | 新鲜度，同一事件里谁先说 |
| 正文（短帖） | ≤90 字直接铺开，一眼读完，不写总结 |
| `summary`（长帖） | 这一条是什么，一句话 |
| `展开原文`（长帖） | 原文/译文折叠在总结下方 |
| `why` | 为什么值得花这 30 秒，只有入选的才有 |
| `★ 命中兴趣` | AI 判断命中 `judge.json` 里的关注方向 |
| `event` / 分类 | 归簇和定位 |
| 原帖 / ★↑↓ | 深挖入口 / 校准标准 |

有 `summary` 就一定把原文折起来——总结说清楚值不值得点开，原文留给想深挖的人。

**观点串卡**（同作者同一 `thread` 的多条）：头部是作者 + 时间范围 + 条数，下面按时间
排一句话时间线，每条带「原帖」和可展开的「原文」；最后一条加粗，是作者最新结论。
组内只出现一次 ★↑↓，作用于整组。跨天时时间自动带日期。

三个按钮各管一件事：
- `★` 是「我感不感兴趣」，两态开关。亮了默认表示 AI 判的相关，点一下变暗＝不感兴趣；
  在「感兴趣」视图里点暗，这条挪到列表最下面，再点 ★ 放回去。
- `↑` 是该看但没进；`↓` 是不值得看，可以选原因。

---

## 6. 交付

- 聊天里发中文摘要：必看全部列出，观察档挑重点，总条数不超过 25 条。
- 说清扫描/候选/入选的真实数字，给出 HTML 绝对路径。没值得报的就直说，不要凑数。

---

## 7. 故障

| 现象 | 处理 |
|---|---|
| 400 / 401 | 检查 `--since`、list_id；凭据写在项目根 `.env` 的 `TIKHUB_TOKEN=...` |
| `Error 1010` | Cloudflare 拦非 curl 客户端，脚本固定走 curl，别改回 urllib |
| 游标重复告警 | 正常保护，停止以免重复计费 |
| 「达到页数上限」警告 | 窗口没覆盖完；调大 `--max-pages` 或缩短 `--since` 后重跑 |
| `build.py` 说没有 page-*.json | 先跑 fetch.py，或检查 `--date` |
| `render.py` 说没有 digest | 判断那步还没做 |
| 卡片是外文 | 缺 `translation`：非简体中文必须给译文 |
| 头像不显示 | pbs.twimg.com 可能被墙，不影响文字 |

TikHub 按次计费：每天时间线 2–3 次，补全文每条 1 次。`--expand-ids` 只补挑出来的，
已补过的不重复拉。不要重复拉同一页。
