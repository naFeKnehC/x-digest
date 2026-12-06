#!/usr/bin/env python3
"""服务层：本地托管已渲染的日报 HTML。

用法：
  python3 scripts/serve.py --date 2026-11-24                 # 起服务（127.0.0.1:8766）
  python3 scripts/serve.py --date 2026-11-24 --no-open       # 起服务但不自动开浏览器
  python3 scripts/serve.py --date 2026-11-24 --idle-timeout 14400

服务只做两件事：把 out/<今天>/<今天>.html 发给浏览器、在空闲超时后自行退出。
页面状态（Tab / 分类 / 滚动位置）存在浏览器 localStorage，服务端不保存用户数据。

空闲超时按「最后一次请求」计时，不是按启动时间：只要中途有人访问就不会退出。
"""
from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

# 页面允许进 bfcache，但每次仍向服务端校验，保证渲染后不重启就能看到新内容。
# 不能写成 no-store：页面带 no-store 会被浏览器排除在 bfcache 之外。
PAGE_CACHE_CONTROL = "no-cache, must-revalidate"

# 最后一次请求的时间戳（monotonic 秒），空闲超时判断用。
_last_request = time.monotonic()


def page_path(date: str) -> str:
    """新结构 out/<date>/<date>.html。"""
    return os.path.join(common.OUT_DIR, date, f"{date}.html")


def touch() -> None:
    """记录一次请求，重置空闲计时。"""
    global _last_request
    _last_request = time.monotonic()


def idle_seconds() -> float:
    return time.monotonic() - _last_request


class Handler(BaseHTTPRequestHandler):
    html_path: str = ""
    date: str = ""

    def log_message(self, fmt, *args):
        pass

    def _send(self, code: int, body: bytes, ctype: str,
              cache_control: str = PAGE_CACHE_CONTROL) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache_control)
        self.end_headers()
        self.wfile.write(body)

    def _page_path(self) -> str:
        """优先托管当天的主日报；还没生成今天页面时回落到启动时指定的文件。

        这样 serve 常驻一个端口，第二天打开同一个地址看到的就是新日报。
        新结构是 out/<date>/<date>.html，旧结构 out/<date>.html 仍然兼容。
        """
        today = common.today_cst()
        for path in (page_path(today),
                     os.path.join(common.OUT_DIR, f"{today}.html")):
            if os.path.exists(path):
                return path
        return self.html_path

    def do_GET(self) -> None:
        touch()
        if urlparse(self.path).path in ("/", "/index.html"):
            try:
                with open(self._page_path(), "rb") as f:
                    self._send(200, f.read(), "text/html; charset=utf-8")
            except OSError:
                self._send(404, b"no html", "text/plain; charset=utf-8")
            return
        self._send(404, b"not found", "text/plain; charset=utf-8")


PID_PATH = os.path.join(common.ROOT, "tmp", "serve.pid")
DEFAULT_PORT = 8766


def _pid_is_serve(pid: int) -> bool:
    """确认 pid 仍是 serve.py，避免系统复用 pid 时误杀别的进程。"""
    try:
        out = subprocess.run(["ps", "-p", str(pid), "-o", "command="],
                             capture_output=True, text=True, timeout=3).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return "serve.py" in out


def _existing_instance(date: str) -> str | None:
    """当天已有服务就复用；日期变了先结束旧进程，避免每天累积。"""
    try:
        with open(PID_PATH, encoding="utf-8") as f:
            rec = json.load(f)
        pid, port = int(rec["pid"]), int(rec["port"])
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError):
        return None
    if not _pid_is_serve(pid):
        return None
    if rec.get("date") == date:
        return f"http://127.0.0.1:{port}/"
    try:
        os.kill(pid, signal.SIGTERM)
        for _ in range(40):
            time.sleep(0.05)
            if not _pid_is_serve(pid):
                break
    except OSError:
        pass
    return None


