#!/usr/bin/env python3
"""来源帖子折叠：内容项来源树默认收起、summary 计数、展开后完整来源仍在、嵌套 details 合法。

不依赖真实数据文件，全部在内存里合成。
用法:
  python3 -m unittest tests.test_render_fold -v
"""
from __future__ import annotations

import os
import sys
import unittest
from html.parser import HTMLParser

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                "scripts"))
import render  # noqa: E402


def mk_post(tweet_id, type="original", target_id=None, text=None, **kw):
    text = text if text is not None else f"text-{tweet_id}"
    return {
        "tweet_id": tweet_id,
        "url": f"https://x.com/u/status/{tweet_id}",
        "author": {"name": f"作者{tweet_id}", "handle": f"h{tweet_id}", "avatar": ""},
        "created_at": "2026-12-01T00:00:00+00:00",
        "text": text, "text_full": text, "truncated": False,
        "lang": "zh", "script": "zh-hans",        "type": type, "target_id": target_id, "in_timeline": True, **kw,
    }


def _posts():
    return {
        "R1": mk_post("R1", type="original"),
        "R2": mk_post("R2", type="original"),
        "Q1": mk_post("Q1", type="quote", target_id="R1"),
        "RT1": mk_post("RT1", type="retweet", target_id="R1"),
    }


def make_card(selected=True):
    posts = _posts()
    item = {
        "content_id": "c-R1", "root_post_ids": ["R1", "R2"],
        "post_ids": ["R1", "R2", "Q1", "RT1"],
        "selected": selected,
        "tier": "must" if selected else None,
        "category": "工作流与产品", "summary": "s", "why": "w",
        "translations": [{"tweet_id": "R1", "text": "官方译文"}],
    }
    if not selected:
        item["reason"] = "闲聊或生活日常"
    return render.make_content_card(item, posts, "all")


class _DetailsTracker(HTMLParser):
    """记录 details/summary 的嵌套结构，检查 summary 内是否混入 details。"""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.details_open = 0
        self.summary_open = 0
        self.details_in_summary = 0
        self.max_depth = 0
        self.total_details = 0

    def handle_starttag(self, tag, attrs):
        if tag == "details":
            self.total_details += 1
            if self.summary_open:
                self.details_in_summary += 1
            self.details_open += 1
            self.max_depth = max(self.max_depth, self.details_open)
        elif tag == "summary":
            self.summary_open += 1

    def handle_endtag(self, tag):
        if tag == "details":
            self.details_open -= 1
        elif tag == "summary":
            self.summary_open -= 1


class SourceFoldTest(unittest.TestCase):
    def test_fold_default_collapsed_with_summary_count(self):
        card = make_card(selected=True)
        html = render.content_html(card)
        self.assertIn('<details class="sources sources-fold">', html)
        self.assertNotIn('sources sources-fold" open', html)
        self.assertIn("来源帖子 · 4 条", html)

    def test_expanded_content_still_present(self):
        card = make_card(selected=True)
        html = render.content_html(card)
        # 展开后仍保留 Reddit 风格来源树 + 层级标签 + 作者 + 链接 + 译文
        self.assertIn("src-tree", html)
        self.assertIn("src-kids", html)
        self.assertIn("根帖", html)
        self.assertIn("引用", html)
        self.assertIn("转推", html)
        self.assertIn("官方译文", html)
        self.assertIn('href="https://x.com/u/status/R1"', html)

    def test_nested_details_valid(self):
        # 原文 details.more 可以嵌在来源折叠 details 内，但不能出现在 summary 里
        card = make_card(selected=True)
        # 制造一条长正文，触发内部 <details class="more">
        card["source_by_id"]["R1"]["body"] = "长" * 200
        html = render.content_html(card)
        tracker = _DetailsTracker()
        tracker.feed(html)
        self.assertEqual(tracker.details_open, 0)          # 闭合平衡
        self.assertGreaterEqual(tracker.max_depth, 2)      # 确实发生了嵌套
        self.assertEqual(tracker.details_in_summary, 0)    # summary 内没有 details
        self.assertIn('details class="more"', html)

    def test_group_each_item_folds_independently(self):
        posts = _posts()
        items = [
            {"content_id": "c-R1", "root_post_ids": ["R1", "R2"],
             "post_ids": ["R1", "R2", "Q1", "RT1"], "selected": True,
             "tier": "must", "category": "工作流与产品", "summary": "s", "why": "w"},
            {"content_id": "c-R2", "root_post_ids": ["R2"], "post_ids": ["R2"],
             "selected": True, "tier": "watch", "category": "工作流与产品",
             "summary": "s2", "why": "w2"},
        ]
        cards = [render.make_content_card(it, posts, "all") for it in items]
        block = render.build_content_group_block(
            {"group_id": "g1", "name": "主题", "summary": "组总结", "item_ids": []}, cards)
        html = render.content_group_html(block)
        # 多条来源各自折叠；单条来源直接平铺，不再折叠
        self.assertEqual(html.count('class="sources sources-fold"'), 1)
        self.assertEqual(html.count('class="sources sources-plain"'), 1)
        self.assertIn("来源帖子 · 4 条", html)
        self.assertNotIn("来源帖子 · 1 条", html)

    def test_single_source_plain_no_fold(self):
        card = make_card(selected=True)
        card["tweet_ids"] = card["tweet_ids"][:1]
        card["sources"] = card["sources"][:1]
        card["source_by_id"] = {card["sources"][0]["tweet_id"]: card["sources"][0]}
        html = render.content_html(card)
        self.assertIn('class="sources sources-plain"', html)
        self.assertNotIn("sources-fold", html)
        self.assertNotIn("来源帖子 · 1 条", html)
        self.assertIn("src-tree", html)

    def test_excluded_compact_still_folded_and_compact(self):
        card = make_card(selected=False)
        html = render.content_html(card, excluded=True)
        self.assertIn('class="sources sources-fold"', html)
        self.assertIn("来源帖子 · 4 条", html)
        # 紧凑策略不铺正文全文（正文是 text-R1 等）
        self.assertNotIn("text-R1", html)
        self.assertIn("source compact", html)


if __name__ == "__main__":
    unittest.main(verbosity=2)
