#!/usr/bin/env python3
"""build.py / common.py 的合成数据单测：截断启发式、跨天去重、state 清理。

全部使用临时目录合成 raw 文件，不依赖真实数据。
用法:
  python3 tests/test_build.py
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                "scripts"))
import build  # noqa: E402
import common  # noqa: E402


def tweet(tid, text, lang="en", quote=None):
    """一条最小 timeline 条目。quote 为目标快照（可选）。"""
    item = {
        "tweet_id": tid,
        "text": text,
        "lang": lang,
        "created_at": "Tue Dec 01 12:00:00 +0000 2026",
        "author": {"name": "n", "screen_name": "h", "avatar": ""},
    }
    if quote is not None:
        # 引用帖：内层目标快照带 tweet_id，供 BFS 继续抽取
        item["quoted"] = {
            "tweet_id": quote["tweet_id"],
            "text": quote["text"],
            "lang": quote.get("lang", "en"),
            "created_at": "Tue Dec 01 11:00:00 +0000 2026",
            "author": {"name": "q", "screen_name": "qh", "avatar": ""},
        }
    return item


def write_page(path, timeline):
    """落盘成 TikHub 响应形态（带 data.timeline）。"""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"code": 200, "data": {"timeline": timeline}}, f,
                  ensure_ascii=False)


class LooksTruncatedTest(unittest.TestCase):
    def test_complete_post_ending_with_tco_link_is_not_truncated(self):
        text = "i highly recommend that you read this at least once in your life https://t.co/abc"
        self.assertFalse(common.looks_truncated(text, "en"))

    def test_colon_then_tco_link_is_not_truncated(self):
        text = "This guy learned more from 9 podcasts than an MBA: https://t.co/abc"
        self.assertFalse(common.looks_truncated(text, "en"))

    def test_long_complete_prose_ending_with_tco_link_is_not_truncated(self):
        # 正文以句号收尾、后面再跟链接：摘掉链接后是完整句，不判截断
        text = "中" * 150 + "。 https://t.co/abc"
        self.assertFalse(common.looks_truncated(text, "zh"))

    def test_long_prose_without_ellipsis_is_not_truncated(self):
        # 没有省略号的长文可能是完整长帖；脚本不再靠长度猜，交给 AI 判断
        text = "中" * 150 + " https://t.co/abc"
        self.assertFalse(common.looks_truncated(text, "zh"))

    def test_ellipsis_endings_are_truncated(self):
        self.assertTrue(common.looks_truncated("正文被折叠了…", "zh"))
        self.assertTrue(common.looks_truncated("this got cut off...", "en"))

    def test_long_text_without_ellipsis_is_not_truncated(self):
        en = "word " * 60            # 300 字符，无句末标点
        self.assertFalse(common.looks_truncated(en.strip(), "en"))
        zh = "中" * 140
        self.assertFalse(common.looks_truncated(zh, "zh"))

    def test_short_without_sentence_end_is_not_truncated(self):
        self.assertFalse(common.looks_truncated("中" * 139, "zh"))
        self.assertFalse(common.looks_truncated("word " * 50, "en"))  # 250 字符

    def test_empty_lang_does_not_affect_ellipsis(self):
        self.assertTrue(common.looks_truncated("被折叠了…", ""))

    def test_empty_text(self):
        self.assertFalse(common.looks_truncated("", "zh"))
        self.assertFalse(common.looks_truncated(None, "zh"))


class NormalizeContentTest(unittest.TestCase):
    def test_detail_text_used_for_truncation(self):
        # detail 文本仍以省略号收尾 → 仍然 truncated
        details = {"T1": {"tweet_id": "T1", "text": "补到的全文还是断的…"}}
        item = tweet("T1", "时间线摘要…", lang="zh")
        content = build.normalize_content(item, details)
        self.assertEqual(content["text_full"], "补到的全文还是断的…")
        self.assertTrue(content["truncated"])

    def test_detail_full_text_clears_truncation(self):
        details = {"T1": {"tweet_id": "T1", "text": "这是补全后的完整正文。"}}
        item = tweet("T1", "这是补全前…", lang="zh")
        content = build.normalize_content(item, details)
        self.assertFalse(content["truncated"])

    def test_no_detail_uses_timeline_text(self):
        content = build.normalize_content(tweet("T2", "complete sentence."), {})
        self.assertFalse(content["truncated"])
        self.assertNotIn("already_reported", content)


class PrevDayTest(unittest.TestCase):
    def test_prev_raw_day_strictly_earlier(self):
        with tempfile.TemporaryDirectory() as d:
            for day in ("2026-12-01", "2026-12-02", "2026-12-03"):
                write_page(os.path.join(d, day, "page-1.json"), [])
            with mock.patch.object(common, "RAW_DIR", d):
                self.assertEqual(common.prev_raw_day("2026-12-03"), "2026-12-02")
                # 当天自己没有更早的：只有 12-03 一个 → 就是 12-02（严格早于）
                self.assertEqual(common.prev_raw_day("2026-12-02"), "2026-12-01")

    def test_prev_raw_day_none_when_no_earlier(self):
        with tempfile.TemporaryDirectory() as d:
            write_page(os.path.join(d, "2026-12-02", "page-1.json"), [])
            with mock.patch.object(common, "RAW_DIR", d):
                self.assertIsNone(common.prev_raw_day("2026-12-02"))

    def test_raw_timeline_ids_handles_wrapped_and_double_wrapped(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "2026-12-01"))
            # 形态 1：裸响应
            write_page(os.path.join(d, "2026-12-01", "page-1.json"),
                       [tweet("A", "a"), tweet("B", "b")])
            # 形态 2：{result: "<json 字符串>"}
            with open(os.path.join(d, "2026-12-01", "page-2.json"), "w",
                      encoding="utf-8") as f:
                json.dump({"result": json.dumps(
                    {"data": {"timeline": [tweet("C", "c")]}})}, f)
            # 形态 3：双层包装
            with open(os.path.join(d, "2026-12-01", "page-3.json"), "w",
                      encoding="utf-8") as f:
                json.dump({"data": {"code": 200, "data": {
                    "timeline": [tweet("D", "d")]}}}, f)
            with mock.patch.object(common, "RAW_DIR", d):
                ids = common.raw_timeline_ids("2026-12-01")
            self.assertEqual(ids, {"A", "B", "C", "D"})


class BuildDedupeTest(unittest.TestCase):
    """Pass 1 只用前一天的原始 timeline 条目 id 去重。"""

    def _make_days(self, d):
        # 前一天：A、B 已在时间线出现
        write_page(os.path.join(d, "2026-12-01", "page-1.json"),
                   [tweet("A", "old a"), tweet("B", "old b")])
        # 当天：A 重复；C 是新的引用帖，目标 D
        write_page(os.path.join(d, "2026-12-02", "page-1.json"),
                   [tweet("A", "old a again"),
                    tweet("C", "new quote", quote={"tweet_id": "D", "text": "d text"})])

    def test_dedupe_skips_prev_timeline_ids_only(self):
        with tempfile.TemporaryDirectory() as d:
            self._make_days(d)
            with mock.patch.object(common, "RAW_DIR", d):
                out = build.build_posts("2026-12-02")
            ids = {p["tweet_id"]: p for p in out["posts"]}
            self.assertNotIn("A", ids)               # 前一天时间线已有 → 跳过
            self.assertIn("C", ids)
            self.assertTrue(ids["C"]["in_timeline"])
            # D 只作为引用目标出现 → 仍然保留
            self.assertIn("D", ids)
            self.assertFalse(ids["D"]["in_timeline"])
            self.assertEqual(out["stats"]["deduped_prev"], 1)
            self.assertEqual(out["stats"]["prev_day"], "2026-12-01")

    def test_no_dedupe_prev_keeps_duplicate(self):
        with tempfile.TemporaryDirectory() as d:
            self._make_days(d)
            with mock.patch.object(common, "RAW_DIR", d):
                out = build.build_posts("2026-12-02", dedupe_prev=False)
            ids = {p["tweet_id"] for p in out["posts"]}
            self.assertIn("A", ids)
            self.assertEqual(out["stats"]["deduped_prev"], 0)
            self.assertIsNone(out["stats"]["prev_day"])

    def test_detail_not_filtered_by_dedupe(self):
        # detail 的目标帖不受跨天去重影响（只过滤 in_timeline 原始条目）
        with tempfile.TemporaryDirectory() as d:
            self._make_days(d)
            detail = {"data": {"tweet_id": "B", "text": "full b",
                               "lang": "en",
                               "created_at": "Tue Dec 01 12:00:00 +0000 2026",
                               "author": {"name": "n", "screen_name": "h"}}}
            with open(os.path.join(d, "2026-12-02", "detail-B.json"), "w",
                      encoding="utf-8") as f:
                json.dump(detail, f)
            with mock.patch.object(common, "RAW_DIR", d):
                out = build.build_posts("2026-12-02")
            ids = {p["tweet_id"]: p for p in out["posts"]}
            self.assertIn("B", ids)                  # detail 兜底仍保留
            self.assertFalse(ids["B"]["in_timeline"])

    def test_same_day_rerun_does_not_use_itself(self):
        # 只有当天有 raw 时，前一天不存在，不会把自己当基准
        with tempfile.TemporaryDirectory() as d:
            write_page(os.path.join(d, "2026-12-02", "page-1.json"),
                       [tweet("A", "a")])
            with mock.patch.object(common, "RAW_DIR", d):
                out = build.build_posts("2026-12-02")
            self.assertEqual(out["stats"]["deduped_prev"], 0)
            self.assertIn("A", {p["tweet_id"] for p in out["posts"]})


class StateReportedRemovedTest(unittest.TestCase):
    def test_read_state_drops_legacy_fields(self):
        with tempfile.TemporaryDirectory() as d:
            sp = os.path.join(d, "state.json")
            with open(sp, "w", encoding="utf-8") as f:
                json.dump({"last_window_end": "2026-12-01T00:00:00+00:00",
                           "reported": {"A": "2026-11-24"},
                           "feedback": {"A": {"verdict": 1}}}, f)
            with mock.patch.object(common, "STATE_PATH", sp):
                state = common.read_state()
            self.assertNotIn("reported", state)
            # 页面反馈已整体移除：旧 state 里的 feedback 读入后丢弃
            self.assertNotIn("feedback", state)
            self.assertEqual(state["last_window_end"], "2026-12-01T00:00:00+00:00")
            self.assertEqual(common.EMPTY_STATE, {"last_window_end": None})


if __name__ == "__main__":
    unittest.main(verbosity=2)
