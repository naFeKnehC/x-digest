#!/usr/bin/env python3
"""run 进度板：main 会话只读 pipeline.json 判断进度，不读各阶段推理过程。

每个 run 目录一份 `pipeline.json`，记录各阶段状态（pending/running/done/failed/
skipped）、时间、统计和备注。阶段顺序固定，主会话用 `status` 看「下一步是谁」，
子会话完成后用 `mark` 汇报结果。脚本不管业务校验，只维护状态。

阶段：
  prepare       来源包（prepare_digest.py）
  triage        补全文判断（AI 子会话 → triage.json）
  expand        展开 continue 包（prepare_digest.py --expand）
  root_triage   根筛（AI 子会话 → root-decisions.json）
  plan          内容计划（AI 子会话 → content-plan.json）
  translations  译文（translations.py extract/merge + AI 子会话）
  assemble      组装 digest（assemble_digest.py）
  validate      一致性校验（validate_digest.py）
  render        渲染 HTML/MD（render.py）

用法:
  python3 scripts/pipeline.py init   --date 2026-12-11 [--run <id>]
  python3 scripts/pipeline.py mark   --date 2026-12-11 --stage plan --status done --stats '{"items":70}'
  python3 scripts/pipeline.py status --date 2026-12-11 [--json]
退出码：0 = 成功；2 = run 不存在。
"""
from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

SCHEMA_VERSION = "1"
FILENAME = "pipeline.json"

STAGES = (
    ("prepare", "来源包"),
    ("triage", "补全文判断"),
    ("expand", "展开包"),
    ("root_triage", "根筛"),
    ("plan", "内容计划"),
    ("translations", "译文"),
    ("assemble", "组装 digest"),
    ("validate", "一致性校验"),
    ("render", "渲染"),
)
STAGE_KEYS = tuple(key for key, _ in STAGES)
STATUSES = ("pending", "running", "done", "failed", "skipped")


def path(date: str, run_id: str) -> str:
    return os.path.join(common.run_dir(date, run_id), FILENAME)


def _empty(date: str, run_id: str) -> dict:
    return {
        "schema_version": SCHEMA_VERSION,
        "date": date,
        "run_id": run_id,
        "updated_at": common.now_iso(),
        "stages": {key: {"status": "pending"} for key in STAGE_KEYS},
    }


def _load(date: str, run_id: str) -> dict | None:
    data = common.load_json(path(date, run_id))
    if not isinstance(data, dict):
        return None
    stages = data.get("stages")
    if not isinstance(stages, dict):
        return None
    return data


def _write(data: dict) -> None:
    data["updated_at"] = common.now_iso()
    common.save_json(path(data["date"], data["run_id"]), data)


def init(date: str, run_id: str, force: bool) -> int:
    existing = _load(date, run_id)
    if existing and not force and any(
            s.get("status") != "pending" for s in existing["stages"].values()):
        print(f"进度板已存在：{path(date, run_id)}（--force 才重置）", file=sys.stderr)
        return 1
    _write(_empty(date, run_id))
    print(f"进度板：{path(date, run_id)}")
    return 0


def mark(date: str, run_id: str, stage: str, status: str,
         note: str | None, stats: dict | None) -> int:
    if stage not in STAGE_KEYS:
        print(f"未知阶段 {stage!r}，可选：{', '.join(STAGE_KEYS)}", file=sys.stderr)
        return 2
    if status not in STATUSES:
        print(f"未知状态 {status!r}，可选：{', '.join(STATUSES)}", file=sys.stderr)
        return 2
    data = _load(date, run_id) or _empty(date, run_id)
    entry = {"status": status, "at": common.now_iso()}
    if note:
        entry["note"] = note
    if stats:
        entry["stats"] = stats
    data["stages"][stage] = entry
    _write(data)
    print(f"{stage} → {status}")
    return 0


def status(date: str, run_id: str, as_json: bool) -> int:
    data = _load(date, run_id)
    if data is None:
        print(f"缺少进度板：{path(date, run_id)}，先跑 pipeline.py init", file=sys.stderr)
        return 2
    if as_json:
        print(json.dumps(data, ensure_ascii=False, indent=1))
        return 0

    print(f"run {date}/{run_id}  更新于 {data.get('updated_at', '?')}")
    next_stage = None
    for key, label in STAGES:
        entry = data["stages"].get(key) or {}
        st = entry.get("status", "pending")
        bits = [st]
        if st == "running":
            bits.append("…")
        if entry.get("note"):
            bits.append(f"— {entry['note']}")
        if entry.get("stats"):
            bits.append("· " + " ".join(f"{k}={v}" for k, v in entry["stats"].items()))
        print(f"  {key:<13}{label:<10}" + " ".join(bits))
        if next_stage is None and st not in ("done", "skipped"):
            next_stage = key
    print(f"下一步：{next_stage or '完成'}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=("init", "mark", "status"))
    ap.add_argument("--date", default=common.today_cst())
    ap.add_argument("--run", default=None, help="复用指定 run_id（默认 latest/current）")
    ap.add_argument("--stage", default=None)
    ap.add_argument("--status", default=None)
    ap.add_argument("--note", default=None)
    ap.add_argument("--stats", default=None, help="JSON 对象，如 '{\"items\":70}'")
    ap.add_argument("--force", action="store_true", help="init 时重置已有进度")
    ap.add_argument("--json", action="store_true", help="status 输出原始 JSON")
    args = ap.parse_args()

    run_id = args.run or common.current_run_id(args.date)
    if not run_id:
        print(f"未找到 run：先跑 prepare_digest.py --date {args.date} 创建",
              file=sys.stderr)
        return 2

    if args.action == "init":
        return init(args.date, run_id, args.force)
    if args.action == "status":
        return status(args.date, run_id, args.json)

    if not args.stage or not args.status:
        print("mark 需要 --stage 和 --status", file=sys.stderr)
        return 2
    stats = None
    if args.stats:
        try:
            stats = json.loads(args.stats)
        except json.JSONDecodeError as e:
            print(f"--stats 不是合法 JSON：{e}", file=sys.stderr)
            return 2
        if not isinstance(stats, dict):
            print("--stats 必须是 JSON 对象", file=sys.stderr)
            return 2
    return mark(args.date, run_id, args.stage, args.status, args.note, stats)


if __name__ == "__main__":
    raise SystemExit(main())
