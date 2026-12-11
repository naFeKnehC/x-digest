# x-digest

每天从 X 列表抓一批帖子，由 AI 判断哪些值得看，生成中文日报和本地 HTML。

- 抓取、结构化、渲染是脚本；判断（选哪些、写摘要、翻译）由 AI 完成
- 只读：不发帖、不点赞、不关注、不修改列表
- 纯标准库，无第三方依赖，Python 3.10+

## 它怎么跑

一句话：**脚本负责搬运，AI 负责判断，浏览器负责展示**。

```
X 列表 ──fetch──▶ raw JSON ──build──▶ 结构化（帖子 + 引用/转推关系）
                                        │
                                        ▼
                              prepare 切成「来源包」（根帖 + 关联帖）
                                        │
                        ┌───────────────┴───────────────┐
                        │  AI 判断（三阶段，可自循环）   │
                        │  ① 粗筛：哪些长帖要补全文     │
                        │  ② 根筛：每个包 continue/discard│
                        │  ③ 内容计划：合并、分级、翻译  │
                        └───────────────┬───────────────┘
                                        ▼
                         assemble 组装 digest ──validate──▶ render
                                        │
                                        ▼
                     out/<日期>/<日期>.html（单文件，CSS/JS 全内联）
                                        │
                                        ▼
                          serve.py 托管（空闲 N 秒自动退出）
```

几个设计上的取舍，决定了它为什么这么简单：

- **只读**。脚本不发帖、不点赞、不改列表，所有操作都是 `GET`，删掉 token 也不会留下痕迹。
- **判断不写进代码**。哪些该看、怎么归类、哪句该翻译，全在 `src/config/judge.json` 里用提示词描述；
  改口味只改这个文件，不用碰代码。脚本里没有任何「打分」逻辑。
- **中间产物全部落盘**。`src/work/runs/<日期>/<run_id>/` 里留着补全文判断、根筛输入、展开结果、
  内容计划、译文清单和进度板（`pipeline.json`），任何一步出错都能单独重跑，不用从头抓。
- **判断与翻译分给子会话**。主会话只跑脚本、看状态和统计；每个判断阶段是独立子会话，
  只通过落盘结论文件交接，下游不继承上游的推理过程。
- **日报是一个 HTML 文件**。没有前后端分离、没有数据库，双击就能看，发到手机也能看。

## 快速开始

```bash
cp .env.example .env        # 然后填入 TIKHUB_TOKEN，从 https://tikhub.io 获取
python3 scripts/fetch.py    # 抓取，写到 src/data/raw/
python3 scripts/build.py --date 2026-11-24   # 结构化，写到 src/data/structured/
python3 scripts/prepare_digest.py --date 2026-11-24  # 切来源包，写 src/work/runs/<date>/<run_id>/
```

然后按 `SOP/daily.md` §2 的串行子会话链做判断：补全文 → 根筛 → 内容计划 → 翻译，
每一步只通过落盘文件交接。脚本负责骨架、清单、合并、校验与渲染：

```bash
python3 scripts/pipeline.py init --date 2026-11-24

# 子会话 A：补全文判断（写 triage.json；本轮无需补就 record --need ""）
python3 scripts/triage.py record --date 2026-11-24 --need ""
python3 scripts/prepare_digest.py --date 2026-11-24 --expand

python3 scripts/plan_skeleton.py --date 2026-11-24
# 子会话 B：根筛（root-decisions.json）；子会话 C：内容计划（content-plan.json）
python3 scripts/assemble_digest.py --date 2026-11-24 --check-plan --no-translations

python3 scripts/translations.py extract --date 2026-11-24
# 子会话 D：翻译（translations.json）
python3 scripts/translations.py merge --date 2026-11-24

python3 scripts/assemble_digest.py --date 2026-11-24  # 组装 src/data/digest/<date>.json（原子写入）
python3 scripts/validate_digest.py --date 2026-11-24
python3 scripts/render.py --date 2026-11-24
# → out/2026-11-24/2026-11-24.html 和同名 .md
# 子会话 E：独立验收（acceptance.json）
```

**日报模板边界**：输出 HTML/CSS/JS 统一由 `scripts/render.py` 固定生成，不要手改 `out/`
下的 HTML、也不要在日常流程里顺带改模板。日常生成只产数据（`content-plan.json` 等），
只有用户明确要求改结构/样式时才动 `render.py`。固定的是模板与布局约定，卡片数量与
显示分支由数据驱动，随 digest 变化。

