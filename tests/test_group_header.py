#!/usr/bin/env python3
"""主题组卡 header 骨架回归：标签与标题相邻、计数一致、内容转义。

不依赖真实数据文件，验证数据变化时的结构约定，不镜像 CSS 实现。
用法:
  python3 -m unittest tests.test_group_header -v
"""
from __future__ import annotations

import os
import re
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                "scripts"))
import render  # noqa: E402


def _block(title="主题标题", count=3, n_posts=5):
    return {
        "kind": "content_group",
        "group_id": "g-1",
        "title": title,
        "overview": "组总结",
        "terms": [],
        "cards": [],
        "tweet_ids": [f"t{i}" for i in range(n_posts)],
        "count": count,
        "tier": "must",
        "tier_label": "必看",
        "category": "其他",
        "relevance": "",
        "area": "all",
        "created_at": "",
    }


def _head(html: str) -> str:
    m = re.search(r'<div class="group-head">(.*?)</div>', html, re.S)
    assert m, "未找到 group-head"
    return m.group(1)


class GroupHeaderTest(unittest.TestCase):
    def test_same_skeleton_across_titles_and_counts(self):
        blocks = [
            _block("短标题", count=1, n_posts=1),
            _block("一个非常长的主题标题用来验证换行与对齐是否仍保持同一行骨架结构不变",
                   count=12, n_posts=34),
            _block('含 <b> 与 & 及 "引号" 的标题', count=5, n_posts=9),
        ]
        for b in blocks:
            head = _head(render.content_group_html(b))
            # 骨架一致：tag 在前，标题居中，计数在后，无多余包裹层
            self.assertRegex(head, r'^<span class="tag event">主题</span>')
            self.assertIn('<h3 class="group-title">', head)
            self.assertIn('</h3><span class="group-meta">', head)
            # tag 与 h3 之间没有其他元素，保证是相邻标题行成员
            self.assertIn('<span class="tag event">主题</span><h3 class="group-title">', head)

    def test_title_escaped(self):
        html = render.content_group_html(
            _block('<script>alert("x")</script> & <img src=x onerror=1>'))
        self.assertNotIn("<script>alert", html)
        self.assertNotIn("<img src=x", html)
        self.assertIn("&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt;", html)
        self.assertIn("&lt;img src=x onerror=1&gt;", html)

    def test_meta_renders_counts(self):
        html = render.content_group_html(_block("标题", count=7, n_posts=19))
        self.assertIn("7 个内容项 · 19 条帖子", html)


if __name__ == "__main__":
    unittest.main(verbosity=2)
