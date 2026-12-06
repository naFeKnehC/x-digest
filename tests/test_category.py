#!/usr/bin/env python3
"""分类体系回归：新枚举、分类标签、分类筛选/分组、历史 digest 兼容。

全部在内存里合成数据；最后一条会遍历 data/digest/ 真实历史日期，缺文件则跳过。
用法:
  python3 -m unittest tests.test_category -v
"""
from __future__ import annotations

import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import assemble_digest  # noqa: E402
import common  # noqa: E402
import render  # noqa: E402

NEW_CATEGORIES = ("模型与能力", "编码工具与技巧", "AI 工作流与自动化", "产品与行业动态")


def mk_post(tweet_id):
    return {
        "tweet_id": tweet_id,
        "url": f"https://x.com/u/status/{tweet_id}",
        "author": {"name": "作者甲", "handle": "alice", "avatar": ""},
        "created_at": "2026-12-04T01:00:00+00:00",
        "text": "正文", "text_full": "正文",
        "truncated": False, "lang": "zh", "script": "zh-hans",
        "type": "original", "target_id": None, "in_timeline": True,
    }


def mk_structured(posts):
    return {"date": "2026-12-04", "posts": posts}


def mk_plan(items):
    return {"schema_version": "2", "date": "2026-12-04", "brief": "导读", "items": items}


def mk_item(pid, root, category, selected=True, tier="watch"):
    it = {"plan_id": pid, "source_roots": [root], "selected": selected,
          "summary": "一句话总结"}
    if selected:
        it.update({"tier": tier, "why": "值得看", "category": category})
    else:
        it.update({"tier": "maybe", "category": category})
    return it


def assemble(posts, items):
    structured = mk_structured(posts)
    decisions = {p["tweet_id"]: "continue" for p in posts}
    return assemble_digest.assemble(structured, decisions, mk_plan(items))


class EnumTest(unittest.TestCase):
    def test_three_new_categories_are_first_class(self):
        for cat in NEW_CATEGORIES:
            self.assertIn(cat, assemble_digest.CATEGORIES)
            self.assertIn(cat, render.CATEGORY_ORDER)

    def test_old_mixed_category_is_not_in_new_enum(self):
        self.assertNotIn("工作流与产品", assemble_digest.CATEGORIES)
        self.assertNotIn("工作流与产品", render.CATEGORY_ORDER)
        self.assertIn("工作流与产品", assemble_digest.LEGACY_CATEGORIES)
        self.assertIn("工作流与产品", render.LEGACY_CATEGORY_ORDER)

    def test_new_categories_accepted_by_assemble(self):
        posts = [mk_post("A")]
        digest, errs = assemble(posts, [mk_item("p1", "A", "编码工具与技巧")])
        self.assertEqual(errs, [])
        self.assertEqual(digest["items"][0]["category"], "编码工具与技巧")

    def test_unknown_category_rejected(self):
        posts = [mk_post("A")]
        _, errs = assemble(posts, [mk_item("p1", "A", "随便编一个")])
        self.assertTrue(any("category 非法" in e for e in errs), errs)

    def test_legacy_category_still_assembles(self):
        """历史 run 目录的 plan 仍用旧分类：不能因此校验失败。"""
        posts = [mk_post("A")]
        plan = mk_plan([mk_item("p1", "A", "工作流与产品")])
        structured = mk_structured(posts)
        digest, errs = assemble_digest.assemble(
            structured, {"A": "continue"}, plan)
        self.assertEqual(errs, [])
        self.assertEqual(digest["items"][0]["category"], "工作流与产品")
        self.assertEqual(assemble_digest.legacy_categories(plan), ["工作流与产品"])


class OrderTest(unittest.TestCase):
    def test_known_order_first_unknown_kept(self):
        by_cat = {"其他": [1], "工作流与产品": [2], "模型与能力": [3], "未来新类": [4, 4, 4]}
        ordered = [cat for cat, _ in render.order_categories(by_cat)]
        self.assertEqual(ordered, ["模型与能力", "其他", "工作流与产品", "未来新类"])

    def test_legacy_category_not_dropped(self):
        by_cat = {"工作流与产品": [1, 2]}
        self.assertEqual(render.order_categories(by_cat), [("工作流与产品", [1, 2])])


def _content_card(tweet_id="A", category="模型与能力", selected=True, tier="must",
                  relevance=""):
    posts = {tweet_id: mk_post(tweet_id)}
    item = {"content_id": f"c-{tweet_id}", "root_post_ids": [tweet_id],
            "post_ids": [tweet_id], "selected": selected,
            "tier": tier if selected else "maybe", "category": category,
            "summary": "一句话总结", "why": "值得看", "relevance": relevance}
    return render.make_content_card(item, posts, "all")


