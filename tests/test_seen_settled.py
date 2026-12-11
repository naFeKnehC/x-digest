#!/usr/bin/env python3
"""静态「已在前面 Tab 展示」分区：包含关系命中后置底，并带分隔线。"""
from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                "scripts"))
import render  # noqa: E402


def _post(tid):
    return {
        "tweet_id": tid,
        "url": f"https://x.com/u/status/{tid}",
        "author": {"name": tid, "handle": tid, "avatar": ""},
        "created_at": "2026-12-07T01:00:00+00:00",
        "text": "正文", "text_full": "正文",
        "lang": "zh", "script": "zh-hans", "type": "original",
    }


def _item(tid, selected=True, tier=None, relevance=""):
    return {
        "content_id": f"c-{tid}", "root_post_ids": [tid], "post_ids": [tid],
        "selected": selected,
        "tier": tier if selected else ("maybe" if tier == "maybe" else None),
        "category": "编码工具与技巧",
        "title": tid, "summary": "一句话", "why": "值得看",
        "relevance": relevance,
    }


class SettledTest(unittest.TestCase):
    def setUp(self):
        posts = [_post("must"), _post("high"), _post("low"), _post("maybe")]
        digest = {"date": "2026-12-07", "items": [
            _item("must", tier="must", relevance="high"),
            _item("high", tier="watch", relevance="high"),
            _item("low", tier="watch"),
            _item("maybe", selected=False, tier="maybe", relevance="high"),
        ]}
        self.vm = render.build_view({"date": "2026-12-07", "posts": posts,
                                     "stats": {"unique": 4}}, digest)

    def test_all_moves_covered_blocks_to_bottom(self):
        head = [c["content_id"] for g in self.vm["views"]["all"] for c in g["items"]]
        settled = [(r["item"]["content_id"], r["from"])
                   for r in self.vm["views"]["all_settled"]]
        self.assertEqual(head, ["c-low"])
        self.assertCountEqual(settled, [("c-must", "必看"), ("c-high", "感兴趣")])

    def test_maybe_moves_interested_blocks_to_bottom(self):
        self.assertEqual(self.vm["views"]["maybe"], [])
        self.assertEqual([r["item"]["content_id"] for r in self.vm["views"]["maybe_settled"]],
                         ["c-maybe"])

    def test_must_tab_is_not_demoted(self):
        self.assertEqual([c["content_id"] for c in self.vm["views"]["must"]], ["c-must"])

    def test_html_has_separator_and_filter_hook(self):
        html = render.render_html(self.vm)
        self.assertIn("已在前面 Tab 展示（必看 / 感兴趣）", html)
        self.assertIn("seen-wrap", html)
        self.assertIn("w.querySelector('[data-cat]:not([hidden])')", html)


if __name__ == "__main__":
    unittest.main()
