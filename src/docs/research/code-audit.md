# x-digest 代码审查（只读）

审查范围：`scripts/` 全量、`tests/`、根目录 `judge.json` / `SOP.md` / `README.md` / `.gitignore`。
不含 `data/`、`out/`（运行产物）。
基线：当前工作树，`python3 -m unittest discover -s tests` 共 **104 个测试全过**。
所有建议均为「删几行 / 合并几行 / 补一行异常」级别，不含架构调整。

---

## 1. 死代码（定义了但没有任何调用方）

> 方法：AST 扫全仓（排除 data/out/tmp/_backup）的顶层函数/常量引用；对 render 的 VM 字段逐个反查读取点。

### 1.1 `scripts/common.py:144` `to_int()`
- **现状**：定义了但仓内无任何引用；只有 `_backup/2026-11-24-v2/scripts/ingest.py`（已忽略、不被任何脚本读取）用过。
- **影响**：死函数，约 7 行。
- **建议**：删除 `to_int`。
- **风险**：低。
- **验证**：`python3 -m unittest discover -s tests`。

### 1.2 `scripts/fetch.py:37` `TRUNCATED_EN_MIN = 270`
- **现状**：常量无引用；旧版 `_backup/.../fetch.py` 里才有使用（`return len(text) >= TRUNCATED_EN_MIN ...`）。现行截断判定已改为 `common.looks_truncated`（只看省略号）。
- **影响**：孤立的遗留常量。
- **建议**：删除该行。
- **风险**：低。
- **验证**：`python3 -m unittest discover -s tests`。

### 1.3 `scripts/validate_digest.py:166-172` `check_digest()`
- **现状**：`run()` 在 265/272 行直接调用 `check_content_digest` / `check_legacy_digest`，`check_digest` 无任何调用方（tests 也没用）。
- **影响**：一个分派函数成为死代码。
- **建议**：删除 `check_digest`。
- **风险**：低。
- **验证**：`python3 -m unittest discover -s tests`。

### 1.4 `scripts/validate_digest.py:49-53` `is_content_digest()`
- **现状**：函数体是「先判 `schema_version=='2'`，再 `return common.is_content_digest(digest)`」，而 `common.is_content_digest`（`common.py:228`）内部**已经**包含同一判断，等于重复了一次。
- **影响**：多一层无意义的包装 + 重复判断。
- **建议**：删除本地包装，文件内直接调用 `common.is_content_digest`（替换 170、244 行）。
- **风险**：低（逻辑等价）。
- **验证**：`python3 -m unittest discover -s tests`；`python3 scripts/validate_digest.py --date 2026-12-06`。

### 1.5 `scripts/serve.py:56` / `:178` `Handler.date`
- **现状**：类属性 `date: str = ""` 与 `Handler.date = date` 均无读取点（全文件只有 `self.html_path` 被读；`serve()` 的 `date` 参数本身另用于 `_existing_instance`/`_write_pid`）。
- **影响**：两行无效赋值 + 一个无效类属性。
- **建议**：删掉类属性 `date` 与 `Handler.date = date`（保留函数参数 `date`）。
- **风险**：低。
- **验证**：`python3 -m unittest tests.test_serve -v`。

### 1.6 `scripts/render.py` 里构造了但从不被读取的 VM 字段
逐项确认过「无任何读取点」的字段：

| 位置 | 字段 | 证据 |
|---|---|---|
| `render.py:664` | `make_card` 的 `"short": short` | 无 `get("short")` / `["short"]` 读取 |
| `render.py:638,670` | `make_card` 的 `script` 局部变量与 `"script":` | 仅赋值，无读取 |
| `render.py:1009` | `make_source_entry` 的 `"created_at"` | 来源渲染只用 `time_local` / `body` / `url` |
| `render.py:1011` | `make_source_entry` 的 `"text"` | 只用 `body` |
| `render.py:1015` | `make_source_entry` 的 `"target_id"` | 关系树重建直接读 structured，不读 source entry |
| `render.py:1016` | `make_source_entry` 的 `"script"` | 无读取 |
| `render.py:1083` | `build_source_tree` 返回的 `"order"` | 无 `tree["order"]` 读取 |
| `render.py:1270,1351` | stats 的 `"generated_at"` | tests 只在 fixture 里写 `""`，无断言读取 |
| `render.py:1354-1357` | stats 的 `"raw_entries"` / `"retweets"` / `"replies"` | 页面/页脚/markdown 都不读（`candidates` 另说，见下） |

