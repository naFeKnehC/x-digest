#!/usr/bin/env python3
"""digest 准备层：src/data/structured/<date>.json → 来源包（根帖 = 最深已知终端）。

structured 里帖子是平级实体，关系靠 `type` / `target_id` 表达。`target_id` 表示该帖子
直接 quote/retweet 的**目标**。因此关系方向是「帖子 → 目标」，而不是「时间线 → 引用者」。

本脚本只做确定性的「来源包」切分，供下一步 AI 两阶段判断（根筛 → 内容计划）读取，
不写回 raw / structured，也不做任何取舍判断。

来源包规则（方向已反转，与旧版「每个 timeline 当根」不同）：
  - 根 = 沿 `target_id` 走到**最深已知终端**：没有 target_id 的帖子，或 target_id 指向
    未知 ID 的帖子（此时以最后可见节点为根）。
  - 所有（直接或传递）指向同一终端的帖子归入同一个包；来源包以唯一 `root_post_id` 为键，
    不再有冗余 package_id（来源关系可从 structured 确定性重建）。
  - 环：取环中最小 tweet_id 为锚，整环归该锚所在的包，并在顶层 `warnings` 提示异常。
  - 全部 structured posts 恰好被覆盖一次：不漏、不重复。生成与输入顺序无关，不用时间戳。

两个输出阶段，中间产物写入 `src/work/runs/<date>/<run_id>/`：
  - 默认：写 `prepare.json`（根筛输入）。每包含 root 正文、root_hint 与 `related_count`
    （仅关联数量，**不含关联帖 ID 清单**），供根筛逐个判 continue/discard。
  - `--expand`：读同 run 目录 `root-decisions.json` 的 decisions（root_post_id → continue|discard），
    校验完整性后写 `expanded.json`，含且仅含 continue 包的根帖 + 关联帖完整内容。

`build_packages(structured)` 返回**全量**包（含关联帖正文），供 --expand 与组装/校验层
共用的内存态；落盘前用 `to_root_input` 去掉关联帖正文与 ID，得到根筛输入。

用法:
  python3 scripts/prepare_digest.py --date 2026-12-01
  python3 scripts/prepare_digest.py --date 2026-12-01 --expand [--run <run_id>]
"""
from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

SCHEMA_VERSION = 2

# 供 AI 判断的帖子字段：直接从 structured 拷贝，不做加工
BRIEF_KEYS = (
    "tweet_id", "url", "author", "created_at", "text", "text_full",
    "truncated", "lang", "script",
    "type", "target_id", "in_timeline",
)

# 根筛决定取值
CONTINUE = "continue"
DISCARD = "discard"
DECISION_VALUES = (CONTINUE, DISCARD)


def _brief(post: dict) -> dict:
    return {k: post.get(k) for k in BRIEF_KEYS}


def _relation(depth: int, ptype: str | None) -> str:
    """这个关联帖如何进入当前包：按它的 type 与到根帖的层数描述。"""
    if ptype == "quote":
        verb = "引用（quote）"
    elif ptype == "retweet":
        verb = "转推（retweet）"
    else:
        verb = "关联"
    if depth == 1:
        return f"直接{verb}根帖"
    return f"间接{verb}根帖（深度 {depth}）"


def _root_hint(root: dict, cycle_anchor: bool = False) -> str:
    """根帖类型 / 目标缺失 / 环时的提示，交给 AI 在根筛阶段参考。"""
    hints: list[str] = []
    if cycle_anchor:
        hints.append("检测到 target_id 环，已锚定到环中最小 id，关系异常需人工确认。")
    t = root.get("type")
    if t == "unexpanded_target":
        hints.append("该根帖 type=unexpanded_target，自身 relation 未展开，"
                     "不能确认它是不是 original；仍按当前可见根帖判断。")
    elif t in ("quote", "retweet") and not root.get("target_id"):
        hints.append(f"该根帖 type={t} 但 target_id 缺失，"
                     "保留当前可见帖子及其关系事实，不补造目标。")
    return " ".join(hints)


def _resolve_roots(posts: list[dict]) -> tuple[dict[str, str], list[tuple[str, list[str]]]]:
    """求每个帖子最终归属的根（最深已知终端）。返回 (memo, cycles)。

    规则：
      - 无 target_id，或 target_id 不在已知 ID 集合里 → 自身即根。
      - 环 → 取环中最小 tweet_id 为锚，环内所有节点归该锚。
    带记忆化，确定性与输入顺序无关。
    """
    by_id = {p["tweet_id"]: p for p in posts}
    ids = set(by_id)
    memo: dict[str, str] = {}
    cycles: list[tuple[str, list[str]]] = []

    def resolve(start: str) -> str:
        if start in memo:
            return memo[start]
        path: list[str] = []
        pos: dict[str, int] = {}
        cur = start
        root = start
        while True:
            if cur in memo:
                root = memo[cur]
                break
            if cur in pos:
                cyc = path[pos[cur]:]
                anchor = min(cyc)
                root = anchor
                cycles.append((anchor, cyc))
                break
            node = by_id.get(cur)
            if node is None:
                root = cur  # 防御：ID 不在 posts 里，自身为根
                break
            pos[cur] = len(path)
            path.append(cur)
            t = node.get("target_id")
            if not t or t not in ids:
                root = cur  # 终端：无目标或目标未知
                break
            cur = t
        for nid in path:
            memo[nid] = root
        return root

    for p in posts:
        resolve(p["tweet_id"])

    # 环去重（同一环可能从不同入口多次检测到）
    seen: set[tuple[str, ...]] = set()
    unique: list[tuple[str, list[str]]] = []
    for anchor, cyc in cycles:
        key = tuple(sorted(cyc))
        if key not in seen:
            seen.add(key)
            unique.append((anchor, cyc))
    return memo, unique


