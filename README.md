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
```

然后把 `data/structured/<date>.json` 的 `candidates` 交给 AI，按 `judge.json` 判断，
结果写成 `data/digest/<date>.json`，最后渲染：

```bash
python3 scripts/render.py --date 2026-11-24
# → out/2026-11-24.html 和 out/2026-11-24.md
```

完整流程见 [SOP.md](SOP.md)，判断规则见 [judge.json](judge.json)，
各文件字段见 [data/README.md](data/README.md)。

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
- judge.json（triage / select / interest 三段判断规则 + 关注方向）
- data/README.md（structured / digest / state 的字段定义）

硬性约束：
1. 凭据在项目根 .env，不要打印、不要复制到任何其他文件。
2. 临时文件只写项目内的 tmp/，绝对不要写 /tmp 或仓库外。
3. 抓取和结构化必须用脚本；判断由你来做，不要在脚本里写启发式规则代替判断。
4. digest 只写 SOP 和 data/README.md 里定义的字段，不要自造字段。
5. 同一天重跑不要覆盖当天主日报，渲染时用 --out <date>-<HHMM>。

执行顺序：
1. cd 到仓库根目录，mkdir -p tmp
2. python3 scripts/fetch.py
3. python3 scripts/build.py --date <今天>
4. 读 data/structured/<今天>.json 的 candidates 和 posts，按 judge.json 的 triage
   规则挑出值得补全文的 id，一行一个写进 tmp/ids.txt
5. python3 scripts/fetch.py --expand-ids tmp/ids.txt
6. 再跑一次 build（补全后的正文会进结构化数据）
7. 按 judge.json 的 select 和 interest 规则逐条判断，结果写成
   data/digest/<今天>.json，顶层只有 items
8. 自检覆盖率，必须输出「漏判 0 多出 0」：
   python3 -c "import json;c=set(json.load(open('data/structured/<今天>.json'))['candidates']);i={x['tweet_id'] for x in json.load(open('data/digest/<今天>.json'))['items']};print('漏判',len(c-i),'多出',len(i-c))"
9. python3 scripts/render.py --date <今天>

交付格式：最后一条消息只写
- 入选 / 必看数量、扫描和候选条数
- 必看条目标题（全部）
- HTML 绝对路径
- 遗留问题（抓取失败、仍截断的条目等）

长内容一律落盘，不要贴进对话。
```

agent 跑完后，你只需要检查 `out/<date>.html` 和它回报的数字；
如果判断口味不对，改 `judge.json` 重跑，不用改代码。

## 配置

| 项 | 说明 |
|---|---|
| `.env` 的 `TIKHUB_TOKEN` | 唯一必需的配置。也可以改用环境变量或 `~/.config/x-digest/tikhub.json` |
| `scripts/common.py` 的 `LIST_ID` | 要抓的 X 列表 id，换成你自己的 |
| `judge.json` | 判断规则和关注方向，首次使用请改成自己的口味 |
| `data/state.json` | 水位线、已报 id、反馈，脚本自动维护，不要手改 |

## 目录

```
scripts/     fetch / build / render / serve / common
data/        raw → structured → digest，外加 state
out/         生成的 HTML 和 Markdown（git 忽略）
tmp/         运行期临时文件（git 忽略，只保留说明）
judge.json   AI 判断规则 + 关注方向
SOP.md       作业规范
```
