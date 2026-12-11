# Node.js 替换 Python `http.server`：内存基准调研

- 调研日期：2026-12-06
- 环境：macOS 27.0（Darwin 27.0.0），Apple Silicon，8 核 / 16 GB
- Python：3.15.2（`/opt/homebrew/Cellar/python@3.15`）
- Node：v24.14.0
- 被测页面：`out/2026-12-06/2026-12-06.html`，275,437 字节
- 压测工具：ApacheBench `ab`，另用 `curl` 并发做慢请求对照
- 口径：RSS/VSZ 取 `ps -o rss=,vsz=`；`phys_footprint` 取 macOS `footprint` 命令（更接近独占物理内存）
- 临时脚本与日志：`tmp/research/node-bench/`

---

## 一、结论摘要

1. **不换。** 本机实测 Node 最小 HTTP 服务的内存反而更高：常驻 RSS 约 **58 MB**，Python `http.server` 约 **23 MB**（真实 `serve.py` 仅约 **16 MB**）。"Node 一定更省内存"在本负载下不成立，方向是反的。
2. 差距的量级是 **几十 MB**。在 16 GB 机器上占比 **< 0.5%**，对一个"每天几十次请求、单用户"的本地日报服务没有实际意义。
3. VSZ 两边都在 **488 GB 量级**，是 macOS 的虚拟地址预留，**不能用来比较**；只看 RSS / phys_footprint 才有意义。
4. Python 的"每请求一线程"确实成立（实测 300 并发时活跃线程 302 个），但代价很小：300 线程只让 RSS 从 23 MB 升到 31 MB，且压测后能回落。这个负载远达不到它的并发上限。
5. 真要换的成本不止 `serve.py`：还要重写 `--import` / `--show` 两个 CLI 子命令、`state.json` 读写（`common.read_state/write_state`）、PID 复用与 CORS 逻辑。**render/build 不受影响**（它们只生成本地文件，不依赖服务层）。

---

## 二、实测数据表

### 2.1 基线（进程启动后、无请求）

| 服务 | 运行时 | 基线 RSS | phys_footprint | VSZ |
|---|---|---:|---:|---:|
| 裸 Python 进程 | python3 3.15.2 | 12.7 MB | — | 488.7 GB |
| 裸 Node 进程 | node v24.14.0 | 40.7 MB | — | 489.6 GB |
| Python `ThreadingHTTPServer`（最小等价服务） | python3 | **22.6 MB** | 14 MB | 488.8 GB |
| Python `HTTPServer`（单线程对照） | python3 | 22.8 MB | — | 488.8 GB |
| Node `http.createServer`（最小等价服务，零依赖） | node | **57.9 MB** | 20 MB | 489.7 GB |
| Node + `--max-old-space-size=16`（限堆对照） | node | 57.8 MB | — | 489.7 GB |
| **项目真实 `scripts/serve.py`**（常驻，pid 82341） | python3 | **15.8 MB** | **15 MB** | 488.8 GB |

> 关键点：V8 的堆上限参数压不动 RSS——Node 的基线主要是运行时自身（V8、libuv、内置模块、JIT 代码页），不是 JS 堆。

### 2.2 压测（`ab -n 200`，静态 HTML 275 KB）

| 服务 | 并发 | 基线 RSS | 峰值 RSS | 压测后 20 s | 请求/秒 |
|---|---:|---:|---:|---:|---:|
| Python `ThreadingHTTPServer` | 10 | 22.6 MB | 26.8 MB | — | 3,308 |
| Python `ThreadingHTTPServer` | 100 | 22.9 MB | **34.9 MB** | **12.8 MB** | 3,693 |
| Python `HTTPServer`（单线程） | 10 | 22.8 MB | 23.9 MB | — | 4,620 |
| Node `http` | 10 | 57.9 MB | **91.4 MB** | — | 4,238 |
| Node `http` | 100 | 57.8 MB | 84.8 MB | **57.7 MB** | 4,097 |
| Node 限堆 16 MB | 10 → 50 | 57.8 MB | 85.1 MB | 65.1 MB（+6 s） | — |
| **真实 `serve.py`** | 10 | 15.8 MB | 19.8 MB | 19.8 MB | 3,623 |