- **影响**：约 10 行无效数据，`generated_at` 还让 `build_view` 引入不必要的时间依赖。
- **建议**：逐项删除。注意 `"candidates"` **保留**——legacy 统计行（1869-1870、1959-1960、2008-2009）真的读它。`make_card` 的局部 `short` 保留（641/643 行用它决定是否写 summary），只删 `"short":` 那个字典项。
- **风险**：低（纯 VM 输出字段，无渲染/测试读取）。
- **验证**：`python3 -m unittest discover -s tests`；`python3 scripts/render.py --date 2026-12-06 --out audit-check` 后目测 `out/2026-12-06/audit-check.html` 与改动前 diff 为空。

### 1.7 `scripts/render.py` 的 `area` 整条管道
- **现状**：`make_card(..., area)`（633）→ `"area": area`（651）→ `merge_group` `latest["area"]`（836）→ `build_group_block` `best.get("area")`（938）→ `make_content_card(..., area)`（1090）→ `"area": area`（1109）→ `build_content_group_block` `best.get("area")`（1167）；`blocks(items_, area)`（1335）一路传 `"must"/"maybe"/"mine"/"excluded"/"all"`。
- **影响**：没有任何渲染函数读取 `area`，整条参数/字段链是死数据（约 8 处）。
- **建议**：删 `area` 参数与 `"area"` 字段（`make_card`、`make_content_card`、`blocks` 签名及 2 处调用）。
- **风险**：低（仅 VM 内部流转，无 HTML/MD/测试读取；`test_group_header.py:34` 手写 `"area"` 只是多余键，删不删都不影响）。
- **验证**：同上全量测试 + `test_group_header`。

### 1.8 `scripts/prepare_digest.py:218` stats 的 `"roots"`
- **现状**：`"roots": len(groups)` 与 `"packages": len(groups)` 完全同值；`stats` 只被 `_run_prepare` 打印 `posts/packages/with_related/single`，`roots` 无人读。
- **影响**：一行冗余统计键。
- **建议**：可删；但见风险说明。
- **风险**：**中**。`assemble_digest.validate_run_inputs` 用 `prepared != expected_prepare` **逐字段比对**落盘的 `prepare.json`（`assemble_digest.py:82-84`），删键会让历史 run 的 prepare.json 与重算结果不一致，`--run` 复跑历史 run 时会报 FAIL。
- **验证**：`python3 scripts/validate_digest.py --date 2026-12-06 --run <当前 run>`；再抽一个历史日期（如 2026-12-01 的 run）验证。若不想动历史 run，建议**不删**。

---

## 2. 重复逻辑（可抽出来共用，行为不变）

### 2.1 `resolve_run_id()` 在三个脚本里三份拷贝
- **位置**：`prepare_digest.py:354`、`assemble_digest.py:442`、`validate_digest.py:226`。
- **现状**：三份实现逐字相同（`getattr(args,"run",None)` 或 `common.current_run_id(date)`）。
- **建议**：提到 `common.py` 一个 `resolve_run_id(date, run=None)`，三处改为调用。
- **风险**：低。
- **验证**：全量测试 + 任一日期跑一遍 `prepare/assemble/validate`。

### 2.2 `_load_structured()` 两份拷贝
- **位置**：`prepare_digest.py:297-303`、`assemble_digest.py:414-420`。
- **现状**：函数体完全相同（缺文件打印同一条提示）。
- **建议**：合并为 `common.load_structured(date)` 或复用 `prepare_digest._load_structured`。
- **风险**：低。
- **验证**：全量测试；`python3 scripts/assemble_digest.py --date 不存在的日期` 看提示不变。

