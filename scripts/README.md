# scripts/

业务脚本按环节各管一段，互不调用业务逻辑；判断与翻译由 AI 子会话完成，脚本只做搬运、留痕和校验。测试统一放 `tests/`。

| 脚本 | 干什么 | 用法 |
|---|---|---|
| `common.py` | 路径常量、JSON 读写、时间转换、state、run 目录、digest 结构判断 | 被其他脚本 import，不单独运行 |
| `fetch.py` | TikHub REST → `src/data/raw/` | `python3 scripts/fetch.py` 按水位线抓时间线<br>`python3 scripts/fetch.py --expand-ids ids.txt` 只补指定帖子的全文 |
| `build.py` | raw → `src/data/structured/`：归一、去重、quote/retweet 关系抽取与合并；默认与前一天原始 timeline 条目 id 跨天去重（`--no-dedupe-prev` 关闭） | `python3 scripts/build.py --date 2026-11-24` |
| `prepare_digest.py` | structured → 来源包。默认写 run 目录 `prepare.json`（根筛输入：仅根帖正文 + 关联数量）；`--expand` 按根筛写 `expanded.json` | `python3 scripts/prepare_digest.py --date 2026-11-24`<br>`python3 scripts/prepare_digest.py --date 2026-11-24 --expand` |
| `triage.py` | 补全文判断留痕：`record` 追加每轮 `need_expand`，`ids` 导出 `tmp/ids.txt` 给 fetch | `python3 scripts/triage.py record --date 2026-11-24 --need id1,id2`<br>`python3 scripts/triage.py ids --date 2026-11-24` |
| `plan_skeleton.py` | 展开包 → `plan-input.md`（按包整理正文）+ `content-plan.draft.json`（每包一个 item 骨架） | `python3 scripts/plan_skeleton.py --date 2026-11-24` |
| `translations.py` | `extract` 从内容计划挑出需翻译帖子 → `translate-targets.json`；`merge` 把 `translations.json` 写回计划并校验归属 | `python3 scripts/translations.py extract --date 2026-11-24`<br>`python3 scripts/translations.py merge --date 2026-11-24` |
| `pipeline.py` | run 进度板：`init` / `mark` / `status`，维护 `pipeline.json` 各阶段状态与统计 | `python3 scripts/pipeline.py mark --date 2026-11-24 --stage plan --status done --stats '{"items":70}'`<br>`python3 scripts/pipeline.py status --date 2026-11-24` |
| `regress.py` | 维护后回归：复用某天原 run 的根筛/计划/译文，在隔离目录重走脚本链并检查 HTML；不碰正式 digest 与 out | `python3 scripts/regress.py --date 2026-11-24`<br>`python3 scripts/regress.py --date 2026-11-24 --run <run_id> --dir src/work/regress/test` |
| `assemble_digest.py` | 核对同一 run 的来源包 / 根筛 / 展开输入，校验内容计划，推导 root_post_ids / post_ids / content_id / group_id 后原子写 digest；`--check-plan` 只校验不写；`--plan` / `--digest-out` 指定测试产物；`--no-translations` 仅内容计划阶段放宽入选译文 | `python3 scripts/assemble_digest.py --date 2026-11-24`<br>`python3 scripts/assemble_digest.py --date 2026-11-24 --check-plan --no-translations`<br>`python3 scripts/assemble_digest.py --date 2026-11-24 --digest-out src/work/renders/2026-11-24/test-digest.json` |
| `validate_digest.py` | 校验来源包稳定、根筛覆盖、展开、内容计划、digest 与重算结果一致、渲染构造正常；`--digest` / `--plan` 可指向测试产物 | `python3 scripts/validate_digest.py --date 2026-11-24`<br>`python3 scripts/validate_digest.py --date 2026-11-24 --digest src/work/renders/2026-11-24/test-digest.json` |
| `render.py` | structured + digest → `out/` 下的 HTML 和 Markdown（兼容新内容包 / 旧单帖 digest）；`--digest` 可指向测试 digest | `python3 scripts/render.py --date 2026-11-24`<br>`XDIGEST_OUT=src/work/renders python3 scripts/render.py --date 2026-11-24 --out 2026-11-24-test` |
| `preview.py` | 起临时静态服务预览某天日报，打印本机 / 局域网地址，方便手机同一 Wi-Fi 打开；不生成、不改数据 | `python3 scripts/preview.py`<br>`python3 scripts/preview.py --date 2026-11-24 --open` |

判断那一步由 AI 完成，规则在 `src/config/judge.json`。每轮判断的中间产物写入
`src/work/runs/<date>/<run_id>/`（run_id 由 prepare 生成并记为 current）：

- `prepare.json` — 根筛输入（仅根帖正文 + `related_count`，不含关联帖 ID 清单）
- `triage.json` — 补全文判断留痕（每轮 `need_expand` + 备注）
- `root-decisions.json` — 根筛输出（`root_post_id → continue|discard`）
- `expanded.json` — 展开输入（continue 包的根帖 + 关联帖完整内容）
- `plan-input.md` / `content-plan.draft.json` — 内容计划的阅读材料与 item 骨架
- `content-plan.json` — 内容计划（AI 只写决策字段，ID 由 assemble 推导；不含译文）
- `translate-targets.json` / `translations.json` — 翻译清单与译文结果
- `pipeline.json` — 进度板（主会话只读它判断下一步）
- `acceptance.json` — 独立验收结论

最终结果写 `src/data/digest/<date>.json`（原子替换），由 `assemble_digest.py` 生成。
测试产物用 `--digest-out` / `--digest` 写到 `src/work/renders/`，不动正式数据；
维护后回归写 `src/work/regress/<date>-<HHMMSS>/`，同样不动正式数据。
各文件的字段含义见 `src/data/README.md`。

digest v2 语义：`items` 是内容项（每条围绕同一个事件/信息锚点聚合高度相关帖子，观点可以相反），
item 的短标签字段是 `title`（不再是 `topic`）；`groups` 是更高层的主题层，把多个不同内容项按
共同趋势/问题/发展方向组织起来，用 `name` 命名、用 `item_ids` 引用多个内容项，每个组至少包含
两个不同内容项。渲染器对 v2 仍回退兼容旧的 `topic` 字段。

item 评价字段的声明在 `src/schema/item-labels.json`，用户分类方向在
`src/schema/user-categories.json`；脚本执行规则在 `scripts/item_rules.py`。写
`content-plan.json` 前先读前两个 schema。