def build_packages(structured: dict) -> dict:
    """从 structured 生成**全量**来源包（根帖 + 关联帖完整正文）。

    纯函数：不改输入、不落盘、无时间戳，结果与输入顺序无关。
    包根 = 最深已知终端，来源包以 `root_post_id` 唯一标识。
    """
    posts = structured.get("posts") or []
    by_id = {p["tweet_id"]: p for p in posts}
    ids = set(by_id)

    memo, cycles = _resolve_roots(posts)
    cycle_anchors = {anchor for anchor, _ in cycles}

    # 反向边：target_id → 指向它的帖子（用于求深度）
    children: dict[str, list[str]] = {}
    for p in posts:
        t = p.get("target_id")
        if t and t in ids:
            children.setdefault(t, []).append(p["tweet_id"])

    # 分组：根 → 成员（根 + 关联帖）
    groups: dict[str, list[str]] = {}
    for p in posts:
        groups.setdefault(memo[p["tweet_id"]], []).append(p["tweet_id"])

    packages: list[dict] = []
    # 根排序：tweet_id 降序（确定性；tweet_id 单调递增，约等于「新帖在前」）
    for root_id in sorted(groups, reverse=True):
        root_post = by_id[root_id]
        members = sorted(set(groups[root_id]))

        # 深度：BFS 自根向下
        depth: dict[str, int] = {root_id: 0}
        frontier = [root_id]
        while frontier:
            nxt: list[str] = []
            for nid in frontier:
                for c in children.get(nid, []):
                    if c not in depth:
                        depth[c] = depth[nid] + 1
                        nxt.append(c)
            frontier = nxt

        related_ids = [x for x in members if x != root_id]
        # 关联排序：先按深度升序，同深度按 tweet_id 降序（稳定两趟排序）
        related_ids.sort(reverse=True)
        related_ids.sort(key=lambda x: depth.get(x, 0))

        related: list[dict] = []
        for rid in related_ids:
            node = by_id[rid]
            entry = _brief(node)
            entry["depth"] = depth[rid]
            entry["relation"] = _relation(depth[rid], node.get("type"))
            related.append(entry)

        root_brief = _brief(root_post)
        root_brief["root_hint"] = _root_hint(root_post, root_id in cycle_anchors)
        if root_post.get("target_id") and root_post["target_id"] not in ids:
            root_brief["root_hint"] = "已知直接目标 ID，但当前数据缺少该目标对象。"
        packages.append({
            "root_post_id": root_id,
            "root": root_brief,
            "related_posts": related,
        })

    result: dict = {
        "schema_version": SCHEMA_VERSION,
        "date": structured.get("date"),
        "source": "structured",
        "stats": {
            "posts": len(posts),
            "roots": len(groups),
            "packages": len(groups),
            "with_related": sum(1 for g in groups.values() if len(g) > 1),
            "single": sum(1 for g in groups.values() if len(g) == 1),
        },
        "packages": packages,
    }
    if cycles:
        result["warnings"] = [
            f"检测到 target_id 环 {sorted(cyc)}，已锚定到最小 id {anchor}"
            for anchor, cyc in sorted(cycles)
        ]
    return result


def to_root_input(full: dict) -> dict:
    """全量包 → 根筛输入：每包只保留 root 正文与 `related_count`（关联数量），
    不暴露关联帖 ID 清单；关联关系留到展开阶段再给 AI。"""
    out = {k: v for k, v in full.items() if k != "packages"}
    out["roots"] = [
        {
            "root_post_id": p["root_post_id"],
            "root": p["root"],
            "related_count": len(p["related_posts"]),
        }
        for p in full["packages"]
    ]
    return out


def _decisions_error(root_ids: set[str], decisions: dict) -> list[str]:
    """校验根筛 decisions 对来源包根集合的完整性，返回错误列表（空 = 完整合法）。"""
    errs: list[str] = []
    keys = set(decisions)
    missing = root_ids - keys
    extra = keys - root_ids
    bad = {k: v for k, v in decisions.items() if v not in DECISION_VALUES}
    if missing:
        errs.append(f"根筛缺覆盖 {len(missing)} 个来源包：{sorted(missing)[:5]}…")
    if extra:
        errs.append(f"根筛出现多余 root_post_id {len(extra)} 个：{sorted(extra)[:5]}…")
    if bad:
        errs.append(f"根筛取值非法（应为 continue/discard）：{bad}")
    return errs