### 2.3 `page_path()` / `html_path()` 同体
- **位置**：`serve.py:39-41` 与 `preview.py:37-38`，都是 `os.path.join(common.OUT_DIR, date, f"{date}.html")`。
- **建议**：放进 `common.html_path(date)`，两处调用。
- **风险**：低。
- **验证**：`python3 -m unittest tests.test_serve -v`；手动 `python3 scripts/preview.py --date 2026-12-06` 能起服务。

### 2.4 `collect_categories` 里重写了 `category_of`
- **位置**：`render.py:714` `cat = (group.get("category") or "").strip() or "其他"`，与 `category_of()`（677-679）相同。
- **建议**：改为 `cat = category_of(group)`。
- **风险**：低。
- **验证**：`python3 -m unittest tests.test_category -v`。

### 2.5 tests 里 `mk_post` / `mk_structured` / `mk_plan` 三份近似实现
- **位置**：`tests/test_category.py:24-45`、`tests/test_digest_flow.py:24-50`、`tests/test_render_fold.py:20-29`。
- **现状**：字段集合基本一致，默认值不同（date、lang/script、author 名）。
- **建议**：可抽到 `tests/_fixtures.py`；但默认值差异需要保留参数，属「可做可不做」。
- **风险**：中（测试辅助，改动面大、收益小；**本轮不建议动**，仅记录）。
- **验证**：若做，`python3 -m unittest discover -s tests`。

---

## 3. 无用资源（文件 / 样式 / 配置）

### 3.1 根目录 `workflow*.html` 的引用关系（按要求核实）
- `workflow-user.html`（未跟踪，`git status` 显示 `??`）：**没有被任何文档、脚本、测试引用**；它自己反过来链接 `workflow.html`（`workflow-user.html:320`）。
- `workflow.html`：只被 `workflow-user.html:320` 链接；由 `scripts/build_workflow.py` 生成（`HTML_PATH`）。
- `workflow.mmd`：只被 `scripts/build_workflow.py:25` 读取。
- `scripts/build_workflow.py`：**README / SOP / scripts/README 都没有提到它**；`--check` 可正常通过（已实测）。
- **结论**：三者是「自成一体但入口不透明」的一组——入口是未跟踪的 `workflow-user.html`；而 `workflow.html` 被 `README.md:245` 的目录清单遗漏。
- **建议**：三选一 —— ①把 `workflow-user.html` 纳入 git 并在 README 加一句入口；②删掉 `workflow-user.html` 及整套图；③保持现状但至少在 README 目录里补一行。不建议审查阶段直接删。
- **补充**：脚本自身不依赖 `workflow.html`，`build_workflow.py` 在 `--check` 时若缺失 `workflow.html` 会报错；真正唯一「无人引用」的是 `workflow-user.html`。
- **风险**：低（不删就不影响任何流程）。
- **验证**：`python3 scripts/build_workflow.py --check`。

### 3.2 `scripts/render.py:52` `.meta{}` 样式
- **现状**：CSS 里定义了 `.meta`，但全仓没有 `class="meta"` 的产出点。
- **建议**：删除这一条 CSS。
- **风险**：低。
- **验证**：`python3 -m unittest discover -s tests`；渲染后页面 diff 无变化。

### 3.3 `scripts/render.py:87` `.cat-section[hidden]{display:none}`
- **现状**：第 77 行已有全局 `[hidden]{display:none !important}`，该条完全被覆盖。
- **建议**：删除 87 行。
- **风险**：低。
- **验证**：`tests.test_category`（分类筛选相关断言）。

### 3.4 `.gitignore:12` `data/roster/`
- **现状**：仓库已无 `data/roster/` 目录、无任何代码/文档引用 `roster`；`out/README.md` 里的 `people-<date>.md`（每周名单扫描）也无脚本产出。属已移除功能（914c449 一提交范围内）的残留忽略规则。
- **建议**：删除该行（连同第 3.6 的 members 端点一起判断）。
- **风险**：低。
- **验证**：`git status --ignored | grep roster` 无输出（当前已无该目录）。

---

