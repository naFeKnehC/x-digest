# tmp/

运行期临时文件，全部在项目内。这里的内容原则上都可以随时删，但不要把整棵目录
当成无成本垃圾场：长期累积会有几十 MB，且历史 run / 备份偶尔要回看。

| 文件 | 谁写 | 用途 |
|---|---|---|
| `ids.txt` | AI（triage） | 待补全文的 tweet_id，一行一个，`#` 开头为注释 |
| `*.py` | AI（select） | 候选很多时批量写 digest 用的一次性脚本 |
| `serve.log` / `serve.pid` | serve.py | 本地预览服务的日志与进程号 |

不要往这里放日报或判断结果——那些分别属于 `out/` 和 `src/data/digest/`。
run 中间产物在 `src/work/runs/<date>/<run_id>/`，研究资料在 `src/docs/research/`，
虚拟环境在项目根 `.venv/`。

## 清理

用 `scripts/clean_tmp.py`，默认是 dry-run：只打印将删除的路径和释放空间；
加 `--apply --allow-real-tmp` 才真正删除真实仓库 tmp。

```bash
python3 scripts/clean_tmp.py                 # 审计，不删任何文件
python3 scripts/clean_tmp.py --apply --allow-real-tmp  # 按默认策略删除（确认真实目录）
python3 scripts/clean_tmp.py --keep-days 14  # 放宽到保留 14 天
python3 scripts/clean_tmp.py --apply --allow-real-tmp --include-backups  # 连历史备份一起清
python3 scripts/clean_tmp.py --tmp-dir /tmp/x-digest-test --apply  # 只清理指定临时目录
```

默认策略（`--keep-days 7`，按北京时间自然日）：

- `src/work/runs/<date>/`：保留最近 7 个日期目录，更早的整目录删除。只按日期目录处理，
  不单独改 `<date>/current`；删除后历史日期不再可回看。
- `tmp/` 顶层一次性文件（除白名单外的普通文件，常见如 `*.py`、`*.json`、
  `*.txt`、`*.png`、`*.log`、`*.patch`、`*.bak`）：按 mtime 保留最近 7 天。
- 永远保留：`README.md`。`__pycache__/` 和 `*.pyc` 属于缓存，直接清理；
  `.venv/`、`research/` 已迁出 tmp，不在清理范围。
- `backup*`、`audit*`、`rerun*` 这类历史备份目录：默认保留（可能用于回滚），
  只有 `--include-backups` 才按同一套规则清理。
- 安全边界：默认处理项目内 `tmp/` 与 `src/work/runs/`（`--tmp-dir` / `--runs-root` 可显式改路径）；遇到 symlink 只删链接本身，绝不跟随到目标；
  `tmp/` 或 runs 根本身是 symlink 时直接拒绝并报错。删除失败不会中断，
  最后汇总错误并以非 0 退出。
- 对真实仓库 `tmp/` 执行 `--apply` 必须显式加 `--allow-real-tmp`；库调用默认拒绝，
  避免测试或误操作直接删除真实数据。`--tmp-dir` 可指向临时目录做演练。

### 定时审计

建议每天跑一次 dry-run 看趋势，每周手动执行一次 `--apply`。脚本不会自己安装
定时任务；下面命令可自行复制到 crontab 或 launchd。

cron（`crontab -e`，路径按实际仓库改）：

```cron
# 每天 08:30 审计，只写日志不删除
30 8 * * * cd /Users/chenkefan/project/x-digest && /usr/bin/python3 scripts/clean_tmp.py >> tmp/clean-tmp.log 2>&1

# 每周日 09:00 实际清理（保留最近 7 天，不含备份）
0 9 * * 0 cd /Users/chenkefan/project/x-digest && /usr/bin/python3 scripts/clean_tmp.py --apply --allow-real-tmp >> tmp/clean-tmp.log 2>&1
```

launchd（存为 `~/Library/LaunchAgents/com.example.x-digest-clean-tmp.plist` 后
`launchctl load`；两段 `StartCalendarInterval` 分别对应每日审计与每周清理）：

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>com.example.x-digest-clean-tmp</string>
  <key>ProgramArguments</key>
  <array>
    <string>/usr/bin/python3</string>
    <string>/Users/chenkefan/project/x-digest/scripts/clean_tmp.py</string>
  </array>
  <key>WorkingDirectory</key><string>/Users/chenkefan/project/x-digest</string>
  <key>StandardOutPath</key><string>/Users/chenkefan/project/x-digest/tmp/clean-tmp.log</string>
  <key>StandardErrorPath</key><string>/Users/chenkefan/project/x-digest/tmp/clean-tmp.log</string>
  <key>StartCalendarInterval</key>
  <dict><key>Hour</key><integer>8</integer><key>Minute</key><integer>30</integer></dict>
</dict>
</plist>
```

上面只是每日审计。要每周自动 `--apply`，复制一份 plist，改 `Label`，在
`ProgramArguments` 末尾加 `<string>--apply</string>` 与
`<string>--allow-real-tmp</string>`，把 `StartCalendarInterval`
改成 `<dict><key>Weekday</key><integer>0</integer><key>Hour</key><integer>9</integer>
<key>Minute</key><integer>0</integer></dict>`，再单独 `load`。

命令里的 `/usr/bin/python3` 只是示例；macOS 自带版本可能低于项目要求的 3.10，
请换成 `which python3` 输出的实际解释器路径。cron 的 `PATH` 很短，不要依赖
shell 里临时配置的别名。

## 其他缓存

项目根的 `.pytest_cache/` 是 pytest 的运行缓存。本项目测试实际用 `unittest`
（`python3 -m unittest discover -s tests -p 'test_*.py'`），正常不会生成它；
如果曾用 pytest 跑过，可以直接删除，该目录已加入 `.gitignore`。