def _vm(blocks_by_cat, mine=None, excluded=None):
    all_groups = [{"category": cat, "items": blocks}
                  for cat, blocks in render.order_categories(blocks_by_cat)]
    sel = sum(len(b) for _, b in render.order_categories(blocks_by_cat))
    return {
        "date": "2026-12-04", "window": {}, "generated_at": "", "mode": "content",
        "stats": {"scanned": 1, "content_items": sel, "selected": sel, "must": 1,
                  "maybe": 0, "mine": len(mine or []), "excluded": len(excluded or []),
                  "need_translation": 0, "translated": 0},
        "views": {"mine": mine or [], "must": [], "all": all_groups,
                  "maybe": [], "excluded": excluded or []},
        "brief": "",
    }


class PageTest(unittest.TestCase):
    def setUp(self):
        self.a = _content_card("A", "模型与能力")
        self.b = _content_card("B", "编码工具与技巧")
        self.x = _content_card("X", "工作流与产品")
        self.html = render.render_html(_vm({"模型与能力": [self.a],
                                            "编码工具与技巧": [self.b],
                                            "工作流与产品": [self.x]},
                                           mine=[self.a]))

    def test_every_card_carries_category_attr_and_tag(self):
        arts = re.findall(r"<article[^>]*>", self.html)
        self.assertEqual(len(arts), 4)          # 三个在全部视图，一个在感兴趣
        for tag in arts:
            self.assertIn("data-cat=", tag)
        self.assertEqual(self.html.count('class="tag cat"'), 4)

    def test_category_tag_shown_even_for_other_and_excluded(self):
        other = _content_card("O", "其他", selected=False, tier=None)
        html = render.render_html(_vm({"其他": [other]}, excluded=[other]))
        self.assertIn('<span class="tag cat">其他</span>', html)
        self.assertIn('data-cat="其他"', html)

    def test_all_view_groups_wrapped_by_category(self):
        secs = re.findall(r'<div class="cat-section" data-cat="([^"]+)">', self.html)
        self.assertEqual(secs, ["模型与能力", "编码工具与技巧", "工作流与产品"])
        for i in range(3):
            self.assertIn(f'id="cat-{i}"', self.html)

    def test_filter_bar_lists_categories_with_counts(self):
        chips = re.findall(r'<button class="cat-chip[^"]*" type="button" '
                           r'data-cat-filter="([^"]*)">(.*?)</button>', self.html)
        self.assertEqual([c for c, _ in chips],
                         ["", "模型与能力", "编码工具与技巧", "工作流与产品"])
        # 计数按内容块去重：同一张卡在「感兴趣」和「全部」各出现一次，只算一次
        self.assertEqual(re.sub(r"<[^>]+>", "", chips[1][1]), "模型与能力1")

    def test_each_view_has_empty_hint(self):
        self.assertEqual(self.html.count('class="cat-empty"'), 5)

    def test_script_has_filter_logic(self):
        self.assertIn("function applyCatFilter", render.HTML_SCRIPT)
        self.assertIn("function setCatFilter", render.HTML_SCRIPT)
        self.assertIn("data-cat-filter", render.HTML_SCRIPT)

    def test_collect_categories_dedupes_across_views(self):
        vm = _vm({"模型与能力": [self.a]}, mine=[self.a, self.b])
        cats = dict(render.collect_categories(vm))
        self.assertEqual(cats["模型与能力"], 1)
        self.assertEqual(cats["编码工具与技巧"], 1)


class HistoryCompatTest(unittest.TestCase):
    """真实历史 digest（含旧枚举）重渲染：不抛异常、不丢卡片、每张卡都有分类。"""

    def test_all_history_digests_render(self):
        dates = sorted(f[:-5] for f in os.listdir(common.DIGEST_DIR)
                       if f.endswith(".json")) if os.path.isdir(common.DIGEST_DIR) else []
        if not dates:
            self.skipTest("没有 data/digest 历史数据")
        for date in dates:
            structured = common.load_json(common.structured_path(date))
            digest = common.load_json(common.digest_path(date))
            if not structured or not digest:
                continue
            with self.subTest(date=date):
                html = render.render_html(render.build_view(structured, digest))
                for tag in re.findall(r"<article[^>]*>", html):
                    self.assertIn("data-cat=", tag)
                # 旧分类必须仍在页面上，而不是被新枚举过滤掉
                if any(i.get("category") == "工作流与产品" for i in digest.get("items") or []):
                    self.assertIn('data-cat="工作流与产品"', html)


if __name__ == "__main__":
    unittest.main(verbosity=2)
