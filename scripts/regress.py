#!/usr/bin/env python3
"""维护后回归：用某天已有的判断结论，在隔离目录重走脚本链，确认还能产出 HTML。

改过脚本、模板或流程后，先跑这个再跑当天正式流程。回归不重新判断、不重新翻译：
根筛与内容计划复用该日期原 run，译文从原计划的 translations 里提取；只验证
prepare → 展开 → 骨架 → 计划校验 → 译文清单/合并 → 组装 → validate → 渲染
这一串脚本仍能跑通，且 HTML 非空。

产物全部写在 `src/work/regress/<date>-<HHMMSS>/` 下，通过 XDIGEST_DATA /
XDIGEST_WORK / XDIGEST_OUT 隔离，不碰 `src/data/digest/` 与 `out/`。

前提：原 run 有 `prepare.json`、`root-decisions.json`、`expanded.json`、
`content-plan.json`，且需要翻译的帖子在原计划里都有译文。

用法:
  python3 scripts/regress.py --date 2026-12-11 [--run <run_id>] [--dir <输出目录>]
退出码：0 = 全链路通过；1 = 某步失败或 HTML 异常；2 = 缺输入/run。
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

SCRIPTS = os.path.join(common.ROOT, "scripts")
SOURCE_FILES = ("prepare.json", "root-decisions.json", "expanded.json",
                "content-plan.json")


def _say(msg: str = "") -> None:
    print(msg, flush=True)


def _new_dir(date: str, out_dir: str | None) -> str:
    if out_dir:
        return os.path.abspath(out_dir)
    base = os.path.join(common.WORK_DIR, "regress",
                        datetime.now(common.CST).strftime(f"{date}-%H%M%S"))
    candidate, n = base, 2
    while os.path.exists(candidate):
        candidate = f"{base}-{n}"
        n += 1
    return candidate


def _env(root: str) -> dict:
    env = os.environ.copy()
    env["XDIGEST_DATA"] = os.path.join(root, "data")
    env["XDIGEST_WORK"] = os.path.join(root, "work")
    env["XDIGEST_OUT"] = os.path.join(root, "out")
    return env


def _step(script: str, args: list[str], env: dict) -> bool:
    cmd = [sys.executable, os.path.join(SCRIPTS, script), *args]
    proc = subprocess.run(cmd, capture_output=True, text=True, env=env,
                          cwd=common.ROOT)
    if proc.returncode != 0:
        _say(f"  ✗ {script} {' '.join(args)}（退出码 {proc.returncode}）")
        if proc.stdout.strip():
            _say(proc.stdout.rstrip())
        if proc.stderr.strip():
            _say(proc.stderr.rstrip())
        return False
    for line in proc.stdout.splitlines():
        if line.strip():
            _say(f"    {line}")
    return True


def _load(path: str) -> dict | None:
    return common.load_json(path)


def _prepare_root(date: str, run_id: str, root: str) -> tuple[str, dict] | None:
    """复制回归所需输入到隔离目录，返回 (隔离 run 目录, 原内容计划)。"""
    src_run = common.run_dir(date, run_id)
    for name in SOURCE_FILES:
        if not os.path.exists(os.path.join(src_run, name)):
            _say(f"缺少原 run 文件：{os.path.join(src_run, name)}")
            return None
    source_plan = _load(os.path.join(src_run, "content-plan.json"))
    if not source_plan:
        _say("原内容计划无法读取")
        return None

    src_structured = common.structured_path(date)
    if not os.path.exists(src_structured):
        _say(f"缺少结构化数据：{src_structured}")
        return None

    data_dir = os.path.join(root, "data")
    os.makedirs(os.path.join(data_dir, "structured"), exist_ok=True)
    shutil.copy2(src_structured,
                 os.path.join(data_dir, "structured", f"{date}.json"))

    dst_run = os.path.join(root, "work", "runs", date, run_id)
    os.makedirs(dst_run, exist_ok=True)
    for name in ("prepare.json", "root-decisions.json", "expanded.json"):
        shutil.copy2(os.path.join(src_run, name), os.path.join(dst_run, name))
    with open(os.path.join(root, "work", "runs", date, "current"), "w") as f:
        f.write(run_id + "\n")

    # 模拟内容计划子会话的产物：去掉译文，只留决策字段
    plan = json.loads(json.dumps(source_plan))
    for item in plan.get("items") or []:
        item.pop("translations", None)
    common.save_json(os.path.join(dst_run, "content-plan.json"), plan)
    return dst_run, source_plan


def _write_translations(targets_path: str, source_plan: dict,
                        dst_run: str) -> bool:
    """从原计划的 translations 里取出清单需要的条目，不补、不改。"""
    targets = _load(targets_path) or {}
    wanted = [t["tweet_id"] for t in targets.get("targets") or []]
    have: dict[str, str] = {}
    for item in source_plan.get("items") or []:
        for tr in item.get("translations") or []:
            if isinstance(tr, dict) and tr.get("tweet_id") and tr.get("text"):
                have[tr["tweet_id"]] = tr["text"]
    missing = [tid for tid in wanted if tid not in have]
    if missing:
        _say(f"原计划缺少 {len(missing)} 条译文，回归无法继续：{missing[:5]}…")
        return False
    payload = {
        "schema_version": "1",
        "date": source_plan.get("date"),
        "translations": [{"tweet_id": tid, "text": have[tid]} for tid in wanted],
    }
    common.save_json(os.path.join(dst_run, "translations.json"), payload)
    _say(f"    从原计划提取 {len(wanted)} 条译文")
    return True


def _check_html(path: str) -> bool:
    if not os.path.exists(path):
        _say(f"  ✗ 没有生成 HTML：{path}")
        return False
    size = os.path.getsize(path)
    with open(path, encoding="utf-8") as f:
        head = f.read(2048).lower()
    if size < 1024 or "<!doctype html" not in head or "<html" not in head:
        _say(f"  ✗ HTML 异常：{path}（{size} 字节）")
        return False
    _say(f"  ✓ HTML：{path}（{size // 1024} KB）")
    return True


def run(date: str, run_id: str, out_dir: str | None) -> int:
    root = _new_dir(date, out_dir)
    _say(f"回归目录：{root}")
    prepared = _prepare_root(date, run_id, root)
    if prepared is None:
        return 2
    dst_run, source_plan = prepared
    env = _env(root)
    targets_path = os.path.join(dst_run, "translate-targets.json")

    _say("\n[1/6] 内容计划自检（允许暂缺译文）")
    if not _step("assemble_digest.py",
                 ["--date", date, "--check-plan", "--no-translations"], env):
        return 1

    _say("\n[2/6] 提取译文清单")
    if not _step("translations.py", ["extract", "--date", date], env):
        return 1

    _say("\n[3/6] 复用原计划译文并合并")
    if not _write_translations(targets_path, source_plan, dst_run):
        return 1
    if not _step("translations.py", ["merge", "--date", date], env):
        return 1

    _say("\n[4/6] 完整计划校验与组装")
    if not _step("assemble_digest.py", ["--date", date, "--check-plan"], env):
        return 1
    if not _step("assemble_digest.py", ["--date", date], env):
        return 1

    _say("\n[5/6] 六项一致性校验")
    if not _step("validate_digest.py", ["--date", date], env):
        return 1

    _say("\n[6/6] 渲染")
    if not _step("render.py", ["--date", date], env):
        return 1

    digest = _load(os.path.join(root, "data", "digest", f"{date}.json")) or {}
    items = digest.get("items") or []
    _say("")
    _say(f"摘要：内容项 {len(items)} · 入选 "
         f"{sum(1 for i in items if i.get('selected'))} · "
         f"主题组 {len(digest.get('groups') or [])}")
    html = os.path.join(root, "out", date, f"{date}.html")
    if not _check_html(html):
        return 1
    _say("回归通过：正式数据与 out/ 未被改动。")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=common.today_cst())
    ap.add_argument("--run", default=None, help="复用指定 run_id（默认 latest/current）")
    ap.add_argument("--dir", default=None,
                    help="回归输出目录（默认 src/work/regress/<date>-<HHMMSS>）")
    args = ap.parse_args()

    run_id = args.run or common.current_run_id(args.date)
    if not run_id:
        _say(f"未找到 run：{args.date} 还没有完整 run，无法回归")
        return 2
    return run(args.date, run_id, args.dir)


if __name__ == "__main__":
    raise SystemExit(main())
