#!/usr/bin/env python3
"""清理项目内 tmp/：默认只审计，--apply 才删除。

保留策略：
  - src/work/runs/<date>/ 按北京时间自然日保留最近 N 天，整目录删除，不单独改 current
  - tmp/ 顶层普通文件按 mtime 保留最近 N 天，README.md 永不删除
  - tmp/__pycache__/ 直接清理；.venv 与 research 已迁出 tmp，不再特殊处理
  - backup* / audit* / rerun* 备份目录默认保留，--include-backups 才清理
  - symlink 只删除链接本身，绝不跟随到链接目标
  - 对真实仓库 tmp/ 执行 --apply 必须显式 --allow-real-tmp（库调用默认拒绝）
"""
from __future__ import annotations

import argparse
import os
import stat
import sys
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import TextIO

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_TMP = os.path.join(ROOT, "tmp")
DEFAULT_RUNS = os.path.join(ROOT, "src", "work", "runs")
CST = timezone(timedelta(hours=8))

KEEP_NAMES = {"README.md"}
CACHE_NAMES = {"__pycache__"}
BACKUP_PREFIXES = ("backup", "audit", "rerun")

CATEGORY_LABELS = {
    "runs": "runs",
    "files": "一次性文件",
    "cache": "缓存",
    "backups": "备份",
}


@dataclass
class Target:
    path: str
    category: str
    size: int
    is_dir: bool


@dataclass
class Plan:
    targets: list[Target] = field(default_factory=list)
    kept_backups: list[Target] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    @property
    def total_size(self) -> int:
        return sum(t.size for t in self.targets)


def _lstat(path: str) -> os.stat_result:
    return os.lstat(path)


def _path_size(path: str) -> int:
    st = _lstat(path)
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):
        return st.st_size
    total = 0
    for dirpath, dirnames, filenames in os.walk(path, followlinks=False):
        for name in list(dirnames):
            if os.path.islink(os.path.join(dirpath, name)):
                total += _lstat(os.path.join(dirpath, name)).st_size
                dirnames.remove(name)
        for name in filenames:
            try:
                total += _lstat(os.path.join(dirpath, name)).st_size
            except OSError:
                continue
    return total


def _inside_tmp(path: str, tmp_dir: str) -> bool:
    path = os.path.abspath(path)
    tmp_dir = os.path.abspath(tmp_dir)
    return path == tmp_dir or path.startswith(tmp_dir + os.sep)


def _cutoff_date(today, keep_days: int):
    if keep_days <= 0:
        return today + timedelta(days=1)
    return today - timedelta(days=keep_days - 1)


def _is_old_date(name: str, cutoff, today) -> bool:
    try:
        d = datetime.strptime(name, "%Y-%m-%d").date()
    except ValueError:
        return False
    return d < cutoff and d <= today


def _is_backup(name: str) -> bool:
    return name.lower().startswith(BACKUP_PREFIXES)


def _add(plan: Plan, path: str, category: str, base: str) -> None:
    if not _inside_tmp(path, base):
        plan.errors.append(f"拒绝处理根目录之外路径：{path}")
        return
    try:
        size = _path_size(path)
        is_dir = not os.path.islink(path) and os.path.isdir(path)
    except OSError as e:
        plan.errors.append(f"无法读取 {path}: {e}")
        return
    plan.targets.append(Target(path, category, size, is_dir))


def plan_cleanup(tmp_dir: str, keep_days: int = 7, include_backups: bool = False,
                 today=None, runs_root: str | None = None) -> Plan:
    plan = Plan()
    tmp_dir = os.path.abspath(tmp_dir)
    if os.path.islink(tmp_dir):
        plan.errors.append(f"tmp 本身是 symlink，拒绝跟随：{tmp_dir}")
        return plan
    if not os.path.isdir(tmp_dir):
        plan.errors.append(f"tmp 目录不存在：{tmp_dir}")
        return plan

    today = today or datetime.now(CST).date()
    cutoff = _cutoff_date(today, keep_days)
    cutoff_ts = datetime.combine(cutoff, datetime.min.time(), CST).timestamp()

    runs = os.path.abspath(runs_root) if runs_root else os.path.join(tmp_dir, "runs")
    if os.path.islink(runs):
        plan.errors.append(f"runs 是 symlink，跳过且不跟随：{runs}")
    elif os.path.isdir(runs):
        try:
            entries = sorted(os.scandir(runs), key=lambda e: e.name)
        except OSError as e:
            plan.errors.append(f"无法读取 {runs}: {e}")
            entries = []
        for entry in entries:
            if not _is_old_date(entry.name, cutoff, today):
                continue
            path = entry.path
            if entry.is_symlink():
                _add(plan, path, "runs", runs)
            elif entry.is_dir(follow_symlinks=False):
                _add(plan, path, "runs", runs)

    try:
        entries = sorted(os.scandir(tmp_dir), key=lambda e: e.name)
    except OSError as e:
        plan.errors.append(f"无法读取 {tmp_dir}: {e}")
        entries = []

    for entry in entries:
        name = entry.name
        path = entry.path
        if name in KEEP_NAMES or name == "runs":
            continue
        if name in CACHE_NAMES:
            _add(plan, path, "cache", tmp_dir)
            continue
        if entry.is_symlink():
            if _is_backup(name):
                if include_backups:
                    _add(plan, path, "backups", tmp_dir)
                else:
                    plan.kept_backups.append(Target(path, "backups", _path_size(path), False))
            elif _lstat(path).st_mtime < cutoff_ts:
                _add(plan, path, "files", tmp_dir)
            continue
        try:
            is_dir = entry.is_dir(follow_symlinks=False)
            is_file = entry.is_file(follow_symlinks=False)
        except OSError as e:
            plan.errors.append(f"无法读取 {path}: {e}")
            continue
        if is_dir:
            if _is_backup(name):
                if include_backups:
                    _add(plan, path, "backups", tmp_dir)
                else:
                    plan.kept_backups.append(Target(path, "backups", _path_size(path), True))
            continue
        if is_file:
            category = "cache" if name.endswith(".pyc") else "files"
            try:
                old = _lstat(path).st_mtime < cutoff_ts
            except OSError as e:
                plan.errors.append(f"无法读取 {path}: {e}")
                continue
            if old:
                _add(plan, path, category, tmp_dir)

    plan.targets.sort(key=lambda t: (t.category, t.path))
    return plan