## 4. 安全 / 健壮性小问题（改动小、风险低）

### 4.1 `scripts/render.py:563-569` `window_label()` 漏了 `AttributeError`（真实潜在崩溃）
- **现状**：`except (TypeError, KeyError, ValueError)`；但 `common.iso_to_dt(None)` 抛的是 `AttributeError: 'NoneType' object has no attribute 'replace'`。已实测 `render.window_label({"start": None, "end": None})` **直接抛异常**。
- **触发路径**：`build.py:313` 在「筛选后 timeline 为空」时把 `window.start/end` 置 `None`；此时 `window` 仍是**真值 dict**，`render_html`（1866）的 `if vm.get("window")` 成立 → 调用 `window_label` → 渲染崩溃。典型场景：当天全部 timeline 条目都被跨天去重（同日/次日重跑）。
- **建议**：`except` 增加 `AttributeError`，或在函数开头 `if not (window.get("start") and window.get("end")): return ""`。
- **风险**：低（只加一个异常类型/早退，不影响正常路径）。
- **验证**：`python3 -c` 直接调 `window_label({"start":None,"end":None})` 应返回 `""`；补一条单测；全量测试。

### 4.2 `scripts/fetch.py:241` `--expand-ids` 读文件未处理不存在
- **现状**：`open(args.expand_ids)` 裸调用，文件不存在时抛 `FileNotFoundError` 的完整 traceback，而不是和其它分支一致的「抓取失败：…」提示。
- **建议**：`try/except OSError` 后打印中文提示并 `return 1`（与 236-240 行风格一致）。
- **风险**：低。
- **验证**：`python3 scripts/fetch.py --expand-ids /tmp/不存在.txt` 看退出码 1 且有中文提示。

### 4.3 `scripts/serve.py:115` / `:154` 异常里 `int(rec["pid"])` 的 `TypeError` 已被覆盖
- **现状**：已包含 `TypeError`，没问题；此处仅记录核对结论——**这一类未发现其它问题**。

---

## 5. 可安全删除的兼容层（含「不能删」的证据）

### 5.1 `scripts/serve.py:77-78` 与 `:241-244` 旧扁平布局 `out/<date>.html` 回退
- **依据**：输出目录结构自 914c449（2026-12-02）起为 `out/<date>/<date>.html`；当前 `out/` 下**没有**任何扁平 `<date>.html`（`ls out/*.html` 为空），SOP/README 也只描述新结构。`preview.py` 早已只认新结构，只有 `serve.py` 留着这段回退。
- **建议**：删除 `_page_path` 里的第二个候选与 `main()` 里的 `legacy` 分支。
- **风险**：低（若有人手工放扁平文件才会受影响）。
- **验证**：`python3 -m unittest tests.test_serve -v`；`python3 scripts/serve.py --date 2026-12-06 --no-open --idle-timeout 2` 能正常起停。

### 5.2 `scripts/render.py:1116` `title` 回退到 `topic`
- **依据**：`data/digest/*.json` 里 6 个 v2 digest 的 item **全部**无 `topic` 键（实测 0 条）；`data/README.md:150` 说「兼容早期 v2 曾用过的 topic」，但仓库内不存在这样的历史数据。
- **建议**：可改为 `(item.get("title") or "").strip()`，并删除 `data/README.md` 那句。
- **风险**：低（无数据依赖）；但只有 1 行，收益很小，**可选**。
- **验证**：`python3 -m unittest tests.test_brief -v`（含 title 升级用例）。

