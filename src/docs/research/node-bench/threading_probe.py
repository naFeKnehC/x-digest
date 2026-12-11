#!/usr/bin/env python3
"""验证 ThreadingHTTPServer 的“每请求一线程”及并发线程数与内存关系。

/slow 路由睡眠 2 秒，/stats 返回当前活跃线程数与 RSS。
用法：python3 -I threading_probe.py --port 18761
"""
from __future__ import annotations

import argparse
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE = os.path.join(HERE, "page.html")


def rss_kb() -> int:
    out = os.popen(f"ps -o rss= -p {os.getpid()}").read().strip()
    return int(out) if out else 0


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _send(self, body: bytes, ctype: str) -> None:
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if self.path.startswith("/stats"):
            body = json.dumps({"threads": threading.active_count(),
                               "rss_kb": rss_kb()}).encode()
            self._send(body, "application/json")
            return
        if self.path.startswith("/slow"):
            time.sleep(2.0)
            self._send(b"ok", "text/plain")
            return
        with open(PAGE, "rb") as f:
            self._send(f.read(), "text/html; charset=utf-8")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=18761)
    ap.add_argument("--single", action="store_true")
    a = ap.parse_args()
    cls = ThreadingHTTPServer
    httpd = cls(("127.0.0.1", a.port), Handler)
    httpd.daemon_threads = True
    print("ready", flush=True)
    httpd.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
