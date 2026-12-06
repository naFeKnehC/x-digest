# scripts/

七个业务脚本加一个预览脚本，各管一个环节，互不调用业务逻辑。测试统一放 `tests/`。

| 脚本 | 干什么 | 用法 |
|---|---|---|
| `common.py` | 路径常量、JSON 读写、时间转换、state、run 目录、digest 结构判断 | 被其他脚本 import，不单独运行 |
| `fetch.py` | TikHub REST → `data/raw/` | `python3 scripts/fetch.py` 按水位线抓时间线<br>`python3 scripts/fetch.py --expand-ids ids.txt` 只补指定帖子的全文 |
| `build.py` | raw → `data/structured/`：归一、去重、quote/retweet 关系抽取与合并；默认与前一天原始 timeline 条目 id 跨天去重（`--no-dedupe-prev` 关闭） | `python3 scripts/build.py --date 2026-11-24` |
| `prepare_digest.py` | structured → 来源包。默认写 run 目录 `prepare.json`（根筛输入：仅根帖正文 + 关联数量）；`--expand` 按根筛写 `expanded.json` | `python3 scripts/prepare_digest.py --date 2026-11-24`<br>`python3 scripts/prepare_digest.py --date 2026-11-24 --expand` |
| `assemble_digest.py` | 核对同一 run 的来源包 / 根筛 / 展开输入，校验内容计划，推导 root_post_ids / post_ids / content_id / group_id 后原子写 digest | `python3 scripts/assemble_digest.py --date 2026-11-24` |
| `validate_digest.py` | 校验来源包稳定、根筛覆盖、展开、内容计划、digest 与重算结果一致、渲染构造正常 | `python3 scripts/validate_digest.py --date 2026-11-24` |
| `render.py` | structured + digest → `out/` 下的 HTML 和 Markdown（兼容新内容包 / 旧单帖 digest） | `python3 scripts/render.py --date 2026-11-24` |
| `preview.py` | 起临时静态服务预览某天日报，打印本机 / 局域网地址，方便手机同一 Wi-Fi 打开；不生成、不改数据 | `python3 scripts/preview.py`<br>`python3 scripts/preview.py --date 2026-11-24 --open` |

判断那一步由 AI 完成，规则在 `judge.json`。每轮判断的中间产物写入
`tmp/runs/<date>/<run_id>/`（run_id 由 prepare 生成并记为 current）：

- `prepare.json` — 根筛输入（仅根帖正文 + `related_count`，不含关联帖 ID 清单）
- `root-decisions.json` — 根筛输出（`root_post_id → continue|discard`）
- `expanded.json` — 展开输入（continue 包的根帖 + 关联帖完整内容）
- `content-plan.json` — 内容计划（AI 只写决策字段，ID 由 assemble 推导）

最终结果写 `data/digest/<date>.json`（原子替换），由 `assemble_digest.py` 生成。
各文件的字段含义见 `data/README.md`。

digest v2 语义：`items` 是内容项（每条围绕同一个事件/信息锚点聚合高度相关帖子，观点可以相反），
item 的短标签字段是 `title`（不再是 `topic`）；`groups` 是更高层的主题层，把多个不同内容项按
共同趋势/问题/发展方向组织起来，用 `name` 命名、用 `item_ids` 引用多个内容项，每个组至少包含
两个不同内容项。渲染器对 v2 仍回退兼容旧的 `topic` 字段。
