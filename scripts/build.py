#!/usr/bin/env python3
"""结构化层：data/raw/<date>/ → data/structured/<date>.json。

只做清洗和归一，不做打分、不做取舍——哪些值得看由 AI 在下一步判断。
每条帖子必须保留：头像、发帖人、原文（以及可用时的完整正文）。

用法:
  python3 scripts/build.py --date 2026-11-24
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

URL_RE = re.compile(r"https?://\S+")
WS_RE = re.compile(r"\s+")
RT_RE = re.compile(r"^RT\s+@\w+:?\s*")
MENTION_LEAD_RE = re.compile(r"^@(\w+)")


def clean(text: str) -> str:
    return WS_RE.sub(" ", text or "").strip()


def load_payload(path: str) -> dict:
    """兼容三种落盘形态：{result: str} / 裸响应 / 双层缓存包装。"""
    raw = common.load_json(path, {}) or {}
    if isinstance(raw.get("result"), str):
        raw = json.loads(raw["result"])
    inner = raw.get("data")
    if isinstance(inner, dict) and "data" in inner and "code" in inner:
        raw = inner
    return raw


def load_detail_texts(date: str) -> dict[str, str]:
    out = {}
    for path in glob.glob(os.path.join(common.raw_day_dir(date), "detail-*.json")):
        body = load_payload(path)
        data = body.get("data") or {}
        tid = str(data.get("id") or data.get("tweet_id") or "")
        text = data.get("text")
        if tid and text:
            out[tid] = text
    return out


def author_of(item: dict) -> dict:
    a = item.get("author") or {}
    handle = a.get("screen_name") or item.get("screen_name") or "?"
    return {
        "name": a.get("name") or handle,
        "handle": handle,
        "avatar": a.get("avatar") or "",
    }


def normalize(item: dict, details: dict[str, str]) -> dict | None:
    tid = str(item.get("tweet_id") or "")
    created = common.parse_twitter_time(item.get("created_at"))
    text = clean(item.get("text"))
    if not tid or not created or not text:
        return None

    author = author_of(item)
    rt = item.get("retweeted_tweet") if isinstance(item.get("retweeted_tweet"), dict) else None
    is_retweet = bool(rt) or bool(RT_RE.match(text))
    reply = MENTION_LEAD_RE.match(text)

    full = details.get(tid) or text
    truncated = tid not in details and common.looks_truncated(text, item.get("lang") or "")

    return {
        "tweet_id": tid,
        "url": f"https://x.com/{author['handle']}/status/{tid}",
        "author": author,
        "created_at": created.isoformat(),
        "text": text,
        "text_full": full,
        "truncated": truncated,
        "lang": item.get("lang") or "",
        "script": common.script_of(full, item.get("lang") or ""),
        "is_retweet": is_retweet,
        "is_reply": bool(reply),
        "already_reported": False,   # build_posts 里按 state.reported 填
    }


def build_posts(date: str, include_reported: bool = False,
                since=None, until=None) -> dict:
    details = load_detail_texts(date)
    files = sorted(glob.glob(os.path.join(common.raw_day_dir(date), "page-*.json")))
    if not files:
        raise FileNotFoundError(f"{common.raw_day_dir(date)} 下没有 page-*.json")

    by_id: dict[str, dict] = {}
    raw_entries = 0
    for path in files:
        body = load_payload(path)
        for item in (body.get("data") or {}).get("timeline") or []:
            if not isinstance(item, dict):
                continue
            raw_entries += 1
            post = normalize(item, details)
            if post and post["tweet_id"] not in by_id:
                by_id[post["tweet_id"]] = post

    state = common.read_state()
    reported = state.get("reported") or {}

    posts = []
    for p in by_id.values():
        p["already_reported"] = p["tweet_id"] in reported
        posts.append(p)
    posts.sort(key=lambda x: x["created_at"], reverse=True)
    if since or until:
        def in_window(p: dict) -> bool:
            dt = common.iso_to_dt(p["created_at"])
            return (not since or dt >= since) and (not until or dt <= until)
        posts = [p for p in posts if in_window(p)]

    candidates = [p["tweet_id"] for p in posts
                  if not p["is_retweet"] and not p["is_reply"]
                  and (include_reported or not p["already_reported"])]
    times = [p["created_at"] for p in posts]
    stats = {
        "raw_pages": len(files),
        "raw_entries": raw_entries,
        "unique": len(posts),
        "retweets": sum(1 for p in posts if p["is_retweet"]),
        "replies": sum(1 for p in posts if p["is_reply"]),
        "already_reported": sum(1 for p in posts if p["already_reported"]),
        "longtext": len(details),
        "truncated": sum(1 for p in posts if p["truncated"]),
        "candidates": len(candidates),
    }
    return {
        "date": date,
        "window": {"start": min(times) if times else None,
                   "end": max(times) if times else None},
        "stats": stats,
        "candidates": candidates,
        # 正文可能没给全的候选，给判断那一步挑「值不值得补全文」用，不是自动补
        "truncated_candidates": [p["tweet_id"] for p in posts
                                 if p["truncated"] and p["tweet_id"] in set(candidates)],
        "posts": posts,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=common.today_cst())
    ap.add_argument("--include-reported", action="store_true",
                    help="候选里保留已报过的帖子（补跑历史窗口用）")
    ap.add_argument("--since", default=None, help="只保留此后发布的帖子（ISO）")
    ap.add_argument("--until", default=None, help="只保留此前发布的帖子（ISO）")
    args = ap.parse_args()

    since = common.iso_to_dt(args.since) if args.since else None
    until = common.iso_to_dt(args.until) if args.until else None
    try:
        data = build_posts(args.date, args.include_reported, since, until)
    except FileNotFoundError as e:
        print(e, file=sys.stderr)
        return 1
    path = common.structured_path(args.date)
    common.save_json(path, data)
    s = data["stats"]
    print(f"窗口：{data['window']['start']} → {data['window']['end']}")
    print(f"原始 {s['raw_entries']} 条 → 去重 {s['unique']} 条"
          f"（转推 {s['retweets']} · 回复 {s['replies']} · 已报 {s['already_reported']}）")
    print(f"交给 AI 的候选：{s['candidates']} 条；长文补全 {s['longtext']} 条，"
          f"仍可能截断 {s['truncated']} 条")
    print(f"结构化数据：{path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
