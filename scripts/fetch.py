#!/usr/bin/env python3
"""抓取层：TikHub REST → src/data/raw/<date>/。

只做一件事：把原始响应按页落盘。解析、清洗、判断都在 build.py 和 AI 那一层。

用法:
  python3 scripts/fetch.py                      # 抓今天的列表时间线
  python3 scripts/fetch.py --date 2026-11-24 --since 2026-11-23T00:00:00Z
  python3 scripts/fetch.py --what members       # 列表成员
  python3 scripts/fetch.py --what followings --screen-name yourhandle
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

TIMELINE_PATH = "/api/v1/twitter/web/fetch_list_timeline"
DETAIL_PATH = "/api/v1/twitter/web/fetch_tweet_detail"
MEMBERS_PATH = "/api/v1/twitter/web/fetch_list_members"
FOLLOWINGS_PATH = "/api/v1/twitter/web/fetch_user_followings"

# (接口, data 下的列表键, 游标键, 落盘前缀)
ENDPOINTS = {
    "timeline": (TIMELINE_PATH, "timeline", "cursor", "page"),
    "members": (MEMBERS_PATH, "members", "cursor", "members"),
    "followings": (FOLLOWINGS_PATH, "following", "next_cursor", "followings"),
}
TRUNCATED_EN_MIN = 270


class FetchError(RuntimeError):
    pass


def resolve_auth(explicit: str | None = None) -> tuple[str, str]:
    """返回 (Authorization 头值, 来源)。绝不打印 token。"""
    if explicit:
        return (explicit if explicit.lower().startswith("bearer ") else f"Bearer {explicit}"), "--token"
    for key in ("TIKHUB_TOKEN", "TIKHUB_API_KEY"):
        v = os.environ.get(key)
        if v:
            return (v if v.lower().startswith("bearer ") else f"Bearer {v}"), f"env:{key}"
    # 项目根的 .env（开源仓库的主路径，已被 .gitignore 忽略）
    dotenv = common.dotenv_values()
    for key in ("TIKHUB_TOKEN", "TIKHUB_API_KEY"):
        v = (dotenv.get(key) or "").strip()
        if v:
            return (v if v.lower().startswith("bearer ") else f"Bearer {v}"), ".env"
    path = os.path.expanduser("~/.config/x-digest/tikhub.json")
    tok = (common.load_json(path, {}) or {}).get("token")
    if tok:
        return (tok if tok.lower().startswith("bearer ") else f"Bearer {tok}"), path
    magpie = os.path.expanduser("~/.config/magpie/library.json")
    for server in (common.load_json(magpie, {}) or {}).get("mcp", []):
        if server.get("name") == "tikhub-twitter":
            auth = (server.get("headers") or {}).get("Authorization")
            if auth:
                return auth, "magpie/library.json"
    raise FetchError(
        "找不到 TikHub 凭据：在项目根 .env 里写 TIKHUB_TOKEN=...（参考 .env.example），"
        "或设 TIKHUB_TOKEN 环境变量"
    )


def api_get(auth: str, path: str, params: dict, retries: int = 1) -> dict:
    url = f"{common.TIKHUB_API}{path}?{urlencode({k: v for k, v in params.items() if v})}"
    last_err = ""
    for attempt in range(retries + 1):
        proc = subprocess.run(
            ["curl", "-sS", "--max-time", "90",
             "-H", f"Authorization: {auth}",
             "-H", f"User-Agent: {common.USER_AGENT}",
             "-H", "Accept: application/json", url],
            capture_output=True, text=True,
        )
        if proc.returncode != 0:
            last_err = f"curl 退出码 {proc.returncode}: {proc.stderr[:200]}"
        else:
            try:
                body = json.loads(proc.stdout)
            except json.JSONDecodeError:
                last_err = f"响应不是 JSON（可能被 Cloudflare 拦）: {proc.stdout[:160]!r}"
            else:
                if body.get("code") == 200:
                    return body
                last_err = (f"code={body.get('code')} {body.get('message') or body.get('error')}"
                            f" | {json.dumps(body, ensure_ascii=False)[:200]}")
                if body.get("code") not in (400, 429, 500, 502, 503, 504):
                    break
        if attempt < retries:
            time.sleep(2)
    raise FetchError(f"{path} 请求失败：{last_err}")


def save_page(date: str, stamp: str, page: int, body: dict, prefix: str) -> str:
    path = os.path.join(common.raw_day_dir(date), f"{prefix}-{stamp}-{page:02d}.json")
    common.save_json(path, body)
    return path


def time_range(items: list[dict]) -> tuple[str | None, str | None]:
    times = [t for t in (common.parse_twitter_time(x.get("created_at")) for x in items) if t]
    if not times:
        return None, None
    return min(times).isoformat(), max(times).isoformat()


def expand_ids(date: str, ids: list[str], auth: str, errors: list) -> tuple[int, int]:
    """按给定 id 列表补拉完整正文（判断阶段粗筛后才知道哪些真的需要全文）。"""
    d = common.raw_day_dir(date)
    os.makedirs(d, exist_ok=True)
    done = skipped = 0
    for tid in ids:
        tid = str(tid).strip()
        if not tid or tid.startswith("#"):
            continue
        path = os.path.join(d, f"detail-{tid}.json")
        if os.path.exists(path):
            skipped += 1
            continue
        try:
            body = api_get(auth, DETAIL_PATH, {"tweet_id": tid})
        except FetchError as e:
            errors.append({"tweet_id": tid, "error": str(e)})
            continue
        common.save_json(path, body)
        done += 1
        print(f"  补全 {tid}")
    return done, skipped


def fetch(date: str, auth: str, what: str = "timeline", since: datetime | None = None,
          max_pages: int = 10, screen_name: str | None = None) -> dict:
    api_path, list_key, cursor_key, prefix = ENDPOINTS[what]
    base = {"screen_name": screen_name} if what == "followings" else {"list_id": common.LIST_ID}
    if what == "followings" and not screen_name:
        raise FetchError("followings 需要 --screen-name")

    stamp = datetime.now(timezone.utc).strftime("%H%M%S")
    cursor, seen, items_all, page = None, set(), [], 0
    stop_reason = "达到页数上限"
    hit_limit = False
    pages = []
    while page < max_pages:
        page += 1
        params = dict(base)
        if cursor:
            params["cursor"] = cursor
        body = api_get(auth, api_path, params)
        data = body.get("data") or {}
        items = [x for x in (data.get(list_key) or []) if isinstance(x, dict)]
        path = save_page(date, stamp, page, body, prefix)
        oldest, newest = time_range(items)
        items_all.extend(items)
        pages.append({"page": page, "file": os.path.basename(path),
                      "params": body.get("params") or params,
                      "count": len(items), "oldest": oldest, "newest": newest})
        print(f"第 {page} 页：{len(items)} 条"
              + (f"  {oldest} → {newest}" if oldest else "")
              + f"  → {os.path.basename(path)}")
        if not items:
            stop_reason = "空页"
            break
        if what == "timeline" and since and oldest and common.iso_to_dt(oldest) <= since:
            stop_reason = "已覆盖到窗口起点"
            break
        nxt = data.get(cursor_key)
        if not nxt:
            stop_reason = "没有下一页游标"
            break
        if nxt in seen:
            stop_reason = "游标重复，停止避免重复计费"
            print("  警告：cursor 重复，停止翻页", file=sys.stderr)
            break
        seen.add(nxt)
        cursor = nxt
    else:
        # 循环因页数上限结束：手里还有下一页游标，说明窗口没取完
        if cursor:
            hit_limit = True

    run = {"fetched_at": common.now_iso(), "date": date, "what": what,
           "since": since.isoformat() if since else None,
           "pages": pages, "total_items": len(items_all), "stop_reason": stop_reason,
           "hit_page_limit": hit_limit}
    oldest, newest = time_range(items_all)
    run["oldest"], run["newest"] = oldest, newest
    common.save_json(os.path.join(common.raw_day_dir(date), f"fetch-{stamp}.json"), run)
    print(f"停止原因：{stop_reason}；共 {len(items_all)} 条")
    if hit_limit:
        print(f"⚠️ 已达到页数上限 {max_pages} 页，窗口还没取完，后面可能还有内容；"
              f"需要时调大 --max-pages 或缩短窗口重跑", file=sys.stderr)

    # 水位线只向前推进，补跑历史不会拉回去
    if what == "timeline" and newest:
        state = common.read_state()
        current = state.get("last_window_end")
        if not current or common.iso_to_dt(newest) > common.iso_to_dt(current):
            state["last_window_end"] = newest
            common.write_state(state)
    return run


def waterline(hours: int) -> datetime:
    state = common.read_state()
    if state.get("last_window_end"):
        return common.iso_to_dt(state["last_window_end"])
    return datetime.now(timezone.utc) - timedelta(hours=hours)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=common.today_cst())
    ap.add_argument("--what", choices=sorted(ENDPOINTS), default="timeline")
    ap.add_argument("--screen-name", default=None)
    ap.add_argument("--since", default=None, help="窗口起点 ISO；默认取 state 里的水位线")
    ap.add_argument("--hours", type=int, default=24)
    ap.add_argument("--max-pages", type=int, default=10)
    ap.add_argument("--token", default=None)
    ap.add_argument("--expand-ids", default=None,
                    help="只补这些 tweet_id 的完整正文（一行一个，# 开头为注释）")
    args = ap.parse_args()

    # 只补全文模式：判断阶段粗筛后，把真正需要的 id 存成文件再补
    if args.expand_ids:
        try:
            auth, source = resolve_auth(args.token)
            print(f"凭据来源：{source}")
        except FetchError as e:
            print(f"抓取失败：{e}", file=sys.stderr)
            return 1
        with open(args.expand_ids, encoding="utf-8") as f:
            ids = [ln.strip() for ln in f if ln.strip() and not ln.strip().startswith("#")]
        errors: list = []
        n, skipped = expand_ids(args.date, ids, auth, errors)
        print(f"补全 {n} 条；已存在跳过 {skipped} 条；失败 {len(errors)} 条")
        for e in errors:
            print(f"  失败 {e['tweet_id']}: {e['error']}", file=sys.stderr)
        return 0 if n or skipped or len(ids) == len(errors) else 1

    since = None
    if args.what == "timeline":
        since = common.iso_to_dt(args.since) if args.since else waterline(args.hours)
    try:
        auth, source = resolve_auth(args.token)
        print(f"凭据来源：{source}")
        if since:
            print(f"窗口起点：{since.isoformat()}（UTC）")
        run = fetch(args.date, auth, args.what, since, args.max_pages,
                    args.screen_name)
    except FetchError as e:
        print(f"抓取失败：{e}", file=sys.stderr)
        return 1
    return 0 if run["total_items"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
