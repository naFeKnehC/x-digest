#!/usr/bin/env python3
"""结构化层：src/data/raw/<date>/ → src/data/structured/<date>.json。

只做清洗、归一、帖子去重、引用/转推关系抽取与信息合并，不做打分、不做取舍——
哪些值得看由 AI 在下一步判断。每条帖子保留头像、发帖人、原文（以及可用时的完整正文）。

关系字段（在归一后的帖子上新增，见 src/data/README.md）：
  type      original / quote / retweet / unexpanded_target
  target_id 该帖子直接 quote/retweet 的目标 tweet_id，没有则为 null
  in_timeline  是否直接出现在列表时间线里（false 表示只作为别人的目标被发现）

默认按「前一天（严格更早、最近一个有 page-*.json 的 raw 日期）原始 timeline 条目 id」
做一次跨天去重，只跳过 in_timeline 的原始条目，detail 与内层目标快照不受影响；
`--no-dedupe-prev` 关闭。`truncated` 只表示正文确定被折叠（以 … / ... 结尾），不是 X 字段。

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

WS_RE = re.compile(r"\s+")

# 合并优先级由处理顺序决定（见 build_posts 的 Pass 1/2/3）：
# timeline 自身记录 > detail 完整自身记录 > 内层目标快照。
# 同 ID 多来源合并时，高优先级来源决定 type / target_id / 字段值，低优先级只补缺失。


def clean(text: str) -> str:
    return WS_RE.sub(" ", text or "").strip()


def load_details(date: str) -> dict[str, dict]:
    """tweet_id → fetch_tweet_detail 的 data 对象（完整自身记录）。"""
    out: dict[str, dict] = {}
    for path in glob.glob(os.path.join(common.raw_day_dir(date), "detail-*.json")):
        body = common.load_payload(path)
        data = body.get("data") or {}
        if not isinstance(data, dict):
            continue
        tid = str(data.get("id") or data.get("tweet_id") or "")
        if tid:
            out[tid] = data
    return out


def author_of(item: dict) -> dict:
    a = item.get("author") or {}
    handle = a.get("screen_name") or item.get("screen_name") or "?"
    return {
        "name": a.get("name") or handle,
        "handle": handle,
        "avatar": a.get("avatar") or "",
    }


def extract_relation(item: dict) -> tuple[str | None, str | None, list[dict]]:
    """从一条自身记录里抽 quote / retweet 关系。

    返回 (type, target_id, targets)：
      type      None / 'quote' / 'retweet'（本记录自身明确提供的目标字段）
      target_id 直接目标 tweet_id；无目标 ID 时为 None（不推造，见 case E/F）
      targets   内层目标快照对象（quote 目标 / retweet 目标），交给 BFS 继续抽取

    retweet 优先于 quote：转推的自身字段是 retweeted_tweet（可能同时有冗余的
    retweet={id}），引用贴的自身字段是 quoted，两者在真实数据里互斥。
    """
    rt_obj = item.get("retweeted_tweet") if isinstance(item.get("retweeted_tweet"), dict) else None
    retweeted = item.get("retweeted")
    retweet_id = ""
    if isinstance(retweeted, dict):
        retweet_id = str(retweeted.get("id") or "").strip()

    q_obj = item.get("quoted") if isinstance(item.get("quoted"), dict) else None
    q_id = str(q_obj.get("tweet_id") or q_obj.get("id") or "").strip() if q_obj else ""

    if rt_obj is not None or retweet_id:
        # retweeted_tweet 对象优先；只有 retweet={id} 时（无目标对象）保留 target_id
        target_id = str(rt_obj.get("tweet_id") or rt_obj.get("id") or "").strip() if rt_obj else ""
        target_id = target_id or retweet_id or None
        return ("retweet", target_id, [rt_obj] if rt_obj is not None else [])
    if q_obj is not None:
        return ("quote", q_id or None, [q_obj])
    return (None, None, [])


def normalize_content(item: dict, details: dict[str, dict]) -> dict | None:
    """抽出与关系无关的内容字段。item 可以是 timeline 项、detail 或内层快照。"""
    tid = str(item.get("tweet_id") or item.get("id") or "")
    created = common.parse_twitter_time(item.get("created_at"))
    text = clean(item.get("text"))
    if not tid or not created or not text:
        return None

    author = author_of(item)
    detail = details.get(tid) or {}
    full_text = clean((detail.get("text") or "").strip() or text)
    # 有 detail 就用完整正文判定（detail 文本也可能仍被折叠）；否则用 timeline 文本。
    truncated = common.looks_truncated(full_text, item.get("lang") or "")

    return {
        "tweet_id": tid,
        "url": f"https://x.com/{author['handle']}/status/{tid}",
        "author": author,
        "created_at": created.isoformat(),
        "text": text,
        "text_full": full_text,
        "truncated": truncated,
        "lang": item.get("lang") or "",
        "script": common.script_of(full_text, item.get("lang") or ""),
    }


def _resolve_type(rec: dict) -> str:
    if rec.get("_has_relation") and rec.get("_rel_type"):
        return rec["_rel_type"]
    if rec.get("_own_record"):
        return "original"
    return "unexpanded_target"


def _merge_content(rec: dict, content: dict) -> None:
    """低优先级来源只补缺失字段，不覆盖已有值。"""
    for k, v in content.items():
        if k == "tweet_id":
            continue
        if not rec.get(k):
            rec[k] = v


def build_posts(date: str, dedupe_prev: bool = True,
                since=None, until=None) -> dict:
    details = load_details(date)
    files = sorted(glob.glob(os.path.join(common.raw_day_dir(date), "page-*.json")))
    if not files:
        raise FileNotFoundError(f"{common.raw_day_dir(date)} 下没有 page-*.json")

    # 跨天去重：只和「前一天接口层原始 timeline 条目 id」比对。
    # 不用 structured（同一原贴隔天被转发/评论是新的有价值内容，按它去重会误删）。
    prev_day = common.prev_raw_day(date) if dedupe_prev else None
    prev_ids = common.raw_timeline_ids(prev_day) if prev_day else set()
    deduped_prev = 0

    # tweet_id → 合并中的内部记录。下划线字段只用于合并，序列化前剥掉。
    by_id: dict[str, dict] = {}
    raw_entries = 0
    target_queue: list[dict] = []
    enqueued_snapshots: set[str] = set()   # 跳过完全重复快照，保留同 ID 的不同版本供合并

    def enqueue_targets(snapshots: list[dict]) -> None:
        for snap in snapshots:
            if not isinstance(snap, dict):
                continue
            fingerprint = json.dumps(snap, ensure_ascii=False, sort_keys=True)
            if fingerprint in enqueued_snapshots:
                continue
            enqueued_snapshots.add(fingerprint)
            target_queue.append(snap)

    # --- Pass 1：timeline 自身记录（in_timeline=true；与前一天重复的条目跳过） ---
    for path in files:
        body = common.load_payload(path)
        for item in (body.get("data") or {}).get("timeline") or []:
            if not isinstance(item, dict):
                continue
            raw_entries += 1
            tid = str(item.get("tweet_id") or item.get("id") or "").strip()
            if tid and tid in prev_ids:
                # 前一天已出现过的原始 timeline 条目：连同关系一起跳过，不 enqueue 目标。
                deduped_prev += 1
                continue
            content = normalize_content(item, details)
            if content is None:
                continue
            tid = content["tweet_id"]
            rel_type, rel_target, rel_targets = extract_relation(item)
            rec = by_id.get(tid)
            if rec is None:
                rec = dict(content)
                rec["_own_record"] = True
                rec["_in_timeline"] = True
                rec["_has_relation"] = rel_type is not None
                rec["_rel_type"] = rel_type
                rec["_rel_target"] = rel_target
                by_id[tid] = rec
            else:
                # 同一 tweet_id 跨页重复出现：首条为准，后续只补缺失、不降级
                rec["_own_record"] = True
                rec["_in_timeline"] = True
                if not rec["_has_relation"] and rel_type is not None:
                    rec["_has_relation"] = True
                    rec["_rel_type"] = rel_type
                    rec["_rel_target"] = rel_target
                _merge_content(rec, content)
            enqueue_targets(rel_targets)

    # --- Pass 2：detail 完整自身记录（text_full 富化 + 关系兜底） ---
    for tid, data in details.items():
        rec = by_id.get(tid)
        if rec is None:
            # 兜底：detail 单独作为自身记录（不常见，正常 detail 只对 timeline id 拉取）
            content = normalize_content(data, details)
            if content is None:
                continue
            rec = dict(content)
            rec["_own_record"] = True
            rec["_in_timeline"] = False
            rec["_has_relation"] = False
            rec["_rel_type"] = None
            rec["_rel_target"] = None
            by_id[tid] = rec
        rec["_own_record"] = True
        full = clean(data.get("text"))
        if full:
            rec["text_full"] = full
            # detail 文本也可能仍被折叠，按完整正文重新判定，而不是无条件置 false。
            rec["truncated"] = common.looks_truncated(full, rec.get("lang") or "")
            if not rec.get("text"):
                rec["text"] = full
            rec["script"] = common.script_of(full, rec.get("lang") or "")
        rel_type, rel_target, rel_targets = extract_relation(data)
        if not rec["_has_relation"] and rel_type is not None:
            rec["_has_relation"] = True
            rec["_rel_type"] = rel_type
            rec["_rel_target"] = rel_target
        enqueue_targets(rel_targets)

    # --- Pass 3：内层目标快照（BFS，只补 timeline/detail 没覆盖到的实体） ---
    while target_queue:
        snapshot = target_queue.pop(0)
        content = normalize_content(snapshot, details)
        if content is None:
            continue
        tid = content["tweet_id"]
        rel_type, rel_target, rel_targets = extract_relation(snapshot)
        rec = by_id.get(tid)
        if rec is None:
            # 只作为目标出现、没有自身记录 → 默认 unexpanded_target；
            # 若快照自身带关系字段，按观测记为 quote/retweet 并继续抽更深目标。
            rec = dict(content)
            rec["_own_record"] = False
            rec["_in_timeline"] = False
            rec["_has_relation"] = rel_type is not None
            rec["_rel_type"] = rel_type
            rec["_rel_target"] = rel_target
            by_id[tid] = rec
            enqueue_targets(rel_targets)
        else:
            # 已有 timeline/detail 记录：不降级、不覆盖关系，只补缺失字段
            if (not rec["_own_record"] and not rec["_has_relation"]
                    and rel_type is not None):
                # 之前只见过浅层快照，现在碰到带关系的快照 → 按观测补关系
                rec["_has_relation"] = True
                rec["_rel_type"] = rel_type
                rec["_rel_target"] = rel_target
                enqueue_targets(rel_targets)
            _merge_content(rec, content)

    # --- 组装 ---
    posts = []
    for rec in by_id.values():
        p = {k: v for k, v in rec.items() if not k.startswith("_")}
        p["type"] = _resolve_type(rec)
        p["target_id"] = rec.get("_rel_target")
        p["in_timeline"] = rec.get("_in_timeline", False)
        posts.append(p)

    timeline_posts = [p for p in posts if p["in_timeline"]]
    if since or until:
        def in_window(p: dict) -> bool:
            dt = common.iso_to_dt(p["created_at"])
            return (not since or dt >= since) and (not until or dt <= until)
        included_ids = {p["tweet_id"] for p in timeline_posts if in_window(p)}
        posts_by_id = {p["tweet_id"]: p for p in posts}
        pending_ids = list(included_ids)
        while pending_ids:
            post = posts_by_id[pending_ids.pop()]
            target_id = post.get("target_id")
            if target_id in posts_by_id and target_id not in included_ids:
                included_ids.add(target_id)
                pending_ids.append(target_id)
        posts = [p for p in posts if p["tweet_id"] in included_ids]
        timeline_posts = [p for p in posts if p["in_timeline"]]

    posts.sort(key=lambda x: x["created_at"], reverse=True)

    # window 描述筛选后的 timeline 时间范围，不被窗口外的引用目标拉宽。
    times = [p["created_at"] for p in timeline_posts]
    stats = {
        "raw_pages": len(files),
        "raw_entries": raw_entries,
        "deduped_prev": deduped_prev,
        "prev_day": prev_day,
        "unique": len(posts),
        "longtext": len(details),
        "truncated": sum(1 for p in posts if p["truncated"]),
        "original": sum(1 for p in posts if p["type"] == "original"),
        "quote": sum(1 for p in posts if p["type"] == "quote"),
        "retweet": sum(1 for p in posts if p["type"] == "retweet"),
        "unexpanded_target": sum(1 for p in posts if p["type"] == "unexpanded_target"),
    }
    return {
        "date": date,
        "window": {"start": min(times) if times else None,
                   "end": max(times) if times else None},
        "stats": stats,
        "posts": posts,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=common.today_cst())
    ap.add_argument("--no-dedupe-prev", action="store_true",
                    help="不按前一天原始 timeline 条目 id 去重（历史重跑/对比用）")
    ap.add_argument("--since", default=None, help="只保留此后发布的帖子（ISO）")
    ap.add_argument("--until", default=None, help="只保留此前发布的帖子（ISO）")
    args = ap.parse_args()

    since = common.iso_to_dt(args.since) if args.since else None
    until = common.iso_to_dt(args.until) if args.until else None
    try:
        data = build_posts(args.date, not args.no_dedupe_prev, since, until)
    except FileNotFoundError as e:
        print(e, file=sys.stderr)
        return 1
    path = common.structured_path(args.date)
    common.save_json(path, data)
    s = data["stats"]
    print(f"窗口：{data['window']['start']} → {data['window']['end']}")
    print(f"时间线 {s['raw_entries']} 条 → 实体 {s['unique']} 条"
          f"（original {s['original']} · quote {s['quote']}"
          f" · retweet {s['retweet']} · 目标 {s['unexpanded_target']}）")
    if s["prev_day"]:
        print(f"与前一天（{s['prev_day']}）原始 timeline 条目去重 {s['deduped_prev']} 条")
    else:
        print("没有更早的 raw 日期，跳过跨天去重")
    print(f"长文补全 {s['longtext']} 条，正文仍被折叠 {s['truncated']} 条（以 … 结尾）")
    print(f"结构化数据：{path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
