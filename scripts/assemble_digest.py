#!/usr/bin/env python3
"""digest 组装层：内容计划（content-plan.json）→ src/data/digest/<date>.json。

AI 只产出固定结构的「内容决策草案」（content-plan.json），确定性字段由本脚本推导：
  - root_post_ids：直接取自 AI 声明的来源包根帖（source_roots）。
  - post_ids：根帖置前、关联帖其后，关联帖从 structured 用 build_packages 确定性重建。
  - content_id：`c-<最小根帖ID>`（每个来源包恰好归属一个内容项，故全局唯一且稳定）。
  - group_id：按 groups 数组顺序 `g-<序号>`。
AI 不得自行填充 root_post_ids / post_ids / content_id / group_id 这些程序可推导字段。

严格校验通过后，用原子写（tmp + os.replace）落盘 src/data/digest/<date>.json；任何校验失败
都不会留下半写入的最终 JSON。校验覆盖：来源包归属（每个 continue 根恰好出现一次、弃包/
未知根禁止混入）、字段合法枚举、ID 唯一与引用关系、译文归属、groups 引用。

用法:
  python3 scripts/assemble_digest.py --date 2026-12-01 [--run <run_id>]
  python3 scripts/assemble_digest.py --date 2026-12-01 --check-plan

退出码：0 通过；1 输入存在但校验失败；2 缺 structured / run 输入 / content-plan
（或 schema/item-labels.json 无法读取）。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402
import item_rules  # noqa: E402
import prepare_digest  # noqa: E402

SCHEMA_VERSION = "2"

try:
    item_rules.load_labels()
    item_rules.load_user_categories()
except ValueError as exc:
    print(f"启动失败：{exc}", file=sys.stderr)
    raise SystemExit(2)
TIER_VALUES = item_rules.TIER_VALUES
REASONS = item_rules.REASONS
RELEVANCE_VALUES = item_rules.RELEVANCE_VALUES
GROUP_MIN_DISTINCT_ITEMS = item_rules.GROUP_MIN_DISTINCT_ITEMS
TIER_SELECTED = item_rules.TIER_SELECTED
TIER_MAYBE = item_rules.TIER_MAYBE
CATEGORY_VALUES_TEXT = item_rules.category_values_text

BRIEF_MIN_LINES = 1
BRIEF_MAX_LINES = 5
MUST_MIN = 3
MUST_MAX = 5

# 组装时从 content-plan 原样带出的决策字段（其余为脚本推导）
PLAN_ITEM_KEYS = ("tier", "category", "title", "summary", "why", "reason",
                  "relevance", "translations", "terms")
PLAN_KEYS = {"schema_version", "date", "brief", "items", "groups"}
PLAN_ITEM_INPUT_KEYS = {"plan_id", "source_roots", *PLAN_ITEM_KEYS}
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
                  pkg_by_root: dict[str, dict], plan: dict,
                  warnings: list[str] | None = None,
                  allow_missing_translations: bool = False) -> list[str]:
    """校验 content-plan 的结构与来源包归属，返回错误列表（空 = 合法）。

    `warnings` 传入列表时，软警告（must 数量、brief 行数）追加进去；它不影响返回的
    错误列表，调用方决定是否打印到 stderr。
    `allow_missing_translations` 用于内容计划阶段：先校验结构，译文由独立翻译子会话
    稍后补齐；正式 assemble 必须为 False。
    """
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
        _plan_err(errs, "brief", brief, "必填，1–5 行，推荐 3 行",
                  "写非空字符串，每行一条当天重要事件")
    elif warnings is not None:
        n_lines = len([line for line in brief.splitlines() if line.strip()])
        if not BRIEF_MIN_LINES <= n_lines <= BRIEF_MAX_LINES:
            warnings.append(
                f"content-plan.brief 有 {n_lines} 行（推荐 3 行，软性范围 1–5 行）")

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
        errs += _check_item_fields(pid, pitem, valid_roots, pkg_by_root,
                                   allow_missing_translations=allow_missing_translations)

    if warnings is not None and isinstance(items, list):
        n_must = sum(1 for it in items
                     if isinstance(it, dict) and it.get("tier") == "must")
        if not MUST_MIN <= n_must <= MUST_MAX:
            warnings.append(
                f"must 数量为 {n_must}（推荐 3–5 条；不阻断，但请确认当天确实如此）")

    # 每个 continue 根恰好归属一个内容项（不漏）
    missing = continue_roots - set(covered_roots)
    if missing:
        _err(errs, f"有 {len(missing)} 个 continue 来源包未归入任何内容项：{sorted(missing)[:5]}…")

    # groups 引用
    errs += _check_groups(plan.get("groups"), plan_ids)
    return errs


def _check_item_fields(pid: str, pitem: dict, roots: list[str],
                       pkg_by_root: dict[str, dict],
                       allow_missing_translations: bool = False) -> list[str]:
    """校验单个内容项的决策字段与译文归属；selected 由 tier 派生，不读 AI 的 selected。"""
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

    tier = pitem.get("tier")
    tier_legal = tier is None or tier in TIER_VALUES
    if not tier_legal:
        _item_err(errs, pid, "tier", tier,
                  "或省略：" + " / ".join(TIER_VALUES),
                  "入选用 must/watch，暂留用 maybe，落选不写 tier")
    if tier in TIER_SELECTED:
        if not text_values["summary"].strip():
            _item_err(errs, pid, "summary", pitem.get("summary"), "非空字符串",
                      "入选（must/watch）必须写一句话摘要")
        if not text_values["why"].strip():
            _item_err(errs, pid, "why", pitem.get("why"), "非空字符串",
                      "入选（must/watch）必须写为什么值得看")
        _check_category(errs, pid, pitem, required=True)
        if text_values["reason"].strip():
            _item_err(errs, pid, "reason", pitem.get("reason"), "不写",
                      "入选项不能写 reason；原因只属于落选项")
    elif tier == TIER_MAYBE:
        if not text_values["summary"].strip():
            _item_err(errs, pid, "summary", pitem.get("summary"), "非空字符串",
                      "maybe 是暂留，必须写一句摘要")
        _check_category(errs, pid, pitem, required=True)
        if text_values["reason"].strip():
            _item_err(errs, pid, "reason", pitem.get("reason"), "不写",
                      "maybe 不是落选，不写 reason")
    elif tier is None:
        _check_category(errs, pid, pitem, required=True)

    if "relevance" in pitem:
        rel = pitem.get("relevance")
    else:
        rel = None
    if "relevance" in pitem and rel not in RELEVANCE_VALUES:
        _item_err(errs, pid, "relevance", rel, "high 或省略",
                  "没命中关注方向就整个字段省略，不要写 null / 空字符串 / medium")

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

    errs += _check_translations(pid, post_ids, pkg_by_root, translations,
                                required=(tier is not None
                                          and not allow_missing_translations))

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


def _check_category(errs: list[str], pid: str, pitem: dict, *, required: bool) -> None:
    category = pitem.get("category")
    if category is None or (isinstance(category, str) and not category.strip()):
        if required:
            _item_err(errs, pid, "category", category, CATEGORY_VALUES_TEXT(),
                      "该档位必须给分类；优先用用户方向，不命中可自定义")
        return
    message = item_rules.category_error(category)
    if message:
        _item_err(errs, pid, "category", category, CATEGORY_VALUES_TEXT(), message)


def _post_body(post: dict) -> str:
    return (post.get("text_full") or post.get("text") or "").strip()


def _check_translations(pid: str, post_ids: list[str], pkg_by_root: dict[str, dict],
                        translations, *, required: bool = True) -> list[str]:
    """译文覆盖：入选/暂留（有 tier）的非简体、非纯转推帖子必须有译文。

    落选项（无 tier）在页面上只展示作者和原帖链接，不铺正文，所以不要求译文；
    如果提供了译文，仍校验它归属于该 item 且不能拿原文冒充。
    """
    errs: list[str] = []
    if translations is not None and not isinstance(translations, list):
        return errs  # 结构错误已在调用方报过
    posts: dict[str, dict] = {}
    for pkg in pkg_by_root.values():
        root = pkg.get("root") or {}
        if root.get("tweet_id"):
            posts[root["tweet_id"]] = root
        for rel in pkg.get("related_posts") or []:
            if rel.get("tweet_id"):
                posts[rel["tweet_id"]] = rel
    tr_text = {}
    if isinstance(translations, list):
        for tr in translations:
            if isinstance(tr, dict) and isinstance(tr.get("tweet_id"), str) \
                    and isinstance(tr.get("text"), str):
                tr_text[tr["tweet_id"]] = tr["text"]
    for tid in post_ids:
        post = posts.get(tid)
        if not post:
            continue
        body = _post_body(post)
        if post.get("script") != "zh-hans" and post.get("type") != "retweet":
            if required and tid not in tr_text:
                _item_err(errs, pid, "translations", None,
                          f"补 {{tweet_id:{tid}, text:…}}",
                          "非简体中文且非纯转推的来源必须有译文")
        if tid in tr_text and body and tr_text[tid].strip() == body:
            _item_err(errs, pid, "translations", tr_text[tid],
                      "与原帖不同的中文译文",
                      f"{tid} 的译文不能等于原文，不要用原文冒充译文")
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
        if len(set(item_ids)) < GROUP_MIN_DISTINCT_ITEMS:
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


def _format_value(value) -> str:
    return repr(value)


def _item_err(errs: list[str], pid: str, field: str, value, legal: str,
              fix: str) -> None:
    """单条可照抄修正的字段错误：`[plan_id] items[plan_id].字段 非法：…`。"""
    errs.append(f"[{pid}] items[{pid}].{field} 非法：{_format_value(value)}；"
                f"合法值：{legal}；修复：{fix}")


def _plan_err(errs: list[str], field: str, value, legal: str, fix: str) -> None:
    errs.append(f"[content-plan] content-plan.{field} 非法：{_format_value(value)}；"
                f"合法值：{legal}；修复：{fix}")


def assemble(structured: dict, decisions: dict, plan: dict,
             warnings: list[str] | None = None,
             allow_missing_translations: bool = False) -> tuple[dict | None, list[str]]:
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

    errs = validate_plan(structured, continue_roots, discard_roots, pkg_by_root, plan,
                         warnings, allow_missing_translations=allow_missing_translations)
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
            "selected": item_rules.derive_selected(pitem.get("tier")),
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


def _load_run_inputs(date: str, run_id: str, *, need_plan: bool,
                     plan_file: str | None = None):
    """读 run 目录输入；返回 (structured, decisions, plan, exit_code)。

    退出码：0 正常；1 输入存在但校验失败；2 缺结构化/run/内容计划等输入文件。
    `plan_file` 非空时读指定内容计划（测试或分步产出），否则读 run 目录的
    content-plan.json。
    """
    structured = _load_structured(date)
    if structured is None:
        return None, None, None, 2

    rdir = common.run_dir(date, run_id)
    decisions_file = prepare_digest.decisions_path(date, run_id)
    for filename in ("prepare.json", "root-decisions.json", "expanded.json"):
        if not os.path.exists(os.path.join(rdir, filename)):
            print(f"缺少 run 输入：{os.path.join(rdir, filename)}", file=sys.stderr)
            return structured, None, None, 2
    decisions_data = common.load_json(decisions_file)
    prepared = common.load_json(prepare_digest.prepare_path(date, run_id))
    expanded = common.load_json(prepare_digest.expanded_path(date, run_id))
    decisions, run_errors = validate_run_inputs(structured, prepared, decisions_data, expanded)
    if run_errors:
        print(f"run 输入校验失败（{len(run_errors)} 处）：", file=sys.stderr)
        for error in run_errors:
            print(f"  - {error}", file=sys.stderr)
        return structured, None, None, 1

    pfile = plan_file or plan_path(date, run_id)
    plan = common.load_json(pfile)
    if not plan:
        if need_plan:
            print(f"缺少内容计划：{pfile}，先让 AI 产出 content-plan.json", file=sys.stderr)
        return structured, decisions, None, 2 if need_plan else 0
    return structured, decisions, plan, 0


def check_plan_only(date: str, run_id: str, plan_file: str | None = None,
                    allow_missing_translations: bool = False) -> int:
    """只校验 run 目录输入与 content-plan，不推导/写入 digest。"""
    structured, decisions, plan, code = _load_run_inputs(
        date, run_id, need_plan=True, plan_file=plan_file)
    if code:
        return code
    warnings: list[str] = []
    errs = validate_plan(
        structured,
        {k for k, v in decisions.items() if v == prepare_digest.CONTINUE},
        {k for k, v in decisions.items() if v == prepare_digest.DISCARD},
        {p["root_post_id"]: p for p in prepare_digest.build_packages(structured)["packages"]},
        plan, warnings, allow_missing_translations=allow_missing_translations)
    for warning in warnings:
        print(f"警告：{warning}", file=sys.stderr)
    if errs:
        print(f"内容计划校验失败（{len(errs)} 处）：", file=sys.stderr)
        for e in errs:
            print(f"  - {e}", file=sys.stderr)
        return 1
    print(f"内容计划校验通过：{plan_file or plan_path(date, run_id)}（未写 digest）")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=common.today_cst())
    ap.add_argument("--run", default=None, help="复用指定 run_id（默认 latest/current）")
    ap.add_argument("--plan", default=None,
                    help="指定内容计划文件（默认 run 目录的 content-plan.json）")
    ap.add_argument("--digest-out", default=None,
                    help="digest 输出路径（默认 src/data/digest/<date>.json；测试写 src/work/renders/）")
    ap.add_argument("--no-translations", action="store_true",
                    help="内容计划阶段：允许入选项暂缺译文（正式 assemble 不要用）")
    ap.add_argument("--check-plan", action="store_true",
                    help="只校验 run 目录输入与 content-plan，不写 digest")
    args = ap.parse_args()

    run_id = resolve_run_id(args.date, args)
    if not run_id:
        print(f"未找到 run：先跑 prepare_digest.py --date {args.date} 创建",
              file=sys.stderr)
        return 2

    if args.check_plan:
        return check_plan_only(args.date, run_id, plan_file=args.plan,
                               allow_missing_translations=args.no_translations)

    structured, decisions, plan, code = _load_run_inputs(
        args.date, run_id, need_plan=True, plan_file=args.plan)
    if code:
        return code

    warnings: list[str] = []
    digest, errs = assemble(structured, decisions, plan, warnings,
                            allow_missing_translations=args.no_translations)
    for warning in warnings:
        print(f"警告：{warning}", file=sys.stderr)
    if errs:
        print(f"内容计划校验失败（{len(errs)} 处）：", file=sys.stderr)
        for e in errs:
            print(f"  - {e}", file=sys.stderr)
        return 1

    out_path = os.path.abspath(args.digest_out) if args.digest_out \
        else common.digest_path(args.date)
    _save_digest_atomic(out_path, digest)
    n_items = len(digest["items"])
    n_sel = sum(1 for i in digest["items"] if i.get("selected"))
    n_groups = len(digest["groups"])
    print(f"组装完成：{n_items} 个内容项（入选 {n_sel}）、{n_groups} 个主题组")
    print(f"最终 digest：{out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