### 2.3 慢请求并发对照（每个请求挂 2 秒，300 并发）

| 服务 | 并发模型 | 基线 RSS | 并发中 RSS | 说明 |
|---|---|---:|---:|---|
| Python `ThreadingHTTPServer` | 每请求一线程 | 23.3 MB | **26.1 MB**（50 并发，线程 52） | 300 并发时线程 302、RSS 31.4 MB |
| Node `http` | 单线程事件循环 | 58.1 MB | **57.3 MB** | 300 并发几乎不涨，定时器不占线程栈 |

> 上面的 Python 50 并发 26.1 MB 与 300 并发 31.4 MB 是两个独立采样；Node 一侧 300 并发从 58.1 → 57.3 → 61.5 MB，基本持平。

### 2.4 原始日志位置

- `tmp/research/node-bench/py-t.sample`、`py-c100.sample`、`py-s.sample`、`node.sample`、`node-c100.sample`、`node-lim.sample`、`real.sample`
- `ab` 输出：`*.ab`、`*.api`

---

## 三、原理差异

### 3.1 Python `http.server`：每请求一线程的阻塞模型

- `ThreadingHTTPServer` 在 `accept` 到连接后，为每个连接派生一个 `threading.Thread`，线程内同步读请求、写响应、关闭。请求结束线程销毁（`daemon_threads=True`）。
- 实测验证：`/slow` 每请求睡眠 2 秒，50 并发时 `threading.active_count()` = 52，300 并发时 = 302，与"连接数 ≈ 线程数"一致。
- **并发上限**：受线程栈、文件描述符、内存约束。macOS 每线程默认栈约 512 KB 虚拟、实际按需提交；实测 300 线程只增约 8 MB RSS。真正先撞到的通常是 FD 上限（`ulimit -n`），不是内存。
- 优点：实现简单、标准库零依赖、模型直观；对低并发完全够用。
- 缺点：高并发长连接时线程数线性增长，上下文切换成本上升；但**本场景不会触及**。

### 3.2 Node.js：单线程事件循环

- `http.createServer` 所有连接在同一个事件循环里以回调/异步方式处理；每个请求不是线程，而是一段待执行的回调，只有文件 I/O（`fs.promises.readFile`）走 libuv 线程池（默认 4 线程）。
- 实测：300 个各挂 2 秒的并发请求，Node RSS 几乎不变（57–61 MB），因为没有 300 个线程栈。
- 优点：大量并发短请求 / 高连接数下，内存不随连接数线性增长；单进程吞吐稳定。
- 缺点：**运行时基线固定且偏高**。即使空跑一个 `node` 进程也已 40.7 MB；加一个 HTTP 服务到 57.9 MB。这个基线来自 V8 堆预留、JIT 代码页、libuv、内置模块，`--max-old-space-size=16` 也压不下去（实测仍 57.8 MB 基线）。
- 另一个代价：一旦引入 Node 服务，项目就多一套运行时（`node` 版本管理）、一个 `package.json` 生态位，即使零依赖也要维护它。

### 3.3 "Node 更省内存"什么时候成立

| 条件 | 更省的是 | 说明 |
|---|---|---|
| 高并发长连接 / 大量空闲连接 | **Node** | 每连接不占线程栈，Python 线程模型会线性涨 |
| 长时间运行、每进程一个服务 | **Python（本机实测）** | Python 解释器基线 13–23 MB，Node 运行时基线 41–58 MB |
| 多实例部署（每实例一个进程） | **Python** | 基线差 × 实例数，Python 优势放大 |
| 只跑几个请求的本地小服务 | **Python** | Node 的固定成本摊不开 |
| 需要额外依赖（Express 等） | **Python** | Node 再加依赖，基线只会更高 |

结论：**Node 的"省内存"是相对"线程/进程 per connection"模型在高并发下的优势，不是相对一个 23 MB 的 Python 标准库服务。** 本项目的负载（单用户、每天几十次、275 KB 单文件）恰好落在 Python 占优的区间。

### 3.4 为什么 VSZ 不可用

