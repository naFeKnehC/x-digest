#!/usr/bin/env python3
"""digest 校验：对 run 目录里的来源包 / 根筛 / 展开 / 内容计划 / 最终 digest 做一致性检查。

不依赖重型测试框架，纯标准库，读文件或纯内存跑。分六块：
  1. 来源包（run 目录 prepare.json）：schema_version=2、根筛输入不含关联帖 ID 清单、
     覆盖全部 structured posts（不漏不重复）、生成稳定。
  2. 根筛（root-decisions.json）：decisions（root_post_id → continue/discard）覆盖
     来源包根集合、取值合法。
  3. 展开包（expanded.json，可选）：含且仅含 continue 包，无弃包/跨包混入。
  4. 内容计划（content-plan.json）：结构合法 + 来源包归属（每个 continue 根恰好一次、
     弃包/未知根禁止混入）。
  5. digest（src/data/digest/<date>.json）：新内容包结构必须与 assemble 重算结果逐字段一致；
     老版单帖结构仍可校验（走 check_legacy_digest）。
  6. 渲染：render.build_view 对新/老 digest 都能构造不抛异常。

用法:
  python3 scripts/validate_digest.py --date 2026-12-01 [--run <run_id>]
                                     [--digest <path>] [--plan <path>] [--quiet]
退出码：0 = 全过；1 = 有 FAIL；2 = 缺关键输入（structured / digest）。

缺文件或错结构一律记为 FAIL（非零退出），不靠错误文案里的「缺少/跳过」字样来决定
跳过；只有老版 digest 流程里 prepare/decisions/plan 属于可选输入才不强制。
"""
from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402
import prepare_digest  # noqa: E402
import assemble_digest  # noqa: E402
import render  # noqa: E402
import item_rules  # noqa: E402

CHECK_NAMES = {
    "prepare": "来源包",
    "decisions": "根筛覆盖",
    "expanded": "展开包",
    "plan": "内容计划",
    "digest": "digest 结构",
    "render": "渲染构造",
}


def _fail(problems: list[str], msg: str) -> None:
    problems.append(msg)


def is_content_digest(digest: dict | None) -> bool:
    """digest 是否为新「内容包」结构（schema_version=2 或 item 含 content_id）。"""
    if str((digest or {}).get("schema_version")) == "2":
        return True
    return common.is_content_digest(digest)


# ---------------------------------------------------------------- 来源包

def check_prepare(structured: dict, prepared: dict | None) -> list[str]:
    if prepared is None:
        return ["缺少 prepare 输出（run 目录 prepare.json），先跑 prepare_digest.py"]
    errs: list[str] = []
    posts = {p["tweet_id"] for p in structured.get("posts") or []}
    if str(prepared.get("schema_version")) != "2":
        _fail(errs, f"prepare schema_version 应为 2，实际 {prepared.get('schema_version')!r}")

    roots = prepared.get("roots")
    if not isinstance(roots, list) or not roots:
        _fail(errs, "prepare.roots 为空或缺失")
        return errs

    seen: set[str] = set()
    for r in roots:
        if not isinstance(r, dict):
            _fail(errs, f"roots 每项应为对象，实际 {r!r}")
            continue
        rid = r.get("root_post_id") or ""
        if not rid:
            _fail(errs, "存在缺 root_post_id 的根")
            continue
        if rid in seen:
            _fail(errs, f"root_post_id 重复：{rid}")
        seen.add(rid)
        if rid not in posts:
            _fail(errs, f"root_post_id {rid} 不在 structured posts 里")
        root = r.get("root") or {}
        if root.get("tweet_id") != rid:
            _fail(errs, f"root_post_id {rid} 与 root.tweet_id 不一致")
        if "related_post_ids" in r or "related_posts" in r:
            _fail(errs, f"根筛输入 {rid} 不应含关联帖 ID 清单（只给 related_count）")
        rc = r.get("related_count")
        if not isinstance(rc, int):
            _fail(errs, f"root_post_id {rid} 的 related_count 应为整数，实际 {rc!r}")

    # 生成稳定：重跑 build_packages → to_root_input 应与落盘一致（无时间戳）
    fresh_full = prepare_digest.build_packages(structured)
    fresh = prepare_digest.to_root_input(fresh_full)
    if prepared != fresh:
        _fail(errs, "来源包生成不稳定：重跑 build_packages 结果与落盘 prepare.json 不一致")

    # 不漏不重复：全部 structured posts 恰好被覆盖一次
    covered: set[str] = set()
    for p in fresh_full["packages"]:
        covered.add(p["root_post_id"])
        covered.update(r["tweet_id"] for r in p["related_posts"])
    if covered != posts:
        _fail(errs, f"来源包覆盖异常：漏 {len(posts - covered)} 条 / 多 {len(covered - posts)} 条")
    return errs


