# 当前 HTML 服务（scripts/serve.py）调研

调研日期：2026-12-06　范围：只读代码 + 本机实测，未修改任何项目代码。

---

## 结论摘要

1. **单进程 + 每请求一线程**：`ThreadingHTTPServer`（`daemon_threads=True`，线程随请求结束回收），HTTP/1.0，只监听 `127.0.0.1`，默认端口 8766，被占用时在 8766~8773 之间最多试 8 个。
2. **纯前台阻塞、无任何自动退出机制**：`httpd.serve_forever()` 一直挂着；没有 TTL、超时、空闲退出、单次请求后自杀。只有 Ctrl-C（SIGINT）会走清理分支；SIGTERM / SIGHUP 直接杀进程且**不清理 pid 文件**；父 shell 退出不影响它（实测 ppid 变为 1 后仍存活）。
3. **每次请求现读磁盘**，不是启动时读进内存：`GET /` 里 `open(self._page_path(), "rb")`。页面重新渲染后**不重启服务即可看到新内容**（实测改文件后响应 md5 变化）。`_page_path` 按 `out/<今日>/<今日>.html` → `out/<今日>.html` → 启动时 `--html` 三级回落，因此跨天不重启也会自动切换页面。
4. **成本量级很小**：RSS 约 15 MB（peak 约 15.7 MB，压测 50 次后 rusage 峰值 24 MB），空载 CPU 0%，空载 30~45 秒内存不增长；单页 275 KB 本机单请求 0.8~2.4 ms。主要不是资源问题，而是**进程治理问题**。
5. **两个真实缺陷**（详见痛点）：pid 文件在 SIGTERM/SIGHUP 后残留、丢失后会重复起服务并造成端口漂移；`/api/label` 写入的 feedback 会被 `read_state()` 直接丢弃（`common.py:250`），反馈接口事实上无效。

---

## 证据表格

### 1. 启动与进程模型

| 位置 | 说明 |
|---|---|
| `scripts/serve.py:29` | `from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer` |
| `scripts/serve.py:322-327` | `for p in range(port, port + 8)` 逐个尝试 bind，`except OSError: continue`；默认 8766 → 最远 8773 |
| `scripts/serve.py:324` | `ThreadingHTTPServer(("127.0.0.1", p), Handler)` —— 仅回环，单进程、每请求一线程 |
| `scripts/serve.py:331-332` | 拿到实际端口后拼 URL，并 `_write_pid(date, httpd.server_address[1])` |
| `scripts/serve.py:352` | `--port` 默认 `8766` |
| `scripts/serve.py:262` | `PID_PATH = <ROOT>/tmp/serve.pid` |
| `scripts/serve.py:298-301` | `_write_pid` 写 `{"pid": os.getpid(), "port": port, "date": date}`（无换行、无原子写） |
| `scripts/serve.py:174-175` | `log_message` 被重写为空 → 请求访问日志全部丢弃 |
| 标准库实测 | `ThreadingHTTPServer.daemon_threads = True`；`BaseHTTPRequestHandler.timeout = None`；响应头 `HTTP/1.0`（无 keep-alive） |

### 2. 生命周期

| 位置 | 说明 |
|---|---|
| `scripts/serve.py:337-338` | `httpd.serve_forever()` —— 前台死循环，代码里无任何超时/空闲退出分支 |
| `scripts/serve.py:339-343` | 只捕获 `KeyboardInterrupt`；`finally` 里 `server_close()` + `_clear_pid()` |
| `scripts/serve.py:304-311` | `_clear_pid` 只在 pid 文件里的 pid == 当前进程时才删，且**只在正常返回路径被调用** |
| `scripts/serve.py:275-295` | `_existing_instance`：读 pid 文件 → `_pid_is_serve(pid)` 校验 → 同日直接 `return url` 复用；**日期不同则 `os.kill(pid, SIGTERM)`，然后 40×0.05s = 最多 2 s 轮询进程消失** |
| `scripts/serve.py:265-272` | `_pid_is_serve` 用 `ps -p <pid> -o command=` 且 stdout 含 `serve.py` 才认，防 pid 复用误杀 |
| `scripts/serve.py:314-318` | 有可复用实例时直接 `return 0`，不再 bind、不再写 pid |
| `scripts/serve.py:336` | `--open` 时 `threading.Timer(0.6, webbrowser.open)` —— 唯一的线程创建点（除请求线程） |

实测行为（隔离沙箱 `/tmp/xd-serve-lab-*`，复制 scripts 后运行，未碰项目文件）：

