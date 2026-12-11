#!/usr/bin/env python3
"""译文清单与合并：把「需要翻译的帖子」和「翻译结果」从内容计划里拆出来。

内容计划子会话只写决策字段（tier/category/summary/why/…），不写译文；
翻译子会话读 translate-targets.json、只产出 translations.json；
本脚本负责两端的机械搬运：

  extract  从 content-plan 中挑选入选（有 tier）的非简体、非纯转推帖子，
           输出 translate-targets.json（带正文和上下文，供翻译子会话阅读）。
  merge    把 translations.json 合并进 content-plan（写入各 item 的 translations），
           校验 tweet_id 归属、文本非空且不是原文冒充。

落选项（无 tier）在页面上不铺正文，不进入翻译清单。

用法:
  python3 scripts/translations.py extract --date 2026-12-11 [--run <id>]
  python3 scripts/translations.py merge   --date 2026-12-11 [--run <id>]
退出码：0 = 成功；1 = 输入缺失或校验失败；2 = 参数/run 不存在。
"""
from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402
import prepare_digest  # noqa: E402
import assemble_digest  # noqa: E402

SCHEMA_VERSION = "1"
TARGETS_NAME = "translate-targets.json"
TRANSLATIONS_NAME = "translations.json"


def _posts_by_id(pkg_by_root: dict[str, dict]) -> dict[str, dict]:
    posts: dict[str, dict] = {}
    for pkg in pkg_by_root.values():
        root = pkg.get("root") or {}
        if root.get("tweet_id"):
            posts[root["tweet_id"]] = root
        for rel in pkg.get("related_posts") or []:
            if rel.get("tweet_id"):
                posts[rel["tweet_id"]] = rel
    return posts


def _needs_translation(post: dict) -> bool:
    """页面会展示正文的帖子才翻译：非简体中文，且不是纯转推（转推正文来自目标帖）。"""
    return post.get("script") != "zh-hans" and post.get("type") != "retweet"


def _pkg_by_root(date: str, run_id: str) -> dict[str, dict] | None:
    expanded = common.load_json(prepare_digest.expanded_path(date, run_id))
    if not expanded:
        print(f"缺少展开包：{prepare_digest.expanded_path(date, run_id)}，"
              f"先跑 prepare_digest.py --date {date} --expand", file=sys.stderr)
        return None
    return {p["root_post_id"]: p for p in expanded.get("packages") or []}


def _load_plan(date: str, run_id: str, plan_file: str | None) -> dict | None:
    path = os.path.abspath(plan_file) if plan_file \
        else assemble_digest.plan_path(date, run_id)
    plan = common.load_json(path)
    if not plan:
        print(f"缺少内容计划：{path}", file=sys.stderr)
        return None
    return plan


def _selected_items(plan: dict) -> list[dict]:
    return [it for it in plan.get("items") or []
            if isinstance(it, dict) and it.get("tier") is not None]


def extract(date: str, run_id: str, plan_file: str | None,
            out_file: str | None) -> int:
    plan = _load_plan(date, run_id, plan_file)
    if plan is None:
        return 1
    pkg_by_root = _pkg_by_root(date, run_id)
    if pkg_by_root is None:
        return 1
    posts = _posts_by_id(pkg_by_root)

    targets: list[dict] = []
    covered: dict[str, str] = {}   # tweet_id → plan_id
    for pitem in _selected_items(plan):
        pid = pitem.get("plan_id")
        roots = [r for r in pitem.get("source_roots") or [] if r in pkg_by_root]
        if not pid or not roots:
            continue
        existing = {tr.get("tweet_id") for tr in pitem.get("translations") or []
                    if isinstance(tr, dict)}
        post_ids = assemble_digest._derive_post_ids(roots, pkg_by_root)
        for tid in post_ids:
            post = posts.get(tid)
            if not post or not _needs_translation(post) or tid in existing:
                continue
            if tid in covered:
                print(f"错误：帖子 {tid} 同时属于 {covered[tid]} 和 {pid}",
                      file=sys.stderr)
                return 1
            covered[tid] = pid
            targets.append({
                "plan_id": pid,
                "title": pitem.get("title") or "",
                "summary": pitem.get("summary") or "",
                "tweet_id": tid,
                "author": post.get("author") or {},
                "created_at": post.get("created_at") or "",
                "url": post.get("url") or "",
                "script": post.get("script") or "other",
                "type": post.get("type") or "tweet",
                "text": (post.get("text_full") or post.get("text") or "").strip(),
            })

    payload = {
        "schema_version": SCHEMA_VERSION,
        "date": plan.get("date") or date,
        "targets": targets,
    }
    out_path = os.path.abspath(out_file) if out_file \
        else os.path.join(common.run_dir(date, run_id), TARGETS_NAME)
    common.save_json(out_path, payload)
    print(f"待翻译 {len(targets)} 条（入选内容项 {len(_selected_items(plan))} 个）")
    print(f"译文清单：{out_path}")
    return 0


