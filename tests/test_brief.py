#!/usr/bin/env python3
"""导读列表拆分 + 内容项标题升级的回归测试（不写样式快照类脆弱断言）。"""
from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                "scripts"))
import render  # noqa: E402


class BriefItemsTest(unittest.TestCase):
    def test_newline_split_and_blank_skip(self):
        brief = "第一条\n\n第二条\n第三条"
        self.assertEqual(render.brief_items(brief), ["第一条", "第二条", "第三条"])

    def test_bullet_prefix_stripped(self):
        brief = "- 第一条\n* 第二条\n• 第三条"
        self.assertEqual(render.brief_items(brief), ["第一条", "第二条", "第三条"])

    def test_single_paragraph_splits_at_cn_sentence_end(self):
        brief = "今天主线是 AI 编程竞争。值得深读的是太空算力方案。待观察的是后续格局。"
        self.assertEqual(
            render.brief_items(brief),
            ["今天主线是 AI 编程竞争。", "值得深读的是太空算力方案。", "待观察的是后续格局。"],
        )

    def test_english_period_not_split_numbers_versions(self):
        brief = "值得看 REVIEW.md 的安全设计与 1.25 万亿估值，以及 v2.1.333 更新。待观察后续。"
        items = render.brief_items(brief)
        self.assertEqual(len(items), 2)
        self.assertIn("REVIEW.md", items[0])
        self.assertIn("1.25 万亿", items[0])
        self.assertIn("v2.1.333", items[0])

    def test_empty_returns_empty(self):
        self.assertEqual(render.brief_items(""), [])
        self.assertEqual(render.brief_items("   "), [])


class BriefRenderTest(unittest.TestCase):
    def test_html_uses_semantic_list(self):
        html = render.brief_html("第一条\n第二条")
        self.assertIn('<ul class="brief-list">', html)
        self.assertIn("<li>第一条</li>", html)
        self.assertIn("<li>第二条</li>", html)
        self.assertIn('class="brief"', html)

    def test_html_escapes_content(self):
        html = render.brief_html("带 <script> 的内容")
        self.assertNotIn("<script>", html)
        self.assertIn("&lt;script&gt;", html)

    def test_markdown_uses_bullet_list(self):
        vm = {"date": "2026-12-02", "brief": "第一条\n第二条", "mode": "content",
              "stats": {"scanned": 0, "content_items": 0, "selected": 0, "maybe": 0},
              "views": {"all": []}}
        md = render.render_markdown(vm)
        self.assertIn("- 第一条", md)
        self.assertIn("- 第二条", md)
        self.assertNotIn("> 第一条", md)


class ItemTitleTest(unittest.TestCase):
    def _card(self):
        posts = {
            "R1": {
                "tweet_id": "R1", "url": "https://x.com/u/status/R1",
                "author": {"name": "官方", "handle": "off", "avatar": ""},
                "created_at": "2026-12-01T00:00:00+00:00",
                "text": "text-R1", "text_full": "text-R1", "truncated": False,
                "lang": "zh", "script": "zh-hans",                "type": "original", "target_id": None, "in_timeline": True,
            },
        }
        item = {
            "content_id": "c-R1", "root_post_ids": ["R1"], "post_ids": ["R1"],
            "selected": True, "tier": "must", "category": "工作流与产品",
            "title": "Cursor 更名 Grok Build", "summary": "s", "why": "w",
        }
        return render.make_content_card(item, posts, "all")

    def test_title_promoted_to_heading(self):
        html = render.content_html(self._card())
        self.assertIn('class="item-title"', html)
        self.assertIn("Cursor 更名 Grok Build", html)

    def test_no_title_omits_heading(self):
        card = self._card()
        card["title"] = ""
        html = render.content_html(card)
        self.assertNotIn("item-title", html)


if __name__ == "__main__":
    unittest.main(verbosity=2)