完整流程见 [SOP/daily.md](SOP/daily.md)，判断规则见 [src/config/judge.json](src/config/judge.json)，
各文件字段见 [src/data/README.md](src/data/README.md)。

## 看日报

直接双击 `out/<date>/<date>.html` 即可查看当天日报。把 HTML 文件直接传到手机（AirDrop、微信文件传输等）
再用浏览器打开同样可行。

### 手机预览（同一 Wi-Fi）

手机访问不了 Mac 的 `127.0.0.1`，用预览脚本起一个临时静态服务：

```bash
python3 scripts/preview.py                      # 默认取 out/ 下最新日期
python3 scripts/preview.py --date 2026-12-03    # 指定日期
python3 scripts/preview.py --open               # 顺手用本机浏览器打开
```

终端会打印本机地址和局域网地址（如 `http://192.168.16.142:8766/2026-12-03.html`）。
手机连同一个 Wi-Fi，打开**局域网地址**；不要用 `127.0.0.1`，那指向手机自己。
端口默认 8766，被占用时自动向后找；`--bind` 改成 `127.0.0.1` 则只监听本机。
装了 `qrcode`（可选，不是必需依赖）会额外打印终端二维码，没装直接跳过。
看完 `Ctrl-C` 结束，这是临时进程，不常驻。

## 交给其他 AI agent 用

这套流程里「判断」这一层不绑定任何模型或客户端：只要你的 agent 能读文件、跑 shell、改 JSON，
就能接管。Claude Code、Codex、Cursor、自己写的 agent 都可以，前提是模型能一次读完 100+ 条帖子
并逐条给结论。

### 接管前只需要准备三样

| 准备项 | 说明 |
|---|---|
| **仓库 + Python** | `git clone` 后确认 `python3 --version` ≥ 3.10，零第三方依赖 |
| **TikHub token** | 写到项目根 `.env` 的 `TIKHUB_TOKEN=...`（`.env` 已在 `.gitignore` 里，不会被提交） |
| **X 列表** | 改 `scripts/common.py` 的 `LIST_ID`，换成你自己的列表 id |

选择性地，把 `src/config/judge.json` 的关注方向改成自己的口味——这一步可以等跑过一两次再调。

### 三种用法

**① 一次性跑一天**：把下面的提示词整段发给 agent。

**② 每天定时跑**：让 agent 用定时任务工具（T3 Code 的 `schedule_task`、cron、launchd 都行）
在固定时间执行同一段提示词。关键是把「今天」交给 agent 自己用北京时间算，不要把日期写死在提示词里，
否则第二天会重复抓昨天的数据。

**③ 给它一个每日自动改标题的任务**（可选）：如果宿主支持会话重命名，可以在提示词最前面加一条
「开工先把自己改名为 `每日精选-<M月D日>`」，这样历史会话不会一天天堆成同名。

然后把这个提示词整段发给 agent：