def build_expanded(full: dict, decisions: dict) -> dict:
    """从全量包 + 根筛决定生成 expanded（含且仅含 continue 包的根 + 关联完整内容）。

    不校验完整性，只做过滤；完整性由调用方先用 `_decisions_error` 检查。
    """
    continue_ids = {k for k, v in decisions.items() if v == CONTINUE}
    pkgs = [p for p in full["packages"] if p["root_post_id"] in continue_ids]
    return {
        "schema_version": SCHEMA_VERSION,
        "date": full.get("date"),
        "source": "root-decisions",
        "stats": {
            "continue": len(continue_ids),
            "discard": len(full["packages"]) - len(continue_ids),
            "packages": len(pkgs),
            "posts_included": sum(1 + len(p["related_posts"]) for p in pkgs),
        },
        "packages": pkgs,
    }


def prepare_path(date: str, run_id: str) -> str:
    return os.path.join(common.run_dir(date, run_id), "prepare.json")


def decisions_path(date: str, run_id: str) -> str:
    return os.path.join(common.run_dir(date, run_id), "root-decisions.json")


def expanded_path(date: str, run_id: str) -> str:
    return os.path.join(common.run_dir(date, run_id), "expanded.json")


def _load_structured(date: str) -> dict | None:
    structured = common.load_json(common.structured_path(date))
    if not structured:
        print(f"没有结构化数据：{common.structured_path(date)}，先跑 build.py",
              file=sys.stderr)
        return None
    return structured


def _run_prepare(date: str, full: dict, run_id: str) -> int:
    root_input = to_root_input(full)
    path = prepare_path(date, run_id)
    common.save_json(path, root_input)
    s = root_input["stats"]
    print(f"结构化 {s['posts']} 条实体 → 来源包 {s['packages']} 个"
          f"（{s['with_related']} 个带关联帖、{s['single']} 个单帖）")
    if root_input.get("warnings"):
        for w in root_input["warnings"]:
            print(f"⚠️  {w}", file=sys.stderr)
    print(f"根筛输入（仅根帖）：{path}")
    print(f"run_id: {run_id}")
    return 0


def _run_expand(date: str, full: dict, run_id: str) -> int:
    dpath = decisions_path(date, run_id)
    decisions = common.load_json(dpath)
    if not decisions:
        print(f"缺少根筛结果：{dpath}，先做根筛再 --expand", file=sys.stderr)
        return 1
    if (not isinstance(decisions, dict)
            or str(decisions.get("schema_version")) != str(SCHEMA_VERSION)
            or decisions.get("date") != date):
        print("根筛文件格式或日期错误", file=sys.stderr)
        return 1
    decisions_map = decisions.get("decisions")
    if not isinstance(decisions_map, dict):
        print(f"{dpath} 缺 decisions（root_post_id → continue/discard）", file=sys.stderr)
        return 1

    root_ids = {p["root_post_id"] for p in full["packages"]}
    errs = _decisions_error(root_ids, decisions_map)
    if errs:
        for e in errs:
            print(f"根筛不完整：{e}", file=sys.stderr)
        return 1

    expanded = build_expanded(full, decisions_map)
    path = expanded_path(date, run_id)
    common.save_json(path, expanded)
    s = expanded["stats"]
    print(f"根筛 continue {s['continue']} / discard {s['discard']}"
          f" → 展开包 {s['packages']} 个（含 {s['posts_included']} 帖）")
    print(f"展开输入：{path}")
    return 0


def resolve_run_id(date: str, args) -> str | None:
    """确定本次运行使用的 run_id：显式 --run 优先，否则用 current 指针。"""
    if getattr(args, "run", None):
        return args.run
    return common.current_run_id(date)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=common.today_cst())
    ap.add_argument("--run", default=None,
                    help="复用指定 run_id（默认 latest/current），不填则由本命令创建")
    ap.add_argument("--expand", action="store_true",
                    help="读同 run 目录 root-decisions.json 生成 expanded.json")
    args = ap.parse_args()

    structured = _load_structured(args.date)
    if structured is None:
        return 1

    full = build_packages(structured)

    if args.expand:
        run_id = resolve_run_id(args.date, args)
        if not run_id:
            print(f"未找到 run：先跑 prepare_digest.py --date {args.date} 创建",
                  file=sys.stderr)
            return 1
        return _run_expand(args.date, full, run_id)

    run_id = common.new_run_id(args.date)
    os.makedirs(common.run_dir(args.date, run_id), exist_ok=True)
    common.set_current_run(args.date, run_id)
    return _run_prepare(args.date, full, run_id)


if __name__ == "__main__":
    raise SystemExit(main())