def _load_translations(date: str, run_id: str, file: str | None) -> dict | None:
    path = os.path.abspath(file) if file \
        else os.path.join(common.run_dir(date, run_id), TRANSLATIONS_NAME)
    data = common.load_json(path)
    if not data:
        print(f"缺少译文文件：{path}", file=sys.stderr)
        return None
    if str(data.get("schema_version")) != SCHEMA_VERSION:
        print(f"译文文件 schema_version 应为 {SCHEMA_VERSION!r}", file=sys.stderr)
        return None
    if data.get("date") != date:
        print(f"译文文件日期 {data.get('date')!r} 与 {date} 不一致", file=sys.stderr)
        return None
    if not isinstance(data.get("translations"), list):
        print("译文文件缺少 translations 数组", file=sys.stderr)
        return None
    return data


def merge(date: str, run_id: str, plan_file: str | None,
          translations_file: str | None, out_file: str | None) -> int:
    plan = _load_plan(date, run_id, plan_file)
    if plan is None:
        return 1
    data = _load_translations(date, run_id, translations_file)
    if data is None:
        return 1
    pkg_by_root = _pkg_by_root(date, run_id)
    if pkg_by_root is None:
        return 1
    posts = _posts_by_id(pkg_by_root)

    # tweet_id → (item, item 的 post_ids)；只接受入选内容项里需要翻译的帖子
    owner: dict[str, tuple[dict, list[str]]] = {}
    for pitem in _selected_items(plan):
        roots = [r for r in pitem.get("source_roots") or [] if r in pkg_by_root]
        if not pitem.get("plan_id") or not roots:
            continue
        post_ids = assemble_digest._derive_post_ids(roots, pkg_by_root)
        for tid in post_ids:
            if _needs_translation(posts.get(tid) or {}):
                owner[tid] = (pitem, post_ids)

    errs: list[str] = []
    seen: set[str] = set()
    for i, tr in enumerate(data["translations"]):
        if not isinstance(tr, dict):
            errs.append(f"translations[{i}] 应为对象")
            continue
        tid = tr.get("tweet_id")
        text = tr.get("text")
        if not isinstance(tid, str) or not tid:
            errs.append(f"translations[{i}] 缺 tweet_id")
            continue
        if tid in seen:
            errs.append(f"译文重复：{tid}")
            continue
        seen.add(tid)
        if not isinstance(text, str) or not text.strip():
            errs.append(f"译文 {tid} 文本为空")
            continue
        if tid not in owner:
            errs.append(f"译文 {tid} 不是入选内容项里需要翻译的帖子"
                        f"（落选、简体中文或纯转推不翻译）")
            continue
        pitem, post_ids = owner[tid]
        post = posts.get(tid) or {}
        source = (post.get("text_full") or post.get("text") or "").strip()
        if source and text.strip() == source:
            errs.append(f"译文 {tid} 与原文相同，请写真正的中文译文")

    if errs:
        print(f"译文合并失败（{len(errs)} 处）：", file=sys.stderr)
        for e in errs:
            print(f"  - {e}", file=sys.stderr)
        return 1

    # 按 post_ids 顺序整理每个 item 的译文，避免顺序抖动
    by_item: dict[str, dict[str, str]] = {}
    for tr in data["translations"]:
        tid = tr["tweet_id"]
        pitem, _ = owner[tid]
        by_item.setdefault(pitem["plan_id"], {})[tid] = tr["text"].strip()
    for pitem in _selected_items(plan):
        pid = pitem.get("plan_id")
        if pid not in by_item:
            continue
        roots = [r for r in pitem.get("source_roots") or [] if r in pkg_by_root]
        post_ids = assemble_digest._derive_post_ids(roots, pkg_by_root)
        merged = {tr.get("tweet_id"): tr.get("text")
                  for tr in pitem.get("translations") or [] if isinstance(tr, dict)}
        merged.update(by_item[pid])
        pitem["translations"] = [{"tweet_id": tid, "text": merged[tid]}
                                 for tid in post_ids if merged.get(tid)]

    out_path = os.path.abspath(out_file) if out_file \
        else assemble_digest.plan_path(date, run_id)
    common.save_json(out_path, plan)
    print(f"合并 {len(seen)} 条译文 → {len(by_item)} 个内容项")
    print(f"内容计划：{out_path}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=("extract", "merge"))
    ap.add_argument("--date", default=common.today_cst())
    ap.add_argument("--run", default=None, help="复用指定 run_id（默认 latest/current）")
    ap.add_argument("--plan", default=None,
                    help="指定内容计划文件（默认 run 目录的 content-plan.json）")
    ap.add_argument("--translations", default=None,
                    help="指定译文文件（默认 run 目录的 translations.json）")
    ap.add_argument("--out", default=None,
                    help="输出文件（extract 默认 translate-targets.json，merge 默认覆盖 content-plan.json）")
    args = ap.parse_args()

    run_id = args.run or common.current_run_id(args.date)
    if not run_id:
        print(f"未找到 run：先跑 prepare_digest.py --date {args.date} 创建",
              file=sys.stderr)
        return 2

    if args.action == "extract":
        return extract(args.date, run_id, args.plan, args.out)
    return merge(args.date, run_id, args.plan, args.translations, args.out)


if __name__ == "__main__":
    raise SystemExit(main())
