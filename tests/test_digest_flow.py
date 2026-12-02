#!/usr/bin/env python3
"""prepare_digest / assemble_digest / validate_digest / render 可见性的合成数据单测。

不依赖真实数据文件（真实基线那条除外，缺文件则跳过），全部在内存里跑。
用法:
  python3 tests/test_digest_flow.py
"""
from __future__ import annotations

import copy
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                "scripts"))
import prepare_digest  # noqa: E402
import assemble_digest  # noqa: E402
import validate_digest  # noqa: E402
import render  # noqa: E402


def mk_post(tweet_id, type="original", target_id=None, in_timeline=True, **kw):
    base = {
        "tweet_id": tweet_id,
        "url": f"https://x.com/u/status/{tweet_id}",
        "author": {"name": "a", "handle": "h", "avatar": ""},
        "created_at": "2026-12-01T00:00:00+00:00",
        "text": f"text-{tweet_id}",
        "text_full": f"text-{tweet_id}",
        "truncated": False,
        "lang": "en",
        "script": "other",
               "type": type,
        "target_id": target_id,
        "in_timeline": in_timeline,
    }
    base.update(kw)
    return base


def mk_structured(posts):
    return {"date": "2026-12-01", "posts": posts}


def mk_plan(items, groups=None, brief="验收用导读"):
    plan = {"schema_version": "2", "date": "2026-12-01", "brief": brief, "items": items}
    if groups is not None:
        plan["groups"] = groups
    return plan


class PrepareTest(unittest.TestCase):
    def test_no_package_id_only_root_post_id(self):
        s = mk_structured([
            mk_post("A", type="original", target_id=None),
            mk_post("B", type="retweet", target_id="A"),
        ])
        full = prepare_digest.build_packages(s)
        p = full["packages"][0]
        self.assertNotIn("package_id", p)
        self.assertEqual(p["root_post_id"], "A")
        self.assertEqual([r["tweet_id"] for r in p["related_posts"]], ["B"])

    def test_root_input_gives_count_not_ids(self):
        s = mk_structured([
            mk_post("A", type="original", target_id=None),
            mk_post("B", type="retweet", target_id="A"),
            mk_post("C", type="quote", target_id="A"),
        ])
        root_input = prepare_digest.to_root_input(prepare_digest.build_packages(s))
        r = root_input["roots"][0]
        self.assertEqual(r["root_post_id"], "A")
        self.assertEqual(r["related_count"], 2)
        self.assertNotIn("related_post_ids", r)
        self.assertNotIn("related_posts", r)

    def test_decisions_error_by_root_id(self):
        s = mk_structured([
            mk_post("A", type="original", target_id=None),
            mk_post("C", type="original", target_id=None),
        ])
        full = prepare_digest.build_packages(s)
        root_ids = {p["root_post_id"] for p in full["packages"]}
        self.assertEqual(prepare_digest._decisions_error(
            root_ids, {"A": "continue", "C": "discard"}), [])
        errs = prepare_digest._decisions_error(root_ids, {"A": "continue"})
        self.assertTrue(errs)

    def test_coverage_exact_no_dup_no_missing(self):
        s = mk_structured([
            mk_post("A", type="original", target_id=None),
            mk_post("B", type="retweet", target_id="A"),
            mk_post("C", type="original", target_id=None),
            mk_post("D", type="quote", target_id="C"),
        ])
        prepared = prepare_digest.to_root_input(prepare_digest.build_packages(s))
        self.assertEqual(validate_digest.check_prepare(s, prepared), [])

    def test_stable_regardless_of_input_order(self):
        posts = [
            mk_post("A", type="original", target_id=None),
            mk_post("B", type="retweet", target_id="A"),
            mk_post("C", type="quote", target_id="B"),
            mk_post("D", type="original", target_id=None),
            mk_post("E", type="retweet", target_id="D"),
        ]
        a = json.dumps(prepare_digest.build_packages(mk_structured(posts))["packages"],
                       sort_keys=True)
        import random
        for _ in range(3):
            shuffled = posts[:]
            random.shuffle(shuffled)
            b = json.dumps(prepare_digest.build_packages(mk_structured(shuffled))["packages"],
                           sort_keys=True)
            self.assertEqual(a, b)