def _remove_tree(path: str) -> None:
    for entry in os.scandir(path):
        p = entry.path
        if entry.is_symlink():
            os.unlink(p)
        elif entry.is_dir(follow_symlinks=False):
            _remove_tree(p)
        else:
            os.unlink(p)
    os.rmdir(path)


def _remove(path: str) -> None:
    if os.path.islink(path):
        os.unlink(path)
    elif os.path.isdir(path):
        _remove_tree(path)
    else:
        os.unlink(path)


def _size_text(size: int) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} GB"


def _print_plan(plan: Plan, tmp_dir: str, keep_days: int, apply: bool, out: TextIO) -> None:
    mode = "apply，实际删除" if apply else "dry-run，不删除"
    print(f"tmp 清理（{mode}）；保留最近 {keep_days} 天（北京时间）", file=out)
    print(f"tmp: {tmp_dir}", file=out)
    for category, label in CATEGORY_LABELS.items():
        items = [t for t in plan.targets if t.category == category]
        if not items:
            print(f"[{label}] 0 项，0 B", file=out)
            continue
        size = sum(t.size for t in items)
        print(f"[{label}] {len(items)} 项，{_size_text(size)}，将删除", file=out)
        for t in items:
            rel = os.path.relpath(t.path, tmp_dir)
            suffix = "/" if t.is_dir else ""
            print(f"  - {rel}{suffix}  {_size_text(t.size)}", file=out)
    if plan.kept_backups:
        size = sum(t.size for t in plan.kept_backups)
        print(f"[备份·保留] {len(plan.kept_backups)} 项，{_size_text(size)}"
              "（加 --include-backups 才清理）", file=out)
        for t in plan.kept_backups:
            suffix = "/" if t.is_dir else ""
            print(f"  - {os.path.relpath(t.path, tmp_dir)}{suffix}", file=out)
    print(f"合计：将删除 {len(plan.targets)} 项，释放约 {_size_text(plan.total_size)}", file=out)


def run_cleanup(tmp_dir: str, keep_days: int = 7, include_backups: bool = False,
                apply: bool = False, out: TextIO | None = None, today=None,
                allow_real_tmp: bool = False, runs_root: str | None = None) -> int:
    out = out or sys.stdout
    if apply and not allow_real_tmp:
        real_tmp = os.path.abspath(DEFAULT_TMP)
        target = os.path.abspath(tmp_dir)
        if target == real_tmp or target.startswith(real_tmp + os.sep):
            print("拒绝：对真实仓库 tmp 执行 --apply 需要显式 --allow-real-tmp。"
                  "请先 dry-run 确认清单。", file=sys.stderr)
            return 2
    plan = plan_cleanup(tmp_dir, keep_days, include_backups, today, runs_root)
    if plan.errors:
        for e in plan.errors:
            print(f"错误：{e}", file=sys.stderr)
        return 2
    _print_plan(plan, os.path.abspath(tmp_dir), keep_days, apply, out)
    if not plan.targets:
        print("没有需要清理的内容。", file=out)
        return 0
    if not apply:
        print("提示：确认无误后加 --apply 实际删除。", file=out)
        return 0

    deleted: dict[str, int] = {k: 0 for k in CATEGORY_LABELS}
    freed = 0
    errors = []
    for t in plan.targets:
        try:
            _remove(t.path)
        except OSError as e:
            errors.append(f"{t.path}: {e}")
            continue
        deleted[t.category] += 1
        freed += t.size
    counts = "，".join(f"{CATEGORY_LABELS[k]} {v}" for k, v in deleted.items())
    print(f"已删除 {sum(deleted.values())} 项（{counts}），释放 {_size_text(freed)}", file=out)
    if errors:
        for e in errors:
            print(f"删除失败：{e}", file=sys.stderr)
        print(f"失败 {len(errors)} 项，退出码 1。", file=sys.stderr)
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="清理项目 tmp/：默认 dry-run，--apply 才删除")
    ap.add_argument("--tmp-dir", default=DEFAULT_TMP,
                    help="要清理的 tmp 目录（默认项目 tmp/）")
    ap.add_argument("--runs-root", default=DEFAULT_RUNS,
                    help="runs 根目录（默认 src/work/runs）")
    ap.add_argument("--keep-days", type=int, default=7,
                    help="保留最近 N 天（默认 7；0 表示不保留）")
    ap.add_argument("--include-backups", action="store_true",
                    help="同时清理 backup* / audit* / rerun* 历史备份目录")
    ap.add_argument("--apply", action="store_true", help="实际删除（默认只打印）")
    ap.add_argument("--allow-real-tmp", action="store_true",
                    help="允许对真实仓库 tmp/ 执行 --apply（定时任务用；先 dry-run）")
    args = ap.parse_args(argv)
    if args.keep_days < 0:
        print("错误：--keep-days 不能为负数", file=sys.stderr)
        return 2
    return run_cleanup(args.tmp_dir, args.keep_days, args.include_backups, args.apply,
                       allow_real_tmp=args.allow_real_tmp, runs_root=args.runs_root)


if __name__ == "__main__":
    raise SystemExit(main())
