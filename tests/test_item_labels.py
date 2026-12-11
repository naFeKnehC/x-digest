#!/usr/bin/env python3
"""item 评价枚举（schema/item-labels.json）与 assemble 强制校验的回归测试。

全部用合成数据与临时目录，不依赖真实 data。
用法:
  python3 -m unittest tests.test_item_labels -v
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import assemble_digest  # noqa: E402
import item_rules  # noqa: E402

SCHEMA_PATH = os.path.join(ROOT, "src", "schema", "item-labels.json")
USER_CATEGORIES_PATH = os.path.join(ROOT, "src", "schema", "user-categories.json")
ASSEMBLE = os.path.join(ROOT, "scripts", "assemble_digest.py")
DATE = "2026-12-07"


def mk_post(tweet_id, *, post_type="original", target_id=None, script="zh-hans",
            lang="zh", text=None):
    body = text or f"正文-{tweet_id}"
    return {
        "tweet_id": tweet_id,
        "url": f"https://x.com/u/status/{tweet_id}",
        "author": {"name": "作者", "handle": "u", "avatar": ""},
        "created_at": "2026-12-07T00:00:00+00:00",
        "text": body,
        "text_full": body,
        "truncated": False,
        "lang": lang,
        "script": script,
        "type": post_type,
        "target_id": target_id,
        "in_timeline": True,
    }


def mk_structured(posts):
    return {"date": DATE, "posts": posts}


def mk_item(plan_id="p1", roots=("A",), **overrides):
    item = {
        "plan_id": plan_id,
        "source_roots": list(roots),
        "tier": "watch",
        "category": "AI 最新资讯",
        "summary": "一句话总结",
        "why": "值得看",
    }
    item.update(overrides)
    return item


def mk_plan(items, groups=None, brief="第一条\n第二条\n第三条"):
    plan = {"schema_version": "2", "date": DATE, "brief": brief, "items": items}
    if groups is not None:
        plan["groups"] = groups
    return plan


def graph():
    # A 终端 ← B 转推
    return mk_structured([
        mk_post("A"),
        mk_post("B", post_type="retweet", target_id="A"),
    ])


def two_root_graph():
    # A 终端 ← B 转推；C 终端 ← D 引用
    return mk_structured([
        mk_post("A"),
        mk_post("B", post_type="retweet", target_id="A"),
        mk_post("C"),
        mk_post("D", post_type="quote", target_id="C"),
    ])


DECISIONS = {"A": "continue"}


def run_plan(plan, structured=None):
    return assemble_digest.assemble(structured or graph(), DECISIONS, plan)


class SchemaFileTest(unittest.TestCase):
    def test_schema_is_readable_and_known_version(self):
        with open(SCHEMA_PATH, encoding="utf-8") as f:
            schema = json.load(f)
        self.assertIsInstance(schema["schema_version"], int)
        self.assertIn("fields", schema)
        self.assertIn("rules", schema)
        self.assertIn("groups", schema)

    def test_schema_matches_derived_constants(self):
        with open(SCHEMA_PATH, encoding="utf-8") as f:
            schema = json.load(f)
        fields = schema["fields"]
        self.assertEqual(tuple(fields["reason"]["examples"]), assemble_digest.REASONS)
        self.assertEqual(tuple(fields["tier"]["values"]),
                         assemble_digest.TIER_VALUES)
        self.assertEqual(schema["groups"]["min_distinct_items"],
                         assemble_digest.GROUP_MIN_DISTINCT_ITEMS)

    def test_user_categories_are_open(self):
        with open(USER_CATEGORIES_PATH, encoding="utf-8") as f:
            categories = json.load(f)
        self.assertEqual(tuple(categories["categories"]),
                         item_rules.USER_CATEGORY_ORDER)
        self.assertTrue(categories["allow_ai_defined"])
        self.assertEqual("AI 工作流", item_rules.USER_CATEGORY_ORDER[0])

    def test_unknown_schema_version_hard_fails(self):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False,
                                         encoding="utf-8") as f:
            json.dump({"schema_version": 99, "fields": {}, "rules": [],
                       "groups": {"min_distinct_items": 2}}, f)
            path = f.name
        try:
            with self.assertRaises(ValueError):
                item_rules.load_labels(path)
        finally:
            os.unlink(path)


class TierTest(unittest.TestCase):
    def test_illegal_tier_rejected(self):
        _, errs = run_plan(mk_plan([mk_item(tier="favorite")]))
        self.assertTrue(any("tier 非法" in e for e in errs), errs)

    def test_selected_derived_from_tier(self):
        digest, errs = run_plan(mk_plan([mk_item(tier="watch")]))
        self.assertEqual(errs, [])
        self.assertTrue(digest["items"][0]["selected"])
        digest, errs = run_plan(mk_plan([mk_item(tier="maybe")]))
        self.assertEqual(errs, [])
        self.assertFalse(digest["items"][0]["selected"])

    def test_selected_inside_plan_rejected(self):
        _, errs = run_plan(mk_plan([mk_item(selected=True)]))
        self.assertTrue(any("未定义字段" in e and "selected" in e for e in errs), errs)

    def test_selected_true_missing_fields(self):
        for field in ("summary", "why", "category"):
            item = mk_item()
            del item[field]
            _, errs = run_plan(mk_plan([item]))
            self.assertTrue(any(field in e for e in errs), (field, errs))

    def test_selected_true_with_reason_rejected(self):
        _, errs = run_plan(mk_plan([mk_item(reason="闲聊或生活日常")]))
        self.assertTrue(any("reason" in e for e in errs), errs)


class MaybeTest(unittest.TestCase):
    def test_maybe_requires_summary(self):
        item = mk_item(tier="maybe")
        del item["summary"]
        _, errs = run_plan(mk_plan([item]))
        self.assertTrue(any("summary" in e for e in errs), errs)

    def test_maybe_illegal_category_rejected(self):
        _, errs = run_plan(mk_plan([
            mk_item(tier="maybe", category="坏<分类>")]))
        self.assertTrue(any("category 非法" in e for e in errs), errs)

    def test_maybe_legal_and_open_category_pass(self):
        for extra in ({"category": "交易"}, {"category": "自定分类"}):
            _, errs = run_plan(mk_plan([
                mk_item(tier="maybe", **extra)]))
            self.assertEqual(errs, [], extra)

    def test_maybe_requires_category(self):
        item = mk_item(tier="maybe")
        del item["category"]
        _, errs = run_plan(mk_plan([item]))
        self.assertTrue(any("category" in e for e in errs), errs)

    def test_maybe_with_reason_rejected(self):
        _, errs = run_plan(mk_plan([
            mk_item(tier="maybe", reason="闲聊或生活日常")]))
        self.assertTrue(any("reason" in e for e in errs), errs)

    def test_maybe_with_why_allowed(self):
        _, errs = run_plan(mk_plan([
            mk_item(tier="maybe", why="补充背景")]))
        self.assertEqual(errs, [])


class DroppedItemTest(unittest.TestCase):
    def _dropped(self, **overrides):
        item = {"plan_id": "p1", "source_roots": ["A"], "category": "其他"}
        item.update(overrides)
        return item

    def test_reason_optional_free_text(self):
        _, errs = run_plan(mk_plan([self._dropped()]))
        self.assertEqual(errs, [])
        _, errs = run_plan(mk_plan([self._dropped(reason="不想看")]))
        self.assertEqual(errs, [])

    def test_dropped_category_shape_and_open_values(self):
        _, errs = run_plan(mk_plan([
            self._dropped(category="坏<分类>")]))
        self.assertTrue(any("category 非法" in e for e in errs), errs)
        _, errs = run_plan(mk_plan([
            self._dropped(category="工作流与产品")]))
        self.assertEqual(errs, [])


class RelevanceTest(unittest.TestCase):
    def test_bad_relevance_values_rejected(self):
        for value in ("medium", True, "", None, "low"):
            _, errs = run_plan(mk_plan([mk_item(relevance=value)]))
            self.assertTrue(any("relevance 非法" in e for e in errs), (value, errs))

    def test_high_and_absent_pass(self):
        _, errs = run_plan(mk_plan([mk_item(relevance="high")]))
        self.assertEqual(errs, [])
        _, errs = run_plan(mk_plan([mk_item()]))
        self.assertEqual(errs, [])


class TranslationTest(unittest.TestCase):
    def _english_graph(self):
        return mk_structured([
            mk_post("E", script="other", lang="en", text="English body"),
            mk_post("RT", post_type="retweet", target_id="E"),
        ])

    def test_non_simplified_non_retweet_requires_translation(self):
        _, errs = assemble_digest.assemble(
            self._english_graph(), {"E": "continue"},
            mk_plan([mk_item(roots=["E"])]))
        self.assertTrue(any("translations" in e for e in errs), errs)

    def test_translation_equal_to_source_rejected(self):
        item = mk_item(roots=["E"], translations=[
            {"tweet_id": "E", "text": "English body"}])
        _, errs = assemble_digest.assemble(
            self._english_graph(), {"E": "continue"}, mk_plan([item]))
        self.assertTrue(any("不能等于原文" in e for e in errs), errs)

    def test_retweet_may_reuse_root_translation(self):
        # 根 E 有译文、纯转推 RT 没有自己的译文：借用同 item 根帖译文即可
        item = mk_item(roots=["E"], translations=[
            {"tweet_id": "E", "text": "中文译文"}])
        _, errs = assemble_digest.assemble(
            self._english_graph(), {"E": "continue"},
            mk_plan([item]))
        self.assertEqual(errs, [])


class GroupTest(unittest.TestCase):
    def _items(self):
        return [mk_item("p1", ["A"]), mk_item("p2", ["C"])]

    def _run(self, groups):
        return assemble_digest.assemble(
            two_root_graph(), {"A": "continue", "C": "continue"},
            mk_plan(self._items(), groups=groups))

    def test_single_item_group_rejected(self):
        _, errs = self._run([{"name": "组", "summary": "总结", "item_ids": ["p1"]}])
        self.assertTrue(any("两个不同" in e for e in errs), errs)

    def test_duplicate_and_unknown_and_cross_group(self):
        _, errs = self._run([{"name": "组", "summary": "总结", "item_ids": ["p1", "p1"]}])
        self.assertTrue(any("重复" in e for e in errs), errs)
        _, errs = self._run([{"name": "组", "summary": "总结", "item_ids": ["p1", "nope"]}])
        self.assertTrue(any("不存在" in e for e in errs), errs)
        _, errs = self._run([
                {"name": "一", "summary": "总结", "item_ids": ["p1", "p2"]},
                {"name": "二", "summary": "总结", "item_ids": ["p2"]},
            ])
        self.assertTrue(any("多个 group" in e for e in errs), errs)


class SoftWarningTest(unittest.TestCase):
    def test_must_count_and_brief_lines_warn_without_blocking(self):
        warnings: list[str] = []
        plan = mk_plan(
            [mk_item("p1", ["A"])],
            brief="第一条\n第二条\n第三条\n第四条\n第五条\n第六条")
        digest, errs = assemble_digest.assemble(
            graph(), DECISIONS, plan, warnings)
        self.assertEqual(errs, [])
        self.assertIsNotNone(digest)
        self.assertTrue(any("brief" in w for w in warnings), warnings)
        self.assertTrue(any("must" in w for w in warnings), warnings)

    def test_single_line_brief_is_allowed_without_warning(self):
        warnings: list[str] = []
        plan = mk_plan([mk_item("p1", ["A"])], brief="只有一行")
        digest, errs = assemble_digest.assemble(
            graph(), DECISIONS, plan, warnings)
        self.assertEqual(errs, [])
        self.assertIsNotNone(digest)
        self.assertFalse(any("brief" in w for w in warnings), warnings)


class WorkflowDriftTest(unittest.TestCase):
    def test_rendered_svg_matches_mmd_node_text(self):
        """workflow.mmd 改了但 SVG 没重渲染时，--check 必须能发现。"""
        import re
        with open(os.path.join(ROOT, "src", "docs", "workflow.mmd"), encoding="utf-8") as f:
            mmd = f.read()
        with open(os.path.join(ROOT, "src", "docs", "workflow.html"), encoding="utf-8") as f:
            html = f.read()
        for node in ("n1", "n2", "n8", "n9"):
            match = re.search(rf'{node}\["(.*?)"\]', mmd)
            self.assertIsNotNone(match, node)
            first = match.group(1).split("<br/>")[0]
            self.assertIn(first, html, f"{node} 的首行没有出现在 workflow.html，需重渲染")



class CheckPlanCliTest(unittest.TestCase):
    def _write_run(self, root, plan):
        data_dir = os.path.join(root, "data")
        out_dir = os.path.join(root, "out")
        os.makedirs(os.path.join(data_dir, "structured"))
        structured = two_root_graph()
        decisions = {p["tweet_id"]: "continue" for p in structured["posts"]
                     if p["tweet_id"] in {"A", "C"}}
        with open(os.path.join(data_dir, "structured", f"{DATE}.json"), "w",
                  encoding="utf-8") as f:
            json.dump(structured, f, ensure_ascii=False)
        run_dir = os.path.join(root, "src", "work", "runs", DATE, "r1")
        os.makedirs(run_dir)
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
        import common
        import prepare_digest
        old_root = common.ROOT
        common.ROOT = root
        try:
            full = prepare_digest.build_packages(structured)
            with open(os.path.join(run_dir, "prepare.json"), "w", encoding="utf-8") as f:
                json.dump(prepare_digest.to_root_input(full), f, ensure_ascii=False)
            with open(os.path.join(run_dir, "root-decisions.json"), "w",
                      encoding="utf-8") as f:
                json.dump({"schema_version": "2", "date": DATE,
                           "decisions": decisions}, f, ensure_ascii=False)
            with open(os.path.join(run_dir, "expanded.json"), "w", encoding="utf-8") as f:
                json.dump(prepare_digest.build_expanded(full, decisions), f,
                          ensure_ascii=False)
            with open(os.path.join(run_dir, "content-plan.json"), "w",
                      encoding="utf-8") as f:
                json.dump(plan, f, ensure_ascii=False)
        finally:
            common.ROOT = old_root
        with open(os.path.join(root, "src", "work", "runs", DATE, "current"), "w") as f:
            f.write("r1\n")
        return data_dir, out_dir, run_dir

    def _run_cli(self, root, data_dir, out_dir):
        env = dict(os.environ)
        env["XDIGEST_DATA"] = data_dir
        env["XDIGEST_OUT"] = out_dir
        # 只把 run 目录重定向到临时根；schema / scripts 仍从仓库读取
        code = "\n".join([
            "import runpy, sys",
            f"sys.path.insert(0, {os.path.join(ROOT, 'scripts')!r})",
            "import common",
            f"common.runs_dir = lambda date: {os.path.join(root, 'src', 'work', 'runs')!r}"
            " + '/' + date",
            f"sys.argv = ['assemble_digest.py', '--date', {DATE!r}, '--check-plan']",
            f"runpy.run_path({ASSEMBLE!r}, run_name='__main__')",
        ])
        return subprocess.run([sys.executable, "-c", code], env=env,
                              capture_output=True, text=True)

    def test_check_plan_pass_does_not_write_digest(self):
        with tempfile.TemporaryDirectory() as root:
            plan = mk_plan([mk_item("p1", ["A"]), mk_item("p2", ["C"])])
            data_dir, out_dir, _ = self._write_run(root, plan)
            proc = self._run_cli(root, data_dir, out_dir)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertFalse(os.path.exists(os.path.join(data_dir, "digest", f"{DATE}.json")))

    def test_check_plan_failure_exits_one(self):
        with tempfile.TemporaryDirectory() as root:
            plan = mk_plan([mk_item("p1", ["A"], category="坏<分类>"),
                            mk_item("p2", ["C"])])
            data_dir, out_dir, _ = self._write_run(root, plan)
            proc = self._run_cli(root, data_dir, out_dir)
            self.assertEqual(proc.returncode, 1)
            self.assertIn("category 非法", proc.stderr)
            self.assertFalse(os.path.exists(os.path.join(data_dir, "digest", f"{DATE}.json")))

    def test_check_plan_missing_plan_exits_two(self):
        with tempfile.TemporaryDirectory() as root:
            plan = mk_plan([mk_item("p1", ["A"])])
            data_dir, out_dir, run_dir = self._write_run(root, plan)
            os.unlink(os.path.join(run_dir, "content-plan.json"))
            proc = self._run_cli(root, data_dir, out_dir)
            self.assertEqual(proc.returncode, 2)

    def test_check_plan_missing_run_input_exits_two(self):
        with tempfile.TemporaryDirectory() as root:
            plan = mk_plan([mk_item("p1", ["A"])])
            data_dir, out_dir, run_dir = self._write_run(root, plan)
            os.unlink(os.path.join(run_dir, "expanded.json"))
            proc = self._run_cli(root, data_dir, out_dir)
            self.assertEqual(proc.returncode, 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