# ---------------------------------------------------------------- 根筛

def check_decisions(prepared: dict | None, decisions_data: dict | None) -> list[str]:
    if decisions_data is None:
        return ["缺少根筛输出（run 目录 root-decisions.json）"]
    errs: list[str] = []
    if str(decisions_data.get("schema_version")) != "2":
        _fail(errs, "root-decisions schema_version 应为 2")
    extra_keys = set(decisions_data) - {"schema_version", "date", "decisions"}
    if extra_keys:
        _fail(errs, f"root-decisions 含未定义字段：{sorted(extra_keys)}")
    decisions = decisions_data.get("decisions")
    if not isinstance(decisions, dict):
        _fail(errs, "root-decisions 缺少 decisions（root_post_id → continue/discard）")
        return errs
    if prepared is not None:
        if decisions_data.get("date", prepared.get("date")) != prepared.get("date"):
            errs.append("根筛日期与来源包不一致")
        root_ids = {r["root_post_id"] for r in prepared.get("roots") or []}
        errs += prepare_digest._decisions_error(root_ids, decisions)
    else:
        bad = {k: v for k, v in decisions.items() if v not in prepare_digest.DECISION_VALUES}
        if bad:
            _fail(errs, f"根筛取值非法（应为 continue/discard）：{bad}")
    return errs


# ---------------------------------------------------------------- 展开包

def check_expanded(structured: dict, decisions: dict | None, expanded: dict | None) -> list[str]:
    if expanded is None:
        return ["缺少 expanded 输出，请先运行 prepare_digest.py --expand"]
    if not isinstance(decisions, dict):
        return ["需要有效的根筛结果校验展开包"]
    expected = prepare_digest.build_expanded(
        prepare_digest.build_packages(structured), decisions)
    return [] if expected == expanded else ["展开包与当前 structured 和根筛结果不一致"]


# ---------------------------------------------------------------- 内容计划

def check_plan(structured: dict, decisions: dict | None, plan: dict | None) -> list[str]:
    if plan is None:
        return ["缺少内容计划（run 目录 content-plan.json）"]
    if not isinstance(decisions, dict):
        return ["需要有效的根筛结果校验内容计划"]
    full = prepare_digest.build_packages(structured)
    pkg_by_root = {p["root_post_id"]: p for p in full["packages"]}
    continue_roots = {k for k, v in decisions.items() if v == prepare_digest.CONTINUE}
    discard_roots = {k for k, v in decisions.items() if v == prepare_digest.DISCARD}
    return assemble_digest.validate_plan(structured, continue_roots, discard_roots,
                                         pkg_by_root, plan)


# ---------------------------------------------------------------- digest

def check_digest(structured: dict, digest: dict | None, decisions: dict | None,
                 plan: dict | None) -> list[str]:
    if digest is None:
        return ["缺少 digest（src/data/digest/<date>.json）"]
    if is_content_digest(digest):
        return check_content_digest(structured, digest, decisions, plan)
    return check_legacy_digest(structured, digest)


def check_content_digest(structured: dict, digest: dict, decisions: dict | None,
                         plan: dict | None) -> list[str]:
    """新内容包 digest 必须与 assemble 重算结果逐字段一致（ID / post_ids 由脚本推导）。"""
    if not isinstance(decisions, dict):
        return ["缺少根筛输出，无法校验 digest 与内容计划一致性"]
    if plan is None:
        return ["缺少内容计划，无法校验 digest 与内容计划一致性"]
    expected, errs = assemble_digest.assemble(structured, decisions, plan)
    if errs:
        return [f"内容计划校验失败：{errs[0]}"] + [f"  - {e}" for e in errs[1:]]
    if expected != digest:
        return ["digest 与 assemble 重算结果不一致（字段或 ID 被改动）"]
    shape = []
    for item in digest.get("items") or []:
        message = item_rules.category_error(item.get("category"))
        if message:
            shape.append(f"{item.get('content_id')} 的 category 非法：{message}")
    return shape