```text
你要接手这个仓库（x-digest），生成今天（北京时间）的 X 日报。

开场先完整读三份文件，再动手：
- SOP/daily.md（作业规范，严格照做，不要自己发明步骤）
- src/config/judge.json（triage / root_triage / select / interest 四段判断规则 + 关注方向）
- src/data/README.md（structured / digest / state 的字段定义）

硬性约束：
1. 凭据在项目根 .env，不要打印、不要复制到任何其他文件。
2. 临时文件只写项目内的 tmp/，绝对不要写 /tmp 或仓库外。
3. 抓取和结构化必须用脚本；判断由你来做，不要在脚本里写启发式规则代替判断。
4. 你只写 SOP 和 src/data/README.md 里定义的 content-plan.json 字段，最终 digest 由 assemble_digest.py 组装，不要自己写 digest、不要填 root_post_ids/post_ids/content_id。
5. 用户说「重新生成」就覆盖同日 digest 与 out/；说「测试」才隔离：assemble 用
   `--digest-out src/work/renders/<date>/test-digest.json`，validate 用 `--digest` 指同一文件，
   render 用 `XDIGEST_OUT=src/work/renders ... --out <date>-test`，不动正式数据。

执行顺序（主会话只编排；判断、翻译、验收各起独立子会话，只交接落盘文件）：
1. cd 到仓库根目录
2. python3 scripts/fetch.py
3. python3 scripts/build.py --date <今天>（默认与前一天原始 timeline 条目 id 跨天去重）
4. python3 scripts/prepare_digest.py --date <今天>；python3 scripts/pipeline.py init --date <今天>
5. 起子会话 A 补全文：读 run 目录 prepare.json 的根帖，按 triage 用
   python3 scripts/triage.py record --date <今天> --need id1,id2 留痕；
   有待补就 python3 scripts/triage.py ids --date <今天>，
   再 fetch.py --expand-ids tmp/ids.txt → build → prepare 重建，回子会话 A 复核；
   某轮 --need "" 即结束。完成后 pipeline.py mark --stage triage --status done。
6. python3 scripts/prepare_digest.py --date <今天> --expand
7. 起子会话 B 根筛：按 root_triage 写 run 目录 root-decisions.json（键是 root_post_id）；
   完成后 pipeline.py mark --stage root_triage --status done。
8. python3 scripts/plan_skeleton.py --date <今天>（生成 plan-input.md 与草稿）
9. 起子会话 C 内容计划：读 plan-input.md / content-plan.draft.json，按 select / interest
   写 run 目录 content-plan.json（只写决策字段，不写译文）。
   item 评价声明在 src/schema/item-labels.json，用户分类方向在 src/schema/user-categories.json；
   脚本执行规则在 scripts/item_rules.py，写 plan 前先读前两个 schema。
   自检：python3 scripts/assemble_digest.py --date <今天> --check-plan --no-translations
10. python3 scripts/translations.py extract --date <今天>
11. 起子会话 D 翻译：只翻 translate-targets.json 里的 tweet_id，写 translations.json；
    简体中文和纯转推不在清单里，不要补翻、不要用原文冒充译文。
12. python3 scripts/translations.py merge --date <今天>
13. python3 scripts/assemble_digest.py --date <今天> --check-plan；
    通过后再运行 python3 scripts/assemble_digest.py --date <今天>，组装 src/data/digest/<今天>.json。
14. 自检，必须输出退出码 0：python3 scripts/validate_digest.py --date <今天>
15. python3 scripts/render.py --date <今天>
16. 起子会话 E 独立验收：读 validate 输出、渲染统计与 content-plan，写 acceptance.json；
    FAIL 交回对应子会话重做，不跳过。
17. 起或复用本地页面服务：
   - 先 curl -s "http://127.0.0.1:8766/" 有响应就复用；
   - 否则在项目根执行
     nohup python3 scripts/serve.py --date <今天> --no-open --idle-timeout 14400 > tmp/serve.log 2>&1 & disown
     再读 tmp/serve.log 拿实际端口（8766 被占会自动往后找）。

交付格式：最后一条消息只写
- 入选 / 必看内容项数、扫描帖子数
- 必看条目标题（全部）
- HTML 绝对路径 + 页面地址
- 遗留问题（抓取失败、仍截断的条目等）

长内容一律落盘，不要贴进对话。
```

### 定时任务的提示词模板

在每日固定时间跑，提示词只需要一句话加几条约束：

```text
执行 x-digest 每日流程（北京时间）。

先读 SOP/daily.md 和 src/config/judge.json，严格按流程执行，不要自己发明步骤。
临时文件只写项目内的 tmp/，不要写 /tmp。
「今天」用北京时间现算，不要用昨天或写死的日期。

1. digest 顶层必须写 brief：2–3 句当天导读，点出主线、值得深读的、待观察的，不要复述单条摘要。
2. 渲染完成后确保本地页面服务可用，并给出页面地址。
3. 交付只写结论摘要、必看标题、页面地址、遗留问题；长内容落盘。
```

agent 跑完后，你只需要检查 `out/<date>/<date>.html` 和它回报的数字；
如果判断口味不对，改 `src/config/judge.json` 重跑，不用改代码。

### 接手的 agent 需要知道的三个坑

- **跨天去重**：`build.py` 默认按「前一天原始 timeline 条目 id」去重，所以补跑历史日期时
  要加 `--no-dedupe-prev`，否则会把当天的帖子误当成重复项跳过。
- **同日重新生成 vs 测试**：用户说「重新生成」就直接覆盖同日 digest 与 `out/`；
  说「测试」才写 `src/work/renders/`（assemble `--digest-out`、validate `--digest`、
  `XDIGEST_OUT=src/work/renders` + `--out <date>-test`），不动正式数据。
