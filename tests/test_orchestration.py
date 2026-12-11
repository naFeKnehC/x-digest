#!/usr/bin/env python3
"""编排层脚本的回归测试：plan_skeleton / translations / pipeline / triage，
以及「落选项免译文、--no-translations 放宽入选译文」的规则。

全部用合成数据与临时目录（XDIGEST_DATA / XDIGEST_WORK / XDIGEST_OUT），
不碰真实 data 与 run 目录。
用法:
  python3 -m unittest tests.test_orchestration -v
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
import prepare_digest  # noqa: E402

DATE = "2026-12-08"
RUN = "20261208-090000"
SCRIPTS = os.path.join(ROOT, "scripts")


def mk_post(tweet_id, *, post_type="tweet", target_id=None, script="en", text=None):
    body = text or f"body-{tweet_id}"
    return {
        "tweet_id": tweet_id,
        "url": f"https://x.com/u/status/{tweet_id}",
        "author": {"name": f"作者{tweet_id}", "handle": f"u{tweet_id}", "avatar": ""},
        "created_at": "2026-12-08T00:00:00+00:00",
        "text": body,
        "text_full": body,
        "truncated": False,
        "lang": "en",
        "script": script,
        "type": post_type,
        "target_id": target_id,
        "in_timeline": True,
    }


def posts_fixture():
    # R1 根 ← A1 引用；R2 简体中文根；R3 英文根（计划里落选）
    return [
        mk_post("R1"),
        mk_post("A1", post_type="quote", target_id="R1"),
        mk_post("R2", script="zh-hans"),
        mk_post("R3"),
    ]


def expanded_fixture():
    posts = {p["tweet_id"]: p for p in posts_fixture()}
    return {
        "schema_version": "2",
        "date": DATE,
        "packages": [
            {"root_post_id": "R1", "root": posts["R1"], "related_posts": [posts["A1"]]},
            {"root_post_id": "R2", "root": posts["R2"], "related_posts": []},
            {"root_post_id": "R3", "root": posts["R3"], "related_posts": []},
        ],
    }


def plan_fixture(translations=None):
    items = [
        {"plan_id": "p-R1", "source_roots": ["R1"], "tier": "watch",
         "category": "AI 最新资讯", "summary": "一句话", "why": "值得看"},
        {"plan_id": "p-R2", "source_roots": ["R2"], "tier": "maybe",
         "category": "AI 最新资讯", "summary": "中文帖"},
        {"plan_id": "p-R3", "source_roots": ["R3"], "category": "其他",
         "reason": "片段"},
    ]
    if translations:
        items[0]["translations"] = translations
    return {"schema_version": "2", "date": DATE, "brief": "一\n二\n三",
            "items": items, "groups": []}


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.data = os.path.join(self.tmp.name, "data")
        self.work = os.path.join(self.tmp.name, "work")
        self.out = os.path.join(self.tmp.name, "out")
        self.run_dir = os.path.join(self.work, "runs", DATE, RUN)
        os.makedirs(os.path.join(self.data, "structured"))
        os.makedirs(self.run_dir, exist_ok=True)
        self.write_json(os.path.join(self.data, "structured", f"{DATE}.json"),
                        {"date": DATE, "posts": posts_fixture()})
        self.write_json(os.path.join(self.run_dir, "expanded.json"),
                        expanded_fixture())
        self.write_json(os.path.join(self.run_dir, "content-plan.json"),
                        plan_fixture())
        with open(os.path.join(self.work, "runs", DATE, "current"), "w") as f:
            f.write(RUN + "\n")
        self.env = os.environ.copy()
        self.env["XDIGEST_DATA"] = self.data
        self.env["XDIGEST_WORK"] = self.work
        self.env["XDIGEST_OUT"] = self.out

    @staticmethod
    def write_json(path, obj):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=1)

    def read_json(self, *parts):
        with open(os.path.join(*parts), encoding="utf-8") as f:
            return json.load(f)

    def run_script(self, name, *args, check=True):
        proc = subprocess.run(
            [sys.executable, os.path.join(SCRIPTS, name), *args],
            capture_output=True, text=True, env=self.env, cwd=ROOT)
        if check and proc.returncode != 0:
            self.fail(f"{name} 退出码 {proc.returncode}\n"
                      f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}")
        return proc

    # ------------------------------------------------------------ 骨架

    def test_plan_skeleton_one_item_per_package(self):
        self.run_script("plan_skeleton.py", "--date", DATE)
        draft = self.read_json(self.run_dir, "content-plan.draft.json")
        self.assertEqual(draft["schema_version"], "2")
        self.assertEqual([i["plan_id"] for i in draft["items"]],
                         ["p-R1", "p-R2", "p-R3"])
        self.assertTrue(all(len(i["source_roots"]) == 1 for i in draft["items"]))
        self.assertEqual(draft["groups"], [])

    def test_plan_skeleton_input_keeps_bodies(self):
        self.run_script("plan_skeleton.py", "--date", DATE)
        with open(os.path.join(self.run_dir, "plan-input.md"), encoding="utf-8") as f:
            text = f.read()
        self.assertIn("body-R1", text)
        self.assertIn("body-A1", text)
        self.assertIn("### 关联帖", text)
        self.assertIn("## p-R3", text)

    # ------------------------------------------------------------ 译文

    def test_extract_only_selected_foreign(self):
        self.run_script("translations.py", "extract", "--date", DATE)
        data = self.read_json(self.run_dir, "translate-targets.json")
        ids = [t["tweet_id"] for t in data["targets"]]
        # R1（入选英文根）+ A1（关联帖）；不含中文 R2、落选 R3
        self.assertEqual(ids, ["R1", "A1"])
        self.assertTrue(all(t["plan_id"] == "p-R1" for t in data["targets"]))

    def test_extract_skips_existing_translation(self):
        self.write_json(os.path.join(self.run_dir, "content-plan.json"),
                        plan_fixture([{"tweet_id": "A1", "text": "已有译文"}]))
        self.run_script("translations.py", "extract", "--date", DATE)
        data = self.read_json(self.run_dir, "translate-targets.json")
        self.assertEqual([t["tweet_id"] for t in data["targets"]], ["R1"])

    def test_merge_writes_and_rejects_dropped(self):
        tr_path = os.path.join(self.tmp.name, "translations.json")
        self.write_json(tr_path, {
            "schema_version": "1", "date": DATE,
            "translations": [
                {"tweet_id": "R1", "text": "译文一"},
                {"tweet_id": "A1", "text": "译文二"},
                {"tweet_id": "R3", "text": "落选项不该翻"},
            ],
        })
        proc = self.run_script("translations.py", "merge", "--date", DATE,
                               "--translations", tr_path, check=False)
        self.assertEqual(proc.returncode, 1)
        self.assertIn("R3", proc.stderr)

        self.write_json(tr_path, {
            "schema_version": "1", "date": DATE,
            "translations": [
                {"tweet_id": "R1", "text": "译文一"},
                {"tweet_id": "A1", "text": "译文二"},
            ],
        })
        self.run_script("translations.py", "merge", "--date", DATE,
                        "--translations", tr_path)
        plan = self.read_json(self.run_dir, "content-plan.json")
        by_id = {i["plan_id"]: i for i in plan["items"]}
        self.assertEqual([t["tweet_id"] for t in by_id["p-R1"]["translations"]],
                         ["R1", "A1"])

    def test_merge_rejects_source_copy(self):
        tr_path = os.path.join(self.tmp.name, "translations.json")
        self.write_json(tr_path, {
            "schema_version": "1", "date": DATE,
            "translations": [{"tweet_id": "R1", "text": "body-R1"}],
        })
        proc = self.run_script("translations.py", "merge", "--date", DATE,
                               "--translations", tr_path, check=False)
        self.assertEqual(proc.returncode, 1)
        self.assertIn("原文", proc.stderr)

    # ------------------------------------------------------------ 进度板

    def test_pipeline_mark_and_status(self):
        self.run_script("pipeline.py", "init", "--date", DATE)
        self.run_script("pipeline.py", "mark", "--date", DATE,
                        "--stage", "prepare", "--status", "done")
        self.run_script("pipeline.py", "mark", "--date", DATE,
                        "--stage", "triage", "--status", "done",
                        "--stats", '{"need":0}')
        proc = self.run_script("pipeline.py", "status", "--date", DATE)
        self.assertIn("triage", proc.stdout)
        self.assertIn("下一步：expand", proc.stdout)

        proc = self.run_script("pipeline.py", "status", "--date", DATE, "--json")
        data = json.loads(proc.stdout)
        self.assertEqual(data["stages"]["triage"]["status"], "done")
        self.assertEqual(data["stages"]["triage"]["stats"], {"need": 0})

    def test_pipeline_rejects_unknown_stage(self):
        self.run_script("pipeline.py", "init", "--date", DATE)
        proc = self.run_script("pipeline.py", "mark", "--date", DATE,
                               "--stage", "nope", "--status", "done", check=False)
        self.assertEqual(proc.returncode, 2)

    # ------------------------------------------------------------ 补全文留痕

    def test_triage_record_and_ids(self):
        ids_path = os.path.join(self.tmp.name, "ids.txt")
        self.run_script("triage.py", "record", "--date", DATE,
                        "--need", "R1,R3", "--note", "第一轮")
        self.run_script("triage.py", "ids", "--date", DATE, "--out", ids_path)
        with open(ids_path, encoding="utf-8") as f:
            self.assertEqual(f.read().split(), ["R1", "R3"])

        self.run_script("triage.py", "record", "--date", DATE, "--need", "")
        self.run_script("triage.py", "ids", "--date", DATE, "--out", ids_path)
        with open(ids_path, encoding="utf-8") as f:
            self.assertEqual(f.read(), "")
        data = self.read_json(self.run_dir, "triage.json")
        self.assertEqual(len(data["rounds"]), 2)

    def test_triage_rejects_unknown_id(self):
        proc = self.run_script("triage.py", "record", "--date", DATE,
                               "--need", "NOPE", check=False)
        self.assertEqual(proc.returncode, 1)


class TranslationRuleTest(unittest.TestCase):
    """validate_plan：落选项免译文；--no-translations 放宽入选项。"""

    def setUp(self):
        structured = {"date": DATE, "posts": posts_fixture()}
        full = prepare_digest.build_packages(structured)
        self.pkg_by_root = {p["root_post_id"]: p for p in full["packages"]}
        self.structured = structured

    def _errs(self, plan, **kwargs):
        return assemble_digest.validate_plan(
            self.structured, {"R1", "R2", "R3"}, set(),
            self.pkg_by_root, plan, **kwargs)

    def test_dropped_foreign_item_needs_no_translation(self):
        errs = self._errs(plan_fixture())
        # R1 入选英文缺译文仍报错；R3 落选英文不报
        self.assertTrue(any("R1" in e and "译文" in e for e in errs))
        self.assertFalse(any("p-R3" in e and "译文" in e for e in errs))

    def test_selected_foreign_item_without_translation_rejected(self):
        plan = plan_fixture()
        plan["items"][2]["tier"] = "watch"
        plan["items"][2]["summary"] = "摘要"
        plan["items"][2]["why"] = "值得看"
        errs = self._errs(plan)
        self.assertTrue(any("p-R3" in e and "译文" in e for e in errs))

    def test_allow_missing_translations(self):
        errs = self._errs(plan_fixture(), allow_missing_translations=True)
        self.assertFalse(any("译文" in e for e in errs))


if __name__ == "__main__":
    unittest.main()