- 同日第二次启动 → `已有服务在跑，直接复用：http://127.0.0.1:9100/`，exit 0，旧进程不变。
- 换日期启动 → 旧进程被 SIGTERM 终止，pid 文件被新进程覆盖为 `{"pid": 新, "date": 新日期}`。
- `kill -TERM` → 进程退出，**pid 文件残留**（旧 pid）。
- `kill -HUP` → 进程退出，**pid 文件残留**。
- 前台 Ctrl-C（SIGINT）→ 打印 `已停止`，pid 文件被删除。
- `zsh -c "... &"` 后父 shell 退出 → 子进程存活，ppid 变为 1。

### 3. 请求路径与文件读取

| 位置 | 说明 |
|---|---|
| `scripts/serve.py:209-220` | `_page_path`：`out/<today>/<today>.html` → `out/<today>.html` → `self.html_path`（启动时 `--html` 或 `--date` 推导的文件） |
| `scripts/serve.py:229-234` | `GET /` 和 `/index.html` **每次请求都 `open(path,"rb")` 全量读入再写出**；文件不存在返回 404 `no html` |
| `scripts/serve.py:190-197` | 统一 `Cache-Control: no-store` |
| `scripts/serve.py:224-227` | `GET /api/labels` → `common.read_state()` 后按 date 过滤返回 |
| `scripts/serve.py:238-259` | `POST /api/label` → 校验 JSON/tweet_id/reason → `write_label(...)` → `{"ok": true}` |
| `scripts/serve.py:84-94` | `write_label` 用进程内 `threading.Lock` 保护 `read_state`/`write_state`（跨进程无锁） |
| `scripts/common.py:111-116` | `save_json` 写 `.tmp` 再 `os.replace`，单文件写入是原子的 |
| `scripts/common.py:17,22,182-183` | `ROOT`、`OUT_DIR`（可被 `XDIGEST_OUT` 覆盖）、`today_cst()` 按 UTC+8 取日期 |
| `scripts/render.py:1918-1926` | 渲染输出就是 `out/<date>/<date>.html` 与同名 `.md`，与服务端回落规则一致 |

实测：

- 响应 `Content-Length: 275437`，与磁盘文件字节数完全一致；`curl -I` 无 keep-alive（HTTP/1.0）。
- 沙箱中替换 `--html` 指向的文件内容后请求 `/`，md5 由 `723176f4…` 变为 `8efcb7bc…`，注入的 `<!--HOT-->` 立即可见 → **无需重启**。
- 三级回落实测：有 `out/<today>/<today>.html` 时返回它；删掉后返回 `out/<today>.html`；都删掉后返回 `--html` 指定的文件。
- **注意 `_page_path` 只按"今天"判断**：沙箱里手动造出 `out/2026-12-07/2026-12-07.html` 但系统日期仍是 12-06 时，`/` 仍返回 12-06 的页面。跨天切换依赖 `today_cst()`，不是文件监听。

### 4. 实测数据

测量方法：
- 进程级：`ps -p <pid> -o rss=,vsz=,etime=,lstart=,stat=,ppid=`；线程数用 `ps -M -p <pid>` 计数（macOS 上 `nlwp`/`thcount` 不可用）。
- 内存足迹：`vmmap -summary <pid> | grep 'Physical footprint'`。
- 峰值：`resource.getrusage(RUSAGE_CHILDREN).ru_maxrss`（在 `subprocess.Popen` 启动的沙箱服务上测，压 50 次请求后 SIGTERM）。
- 空载增长：间隔 15 s × 3 次采样 RSS；CPU 用 `ps -o time=` 前后对比。

| 指标 | 数值 |
|---|---|
| 进程模型 | 1 进程；空载 1 线程；5 个挂起连接时 6 线程，连接释放后回落 1 |
| 内存 RSS（空载，ps） | 12.3 ~ 16.7 MB（不同生命周期采样略有差异） |
| 内存足迹（vmmap） | 14.8 MB；peak 15.7 MB |
| 峰值 RSS（50 请求，rusage） | 24.4 MB |
| VSZ | 约 466 ~ 476 MB（Python 3.15 虚拟地址空间，非实际占用） |
| 空载 30 s / 45 s 增长 | 30 s: 14464→12752 KB（-1712 KB）；45 s 采样恒定 16.72 MB → **无增长** |
| 空载 CPU | 12 s 内 CPU time 0:00.19 → 0:00.19，`%cpu=0.0` |
| 监听 | `127.0.0.1:8766` (LISTEN)，pid 与 `tmp/serve.pid` 一致 |
| 单请求 | 275 437 B，0.0008 ~ 0.0024 s，`Cache-Control: no-store` |
| 冷启动到可服务 | ≈1.2 s（脚本测试用 sleep 1.2 即稳定） |
| 进程归属 | ppid=1（已脱离终端），tty=`??`，无 launchd/cron 托管 |

