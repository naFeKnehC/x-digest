#!/usr/bin/env python3
"""最小 Python 标准库静态服务，功能对齐项目 scripts/serve.py 的托管部分。

用法：
  python3 server.py --port 18701                 # ThreadingHTTPServer（项目当前模型）
  python3 server.py --port 18701 --single        # 单线程 HTTPServer（对照）
"""
from __future__ import annotations

import argparse
import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE = os.path.join(HERE, "page.html")
LABELS = {"labels": [{"tweet_id": str(1000000000000000000 + i), "verdict": 1,
                      "date": "2026-12-06", "area": "all"} for i in range(50)]}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if self.path.startswith("/api/labels"):
            self._send(200, json.dumps(LABELS).encode(), "application/json")
            return
        if self.path in ("/", "/index.html"):
            with open(PAGE, "rb") as f:
                self._send(200, f.read(), "text/html; charset=utf-8")
            return
        self._send(404, b"not found", "text/plain")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=18701)
    ap.add_argument("--single", action="store_true", help="单线程 HTTPServer")
    args = ap.parse_args()
    cls = HTTPServer if args.single else ThreadingHTTPServer
    cls.daemon_threads = True
    httpd = cls(("127.0.0.1", args.port), Handler)
    print(f"listening {args.port} mode={'single' if args.single else 'threading'}", flush=True)
    httpd.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