def pid_path(port: int) -> str:
    """默认端口用共享的 serve.pid；其他端口各用各的。

    否则在别的端口起的临时实例（测试、预览）会覆盖并清掉正式实例的 pid 记录。
    """
    if port == DEFAULT_PORT:
        return PID_PATH
    return os.path.join(common.ROOT, "tmp", f"serve-{port}.pid")


def _write_pid(date: str, port: int) -> None:
    os.makedirs(os.path.dirname(PID_PATH), exist_ok=True)
    with open(pid_path(port), "w", encoding="utf-8") as f:
        json.dump({"pid": os.getpid(), "port": port, "date": date}, f)


def _clear_pid(port: int) -> None:
    try:
        with open(pid_path(port), encoding="utf-8") as f:
            rec = json.load(f)
        if int(rec.get("pid") or 0) == os.getpid():
            os.remove(pid_path(port))
    except (OSError, ValueError, KeyError, json.JSONDecodeError):
        pass


def _watch_idle(httpd: ThreadingHTTPServer, timeout: int) -> None:
    """空闲 watchdog：超过 timeout 秒没有请求就关服务。

    每秒检查一次，精度足够，空闲时不占 CPU。
    """
    while True:
        time.sleep(1)
        if idle_seconds() >= timeout:
            print(f"空闲 {timeout} 秒，自动停止服务", flush=True)
            httpd.shutdown()
            return


def serve(html_path: str, date: str, port: int, open_browser: bool,
          idle_timeout: int = 0) -> int:
    existing = _existing_instance(date)
    if existing:
        print(f"已有服务在跑，直接复用：{existing}", flush=True)
        return 0
    Handler.html_path = html_path
    Handler.date = date
    httpd = None
    for p in range(port, port + 8):
        try:
            httpd = ThreadingHTTPServer(("127.0.0.1", p), Handler)
            break
        except OSError:
            continue
    if httpd is None:
        print(f"端口 {port} 起连续 8 个都被占用", file=sys.stderr)
        return 1
    actual = httpd.server_address[1]
    if actual != port:
        # 端口漂移会让浏览器 origin 变化、localStorage 里的界面状态失效，
        # 所以显式打一条日志，方便排查「状态怎么丢了」。
        print(f"⚠️ 端口 {port} 被占用，已改用 {actual}；"
              f"浏览器按 origin 存的界面状态在这个端口上是新的",
              file=sys.stderr, flush=True)
    url = f"http://127.0.0.1:{actual}/"
    _write_pid(date, actual)

    # SIGTERM / SIGHUP 也走清理，否则 pid 文件会指向已经不存在的进程。
    def _on_stop(signum, _frame):
        raise SystemExit(0)

    for sig in (signal.SIGTERM, signal.SIGHUP):
        try:
            signal.signal(sig, _on_stop)
        except (ValueError, OSError):
            pass

    if idle_timeout > 0:
        threading.Thread(target=_watch_idle, args=(httpd, idle_timeout),
                         daemon=True).start()

    print(f"服务已启动：{url}  (Ctrl-C 停止)", flush=True)
    if idle_timeout > 0:
        print(f"空闲 {idle_timeout} 秒无访问会自动停止", flush=True)
    print(f"页面：{html_path}", flush=True)
    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止")
    finally:
        httpd.server_close()
        _clear_pid(actual)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=common.today_cst())
    ap.add_argument("--html", default=None,
                    help="指定 HTML；默认 out/<date>/<date>.html（兼容旧的 out/<date>.html）")
    ap.add_argument("--port", type=int, default=8766)
    ap.add_argument("--no-open", action="store_true")
    ap.add_argument("--idle-timeout", type=int, default=0,
                    help="空闲多少秒后自动停止；0（默认）表示不自动停止")
    args = ap.parse_args()

    path = args.html or page_path(args.date)
    if not os.path.exists(path):
        legacy = os.path.join(common.OUT_DIR, f"{args.date}.html")
        if os.path.exists(legacy):
            path = legacy
        else:
            print(f"找不到页面：{path}，先跑 render.py", file=sys.stderr)
            return 1
    return serve(path, args.date, args.port, not args.no_open, args.idle_timeout)


if __name__ == "__main__":
    raise SystemExit(main())
