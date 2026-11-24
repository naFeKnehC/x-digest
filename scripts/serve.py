#!/usr/bin/env python3
"""服务层：本地托管 HTML + 读写 state.json 里的反馈。

三种用法：
  python3 scripts/serve.py --date 2026-11-24            # 起服务（127.0.0.1:8766）
  python3 scripts/serve.py --date 2026-11-24 --no-open  # 起服务但不自动开浏览器
  python3 scripts/serve.py --import                      # 从 stdin 读反馈码
  python3 scripts/serve.py --show                        # 看反馈统计

反馈码格式：
  #fb 2026-11-24
  + 2124744854219657522                  # 点赞
  - 2124708548429177140 水               # 踩 + 原因
  !+ 2124744854219657523                 # 在「已排除」里点赞 = 漏选了
  *+ 2124744854219657524                 # 感兴趣（纠正 AI 的判断）
  *- 2124708548429177141                 # 不感兴趣
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

REASONS = ("不感兴趣", "水", "已知道", "广告")
_lock = threading.Lock()


def feedback_of(state: dict, date: str | None = None) -> list[dict]:
    out = []
    for tid, rec in (state.get("feedback") or {}).items():
        if not isinstance(rec, dict):
            continue
        if date and rec.get("date") != date:
            continue
        out.append({"tweet_id": tid, **rec})
    return out


def write_label(tweet_id: str, verdict: int, date: str, area: str,
                reason: str | None, interest: int = 0) -> None:
    with _lock:
        state = common.read_state()
        fb = state.setdefault("feedback", {})
        rec = fb.get(tweet_id)
        rec = dict(rec) if isinstance(rec, dict) else {}
        if verdict:
            rec.update({"verdict": verdict, "date": date, "area": area,
                        "at": common.now_iso()})
            if verdict == -1 and reason:
                rec["reason"] = reason
            else:
                rec.pop("reason", None)
        else:
            rec.pop("verdict", None)
            rec.pop("reason", None)
        if interest:
            rec["interest"] = interest
            rec.setdefault("date", date)
            rec.setdefault("at", common.now_iso())
        else:
            rec.pop("interest", None)
        if rec.get("verdict") or rec.get("interest"):
            fb[tweet_id] = rec
        else:
            fb.pop(tweet_id, None)
        common.write_state(state)


def parse_feedback_code(text: str) -> tuple[str | None, list[dict]]:
    date, rows = None, []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#fb"):
            date = line[3:].strip() or None
            continue
        # *+ / *- 是「感兴趣 / 不感兴趣」，和赞踩分开
        if line.startswith("*"):
            sign = line[1:2]
            if sign not in ("+", "-"):
                continue
            tid = line[2:].strip().split(None, 1)[0] if line[2:].strip() else ""
            if tid:
                rows.append({"tweet_id": tid, "verdict": 0,
                             "interest": 1 if sign == "+" else -1,
                             "area": "all", "reason": None})
            continue
        area = "all"
        if line.startswith("!"):
            area, line = "excluded", line[1:].lstrip()
        sign = line[0]
        if sign not in "+-":
            continue
        rest = line[1:].strip()
        parts = rest.split(None, 1)
        if not parts:
            continue
        tid, reason = parts[0], (parts[1].strip() if len(parts) > 1 else None)
        rows.append({"tweet_id": tid, "verdict": 1 if sign == "+" else -1,
                     "interest": 0, "area": area, "reason": reason})
    return date, rows


def do_import() -> int:
    text = sys.stdin.read()
    date, rows = parse_feedback_code(text)
    date = date or common.today_cst()
    if not rows:
        print("没有解析到任何反馈行", file=sys.stderr)
        return 1
    for row in rows:
        write_label(row["tweet_id"], row["verdict"], date, row["area"],
                    row["reason"], row.get("interest") or 0)
    print(f"写入 {len(rows)} 条反馈（date={date}）")
    return 0


def do_show(date: str | None) -> int:
    state = common.read_state()
    rows = feedback_of(state, date)
    if not rows:
        print("还没有反馈")
        return 0
    up = [r for r in rows if r.get("verdict") == 1]
    down = [r for r in rows if r.get("verdict") == -1]
    leaked = [r for r in up if r.get("area") == "excluded"]
    liked = [r for r in rows if r.get("interest") == 1]
    hated = [r for r in rows if r.get("interest") == -1]
    print(f"共 {len(rows)} 条：赞 {len(up)} · 踩 {len(down)} · 漏选 {len(leaked)}"
          f" · 感兴趣 {len(liked)} · 不感兴趣 {len(hated)}")
    by_reason: dict[str, int] = {}
    for r in down:
        by_reason[r.get("reason") or "未填"] = by_reason.get(r.get("reason") or "未填", 0) + 1
    for reason, n in sorted(by_reason.items(), key=lambda kv: -kv[1]):
        print(f"  踩 · {reason}：{n}")
    if state.get("last_window_end"):
        print(f"水位线：{state['last_window_end']}")
    return 0


class Handler(BaseHTTPRequestHandler):
    html_path: str = ""
    date: str = ""

    def log_message(self, fmt, *args):
        pass

    def _send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code: int = 200) -> None:
        self._send(code, json.dumps(obj, ensure_ascii=False).encode(),
                   "application/json; charset=utf-8")

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/labels":
            qs = parse_qs(parsed.query)
            date = (qs.get("date") or [self.date])[0]
            self._json({"labels": feedback_of(common.read_state(), date)})
            return
        if parsed.path in ("/", "/index.html"):
            try:
                with open(self.html_path, "rb") as f:
                    self._send(200, f.read(), "text/html; charset=utf-8")
            except OSError:
                self._send(404, b"no html", "text/plain; charset=utf-8")
            return
        self._send(404, b"not found", "text/plain; charset=utf-8")

    def do_POST(self) -> None:
        if urlparse(self.path).path != "/api/label":
            self._send(404, b"not found", "text/plain; charset=utf-8")
            return
        try:
            n = int(self.headers.get("Content-Length") or 0)
            payload = json.loads(self.rfile.read(n) or b"{}")
        except (ValueError, json.JSONDecodeError):
            self._json({"ok": False, "error": "bad json"}, 400)
            return
        tid = str(payload.get("tweet_id") or "")
        if not tid:
            self._json({"ok": False, "error": "missing tweet_id"}, 400)
            return
        verdict = int(payload.get("verdict") or 0)
        interest = int(payload.get("interest") or 0)
        reason = payload.get("reason")
        if reason and reason not in REASONS:
            reason = None
        write_label(tid, verdict, payload.get("date") or self.date,
                    payload.get("area") or "all", reason, interest)
        self._json({"ok": True})


def serve(html_path: str, date: str, port: int, open_browser: bool) -> int:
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
    url = f"http://127.0.0.1:{httpd.server_address[1]}/"
    print(f"服务已启动：{url}  (Ctrl-C 停止)")
    print(f"页面：{html_path}")
    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止")
    finally:
        httpd.server_close()
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=common.today_cst())
    ap.add_argument("--html", default=None, help="指定 HTML；默认 out/<date>.html")
    ap.add_argument("--port", type=int, default=8766)
    ap.add_argument("--no-open", action="store_true")
    ap.add_argument("--import", dest="do_import", action="store_true",
                    help="从 stdin 读反馈码写入 state.json")
    ap.add_argument("--show", action="store_true", help="打印反馈统计")
    args = ap.parse_args()

    if args.do_import:
        return do_import()
    if args.show:
        return do_show(args.date if args.date != common.today_cst() else None)

    path = args.html or os.path.join(common.OUT_DIR, f"{args.date}.html")
    if not os.path.exists(path):
        print(f"找不到页面：{path}，先跑 render.py", file=sys.stderr)
        return 1
    return serve(path, args.date, args.port, not args.no_open)


if __name__ == "__main__":
    raise SystemExit(main())