class AssembleTest(unittest.TestCase):
    def _graph(self):
        # A 终端 ← B 转推；C 终端 ← D 引用
        return mk_structured([
            mk_post("A", type="original", target_id=None),
            mk_post("B", type="retweet", target_id="A"),
            mk_post("C", type="original", target_id=None),
            mk_post("D", type="quote", target_id="C"),
        ])

    def _decisions(self):
        return {"A": "continue", "C": "continue"}

    def test_single_root_each(self):
        s = self._graph()
        plan = mk_plan([
            {"plan_id": "p1", "source_roots": ["A"],
             "selected": True, "tier": "must", "category": "研究与方法",
             "summary": "s", "why": "w"},
            {"plan_id": "p2", "source_roots": ["C"],
             "selected": True, "tier": "watch", "category": "研究与方法",
             "summary": "s", "why": "w"},
        ])
        digest, errs = assemble_digest.assemble(s, self._decisions(), plan)
        self.assertEqual(errs, [])
        by_id = {i["content_id"]: i for i in digest["items"]}
        self.assertIn("c-A", by_id)
        self.assertIn("c-C", by_id)
        self.assertEqual(by_id["c-A"]["root_post_ids"], ["A"])
        self.assertEqual(by_id["c-A"]["post_ids"], ["A", "B"])  # 根帖置前、关联帖其后

    def test_merge_multiple_roots(self):
        s = self._graph()
        plan = mk_plan([
            {"plan_id": "p1", "source_roots": ["C", "A"],
             "selected": True, "tier": "must", "category": "研究与方法",
             "summary": "s", "why": "w"},
        ])
        digest, errs = assemble_digest.assemble(s, self._decisions(), plan)
        self.assertEqual(errs, [])
        it = digest["items"][0]
        # content_id 取最小根帖（稳定、不依赖 source_roots 顺序）
        self.assertEqual(it["content_id"], "c-A")
        self.assertEqual(it["root_post_ids"], ["C", "A"])
        # post_ids：根帖全部置前（按 source_roots 顺序），关联帖其后
        self.assertEqual(it["post_ids"], ["C", "A", "D", "B"])
        # root_post_ids 是 post_ids 前缀
        self.assertEqual(it["post_ids"][:2], it["root_post_ids"])

    def test_missing_continue_root_rejected(self):
        s = self._graph()
        plan = mk_plan([
            {"plan_id": "p1", "source_roots": ["A"],
             "selected": True, "tier": "must", "category": "研究与方法",
             "summary": "s", "why": "w"},
        ])
        digest, errs = assemble_digest.assemble(s, self._decisions(), plan)
        self.assertIsNone(digest)
        self.assertTrue(any("continue" in e for e in errs))

    def test_discard_root_rejected(self):
        s = self._graph()
        decisions = {"A": "continue", "C": "discard"}
        plan = mk_plan([
            {"plan_id": "p1", "source_roots": ["C"],
             "selected": True, "tier": "must", "category": "研究与方法",
             "summary": "s", "why": "w"},
        ])
        digest, errs = assemble_digest.assemble(s, decisions, plan)
        self.assertIsNone(digest)
        self.assertTrue(any("discard" in e for e in errs))

    def test_double_assign_rejected(self):
        s = self._graph()
        plan = mk_plan([
            {"plan_id": "p1", "source_roots": ["A"],
             "selected": True, "tier": "must", "category": "研究与方法",
             "summary": "s", "why": "w"},
            {"plan_id": "p2", "source_roots": ["A"],
             "selected": True, "tier": "watch", "category": "研究与方法",
             "summary": "s", "why": "w"},
        ])
        digest, errs = assemble_digest.assemble(s, self._decisions(), plan)
        self.assertIsNone(digest)
        self.assertTrue(any("同时归属" in e for e in errs))

    def test_incomplete_decisions_rejected(self):
        # decisions 漏掉某个根（既非 continue 也非 discard）应被拦截
        s = self._graph()
        decisions = {"A": "continue"}  # 漏 C
        plan = mk_plan([
            {"plan_id": "p1", "source_roots": ["A"],
             "selected": True, "tier": "must", "category": "研究与方法",
             "summary": "s", "why": "w"},
        ])
        digest, errs = assemble_digest.assemble(s, decisions, plan)
        self.assertIsNone(digest)
        self.assertTrue(any("缺覆盖" in e for e in errs))

    def test_all_discard_allows_empty_content_plan(self):
        s = self._graph()
        decisions = {"A": "discard", "C": "discard"}
        plan = mk_plan([])
        digest, errs = assemble_digest.assemble(s, decisions, plan)
        self.assertEqual(errs, [])
        self.assertEqual(digest["items"], [])

    def test_run_inputs_must_match_current_structured(self):
        s = self._graph()
        full = prepare_digest.build_packages(s)
        prepared = prepare_digest.to_root_input(full)
        decisions_data = {
            "schema_version": "2", "date": s["date"],
            "decisions": self._decisions(),
        }
        expanded = prepare_digest.build_expanded(full, decisions_data["decisions"])
        decisions, errs = assemble_digest.validate_run_inputs(
            s, prepared, decisions_data, expanded)
        self.assertEqual(errs, [])
        self.assertEqual(decisions, self._decisions())

        expanded["packages"].pop()
        decisions, errs = assemble_digest.validate_run_inputs(
            s, prepared, decisions_data, expanded)
        self.assertTrue(any("expanded.json" in e for e in errs))

    def test_unknown_plan_fields_rejected(self):
        s = self._graph()
        plan = mk_plan([
            {"plan_id": "p1", "source_roots": ["A"], "selected": True,
             "tier": "must", "category": "研究与方法", "summary": "s", "why": "w",
             "post_ids": ["AI 手填 ID"]},
            {"plan_id": "p2", "source_roots": ["C"], "selected": True,
             "tier": "watch", "category": "研究与方法", "summary": "s", "why": "w"},
        ])
        digest, errs = assemble_digest.assemble(s, self._decisions(), plan)
        self.assertIsNone(digest)
        self.assertTrue(any("未定义字段" in e for e in errs))

    def test_malformed_ids_are_reported_without_crashing(self):
        s = self._graph()
        plan = mk_plan([
            {"plan_id": "p1", "source_roots": [["A"]], "selected": True,
             "tier": "must", "category": "研究与方法", "summary": "s", "why": "w"},
            {"plan_id": "p2", "source_roots": ["C"], "selected": True,
             "tier": "watch", "category": "研究与方法", "summary": "s", "why": "w"},
        ])
        digest, errs = assemble_digest.assemble(s, self._decisions(), plan)
        self.assertIsNone(digest)
        self.assertTrue(any("source_roots" in e for e in errs))

    def test_dropped_requires_reason_enum(self):
        s = self._graph()
        decisions = {"A": "continue", "C": "discard"}
        plan = mk_plan([
            {"plan_id": "p1", "source_roots": ["A"], "selected": False},
        ])
        digest, errs = assemble_digest.assemble(s, decisions, plan)
        self.assertIsNone(digest)
        self.assertTrue(any("reason" in e for e in errs))
        # 合法 reason 应通过
        plan["items"][0]["reason"] = "闲聊或生活日常"
        digest, errs = assemble_digest.assemble(s, decisions, plan)
        self.assertEqual(errs, [])
        self.assertEqual(digest["items"][0]["selected"], False)

    def test_maybe_requires_summary(self):
        s = self._graph()
        decisions = {"A": "continue", "C": "discard"}
        plan = mk_plan([
            {"plan_id": "p1", "source_roots": ["A"], "selected": False, "tier": "maybe"},
        ])
        digest, errs = assemble_digest.assemble(s, decisions, plan)
        self.assertIsNone(digest)
        self.assertTrue(any("maybe" in e and "summary" in e for e in errs))

    def test_translation_must_belong_to_post_ids(self):
        s = self._graph()
        decisions = {"A": "continue", "C": "discard"}
        plan = mk_plan([
            {"plan_id": "p1", "source_roots": ["A"],
             "selected": True, "tier": "must", "category": "研究与方法",
             "summary": "s", "why": "w",
             "translations": [{"tweet_id": "B", "text": "译文"}]},
        ])
        digest, errs = assemble_digest.assemble(s, decisions, plan)
        self.assertEqual(errs, [])
        # 归属外 ID 应报错
        plan["items"][0]["translations"] = [{"tweet_id": "Z", "text": "x"}]
        digest, errs = assemble_digest.assemble(s, decisions, plan)
        self.assertIsNone(digest)
        self.assertTrue(any("post_ids" in e for e in errs))

    def test_groups_mapped_to_content_id(self):
        s = self._graph()
        plan = mk_plan(
            [
                {"plan_id": "p1", "source_roots": ["A"],
                 "selected": True, "tier": "must", "category": "研究与方法",
                 "summary": "s", "why": "w"},
                {"plan_id": "p2", "source_roots": ["C"],
                 "selected": True, "tier": "watch", "category": "研究与方法",
                 "summary": "s", "why": "w"},
            ],
            groups=[{"name": "主题", "summary": "整体总结", "item_ids": ["p1", "p2"]}],
        )
        digest, errs = assemble_digest.assemble(s, self._decisions(), plan)
        self.assertEqual(errs, [])
        self.assertEqual(digest["groups"][0]["group_id"], "g-1")
        self.assertEqual(digest["groups"][0]["item_ids"], ["c-A", "c-C"])

    def test_item_cannot_belong_to_two_groups(self):
        s = self._graph()
        plan = mk_plan(
            [
                {"plan_id": "p1", "source_roots": ["A"],
                 "selected": True, "tier": "must", "category": "研究与方法",
                 "summary": "s", "why": "w"},
                {"plan_id": "p2", "source_roots": ["C"],
                 "selected": True, "tier": "watch", "category": "研究与方法",
                 "summary": "s", "why": "w"},
            ],
            groups=[
                {"name": "同名主题", "summary": "主题一", "item_ids": ["p1"]},
                {"name": "同名主题", "summary": "主题二", "item_ids": ["p1", "p2"]},
            ],
        )
        digest, errs = assemble_digest.assemble(s, self._decisions(), plan)
        self.assertIsNone(digest)
        self.assertTrue(any("多个 group" in e for e in errs))

    def test_assemble_is_deterministic(self):
        s = self._graph()
        plan = mk_plan([
            {"plan_id": "p1", "source_roots": ["A"],
             "selected": True, "tier": "must", "category": "研究与方法",
             "summary": "s", "why": "w"},
            {"plan_id": "p2", "source_roots": ["C"],
             "selected": True, "tier": "watch", "category": "研究与方法",
             "summary": "s", "why": "w"},
        ])
        d1, _ = assemble_digest.assemble(s, self._decisions(), plan)
        d2, _ = assemble_digest.assemble(s, self._decisions(), copy.deepcopy(plan))
        self.assertEqual(json.dumps(d1, sort_keys=True), json.dumps(d2, sort_keys=True))


