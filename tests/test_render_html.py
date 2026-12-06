#!/usr/bin/env python3
"""渲染层移动端优化回归：头像不阻塞 load、非首屏视图模板化。

不依赖真实数据文件，全部在内存里合成。
用法:
  python3 -m unittest tests.test_render_html -v
"""
from __future__ import annotations

import os
import re
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                "scripts"))
import render  # noqa: E402


def _post(tweet_id="P1", avatar="https://pbs.twimg.com/a.jpg"):
    return {
        "tweet_id": tweet_id,
        "url": f"https://x.com/u/status/{tweet_id}",
        "author": {"name": "作者甲", "handle": "alice", "avatar": avatar},
        "created_at": "2026-12-03T01:00:00+00:00",
        "text": "正文", "text_full": "正文",
        "lang": "zh", "script": "zh-hans", "type": "original",
    }


def _card(selected=True, tier="must", relevance=""):
    posts = {"P1": _post()}
    item = {
        "content_id": "c-P1", "root_post_ids": ["P1"], "post_ids": ["P1"],
        "selected": selected, "tier": tier if selected else None,
        "category": "工作流与产品", "summary": "一句话总结", "why": "值得看",
        "relevance": relevance,
    }
    return render.make_content_card(item, posts, "all")


def _vm(mine=None, must=None, all_items=None, maybe=None, excluded=None, brief=""):
    z = {"scanned": 1, "content_items": 1, "selected": 1, "must": 1,
         "maybe": 0, "mine": 1, "excluded": 0,
         "need_translation": 0, "translated": 0}
    return {
        "date": "2026-12-03", "window": {}, "generated_at": "", "mode": "content",
        "stats": z,
        "views": {
            "mine": mine or [], "must": must or [],
            "all": [{"category": "工作流与产品", "items": all_items or []}],
            "maybe": maybe or [], "excluded": excluded or [],
        },
        "brief": brief,
    }


def _sections(html: str) -> dict[str, str]:
    out = {}
    for m in re.finditer(r'<section class="view(?: on)?" data-view="([^"]+)">', html):
        a = html.find(">", m.start()) + 1
        b = html.find("</section>", a)
        out[m.group(1)] = html[a:b]
    return out


class AvatarTest(unittest.TestCase):
    def test_avatar_has_no_img_and_keeps_fallback(self):
        html = render.avatar_html(_post()["author"])
        self.assertNotIn("<img", html)
        self.assertIn('class="avatar-wrap"', html)
        self.assertIn('data-avatar="https://pbs.twimg.com/a.jpg"', html)
        self.assertIn('class="fallback">作<', html)

    def test_avatar_without_url_only_fallback(self):
        html = render.avatar_html({"name": "A", "handle": "a", "avatar": ""})
        self.assertNotIn("data-avatar", html)
        self.assertIn('class="fallback">A<', html)


class TemplateViewTest(unittest.TestCase):
    def setUp(self):
        card = _card()
        self.html = render.render_html(_vm(mine=[card], must=[card], all_items=[card]))

    def test_first_view_inline_others_templated(self):
        secs = _sections(self.html)
        self.assertNotIn("<template", secs["mine"])
        self.assertIn("<article", secs["mine"])
        for view in ("must", "all", "maybe", "excluded"):
            self.assertIn('<template class="view-tpl">', secs[view], view)
        self.assertEqual(self.html.count('<template class="view-tpl">'), 4)

    def test_all_view_nav_outside_template(self):
        secs = _sections(self.html)
        nav_pos = secs["all"].find('class="catnav')
        tpl_pos = secs["all"].find('<template class="view-tpl">')
        self.assertGreaterEqual(nav_pos, 0)
        self.assertGreater(tpl_pos, nav_pos)
        self.assertIn('id="cat-0"', secs["all"])   # 分类标题在模板里

    def test_no_external_img_in_initial_html(self):
        # 初始 HTML 不产生任何 <img>，头像由脚本按视口创建
        self.assertNotIn("<img", self.html)
        self.assertNotIn('loading="lazy"', self.html.split("<script>")[0])

    def test_each_view_rendered_exactly_once(self):
        # 同一张卡只出现在它所属的视图里（mine/must/all 各一次），不遗漏不重复
        self.assertEqual(self.html.count("<article"), 3)

    def test_empty_views_keep_foot_messages(self):
        secs = _sections(self.html)
        self.assertIn("今天没有中间档的条目。", secs["maybe"])
        self.assertIn("没有需要复查的条目。", secs["excluded"])

    def test_excluded_template_uses_excluded_style(self):
        card = _card(selected=False, tier=None)
        html = render.render_html(_vm(mine=[], must=[], all_items=[], excluded=[card]))
        secs = _sections(html)
        self.assertIn('class="card content-card excluded"', secs["excluded"])


class ScriptTest(unittest.TestCase):
    SCRIPT = render.HTML_SCRIPT

    def test_avatars_wait_for_viewport_and_load(self):
        self.assertIn("IntersectionObserver", self.SCRIPT)
        self.assertIn("data-avatar", self.SCRIPT)
        self.assertIn("window.addEventListener('load', bootAvatars)", self.SCRIPT)

    def test_templates_filled_once_and_no_smooth_scroll(self):
        self.assertIn("function fillView", self.SCRIPT)
        self.assertIn("dataset.filled", self.SCRIPT)
        self.assertIn("template.view-tpl", self.SCRIPT)
        self.assertNotIn("behavior: 'smooth'", self.SCRIPT.split("function switchView")[1]
                         .split("}")[0])


if __name__ == "__main__":
    unittest.main(verbosity=2)
