#!/usr/bin/env python3
"""内容计划骨架：从展开包生成 plan-input.md 与 content-plan.draft.json。

脚本只做机械部分——每个 continue 来源包给一个 item 骨架（plan_id + source_roots），
并把根帖/关联帖正文整理成一份可读材料，供内容计划子会话判断。brief、tier、
category、summary、why、groups 等决策字段全部留给 AI。

draft 只是起点，不是合法计划：brief 为空、item 无 tier/category，
`assemble_digest.py --check-plan` 会拒绝它；AI 应另存 content-plan.json。

用法:
  python3 scripts/plan_skeleton.py --date 2026-12-11 [--run <run_id>]
退出码：0 = 生成成功；1 = 缺结构化/run 输入；2 = 参数或 run 不存在。
"""
from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402
import prepare_digest  # noqa: E402

SCHEMA_VERSION = "2"
DRAFT_NAME = "content-plan.draft.json"
INPUT_NAME = "plan-input.md"


def _fmt_time(value: str | None) -> str:
    """UTC ISO → 北京时间「YYYY-MM-DD HH:MM」；解析失败原样返回。"""
    if not value:
        return "未知时间"
    try:
        dt = common.iso_to_dt(value).astimezone(common.CST)
    except (TypeError, ValueError):
        return value
    return dt.strftime("%Y-%m-%d %H:%M")


def _author(post: dict) -> str:
    author = post.get("author") or {}
    name = (author.get("name") or "").strip()
    handle = (author.get("handle") or "").strip()
    if name and handle:
        return f"{name}（@{handle}）"
    return name or (f"@{handle}" if handle else "未知作者")


def _body(post: dict) -> str:
    return (post.get("text_full") or post.get("text") or "").strip()


def _post_meta(post: dict, *, with_hint: bool = False) -> str:
    ptype = post.get("type") or "tweet"
    script = post.get("script") or "other"
    truncated = "截断" if post.get("truncated") else "完整"
    line = (f"{_fmt_time(post.get('created_at'))} · {ptype} · {script}"
            f" · 正文{truncated}")
    if with_hint and post.get("root_hint"):
        line += f"\n- 线索：{post['root_hint']}"
    return line


def render_input(expanded: dict) -> str:
    packages = expanded.get("packages") or []
    date = expanded.get("date", "")
    lines = [
        f"# 内容计划输入 {date}",
        "",
        f"continue 来源包 {len(packages)} 个。每个 `##` 是一个来源包，"
        "同一事件/讨论的根帖与关联帖已归在包内。",
        "",
        "产出：另写 `content-plan.json`（结构见 `SOP/daily.md` §3 与 "
        "`src/config/judge.json` 的 `prompts.select`）。每个来源包恰好归属一个"
        "内容项；围绕同一事件/信息锚点可合并多个包，也可只保留一个包。",
        "可选起点：`content-plan.draft.json` 已为每包放好 `plan_id` + `source_roots`，"
        "补上 brief 与决策字段即可（合并时删掉多余的 item，把 source_roots 并到保留项）。",
        "",
    ]
    for pkg in packages:
        root = pkg.get("root") or {}
        rid = pkg.get("root_post_id") or root.get("tweet_id") or "?"
        related = pkg.get("related_posts") or []
        lines.append(f"## p-{rid}")
        lines.append("")
        lines.append(f"- 根帖：{_author(root)}")
        lines.append(f"- {_post_meta(root, with_hint=True)}")
        if root.get("url"):
            lines.append(f"- 链接：{root['url']}")
        lines.append(f"- 关联帖：{len(related)} 条")
        lines.append("")
        lines.append("### 根帖正文")
        lines.append("")
        body = _body(root) or "（正文为空）"
        lines.append(body)
        lines.append("")
        if related:
            lines.append("### 关联帖")
            lines.append("")
            for i, rel in enumerate(related, 1):
                lines.append(f"#### R{i} {_author(rel)}")
                lines.append("")
                lines.append(f"- {_post_meta(rel)}")
                if rel.get("target_id"):
                    lines.append(f"- 指向：{rel['target_id']}")
                if rel.get("url"):
                    lines.append(f"- 链接：{rel['url']}")
                lines.append("")
                lines.append(_body(rel) or "（正文为空）")
                lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def build_draft(expanded: dict) -> dict:
    packages = expanded.get("packages") or []
    items = [{"plan_id": f"p-{pkg['root_post_id']}",
              "source_roots": [pkg["root_post_id"]]}
             for pkg in packages]
    return {
        "schema_version": SCHEMA_VERSION,
        "date": expanded.get("date"),
        "brief": "",
        "items": items,
        "groups": [],
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=common.today_cst())
    ap.add_argument("--run", default=None, help="复用指定 run_id（默认 latest/current）")
    args = ap.parse_args()

    run_id = args.run or common.current_run_id(args.date)
    if not run_id:
        print(f"未找到 run：先跑 prepare_digest.py --date {args.date} 创建",
              file=sys.stderr)
        return 2

    expanded = common.load_json(prepare_digest.expanded_path(args.date, run_id))
    if not expanded:
        print(f"缺少展开包：{prepare_digest.expanded_path(args.date, run_id)}，"
              f"先跑 prepare_digest.py --date {args.date} --expand", file=sys.stderr)
        return 1
    if not (expanded.get("packages") or []):
        print("展开包为空：没有 continue 来源包，检查根筛结果", file=sys.stderr)
        return 1

    rdir = common.run_dir(args.date, run_id)
    draft_path = os.path.join(rdir, DRAFT_NAME)
    input_path = os.path.join(rdir, INPUT_NAME)
    common.save_json(draft_path, build_draft(expanded))
    with open(input_path, "w", encoding="utf-8") as f:
        f.write(render_input(expanded))

    print(f"内容计划骨架：{len(expanded['packages'])} 个来源包")
    print(f"阅读材料：{input_path}")
    print(f"草稿起点：{draft_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
