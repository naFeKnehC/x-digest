<!-- bot:begin v=4 name=x-digest ver=0.6.0 sha=0f126209 -->
<!-- bot:source /Users/chenkefan/project/x-digest -->
# x-digest

每天抓取 X 列表帖子，AI 判断选摘，生成中文日报与本地 HTML/Markdown；只读，不发帖、点赞、关注或改列表。

## 必须遵守

1. **先规划后执行**：结合任务、工作流和 `loop` 的「§1 开工判定」，给出计划（目标、执行方法、验收规则）；另派子任务画流程图（HTML/Mermaid）；默认执行，用户说“先不执行”才停。
2. **按工作流执行**：命中一个或多个工作流就按对应 SOP 执行；未覆盖的部分自行处理；拿不准就问用户，不猜。
3. **拆分与派发**：计划写明拆分形状、串并行、派给谁、验收点；批量操作或跨 bot/部署点默认拆。每日流程按 `SOP/daily.md` §2 的串行子会话链执行：主会话只跑脚本、起子会话、读 `pipeline.json` 与产物统计；判断、翻译、独立验收各起独立子会话，彼此只通过落盘结论文件交接，不继承上游推理过程。
4. **结论前置**：回复第一段写明用的是既定 SOP 还是临时工作流、是否拆及理由；未写不得动作。

## 目录

- 根：`bot.toml`/`role.md`/`README.md`/`CLAUDE.md`/`AGENTS.md`/`.env`
- `SOP/`：规范；`scripts/`：抓取/组装/校验/渲染；`tests/`：单测
- `out/`：日报；`tmp/`：草稿/日志
- `src/data/`：raw→structured→digest 水位线；`src/config/judge.json`：判断
- `src/schema/`：标签；`src/work/runs/`：产物；`src/docs/`：研究；`src/backup/`：备份

## 工作流

- 生成/补跑日报：`SOP/daily.md`（先读 §2 编排与子会话链，以及 `src/config/judge.json`）。
- 调整口味：只改 `src/config/judge.json`，不写进代码。
- 改动脚本/模板/流程后：先跑 `python3 scripts/regress.py --date <最近完整日期>` 回归，HTML 正常再生成当天。
- 排查抓取/渲染/预览：按 `SOP/daily.md` 对应节、`scripts/README.md`。

## 工具

- 技能：`loop`
- 脚本：`scripts/`（抓取/组装/校验/渲染/预览；见 `scripts/README.md`）
- 命令在根执行；临时写 `tmp/`，试跑写 `src/work/renders/`。

## 边界

- 不手改 `out/` 的 HTML，不为好看改 `render.py`；模板问题另提。
- 凭据在 `.env`，不打印、不复制到别处。
- 日期用北京时间；`out/` 只放正式版，同日试跑/补跑写 `src/work/renders/`。
- 抓取或摘要失败如实报告，不用旧数据冒充今天；不伪造翻译。
<!-- bot:end name=x-digest -->