沙箱补充（临时目录，已清理）：
- 端口被占 9100~9102 时自动落到 9103，pid 文件记录 9103 → 端口回扫 8 个确认可用。
- 删除 `tmp/serve.pid` 但第一个进程仍活着时再启动 → 起了第二个进程并落到 9161，两个都活着（`_existing_instance` 失效）。

---

## 当前方案的 3 个真实痛点

### 1. 没有"生命周期契约"：杀不死得干净，pid 文件会骗人
`_clear_pid` 只在 `finally` 里执行，而 `finally` 只在 `KeyboardInterrupt` 或正常退出时到达。实测 SIGTERM（也就是 `_existing_instance` 自己用的信号）和 SIGHUP（终端关闭）都会让进程退出但**留下旧 pid 文件**。随后：
- 同日再启动时 `_existing_instance` 读到的 pid 已死，`_pid_is_serve` 返回 False → 继续起新服务，行为"碰巧正确"，但旧 pid 文件一直留在 `tmp/`；
- 若 pid 文件被删/被 `XDIGEST_OUT` 之类切换弄丢而旧进程还活着，就会**重复起服务 + 端口漂移到 8767/8768…**，用户拿到的地址与 `serve.pid` 记录不一致（沙箱已复现：8766 与 9161 两个实例同时存活）。
- 进程 ppid=1、无 launchd/cron 托管，谁也不知道它何时该死；`.venv`、路径、端口都靠人手敲。

### 2. `/api/label` 是死接口：写进去的反馈下一次读就被扔掉
`common.read_state()` 在 `common.py:250` 有 `state.pop("feedback", None)`（注释说"早期页面反馈已整体移除，读到就丢弃"），而 `write_label` 正是先 `read_state()` 再往 `feedback` 里写、再 `write_state()`。结果：
- 单次 POST 后磁盘上能看到 `feedback`；
- 第二次 POST（或任何 `GET /api/labels`）会先读盘，把上一条 `feedback` pop 掉，于是**之前的反馈被静默丢弃**。实测连续写 `__probeA__`、`__probeB__` 后，磁盘只剩 `__probeB__`，且 `/api/labels` 返回 `{"labels": []}`。
- 生成的 HTML 里也没有任何 `fetch("/api/label")` 调用（`grep -c 'api/label' out/2026-12-06/2026-12-06.html` = 0）。所以这两个接口目前既是孤儿也是坏的。

### 3. 服务是"手工常驻"，没有用一次就结束的语义
- `render.py` 生成完后并不会自动起/停服务；`serve.py` 起完就一直挂着，唯一收敛手段是人按 Ctrl-C。
- 只监听 `127.0.0.1`，手机在同一 Wi-Fi 打不开（要做手机预览得另起 `scripts/preview.py`，那是另一套 `SimpleHTTPRequestHandler` + `0.0.0.0` + 50 端口扫描 + 每请求打日志的代码，两套实现语义不同）。
- 无 keep-alive、每请求都全量读盘 275 KB 并新开线程：本机足够快，但它是一个"永远在线"的常量成本，而实际使用场景是"看一眼就关"。当前没有任何"空闲 N 分钟自杀 / 请求 N 次后退出 / 页面被读一次就结束"的机制。

---

## 未确认项 / 需要说明的副作用

1. **实测过程中误杀了原服务进程**：在做并发/线程测试时用了 `pkill -f "scripts/serve.py"`，匹配到了正在运行的原 pid 28431（启动于 08:15:23），已用 `nohup python3 scripts/serve.py --date 2026-12-06 --no-open > tmp/serve.log 2>&1 &` 重新拉起（当前 pid 82341，端口 8766，已验证 `GET /` 返回 200 / 275437 B）。同一个 `pkill` 也误删过 `tmp/serve.pid`，已按当前进程重写为 `{"pid": 82341, "port": 8766, "date": "2026-12-06"}`。**当前状态与调研开始时等价，但 pid 号已变。**
2. **`data/state.json` 曾被临时写入探测记录**（`__probe__`/`__probeA__`/`__probeB__`），已用与 `save_json` 相同的格式还原为原始 51 字节内容（`{"last_window_end": "2026-12-06T00:00:12+00:00"}`，indent=1）。还原后字节数 51，与初始 `ls -l` 一致。
3. 未验证：如果 `--date` 是过去日期、而 `out/` 下当天（今天）确有页面，`/` 会优先返回"今天"而不是 `--date` 指定的过去日期。这是 `_page_path` 的既定行为（`serve.py:215-220`），但可能不符合"指定日期就只看那天"的直觉，建议后续确认产品预期。
4. 未测：长时间（小时级）运行是否有 fd/线程泄漏。当前 1 进程 1 线程、fd 数 28，短时压测后回落正常，但没有跑过持续负载。