class VisibilityTest(unittest.TestCase):
    """可见性规则：命中主题组的筛选显示整组，组内各档位保持原判定，落选项紧凑呈现。"""

    def _scene(self):
        posts = {
            "R1": mk_post("R1", type="original"),
            "R1a": mk_post("R1a", type="retweet", target_id="R1"),
            "R2": mk_post("R2", type="original"),
            "R2a": mk_post("R2a", type="quote", target_id="R2"),
            "R3": mk_post("R3", type="original"),
        }
        digest = {
            "schema_version": "2",
            "date": "2026-12-01",
            "groups": [
                {"group_id": "g1", "name": "同一主题", "summary": "组总结",
                 "item_ids": ["c-R1", "c-R2", "c-R3"]},
            ],
            "items": [
                {"content_id": "c-R1", "root_post_ids": ["R1"], "post_ids": ["R1", "R1a"],
                 "selected": True, "tier": "must", "category": "模型与能力",
                 "summary": "s1", "why": "w1"},
                {"content_id": "c-R2", "root_post_ids": ["R2"], "post_ids": ["R2", "R2a"],
                 "selected": False, "tier": "maybe", "summary": "s2"},
                {"content_id": "c-R3", "root_post_ids": ["R3"], "post_ids": ["R3"],
                 "selected": False, "reason": "闲聊或生活日常"},
            ],
        }
        return mk_structured(list(posts.values())), digest

    def test_group_expands_in_must_view(self):
        structured, digest = self._scene()
        vm = render.build_view(structured, digest)
        # must 视图：c-R1 是 must，整组进入，含 maybe/excluded 成员
        must_blocks = vm["views"]["must"]
        self.assertEqual(len(must_blocks), 1)
        cards = must_blocks[0]["cards"]
        self.assertEqual({c["content_id"] for c in cards}, {"c-R1", "c-R2", "c-R3"})
        # 各档位保持原判定
        tiers = {c["content_id"]: c["tier"] for c in cards}
        self.assertEqual(tiers["c-R1"], "must")
        self.assertEqual(tiers["c-R2"], "maybe")
        self.assertIsNone(tiers["c-R3"])

    def test_group_expands_in_maybe_view(self):
        structured, digest = self._scene()
        vm = render.build_view(structured, digest)
        maybe_blocks = vm["views"]["maybe"]
        cards = maybe_blocks[0]["cards"]
        self.assertEqual({c["content_id"] for c in cards}, {"c-R1", "c-R2", "c-R3"})

    def test_excluded_view_does_not_pull_in_selected(self):
        structured, digest = self._scene()
        vm = render.build_view(structured, digest)
        excluded_blocks = vm["views"]["excluded"]
        # 只展示落选成员，不把入选/暂留混进来
        cards = [c for b in excluded_blocks for c in (b.get("cards") or [b])]
        self.assertEqual({c["content_id"] for c in cards}, {"c-R3"})

    def test_dropped_member_rendered_compact(self):
        structured, digest = self._scene()
        vm = render.build_view(structured, digest)
        block = vm["views"]["must"][0]
        html = render.content_group_html(block)
        # 落选项带排除原因
        self.assertIn("闲聊或生活日常", html)
        self.assertIn("xreason", html)
        # 落选项来源紧凑：不铺正文全文（text-R3 是 R3 的正文）
        self.assertNotIn("text-R3", html)
        # 入选项保留档位徽标
        self.assertIn("tier-must", html)

    def test_stats_unchanged_by_expansion(self):
        structured, digest = self._scene()
        vm = render.build_view(structured, digest)
        s = vm["stats"]
        self.assertEqual(s["selected"], 1)
        self.assertEqual(s["must"], 1)
        self.assertEqual(s["maybe"], 1)
        self.assertEqual(s["excluded"], 1)