### 5.3 明确**不能删**的兼容层（avoid 误删）
- **legacy 单帖 digest 渲染路径**（`build_view`、`make_card`、`group_blocks`、`cluster_html`、`group_html`、`check_legacy_digest`）：`data/digest/` 里 7 个老结构 digest（2026-11-24…11-30）仍被 `tests/test_category.py:186 HistoryCompatTest` 遍历重渲染。
- **`brief_items` 的单段中文拆分**（`_split_cn_sentences`）：2026-11-25…12-01、12-05 的 brief 是单段无换行，仍依赖它。
- **`common.load_payload` 的 `{result:str}` / 双层包装分支**：当前 297 个 raw 文件全是 plain、0 命中包装形态；但 `tests/test_build.py:130` 显式构造并断言这两种形态。删代码必须同时删该用例，属「有意保留的容错」，建议**不删**。
- **`scripts/fetch.py:28-35` 的 `members` / `followings` 端点**：仓内无消费者、文档未提，`data/raw/2026-11-24` 里确有 `members-*` 但无脚本读取，像是已下线的名单扫描功能残留。若确认不再用，可删 `MEMBERS_PATH`/`FOLLOWINGS_PATH`/两个 ENDPOINTS 项/`--screen-name` 分支及 docstring 9-10 行；否则保留。**需用户确认**。
- **`common.is_content_digest` 里按 item 字段嗅探的分支**：所有 v2 digest 都有 `schema_version:"2"`，该回退当前 0 命中；但它是对「未来/异常数据」的防御，删不删收益都小，**建议保留**。

---

## 6. 文档陈旧（属审查范围，非代码）

| 位置 | 现状 | 建议 | 风险 | 验证 |
|---|---|---|---|---|
| `scripts/README.md:3` | 「七个业务脚本」+「互不调用业务逻辑」；表中只有 8 行 | 实际 `scripts/` 有 10 个 `.py`，表格漏了 `serve.py` 与 `build_workflow.py`；且 `assemble_digest.py:28` import `prepare_digest`、`validate_digest.py:31-33` import `prepare_digest/assemble_digest/render`，「互不调用」不成立 | 低 | 目测 |
| `README.md:245` | 目录清单漏 `build_workflow.py` | 补上 | 低 | 目测 |
| `data/README.md:114` | 示例 `"category": "工作流与产品"`（已废弃分类） | 改为新枚举之一（如「AI 工作流与自动化」） | 低 | 目测 |
| `SOP.md:150` | 「`items` 必有；`brief` / `groups` 可选」 | 代码里 `validate_plan` 要求 `brief` 非空（`assemble_digest.py:140-142`），`brief` 实际必填 | 低 | `python3 scripts/validate_digest.py` 必过 brief 校验 |

---

## 建议优先处理的前 5 条

1. **修 `window_label` 的 null window 崩溃**（`render.py:563-569`）：timeline 全被去重的那天会直接渲染失败，加 `AttributeError` 或早退即可，风险最低、收益最高。
2. **删 4 处孤立死代码**：`common.to_int`（144）、`fetch.TRUNCATED_EN_MIN`（37）、`validate.check_digest`（166）、`serve.Handler.date`（56/178）。
3. **删 render 的死 VM 字段**：`short` / `script` / source entry 的 `text·created_at·target_id·script` / `tree.order` / `generated_at` / `raw_entries·retweets·replies`，渲染结果不变。
4. **合并重复工具函数**：`resolve_run_id` ×3、`_load_structured` ×2、`page_path`/`html_path` 同体。
5. **删旧扁平布局回退 + 过期 CSS/忽略项**：`serve.py:77-78/241-244`、`.meta`（52）、`.cat-section[hidden]`（87）、`.gitignore:12 data/roster/`。

---

## 未确认项（需用户判断，审查阶段不动）

- `workflow-user.html` 未纳入 git、无任何引用；`workflow.html` 仅被它链接，且 README 目录未列。**是否保留/入库/删除？**
- `fetch.py` 的 `members` / `followings` 端点是否还有手工用途？无消费者且文档未提。
- `prepare_digest` 的 `stats.roots` 与 `packages` 完全重复，但删它会破坏历史 run 的逐字段比对（`assemble_digest.py:82-84`），**是否接受历史 run 不能 `--run` 复校验？**
- tests 三份 `mk_post` 辅助是否值得抽公共 fixture（改动面大、收益小，本轮未动）。

---

附：核对命令
- 全量测试：`python3 -m unittest discover -s tests` → 104 tests OK
- 流程图：`python3 scripts/build_workflow.py --check` → 通过
- 语法：`python3 -m py_compile scripts/*.py tests/*.py` → OK
