#!/usr/bin/env python3
"""补全文判断留痕：triage 子会话每轮写 run/triage.json，下一步不看推理过程只看结论。

问题：旧流程只把待补 ID 写进 tmp/ids.txt，补完就清空，事后无法说明「哪些帖子
判断过、为什么没补」。本脚本把每轮结论落到 run 目录：

  record  追加一轮判断：need_expand 为待补全文的帖子 ID（空数组 = 无需再补）。
  ids     读最后一轮 need_expand，写成 tmp/ids.txt 供 fetch.py --expand-ids 使用。

triage 子会话的循环：record（挑 ID）→ ids → fetch/build/prepare → record（复核）→
直到某轮 need_expand 为空。主会话只读 pipeline.py status 和 triage.json 的结论。

用法:
  python3 scripts/triage.py record --date 2026-12-11 --need id1,id2 --note "第一轮"
  python3 scripts/triage.py record --date 2026-12-11 --need-file tmp/ids.txt
  python3 scripts/triage.py ids    --date 2026-12-11 [--out tmp/ids.txt]
退出码：0 = 成功；1 = 输入缺失/ID 非法；2 = run 不存在。
"""
from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

SCHEMA_VERSION = "1"
FILENAME = "triage.json"


def path(date: str, run_id: str) -> str:
    return os.path.join(common.run_dir(date, run_id), FILENAME)


def _load(date: str, run_id: str) -> dict:
    data = common.load_json(path(date, run_id))
    if not isinstance(data, dict) or not isinstance(data.get("rounds"), list):
        return {"schema_version": SCHEMA_VERSION, "date": date, "rounds": []}
    return data


def _read_need(args) -> list[str] | None:
    if args.need is None and args.need_file is None:
        print("record 需要 --need 或 --need-file（无需补全文时传 --need \"\"）",
              file=sys.stderr)
        return None
    ids: list[str] = []
    if args.need:
        ids += [part.strip() for part in args.need.replace("\n", ",").split(",")]
    if args.need_file:
        try:
            with open(args.need_file, encoding="utf-8") as f:
                ids += [line.strip() for line in f]
        except OSError as e:
            print(f"读取待补 ID 失败：{e}", file=sys.stderr)
            return None
    ids = [i for i in ids if i]
    seen: set[str] = set()
    dup: list[str] = []
    for tid in ids:
        if tid in seen:
            dup.append(tid)
        seen.add(tid)
    if dup:
        print(f"待补 ID 重复：{dup}", file=sys.stderr)
        return None
    return ids


def record(date: str, run_id: str, need: list[str], note: str | None) -> int:
    structured = common.load_json(common.structured_path(date))
    if not structured:
        print(f"缺少结构化数据：{common.structured_path(date)}，先跑 build.py",
              file=sys.stderr)
        return 1
    known = {p.get("tweet_id") for p in structured.get("posts") or []}
    missing = [tid for tid in need if tid not in known]
    if missing:
        print(f"待补 ID 不在 structured 里：{missing[:5]}", file=sys.stderr)
        return 1

    data = _load(date, run_id)
    data["schema_version"] = SCHEMA_VERSION
    data["date"] = date
    entry = {"need_expand": need, "at": common.now_iso()}
    if note:
        entry["note"] = note
    data["rounds"].append(entry)
    common.save_json(path(date, run_id), data)
    print(f"第 {len(data['rounds'])} 轮：待补 {len(need)} 条")
    print(f"记录：{path(date, run_id)}")
    return 0


def ids(date: str, run_id: str, out: str | None) -> int:
    data = common.load_json(path(date, run_id))
    if not isinstance(data, dict) or not data.get("rounds"):
        print(f"缺少补全文记录：{path(date, run_id)}，先跑 triage.py record",
              file=sys.stderr)
        return 1
    need = data["rounds"][-1].get("need_expand") or []
    out_path = os.path.abspath(out) if out else os.path.join(common.ROOT, "tmp", "ids.txt")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(need) + ("\n" if need else ""))
    if need:
        print(f"待补 {len(need)} 条 → {out_path}")
    else:
        print("最新一轮无需补全文，ids.txt 已清空")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=("record", "ids"))
    ap.add_argument("--date", default=common.today_cst())
    ap.add_argument("--run", default=None, help="复用指定 run_id（默认 latest/current）")
    ap.add_argument("--need", default=None, help="逗号分隔的待补帖子 ID（空字符串表示无需补）")
    ap.add_argument("--need-file", default=None, help="一行一个 ID 的文件")
    ap.add_argument("--note", default=None, help="本轮备注")
    ap.add_argument("--out", default=None, help="ids 输出路径（默认 tmp/ids.txt）")
    args = ap.parse_args()

    run_id = args.run or common.current_run_id(args.date)
    if not run_id:
        print(f"未找到 run：先跑 prepare_digest.py --date {args.date} 创建",
              file=sys.stderr)
        return 2

    if args.action == "ids":
        return ids(args.date, run_id, args.out)
    need = _read_need(args)
    if need is None:
        return 1
    return record(args.date, run_id, need, args.note)


if __name__ == "__main__":
    raise SystemExit(main())