class SourceTreeTest(unittest.TestCase):
    """来源树：target_id 重建父子、多根并列、节点唯一、缺目标/环不丢节点。"""

    def _posts(self, *ps):
        return {p["tweet_id"]: p for p in ps}

    def _item(self, root_ids, post_ids):
        return {"root_post_ids": root_ids, "post_ids": post_ids}

    def test_multiple_roots_chain_and_siblings(self):
        posts = self._posts(
            mk_post("R1", type="original"),
            mk_post("R2", type="original"),
            mk_post("C1", type="retweet", target_id="R1",
                    created_at="2026-12-01T00:02:00+00:00"),
            mk_post("C2", type="quote", target_id="R1",
                    created_at="2026-12-01T00:03:00+00:00"),
            mk_post("G1", type="retweet", target_id="C1",
                    created_at="2026-12-01T00:04:00+00:00"),
        )
        tree = render.build_source_tree(
            self._item(["R1", "R2"], ["R1", "R2", "C1", "C2", "G1"]), posts)
        self.assertEqual(tree["roots"], ["R1", "R2"])
        # 同一父节点的多个子节点：按 created_at 排序
        self.assertEqual(tree["children"]["R1"], ["C1", "C2"])
        # 链式后代：R1 → C1 → G1
        self.assertEqual(tree["children"]["C1"], ["G1"])
        self.assertEqual(tree["children"].get("C2", []), [])
        self.assertEqual(tree["children"].get("R2", []), [])

    def test_every_post_appears_exactly_once(self):
        posts = self._posts(
            mk_post("R1", type="original"),
            mk_post("R2", type="original"),
            mk_post("C1", type="quote", target_id="R1"),
            mk_post("G1", type="retweet", target_id="C1"),
            mk_post("C2", type="quote", target_id="R2"),
        )
        tree = render.build_source_tree(
            self._item(["R1", "R2"], ["R1", "R2", "C1", "G1", "C2"]), posts)
        seen = []

        def walk(pid):
            seen.append(pid)
            for c in tree["children"].get(pid, []):
                walk(c)
        for r in tree["roots"]:
            walk(r)
        self.assertEqual(sorted(seen), sorted(["R1", "R2", "C1", "G1", "C2"]))
        self.assertEqual(len(seen), len(set(seen)))  # 每个帖子恰好一次

    def test_no_relation_shows_all_roots(self):
        posts = self._posts(
            mk_post("R1", type="original"), mk_post("R2", type="original"),
            mk_post("R3", type="original"))
        tree = render.build_source_tree(
            self._item(["R1", "R2", "R3"], ["R1", "R2", "R3"]), posts)
        self.assertEqual(sorted(tree["roots"]), ["R1", "R2", "R3"])
        self.assertEqual(tree["children"], {})

    def test_missing_external_target_becomes_visible_branch(self):
        posts = self._posts(
            mk_post("R1", type="original"),
            mk_post("X", type="retweet", target_id="UNKNOWN_OUTSIDE"),
        )
        tree = render.build_source_tree(
            self._item(["R1"], ["R1", "X"]), posts)
        # target_id 指向项外：X 作为可见根（分支节点），不丢
        self.assertIn("X", tree["roots"])
        self.assertEqual(len(tree["roots"]), 2)

    def test_cycle_does_not_recurse_or_drop(self):
        # A ↔ B 互为目标；C 也指向 A。断环锚定最小 id（A），三者都可见。
        posts = self._posts(
            mk_post("A", type="quote", target_id="B"),
            mk_post("B", type="quote", target_id="A"),
            mk_post("C", type="retweet", target_id="A"),
        )
        tree = render.build_source_tree(
            self._item(["A"], ["A", "B", "C"]), posts)
        seen = []
        def walk(pid, depth=0):
            self.assertLess(depth, 10)  # 防御：不应无限递归
            seen.append(pid)
            for c in tree["children"].get(pid, []):
                walk(c, depth + 1)
        for r in tree["roots"]:
            walk(r)
        self.assertEqual(sorted(seen), ["A", "B", "C"])  # 环不丢节点

    def test_sibling_order_created_at_then_post_ids(self):
        posts = self._posts(
            mk_post("R1", type="original"),
            mk_post("C1", type="quote", target_id="R1",
                    created_at="2026-12-01T00:03:00+00:00"),
            mk_post("C2", type="quote", target_id="R1",
                    created_at="2026-12-01T00:01:00+00:00"),
            mk_post("C3", type="quote", target_id="R1",
                    created_at="2026-12-01T00:01:00+00:00"),
        )
        tree = render.build_source_tree(
            self._item(["R1"], ["R1", "C1", "C2", "C3"]), posts)
        # 先按 created_at 升序，同时间按 post_ids 顺序（C2 在 C3 前）
        self.assertEqual(tree["children"]["R1"], ["C2", "C3", "C1"])

    def test_render_tree_html_contains_hierarchy_and_labels(self):
        posts = self._posts(
            mk_post("R1", type="original", author={"name": "官方", "handle": "off"}),
            mk_post("R2", type="original", author={"name": "乙", "handle": "b"}),
            mk_post("Q1", type="quote", target_id="R1",
                    author={"name": "甲", "handle": "a"}),
            mk_post("RT1", type="retweet", target_id="R1",
                    author={"name": "丙", "handle": "c"}),
        )
        digest = {
            "schema_version": "2", "date": "2026-12-01",
            "items": [{
                "content_id": "c-R1", "root_post_ids": ["R1", "R2"],
                "post_ids": ["R1", "R2", "Q1", "RT1"],
                "selected": True, "tier": "must", "category": "工作流与产品",
                "summary": "s", "why": "w",
                "translations": [{"tweet_id": "R1", "text": "官方译文"}],
            }],
        }
        card = render.make_content_card(digest["items"][0], posts, "all")
        html = render.source_tree_html(card)
        self.assertIn("src-tree", html)
        self.assertIn("src-kids", html)
        self.assertIn("根帖", html)      # 顶层根帖标签
        self.assertIn("引用", html)      # quote 子帖标签
        self.assertIn("转推", html)      # retweet 子帖标签
        self.assertIn('href="https://x.com/u/status/R1"', html)  # 原帖链接保留