def check_legacy_digest(structured: dict, digest: dict) -> list[str]:
    errs: list[str] = []
    posts = {p["tweet_id"] for p in structured.get("posts") or []}
    items = digest.get("items") or []
    seen: set[str] = set()
    for it in items:
        tid = it.get("tweet_id") or ""
        if not tid:
            _fail(errs, "存在缺 tweet_id 的 item（老结构）")
            continue
        if tid not in posts:
            _fail(errs, f"item 的 tweet_id {tid} 不在 structured posts 里")
        if tid in seen:
            _fail(errs, f"tweet_id {tid} 重复")
        seen.add(tid)
    return errs


# ---------------------------------------------------------------- 渲染

def check_render(structured: dict, digest: dict | None) -> list[str]:
    if digest is None:
        return []
    errs: list[str] = []
    try:
        vm = render.build_view(structured, digest)
        if not isinstance(vm, dict) or "views" not in vm or "stats" not in vm:
            _fail(errs, "build_view 返回结构异常")
        else:
            render.render_html(vm)
            render.render_markdown(vm)
    except Exception as e:  # noqa: BLE001 —— 校验层要兜住一切渲染异常
        _fail(errs, f"渲染构造失败：{type(e).__name__}: {e}")
    return errs


# ---------------------------------------------------------------- 主流程

def resolve_run_id(date: str, args) -> str | None:
    if getattr(args, "run", None):
        return args.run
    return common.current_run_id(date)


def run(date: str, run_id: str | None = None, *,
        digest_file: str | None = None,
        plan_file: str | None = None) -> tuple[int, list[str]]:
    """校验指定日期的数据链。

    `digest_file` 可指向测试产物（src/work/renders/），默认 src/data/digest/<date>.json；
    `plan_file` 可指向测试内容计划，默认 run 目录的 content-plan.json。
    """
    lines: list[str] = []
    structured = common.load_json(common.structured_path(date))
    if not structured:
        lines.append(f"[FAIL] 缺 structured：{common.structured_path(date)}（先跑 build.py）")
        return 2, lines

    digest_path = os.path.abspath(digest_file) if digest_file \
        else common.digest_path(date)
    digest = common.load_json(digest_path)
    if not digest:
        lines.append(f"[FAIL] 缺 digest：{digest_path}")
        return 2, lines

    content = is_content_digest(digest)

    prepared = decisions_data = expanded = plan = None
    if run_id:
        rdir = common.run_dir(date, run_id)
        prepared = common.load_json(os.path.join(rdir, "prepare.json"))
        decisions_data = common.load_json(os.path.join(rdir, "root-decisions.json"))
        expanded = common.load_json(os.path.join(rdir, "expanded.json"))
        plan = common.load_json(os.path.abspath(plan_file) if plan_file
                                else os.path.join(rdir, "content-plan.json"))
        decisions = (decisions_data or {}).get("decisions") \
            if isinstance(decisions_data, dict) else None
    else:
        decisions = None

    results: list[tuple[str, list[str]]] = []
    if content:
        # 新流程：prepare / decisions / expanded / plan 为必需输入，缺则 FAIL
        results.append(("prepare", check_prepare(structured, prepared)))
        results.append(("decisions", check_decisions(prepared, decisions_data)))
        results.append(("expanded", check_expanded(structured, decisions, expanded)))
        results.append(("plan", check_plan(structured, decisions, plan)))
        results.append(("digest", check_content_digest(structured, digest, decisions, plan)))
    else:
        # 老版 digest：新流程产物可选，存在才校验
        if prepared is not None:
            results.append(("prepare", check_prepare(structured, prepared)))
            if decisions is not None:
                results.append(("decisions", check_decisions(prepared, decisions_data)))
        results.append(("digest", check_legacy_digest(structured, digest)))
    results.append(("render", check_render(structured, digest)))

    fails = 0
    for label, errs in results:
        if not errs:
            lines.append(f"[PASS] {CHECK_NAMES[label]}")
        else:
            fails += 1
            lines.append(f"[FAIL] {CHECK_NAMES[label]}")
            for e in errs:
                lines.append(f"        - {e}")
    return (1 if fails else 0), lines


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=common.today_cst())
    ap.add_argument("--run", default=None, help="复用指定 run_id（默认 latest/current）")
    ap.add_argument("--digest", default=None,
                    help="指定 digest 文件（默认 src/data/digest/<date>.json）")
    ap.add_argument("--plan", default=None,
                    help="指定内容计划文件（默认 run 目录的 content-plan.json）")
    ap.add_argument("--quiet", action="store_true", help="只打印 FAIL")
    args = ap.parse_args()
    code, lines = run(args.date, resolve_run_id(args.date, args),
                      digest_file=args.digest, plan_file=args.plan)
    for line in lines:
        if args.quiet and not line.startswith("[FAIL]"):
            continue
        print(line)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
