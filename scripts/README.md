# scripts/

五个脚本，各管一个环节，互不调用业务逻辑。

| 脚本 | 干什么 | 用法 |
|---|---|---|
| `common.py` | 路径常量、JSON 读写、时间转换、state | 被其他脚本 import，不单独运行 |
| `fetch.py` | TikHub REST → `data/raw/` | `python3 scripts/fetch.py` 按水位线抓时间线<br>`python3 scripts/fetch.py --expand-ids ids.txt` 只补指定帖子的全文 |
| `build.py` | raw → `data/structured/` | `python3 scripts/build.py --date 2026-11-24` |
| `render.py` | structured + digest → `out/` 下的 HTML 和 Markdown | `python3 scripts/render.py --date 2026-11-24` |
| `serve.py` | 本地托管页面、读写反馈、导入反馈码 | `python3 scripts/serve.py --date 2026-11-24 --no-open` |

判断那一步（选哪些、写摘要、写译文）由 AI 完成，规则在 `judge.json`，
结果写成 `data/digest/<date>.json`，没有对应脚本。

各文件的字段含义见 `data/README.md`。