- **改完先回归**：动过脚本、模板或流程后，先跑
  `python3 scripts/regress.py --date <最近有完整 run 的日期>`，用历史数据在隔离目录重走一遍，
  HTML 正常再生成当天正式日报。

## 配置

### 普通人第一次用：三步

不用懂代码，按顺序做完这三步就能每天收到日报。

**第一步：拿一个 TikHub token**

打开 <https://tikhub.io> 注册，在控制台的 API Keys 里复制 token。
这个 token 只用来读 X 的公开数据，按调用次数计费；每天跑一次通常是个位数到十几次调用。

把 token 写进项目根的 `.env`（没有就从 `.env.example` 复制一份）：

```
TIKHUB_TOKEN=你的token
```

**第二步：提供一个你想看的 X 列表**

在 X 里建一个 List，把想关注的人加进去，然后从浏览器地址栏复制列表 id：

```
https://x.com/i/lists/2103886083142660364
                        ^^^^^^^^^^^^^^^^^^^ 这一串
```

把它填进 `scripts/common.py` 的 `LIST_ID`。注意不是用户名，是列表 id。

**第三步：把任务交给 agent，并让它每天定时跑**

对 agent 说：

```text
把这个仓库（x-digest）接管下来，每天北京时间早上 8 点生成一份中文日报。

先读 README 的「交给其他 AI agent 用」一节，按里面的提示词执行。
用定时任务工具每天固定时间跑，日期要用北京时间现算。
```

agent 会自己读 SOP、跑脚本、做判断、渲染页面。你只需要在它跑完后看 `out/<日期>/<日期>.html`。

### 配置项一览

| 项 | 必填 | 说明 |
|---|---|---|
| `.env` 的 `TIKHUB_TOKEN` | ✅ | 唯一必需的凭据。也可用环境变量或 `~/.config/x-digest/tikhub.json` |
| `scripts/common.py` 的 `LIST_ID` | ✅ | 要抓的 X 列表 id（不是用户名） |
| `src/config/judge.json` | 建议 | 判断规则和关注方向，改成自己的口味后日报会明显更贴合 |
| `src/data/state.json` | 自动 | 水位线，脚本维护，不要手改 |

## 目录

```
scripts/         fetch / build / prepare_digest / assemble_digest / validate_digest / render / serve / preview / common
src/data/        raw → structured → digest，外加 state
src/config/      judge.json（AI 判断规则 + 关注方向）
src/schema/      item-labels / user-categories
src/work/runs/   每轮判断的中间产物（<date>/<run_id>/）
src/docs/        研究资料与流程图
src/backup/      历史备份
tests/           单测（合成数据，不依赖真实数据文件）
out/             正式日报 HTML 和 Markdown，按日期分目录（git 忽略）
tmp/             一次性草稿与 serve 日志（git 忽略，只保留说明）
SOP/daily.md     作业规范
```

`tmp/` 会长期累积，定期执行 `python3 scripts/clean_tmp.py` 审计；确认后加
`--apply --allow-real-tmp` 清理（默认保留最近 7 天；备份目录需额外加
`--include-backups`）。完整策略和
cron / launchd 示例见 `tmp/README.md`。

## 页面服务

`scripts/serve.py` 只做一件事：把当天渲染好的 HTML 发给浏览器。

```bash
python3 scripts/serve.py --date 2026-12-06 --no-open --idle-timeout 14400
```

- 只监听 `127.0.0.1`，默认端口 8766，被占用时自动往后找并在日志里写明实际端口。
- `--idle-timeout` 按「最后一次请求」计时，连续 4 小时无人访问会自行退出并清理 pid；
  不传则一直常驻。
- 页面响应头是 `no-cache, must-revalidate`：内容每次都跟服务端校验，但页面仍能进浏览器的
  bfcache，所以切到别的标签再切回来不会整页重载。
- 页面状态（当前 Tab、分类筛选、每个 Tab 的滚动位置）存在浏览器 `localStorage`，
  按日期分 key，只保留最近 7 天。跨浏览器或跨端口不共享，这是浏览器的同源策略，不是 bug。

想在手机上直接看，用 `scripts/preview.py`（见上文「手机预览」），它会监听局域网地址。
