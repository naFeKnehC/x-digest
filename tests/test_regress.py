#!/usr/bin/env python3
"""维护后回归脚本（scripts/regress.py）的测试。

用合成 run 验证：隔离目录重走脚本链能生成 HTML，且缺译文时明确失败。
用法:
  python3 -m unittest tests.test_regress -v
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
import prepare_digest  # noqa: E402

DATE = "2026-12-09"
RUN = "20261209-090000"
SCRIPTS = os.path.join(ROOT, "scripts")


def mk_post(tweet_id, *, post_type="tweet", target_id=None, script="en", text=None):
    body = text or f"body-{tweet_id}"
    return {
        "tweet_id": tweet_id,
        "url": f"https://x.com/u/status/{tweet_id}",
        "author": {"name": f"作者{tweet_id}", "handle": f"u{tweet_id}", "avatar": ""},
        "created_at": "2026-12-09T00:00:00+00:00",
        "text": body,
        "text_full": body,
        "truncated": False,
        "lang": "en",
        "script": script,
        "type": post_type,
        "target_id": target_id,
        "in_timeline": True,
    }


def structured_fixture():
    return {"date": DATE, "posts": [
        mk_post("R1"),
        mk_post("A1", post_type="quote", target_id="R1"),
        mk_post("R2", script="zh-hans"),
        mk_post("R3"),
    ]}


def plan_fixture(with_translations=True):
    items = [
        {"plan_id": "p-R1", "source_roots": ["R1"], "tier": "watch",
         "category": "AI 最新资讯", "summary": "一句话", "why": "值得看"},
        {"plan_id": "p-R2", "source_roots": ["R2"], "tier": "maybe",
         "category": "AI 最新资讯", "summary": "中文帖"},
        {"plan_id": "p-R3", "source_roots": ["R3"], "category": "其他"},
    ]
    if with_translations:
        items[0]["translations"] = [
            {"tweet_id": "R1", "text": "译文一"},
            {"tweet_id": "A1", "text": "译文二"},
        ]
    return {"schema_version": "2", "date": DATE, "brief": "一\n二\n三",
            "items": items, "groups": []}


def write_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


class RegressTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.data = os.path.join(self.tmp.name, "src", "data")
        self.work = os.path.join(self.tmp.name, "src", "work")
        self.out = os.path.join(self.tmp.name, "src", "out")
        self.regress = os.path.join(self.tmp.name, "regress")
        self.run_dir = os.path.join(self.work, "runs", DATE, RUN)
        self.env = os.environ.copy()
        self.env["XDIGEST_DATA"] = self.data
        self.env["XDIGEST_WORK"] = self.work
        self.env["XDIGEST_OUT"] = self.out

    def prepare_source(self, *, with_translations=True):
        structured = structured_fixture()
        write_json(os.path.join(self.data, "structured", f"{DATE}.json"),
                   structured)
        full = prepare_digest.build_packages(structured)
        write_json(os.path.join(self.run_dir, "prepare.json"),
                   prepare_digest.to_root_input(full))
        decisions = {"R1": "continue", "R2": "continue", "R3": "continue"}
        write_json(os.path.join(self.run_dir, "root-decisions.json"), {
            "schema_version": "2", "date": DATE, "decisions": decisions})
        write_json(os.path.join(self.run_dir, "expanded.json"),
                   prepare_digest.build_expanded(full, decisions))
        write_json(os.path.join(self.run_dir, "content-plan.json"),
                   plan_fixture(with_translations))
        os.makedirs(os.path.join(self.work, "runs", DATE), exist_ok=True)
        with open(os.path.join(self.work, "runs", DATE, "current"), "w") as f:
            f.write(RUN + "\n")

    def run_regress(self):
        return subprocess.run(
            [sys.executable, os.path.join(SCRIPTS, "regress.py"),
             "--date", DATE, "--dir", self.regress],
            capture_output=True, text=True, env=self.env, cwd=ROOT)

    def test_regress_generates_html(self):
        self.prepare_source()
        proc = self.run_regress()
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        html = os.path.join(self.regress, "out", DATE, f"{DATE}.html")
        self.assertTrue(os.path.exists(html))
        with open(html, encoding="utf-8") as f:
            self.assertIn("<html", f.read(2048).lower())
        # 正式目录不受影响
        self.assertFalse(os.path.exists(os.path.join(self.data, "digest",
                                                     f"{DATE}.json")))

    def test_regress_fails_without_translations(self):
        self.prepare_source(with_translations=False)
        proc = self.run_regress()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("缺少 2 条译文", proc.stdout)


if __name__ == "__main__":
    unittest.main()
