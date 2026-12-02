# x-digest

每天从 X 列表抓一批帖子，由 AI 判断哪些值得看，生成中文日报和本地 HTML。

- 抓取、结构化、渲染是脚本；判断（选哪些、写摘要、翻译）由 AI 完成
- 只读：不发帖、不点赞、不关注、不修改列表
- 纯标准库，无第三方依赖，Python 3.10+

## 快速开始

```bash
cp .env.example .env        # 然后填入 TIKHUB_TOKEN，从 https://tikhub.io 获取
python3 scripts/fetch.py    # 抓取，写到 data/raw/
python3 scripts/build.py --date 2026-11-24   # 结构化，写到 data/structured/
python3 scripts/prepare_digest.py --date 2026-11-24  # 切来源包，写 tmp/runs/<date>/<run_id>/
```

然后按 `judge.json` 做判断：先按 `triage` 挑选正文不完整、需要补全文的根帖；有 ID 时补取并重跑 build / prepare，然后**回到 triage 重新粗筛**，直到没有新的待补 ID 才退出循环进入根筛（对每个来源包判 `continue|discard`，写 `root-decisions.json`），
展开后再写内容计划 `content-plan.json`，由脚本组装成最终 digest，校验并渲染：

```bash
python3 scripts/assemble_digest.py --date 2026-11-24  # 组装 data/digest/<date>.json（原子写入）
python3 scripts/validate_digest.py --date 2026-11-24
python3 scripts/render.py --date 2026-11-24
# → out/2026-11-24/2026-11-24.html 和同名 .md
```

**日报模板边界**：输出 HTML/CSS/JS 统一由 `scripts/render.py` 固定生成，不要手改 `out/`
下的 HTML、也不要在日常流程里顺带改模板。日常生成只产数据（`content-plan.json` 等），
只有用户明确要求改结构/样式时才动 `render.py`。固定的是模板与布局约定，卡片数量与
显示分支由数据驱动，随 digest 变化。

完整流程见 [SOP.md](SOP.md)，判断规则见 [judge.json](judge.json)，
各文件字段见 [data/README.md](data/README.md)。

## 看日报

直接双击 `out/<date>/<date>.html` 即可查看当天日报。

## 交给其他 AI agent 用

这套流程里「判断」这一层不绑定任何模型或客户端：只要你的 agent 能读文件、跑 shell，就能接管。
Claude Code、Codex、Cursor、自己写的 agent 都可以，前提是模型能一次读完 100+ 条帖子并逐条给结论。

第一次接管前，确认三件事：

1. 仓库已 clone，Python 3.10+ 可用，`.env` 里填好了 `TIKHUB_TOKEN`
2. `scripts/common.py` 里的 `LIST_ID` 已改成你要抓的列表
3. `judge.json` 里的关注方向已改成你自己的口味

然后把这个提示词整段发给 agent：

```text
你要接手这个仓库（x-digest），生成今天（北京时间）的 X 日报。

开场先完整读三份文件，再动手：
- SOP.md（作业规范，严格照做，不要自己发明步骤）
- judge.json（triage / root_triage / select / interest 四段判断规则 + 关注方向）
- data/README.md（structured / digest / state 的字段定义）

硬性约束：
1. 凭据在项目根 .env，不要打印、不要复制到任何其他文件。
2. 临时文件只写项目内的 tmp/，绝对不要写 /tmp 或仓库外。
3. 抓取和结构化必须用脚本；判断由你来做，不要在脚本里写启发式规则代替判断。
4. 你只写 SOP 和 data/README.md 里定义的 content-plan.json 字段，最终 digest 由 assemble_digest.py 组装，不要自己写 digest、不要填 root_post_ids/post_ids/content_id。
5. 同一天重跑不要覆盖当天主日报，渲染时用 --out <date>-<HHMM>。

执行顺序：
1. cd 到仓库根目录
2. python3 scripts/fetch.py
3. python3 scripts/build.py --date <今天>（默认与前一天原始 timeline 条目 id 跨天去重）
4. python3 scripts/prepare_digest.py --date <今天>，读 run 目录 prepare.json 的根帖（只有根帖正文 + related_count）。
5. 需要补全文时，按 triage 选正文不完整的根帖 ID 并写到 tmp/ids.txt。
6. 如有 ID，运行 python3 scripts/fetch.py --date <今天> --expand-ids tmp/ids.txt，然后重跑 build 和 prepare，**回到第 5 步重新粗筛**；ids.txt 为空（或无新 ID）才退出循环进入第 7 步。
7. 按 root_triage 对每个根帖判 continue/discard，写 run 目录 root-decisions.json（键是 root_post_id）。
8. python3 scripts/prepare_digest.py --date <今天> --expand
9. 读取 run 目录 expanded.json，按 select / interest 围绕同一事件/信息锚点聚合高度相关帖子、保留分歧，写 run 目录 content-plan.json。
10. python3 scripts/assemble_digest.py --date <今天>，组装 data/digest/<今天>.json。
11. 自检，必须输出退出码 0：
   python3 scripts/validate_digest.py --date <今天>
12. python3 scripts/render.py --date <今天>

交付格式：最后一条消息只写
- 入选 / 必看内容项数、扫描帖子数
- 必看条目标题（全部）
- HTML 绝对路径
- 遗留问题（抓取失败、仍截断的条目等）

长内容一律落盘，不要贴进对话。
```

agent 跑完后，你只需要检查 `out/<date>/<date>.html` 和它回报的数字；
如果判断口味不对，改 `judge.json` 重跑，不用改代码。

## 配置

| 项 | 说明 |
|---|---|
| `.env` 的 `TIKHUB_TOKEN` | 唯一必需的配置。也可以改用环境变量或 `~/.config/x-digest/tikhub.json` |
| `scripts/common.py` 的 `LIST_ID` | 要抓的 X 列表 id，换成你自己的 |
| `judge.json` | 判断规则和关注方向，首次使用请改成自己的口味 |
| `data/state.json` | 水位线，脚本自动维护，不要手改 |

## 目录

```
scripts/     fetch / build / prepare_digest / assemble_digest / validate_digest / render / common
data/        raw → structured → digest，外加 state
tests/       单测（合成数据，不依赖真实数据文件）
out/         生成的 HTML 和 Markdown，按日期分目录（git 忽略）
tmp/         运行期临时文件（git 忽略，只保留说明；run 中间产物在 tmp/runs/<date>/<run_id>/）
judge.json   AI 判断规则 + 关注方向
SOP.md       作业规范
```
