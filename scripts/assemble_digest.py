#!/usr/bin/env python3
"""digest 组装层：内容计划（content-plan.json）→ data/digest/<date>.json。

AI 只产出固定结构的「内容决策草案」（content-plan.json），确定性字段由本脚本推导：
  - root_post_ids：直接取自 AI 声明的来源包根帖（source_roots）。
  - post_ids：根帖置前、关联帖其后，关联帖从 structured 用 build_packages 确定性重建。
  - content_id：`c-<最小根帖ID>`（每个来源包恰好归属一个内容项，故全局唯一且稳定）。
  - group_id：按 groups 数组顺序 `g-<序号>`。
AI 不得自行填充 root_post_ids / post_ids / content_id / group_id 这些程序可推导字段。

严格校验通过后，用原子写（tmp + os.replace）落盘 data/digest/<date>.json；任何校验失败
都不会留下半写入的最终 JSON。校验覆盖：来源包归属（每个 continue 根恰好出现一次、弃包/
未知根禁止混入）、字段合法枚举、ID 唯一与引用关系、译文归属、groups 引用。

用法:
  python3 scripts/assemble_digest.py --date 2026-12-01 [--run <run_id>]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402
import prepare_digest  # noqa: E402

SCHEMA_VERSION = "2"

# 入选档位 / 暂留档位
TIER_SELECTED = {"must", "watch"}
TIER_MAYBE = "maybe"

# 合法枚举（与 judge.json / SOP 保持一致）
CATEGORIES = ("模型与能力", "编码工具与技巧", "AI 工作流与自动化", "产品与行业动态",
              "研究与方法", "市场观察", "人事与组织", "安全", "基建与平台",
              "AI 官方速览", "其他")
# 已废弃的旧分类：只为了让历史 run 目录的 content-plan 仍能重算与校验（历史 digest 不回改），
# 新计划不要再用；assemble 遇到时只提示、不报错。
LEGACY_CATEGORIES = ("工作流与产品",)
REASONS = (
    "纯情绪或玩梗，没有可用信息",
    "同一事件的重复表达，已由代表帖覆盖",
    "推广、引流或促销内容",
    "个股交易细节，对非持仓者没有普适价值",
    "闲聊或生活日常",
    "片段或纯链接，信息量不足以单独成条",
)

# 组装时从 content-plan 原样带出的决策字段（其余为脚本推导）
PLAN_ITEM_KEYS = ("tier", "category", "title", "summary", "why", "reason",
                  "relevance", "translations", "terms")
PLAN_KEYS = {"schema_version", "date", "brief", "items", "groups"}
PLAN_ITEM_INPUT_KEYS = {"plan_id", "source_roots", "selected", *PLAN_ITEM_KEYS}
GROUP_INPUT_KEYS = {"name", "summary", "terms", "item_ids"}


def plan_path(date: str, run_id: str) -> str:
    return os.path.join(common.run_dir(date, run_id), "content-plan.json")


def _content_id(source_roots: list[str]) -> str:
    """内容项稳定 ID：取最小根帖 ID 派生（每个根帖恰好归属一个内容项 → 全局唯一）。"""
    return f"c-{min(source_roots)}"


def validate_run_inputs(structured: dict, prepared: dict | None,
                        decisions_data: dict | None,
                        expanded: dict | None) -> tuple[dict | None, list[str]]:
    """写 digest 前核对同一 run 的三个阶段输入与当前 structured 一致。"""
    errs: list[str] = []
    if not isinstance(prepared, dict):
        return None, ["缺少或无法读取 prepare.json"]
    if not isinstance(decisions_data, dict):
        return None, ["缺少或无法读取 root-decisions.json"]
    if not isinstance(expanded, dict):
        return None, ["缺少或无法读取 expanded.json"]

    full = prepare_digest.build_packages(structured)
    expected_prepare = prepare_digest.to_root_input(full)
    if prepared != expected_prepare:
        errs.append("prepare.json 与当前 structured 重算结果不一致")

    if str(prepared.get("schema_version")) != str(prepare_digest.SCHEMA_VERSION):
        errs.append("prepare.json schema_version 错误")
    if prepared.get("date") != structured.get("date"):
        errs.append("prepare.json 日期与 structured 不一致")

    if str(decisions_data.get("schema_version")) != SCHEMA_VERSION:
        errs.append("root-decisions.json schema_version 必须为字符串 \"2\"")
    if decisions_data.get("date") != structured.get("date"):
        errs.append("root-decisions.json 日期与 structured 不一致")
    decisions = decisions_data.get("decisions")
    if not isinstance(decisions, dict):
        errs.append("root-decisions.json 缺少 decisions 对象")
        decisions = None
    else:
        root_ids = {p["root_post_id"] for p in full["packages"]}
        errs.extend(prepare_digest._decisions_error(root_ids, decisions))

    if decisions is not None:
        expected_expanded = prepare_digest.build_expanded(full, decisions)
        if expanded != expected_expanded:
            errs.append("expanded.json 与当前 structured / root-decisions 重算结果不一致")
    return decisions, errs


def _derive_post_ids(source_roots: list[str], pkg_by_root: dict[str, dict]) -> list[str]:
    """推导 post_ids：根帖全部置前（保持 source_roots 顺序）、关联帖其后（按包顺序展开）。

    这样 root_post_ids（= source_roots）始终是 post_ids 的前缀，满足 digest v2 约束。
    """
    roots = list(source_roots)
    related: list[str] = []
    for rid in source_roots:
        related.extend(r["tweet_id"] for r in pkg_by_root[rid].get("related_posts") or [])
    return roots + related


def validate_plan(structured: dict, continue_roots: set[str], discard_roots: set[str],
                  pkg_by_root: dict[str, dict], plan: dict) -> list[str]:
    """校验 content-plan 的结构与来源包归属，返回错误列表（空 = 合法）。"""
    errs: list[str] = []
    if not isinstance(plan, dict):
        return ["content-plan 顶层必须是对象"]
    posts = {p["tweet_id"] for p in structured.get("posts") or []}

    extra_keys = set(plan) - PLAN_KEYS
    if extra_keys:
        _err(errs, f"content-plan 含未定义字段：{sorted(extra_keys)}")

    if str(plan.get("schema_version")) != SCHEMA_VERSION:
        _err(errs, f"content-plan schema_version 应为字符串 {SCHEMA_VERSION!r}，"
                   f"实际 {plan.get('schema_version')!r}")
    if (plan.get("date") or "") != structured.get("date"):
        _err(errs, "content-plan 日期与 structured 不一致")

    brief = plan.get("brief")
    if not isinstance(brief, str) or not brief.strip():
        _err(errs, "content-plan.brief 必须是非空字符串")

    items = plan.get("items")
    if not isinstance(items, list):
        _err(errs, "content-plan.items 必须是数组")
        return errs

    plan_ids: set[str] = set()
    covered_roots: dict[str, str] = {}   # root_post_id → plan_id（检测重复归属）
    for pitem in items:
        if not isinstance(pitem, dict):
            _err(errs, f"items 每项应为对象，实际 {pitem!r}")
            continue
        extra_item_keys = set(pitem) - PLAN_ITEM_INPUT_KEYS
        if extra_item_keys:
            _err(errs, f"item 含未定义字段：{sorted(extra_item_keys)}")
        raw_pid = pitem.get("plan_id")
        pid = raw_pid.strip() if isinstance(raw_pid, str) else ""
        if not pid:
            _err(errs, "存在缺 plan_id 的 item")
            continue
        if pid in plan_ids:
            _err(errs, f"plan_id 重复：{pid}")
        plan_ids.add(pid)

        roots = pitem.get("source_roots")
        if not isinstance(roots, list) or not roots:
            _err(errs, f"{pid} 缺 source_roots 或为空")
            continue
        if any(not isinstance(rid, str) or not rid for rid in roots):
            _err(errs, f"{pid} 的 source_roots 必须全部是非空字符串 ID")
            continue
        if len(set(roots)) != len(roots):
            _err(errs, f"{pid} 的 source_roots 存在重复 ID")
        for rid in roots:
            if rid not in posts:
                _err(errs, f"{pid} 的 source_roots 含不在 structured posts 里的 ID：{rid}")
                continue
            if rid in discard_roots:
                _err(errs, f"{pid} 的 source_roots 含 discard 来源包根帖 {rid}，禁止混入")
            elif rid not in continue_roots:
                _err(errs, f"{pid} 的 source_roots 含非 continue 根帖 {rid}")
            prev = covered_roots.get(rid)
            if prev and prev != pid:
                _err(errs, f"来源包根帖 {rid} 同时归属 {prev} 和 {pid}（每个来源包至多一个内容项）")
            covered_roots[rid] = pid

        # 字段合法枚举（与最终 digest 结构校验同规则）
        valid_roots = [rid for rid in roots if rid in pkg_by_root]
        errs += _check_item_fields(pid, pitem, valid_roots, pkg_by_root)

    # 每个 continue 根恰好归属一个内容项（不漏）
    missing = continue_roots - set(covered_roots)
    if missing:
        _err(errs, f"有 {len(missing)} 个 continue 来源包未归入任何内容项：{sorted(missing)[:5]}…")

    # groups 引用
    errs += _check_groups(plan.get("groups"), plan_ids)
    return errs


def _check_item_fields(pid: str, pitem: dict, roots: list[str],
                       pkg_by_root: dict[str, dict]) -> list[str]:
    """校验单个内容项的决策字段合法枚举与译文归属。"""
    errs: list[str] = []
    text_values: dict[str, str] = {}
    for key in ("summary", "why", "reason", "title"):
        value = pitem.get(key)
        if value is None:
            text_values[key] = ""
        elif isinstance(value, str):
            text_values[key] = value
        else:
            _err(errs, f"{pid} 的 {key} 必须是字符串")
            text_values[key] = ""

    selected = pitem.get("selected")
    if not isinstance(selected, bool):
        _err(errs, f"{pid} 的 selected 应为布尔值，实际 {selected!r}")
        selected = bool(selected)

    tier = pitem.get("tier")
    if selected is True:
        if not isinstance(tier, str) or tier not in TIER_SELECTED:
            _err(errs, f"{pid} selected:true 但 tier={tier!r}（应为 must/watch）")
        if not text_values["summary"].strip():
            _err(errs, f"{pid} selected:true 但缺 summary")
        if not text_values["why"].strip():
            _err(errs, f"{pid} selected:true 但缺 why")
        if (pitem.get("category") or "") not in CATEGORIES + LEGACY_CATEGORIES:
            _err(errs, f"{pid} 的 category 非法（应为十一选一）：{pitem.get('category')!r}")
    else:
        if tier == TIER_MAYBE:
            if not text_values["summary"].strip():
                _err(errs, f"{pid} 是 maybe 但缺 summary")
        elif tier is None:
            if text_values["reason"] not in REASONS:
                _err(errs, f"{pid} 落选（无 tier）但 reason 非法（应为六选一）："
                           f"{text_values['reason']!r}")
        else:
            _err(errs, f"{pid} selected:false 但 tier={tier!r}（应为 maybe 或缺省）")

    rel = pitem.get("relevance")
    if rel is not None and rel != "high":
        _err(errs, f"{pid} 的 relevance 应为 high 或缺省，实际 {rel!r}")

    post_ids = _derive_post_ids(roots, pkg_by_root)
    post_id_set = set(post_ids)
    translations = pitem.get("translations")
    if translations is not None:
        if not isinstance(translations, list):
            _err(errs, f"{pid} 的 translations 应为数组 [{'{tweet_id,text}'}]")
        else:
            seen_tr: set[str] = set()
            for tr in translations:
                if not isinstance(tr, dict):
                    _err(errs, f"{pid} 的 translations 每项应为对象，实际 {tr!r}")
                    continue
                tid = (tr.get("tweet_id") or "")
                txt = tr.get("text")
                if not tid:
                    _err(errs, f"{pid} 的 translations 有缺 tweet_id 的项")
                    continue
                if not isinstance(tid, str) or tid not in post_id_set:
                    _err(errs, f"{pid} 的 translations 键 {tid} 不在推导出的 post_ids 里")
                if not isinstance(txt, str) or not txt.strip():
                    _err(errs, f"{pid} 的 translations 项 {tid} 缺 text")
                if isinstance(tid, str) and tid in seen_tr:
                    _err(errs, f"{pid} 的 translations 重复 {tid}")
                if isinstance(tid, str):
                    seen_tr.add(tid)

    for key in ("terms",):
        terms = pitem.get(key)
        if terms is None:
            continue
        if not isinstance(terms, list):
            _err(errs, f"{pid} 的 {key} 必须是数组")
            continue
        for term in terms:
            if not isinstance(term, dict) or set(term) != {"term", "explain"}:
                _err(errs, f"{pid} 的 {key} 每项必须仅含 term 和 explain")
            elif any(not isinstance(term.get(field), str) or not term[field].strip()
                     for field in ("term", "explain")):
                _err(errs, f"{pid} 的 {key} 中 term/explain 必须是非空字符串")
    return errs


def _check_groups(groups, plan_ids: set[str]) -> list[str]:
    errs: list[str] = []
    if not groups:
        return errs
    if not isinstance(groups, list):
        return ["content-plan.groups 应为数组"]
    item_to_group: dict[str, str] = {}
    for index, g in enumerate(groups):
        if not isinstance(g, dict):
            _err(errs, f"groups 每项应为对象，实际 {g!r}")
            continue
        extra_keys = set(g) - GROUP_INPUT_KEYS
        if extra_keys:
            _err(errs, f"group 含未定义字段：{sorted(extra_keys)}")
        raw_name = g.get("name")
        name = raw_name.strip() if isinstance(raw_name, str) else ""
        if not name:
            _err(errs, "存在缺 name 的 group")
        summary = g.get("summary")
        if not isinstance(summary, str) or not summary.strip():
            _err(errs, f"group {name!r} 缺 summary")
        terms = g.get("terms")
        if terms is not None:
            if not isinstance(terms, list):
                _err(errs, f"group {name!r} 的 terms 必须是数组")
            else:
                for term in terms:
                    if not isinstance(term, dict) or set(term) != {"term", "explain"}:
                        _err(errs, f"group {name!r} 的 terms 每项必须仅含 term 和 explain")
                    elif any(not isinstance(term.get(field), str) or not term[field].strip()
                             for field in ("term", "explain")):
                        _err(errs, f"group {name!r} 的 terms 中 term/explain 必须是非空字符串")
        item_ids = g.get("item_ids")
        if not isinstance(item_ids, list) or not item_ids:
            _err(errs, f"group {name!r} 的 item_ids 为空或缺失")
            continue
        if any(not isinstance(pid, str) or not pid for pid in item_ids):
            _err(errs, f"group {name!r} 的 item_ids 必须全部是非空字符串")
            continue
        if len(set(item_ids)) != len(item_ids):
            _err(errs, f"group {name!r} 的 item_ids 重复")
        if len(set(item_ids)) < 2:
            _err(errs, f"group {name!r} 至少应包含两个不同内容项（item_ids 只有 "
                       f"{len(set(item_ids))} 个，主题组不能只装一个内容项）")
        for pid in item_ids:
            if pid not in plan_ids:
                _err(errs, f"group {name!r} 的 item_ids 引用不存在的 plan_id：{pid}")
            prev = item_to_group.get(pid)
            if prev is not None:
                _err(errs, f"plan_id {pid} 同时属于多个 group")
            else:
                item_to_group[pid] = index
    return errs


def _err(errs: list[str], msg: str) -> None:
    errs.append(msg)


def legacy_categories(plan: dict) -> list[str]:
    """计划里仍在用的旧分类（只提示，不阻断）：历史 run 重算时会出现。"""
    used = {(it.get("category") or "") for it in (plan.get("items") or [])
            if isinstance(it, dict)}
    return sorted(used & set(LEGACY_CATEGORIES))


def assemble(structured: dict, decisions: dict, plan: dict) -> tuple[dict | None, list[str]]:
    """从内容计划组装最终 digest v2。返回 (digest, errors)；errors 非空则 digest 为 None。

    纯函数：不改输入、不落盘、无时间戳，同一输入必得同一输出。
    """
    full = prepare_digest.build_packages(structured)
    pkg_by_root = {p["root_post_id"]: p for p in full["packages"]}
    # decisions 完整性：覆盖全部来源包根、取值合法（漏根 / 非法值在此拦截）
    d_errs = prepare_digest._decisions_error(set(pkg_by_root), decisions)
    if d_errs:
        return None, d_errs
    continue_roots = {k for k, v in decisions.items() if v == prepare_digest.CONTINUE}
    discard_roots = {k for k, v in decisions.items() if v == prepare_digest.DISCARD}

    errs = validate_plan(structured, continue_roots, discard_roots, pkg_by_root, plan)
    if errs:
        return None, errs

    plan_id_to_content: dict[str, str] = {}
    items: list[dict] = []
    for pitem in plan["items"]:
        pid = pitem["plan_id"].strip()
        roots = pitem["source_roots"]
        post_ids = _derive_post_ids(roots, pkg_by_root)
        content_id = _content_id(roots)
        plan_id_to_content[pid] = content_id
        item = {
            "content_id": content_id,
            "root_post_ids": list(roots),
            "post_ids": post_ids,
            "selected": bool(pitem["selected"]),
        }
        for key in PLAN_ITEM_KEYS:
            if key in pitem and pitem[key] is not None:
                item[key] = pitem[key]
        items.append(item)

    groups: list[dict] = []
    for i, g in enumerate(plan.get("groups") or []):
        groups.append({
            "group_id": f"g-{i + 1}",
            "name": (g.get("name") or "").strip(),
            "summary": (g.get("summary") or "").strip(),
            "terms": [t for t in (g.get("terms") or [])
                      if isinstance(t, dict) and (t.get("term") or "").strip()],
            "item_ids": [plan_id_to_content[pid] for pid in g.get("item_ids") or []],
        })

    digest = {
        "schema_version": SCHEMA_VERSION,
        "date": structured["date"],
        "brief": (plan.get("brief") or "").strip(),
        "groups": groups,
        "items": items,
    }
    return digest, []


def _load_structured(date: str) -> dict | None:
    structured = common.load_json(common.structured_path(date))
    if not structured:
        print(f"没有结构化数据：{common.structured_path(date)}，先跑 build.py",
              file=sys.stderr)
        return None
    return structured


def _save_digest_atomic(path: str, digest: dict) -> None:
    """同目录唯一临时文件写入并替换，避免半文件和并发 run 争用临时路径。"""
    directory = os.path.dirname(path)
    os.makedirs(directory, exist_ok=True)
    fd, temp_path = tempfile.mkstemp(prefix=f".{os.path.basename(path)}.",
                                     suffix=".tmp", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(digest, f, ensure_ascii=False, indent=1)
            f.write("\n")
        os.replace(temp_path, path)
    except BaseException:
        try:
            os.unlink(temp_path)
        except FileNotFoundError:
            pass
        raise


def resolve_run_id(date: str, args) -> str | None:
    if getattr(args, "run", None):
        return args.run
    return common.current_run_id(date)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=common.today_cst())
    ap.add_argument("--run", default=None, help="复用指定 run_id（默认 latest/current）")
    args = ap.parse_args()

    structured = _load_structured(args.date)
    if structured is None:
        return 1

    run_id = resolve_run_id(args.date, args)
    if not run_id:
        print(f"未找到 run：先跑 prepare_digest.py --date {args.date} 创建",
              file=sys.stderr)
        return 1

    decisions_file = prepare_digest.decisions_path(args.date, run_id)
    decisions_data = common.load_json(decisions_file)
    prepared = common.load_json(prepare_digest.prepare_path(args.date, run_id))
    expanded = common.load_json(prepare_digest.expanded_path(args.date, run_id))
    decisions, run_errors = validate_run_inputs(structured, prepared, decisions_data, expanded)
    if run_errors:
        print(f"run 输入校验失败（{len(run_errors)} 处）：", file=sys.stderr)
        for error in run_errors:
            print(f"  - {error}", file=sys.stderr)
        return 1

    pfile = plan_path(args.date, run_id)
    plan = common.load_json(pfile)
    if not plan:
        print(f"缺少内容计划：{pfile}，先让 AI 产出 content-plan.json", file=sys.stderr)
        return 1

    digest, errs = assemble(structured, decisions, plan)
    if errs:
        print(f"内容计划校验失败（{len(errs)} 处）：", file=sys.stderr)
        for e in errs:
            print(f"  - {e}", file=sys.stderr)
        return 1

    _save_digest_atomic(common.digest_path(args.date), digest)
    n_items = len(digest["items"])
    n_sel = sum(1 for i in digest["items"] if i.get("selected"))
    n_groups = len(digest["groups"])
    print(f"组装完成：{n_items} 个内容项（入选 {n_sel}）、{n_groups} 个主题组")
    for cat in legacy_categories(plan):
        print(f"提示：内容计划仍在用已废弃的分类「{cat}」，新计划请改用新枚举",
              file=sys.stderr)
    print(f"最终 digest：{common.digest_path(args.date)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