两个运行时启动后 VSZ 都是 **488 GB 量级**（Python 488.8 GB，Node 489.7 GB）。这是 macOS 上 malloc 区域、线程栈、共享库、GPU/图形映射等预留的虚拟地址空间，与真实占用无关；进程实际提交的物理页看 RSS 或 `phys_footprint`。因此任何用 VSZ 比较内存的说法都应忽略。

---

## 四、这个差距值不值得换

负载画像（来自实际用法）：

- 用户数：1 人（本人）
- 频率：每天几十次请求（打开日报、点几次赞踩）
- 静态资源：单个 275 KB HTML
- 运行方式：本机 `127.0.0.1:8766` 常驻，按天复用
- 机器：16 GB

账算下来：

- 内存差：Node ≈ 58 MB vs Python ≈ 16–23 MB，Node 多占 **35–42 MB**（不是少占）。
- 占 16 GB 的比例：约 **0.2%–0.3%**。
- 吞吐：两者都在 3,300–4,200 req/s（`ab` 短连接），对"每天几十次"都是数量级过剩 —— 这个指标在本场景没有决策价值。
- 维护成本：换 Node 要新增一套运行时生态、重写 CLI 与 state 读写，长期熵增。

**结论：不换。** 不仅"没必要"，而且在本机上方向上还更费内存。

---

## 五、如果要换，最小改动面

先明确一点：**不是只改 `serve.py` 一层**。`scripts/serve.py` 除了 HTTP 托管，还承担：

| 功能 | 现实现位置 | Node 侧等价物 |
|---|---|---|
| 静态 HTML 托管 + `/api/labels` GET + `/api/label` POST | `Handler` | 需重写 |
| `--import`（stdin 读反馈码） | `parse_feedback_code` / `do_import` | 需重写 |
| `--show`（反馈统计） | `do_show` | 需重写 |
| `state.json` 读写 + `apply_label` 合并逻辑 | `common.read_state/write_state` + `apply_label` | 需重写或跨进程调 Python |
| PID 复用 / 换日杀旧进程 | `_existing_instance` / `_write_pid` / `_clear_pid` | 需重写 |
| CORS 对 `file://` 回写 | `_cors` | 需重写 |
| 自动开浏览器、端口顺延 | `serve` / `main` | 需重写 |

**不受影响**：`render.py`、`build.py`、`assemble_digest.py`、`fetch.py` 等只写 `out/<date>/<date>.html` 与 `data/`，与服务层解耦。`preview.py` 是另一套独立静态预览，也可不动（或一并替换）。

最小可行改动面（若坚持换）：

1. 新增 `scripts/serve.mjs`，复刻上表前 6 项；
2. 新增 `package.json`（`"type": "module"`，无依赖）与 `engines.node` 约束；
3. 修改文档与调用入口（`README.md`、`SOP.md`、任何 `python3 scripts/serve.py` 的说明）；
4. `state.json` 的写入建议保留 Python 侧逻辑（`apply_label` 有单测 `tests/test_category.py` 覆盖），Node 通过子进程或共享格式读取 —— **这会引入跨语言调用，反而更复杂**，不推荐。

替代方案（如果目标只是"降内存"）：什么都不用换。真实 `serve.py` 的 `phys_footprint` 仅 15 MB，比 Node 空进程还小。

---

## 六、未确认项 / 局限

1. 真实 `serve.py` 没有 `/slow` 这类慢路由，因此 300 并发慢请求的线程增长是在**等价最小服务**（`threading_probe.py`）上测的，不是真实进程；但两者同为 `ThreadingHTTPServer`，模型一致。
2. Node 内存含 JIT，`RSS` 在首次压测后可能不立即回落（实测 c100 峰值 84.8 MB，20 秒后回落到 57.7 MB）；`phys_footprint` 只测了空闲态（20 MB）。不同 Node 版本基线会有差异。
3. `ab` 用短连接且本机回环，测的是吞吐上限而非生产负载；内存结论不受影响，但请求/秒数字不应外推。
4. 若未来要服务多用户 / 局域网多设备 / WebSocket 长连接，结论需重算 —— 那时 Node 的事件循环模型才开始有优势。