class GroupSemanticTest(unittest.TestCase):
    """主题组语义：至少两个不同内容项，单 item 组拒绝。"""

    def _graph(self):
        return mk_structured([
            mk_post("A", type="original", target_id=None),
            mk_post("B", type="retweet", target_id="A"),
            mk_post("C", type="original", target_id=None),
            mk_post("D", type="quote", target_id="C"),
        ])

    def _decisions(self):
        return {"A": "continue", "C": "continue"}

    def _two_items(self):
        return [
            {"plan_id": "p1", "source_roots": ["A"], "selected": True,
             "tier": "must", "category": "研究与方法", "summary": "s", "why": "w"},
            {"plan_id": "p2", "source_roots": ["C"], "selected": True,
             "tier": "watch", "category": "研究与方法", "summary": "s", "why": "w"},
        ]

    def test_single_item_group_rejected(self):
        plan = mk_plan(
            self._two_items(),
            groups=[{"name": "主题", "summary": "整体总结", "item_ids": ["p1"]}],
        )
        digest, errs = assemble_digest.assemble(
            self._graph(), self._decisions(), plan)
        self.assertIsNone(digest)
        self.assertTrue(any("至少应包含两个" in e for e in errs))

    def test_two_item_group_accepted(self):
        plan = mk_plan(
            self._two_items(),
            groups=[{"name": "主题", "summary": "整体总结", "item_ids": ["p1", "p2"]}],
        )
        digest, errs = assemble_digest.assemble(
            self._graph(), self._decisions(), plan)
        self.assertEqual(errs, [])
        self.assertEqual(digest["groups"][0]["item_ids"], ["c-A", "c-C"])


class RealBaselineTest(unittest.TestCase):
    def test_real_structured_build_packages(self):
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "data", "structured", "2026-12-01.json")
        if not os.path.exists(path):
            self.skipTest("缺真实结构化数据")
        with open(path, encoding="utf-8") as f:
            structured = json.load(f)
        full = prepare_digest.build_packages(structured)
        # 覆盖恰好一次
        covered = set()
        for p in full["packages"]:
            covered.add(p["root_post_id"])
            covered.update(r["tweet_id"] for r in p["related_posts"])
        allids = {p["tweet_id"] for p in structured["posts"]}
        self.assertEqual(covered, allids)
        # 无 package_id，root_post_id 唯一
        roots = [p["root_post_id"] for p in full["packages"]]
        self.assertEqual(len(roots), len(set(roots)))


if __name__ == "__main__":
    unittest.main(verbosity=2)
