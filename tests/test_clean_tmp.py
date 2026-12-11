#!/usr/bin/env python3
"""tmp 清理脚本：默认 dry-run、日期保留、白名单、备份开关、symlink 边界。"""
from __future__ import annotations

import io
import os
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                "scripts"))
import clean_tmp  # noqa: E402

CST = timezone(timedelta(hours=8))
TODAY = date(2026, 12, 8)
OLD_TS = datetime(2026, 11, 20, 12, 0, tzinfo=CST).timestamp()


class CleanTmpTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = self._tmp.name
        self.tmp = os.path.join(self.root, "tmp")
        os.makedirs(self.tmp)
        self._outside = tempfile.TemporaryDirectory()

    def tearDown(self):
        self._tmp.cleanup()
        self._outside.cleanup()

    def touch(self, rel: str, content: str = "x", mtime: float | None = None) -> str:
        path = os.path.join(self.tmp, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
        if mtime is not None:
            os.utime(path, (mtime, mtime))
        return path

    def run_clean(self, **kwargs):
        out = io.StringIO()
        kwargs.setdefault("today", TODAY)
        kwargs.setdefault("runs_root", os.path.join(self.tmp, "runs"))
        code = clean_tmp.run_cleanup(self.tmp, out=out, **kwargs)
        return code, out.getvalue()

    def test_dry_run_does_not_delete(self):
        old_run = self.touch("runs/2026-12-01/current/keep.json")
        old_file = self.touch("scratch.json", mtime=OLD_TS)
        code, text = self.run_clean(apply=False)
        self.assertEqual(code, 0)
        self.assertIn("dry-run", text)
        self.assertIn("runs/2026-12-01", text)
        self.assertIn("scratch.json", text)
        self.assertTrue(os.path.exists(old_run))
        self.assertTrue(os.path.exists(old_file))

    def test_apply_deletes_old_runs_only(self):
        old_run = self.touch("runs/2026-12-01/current/keep.json")
        edge_run = self.touch("runs/2026-12-02/20261202-080000/prepare.json")
        new_run = self.touch("runs/2026-12-08/20261208-080000/prepare.json")
        code, text = self.run_clean(apply=True)
        self.assertEqual(code, 0)
        self.assertIn("已删除", text)
        self.assertFalse(os.path.exists(os.path.dirname(os.path.dirname(old_run))))
        self.assertTrue(os.path.exists(edge_run))
        self.assertTrue(os.path.exists(new_run))

    def test_keep_days_zero_removes_all_run_dates(self):
        run = self.touch("runs/2026-12-08/20261208-080000/prepare.json")
        code, _ = self.run_clean(apply=True, keep_days=0)
        self.assertEqual(code, 0)
        self.assertFalse(os.path.exists(run))
        self.assertTrue(os.path.isdir(os.path.join(self.tmp, "runs")))

    def test_keeps_readme_venv_research(self):
        readme = self.touch("README.md", mtime=OLD_TS)
        venv = self.touch(".venv/bin/python", mtime=OLD_TS)
        research = self.touch("research/wechat.md", mtime=OLD_TS)
        code, _ = self.run_clean(apply=True)
        self.assertEqual(code, 0)
        self.assertTrue(os.path.exists(readme))
        self.assertTrue(os.path.exists(venv))
        self.assertTrue(os.path.exists(research))

    def test_top_level_files_follow_mtime(self):
        old = self.touch("old.png", mtime=OLD_TS)
        recent = self.touch("recent.png")
        code, _ = self.run_clean(apply=True)
        self.assertEqual(code, 0)
        self.assertFalse(os.path.exists(old))
        self.assertTrue(os.path.exists(recent))

    def test_pycache_is_removed_regardless_of_mtime(self):
        cached = self.touch("__pycache__/x.cpython-315.pyc")
        code, text = self.run_clean(apply=True)
        self.assertEqual(code, 0)
        self.assertIn("[缓存] 1 项", text)
        self.assertFalse(os.path.exists(cached))

    def test_backups_kept_by_default_and_removed_with_flag(self):
        back = self.touch("backup-2026-12-04/old.json", mtime=OLD_TS)
        audit = self.touch("audit-2026-12-02/report.md", mtime=OLD_TS)
        rerun = self.touch("rerun-2026-12-02/plan.json", mtime=OLD_TS)

        code, text = self.run_clean(apply=True)
        self.assertEqual(code, 0)
        self.assertIn("[备份·保留] 3 项", text)
        self.assertIn("--include-backups", text)
        self.assertTrue(os.path.exists(back))
        self.assertTrue(os.path.exists(audit))
        self.assertTrue(os.path.exists(rerun))

        code, text = self.run_clean(apply=True, include_backups=True)
        self.assertEqual(code, 0)
        self.assertIn("[备份] 3 项，3 B，将删除", text)
        self.assertNotIn("[备份·保留]", text)
        self.assertFalse(os.path.exists(back))
        self.assertFalse(os.path.exists(audit))
        self.assertFalse(os.path.exists(rerun))

    def test_symlink_only_removes_link_not_target(self):
        outside_file = os.path.join(self._outside.name, "keep.txt")
        with open(outside_file, "w", encoding="utf-8") as f:
            f.write("别删我")
        link = os.path.join(self.tmp, "old-link")
        os.symlink(outside_file, link)
        os.utime(link, (OLD_TS, OLD_TS), follow_symlinks=False)

        code, _ = self.run_clean(apply=True)
        self.assertEqual(code, 0)
        self.assertFalse(os.path.lexists(link))
        self.assertTrue(os.path.exists(outside_file))

    def test_symlink_run_date_only_removes_link(self):
        outside_dir = os.path.join(self._outside.name, "runs-target")
        os.makedirs(outside_dir)
        outside_file = os.path.join(outside_dir, "prepare.json")
        with open(outside_file, "w", encoding="utf-8") as f:
            f.write("{}")
        link = os.path.join(self.tmp, "runs", "2026-12-01")
        os.makedirs(os.path.join(self.tmp, "runs"))
        os.symlink(outside_dir, link)

        code, _ = self.run_clean(apply=True)
        self.assertEqual(code, 0)
        self.assertFalse(os.path.lexists(link))
        self.assertTrue(os.path.exists(outside_file))

    def test_symlink_inside_run_is_not_followed(self):
        outside_dir = os.path.join(self._outside.name, "nested-target")
        os.makedirs(outside_dir)
        outside_file = os.path.join(outside_dir, "big.bin")
        with open(outside_file, "wb") as f:
            f.write(b"x" * 65536)
        run_dir = os.path.join(self.tmp, "runs", "2026-12-01")
        os.makedirs(run_dir)
        os.symlink(outside_dir, os.path.join(run_dir, "linked"))
        code, text = self.run_clean(apply=True)
        self.assertEqual(code, 0)
        self.assertNotIn("64.0 KB", text)
        self.assertFalse(os.path.exists(run_dir))
        self.assertTrue(os.path.exists(outside_file))

    def test_tmp_symlink_is_rejected(self):
        real = os.path.join(self._outside.name, "real-tmp")
        os.makedirs(real)
        link_tmp = os.path.join(self.root, "tmp-link")
        os.symlink(real, link_tmp)
        out = io.StringIO()
        code = clean_tmp.run_cleanup(link_tmp, out=out, today=TODAY)
        self.assertEqual(code, 2)
        self.assertTrue(os.path.isdir(real))

    def test_apply_to_real_tmp_requires_explicit_flag(self):
        """测试/库调用不得默认删除真实仓库 tmp；CLI 能力保留为显式参数。"""
        sentinel = os.path.join(clean_tmp.DEFAULT_TMP, "sentinel-should-not-delete")
        created = False
        if os.path.isdir(clean_tmp.DEFAULT_TMP):
            try:
                with open(sentinel, "w", encoding="utf-8") as f:
                    f.write("x")
                old = datetime(2000, 1, 1, tzinfo=CST).timestamp()
                os.utime(sentinel, (old, old))
                created = True
            except OSError:
                created = False
        try:
            out = io.StringIO()
            code = clean_tmp.run_cleanup(
                clean_tmp.DEFAULT_TMP, keep_days=0, apply=True, out=out, today=TODAY)
            self.assertEqual(code, 2)
            if created:
                self.assertTrue(os.path.exists(sentinel),
                                "未显式允许时不得删除真实 tmp 内容")
        finally:
            if created and os.path.exists(sentinel):
                os.unlink(sentinel)

if __name__ == "__main__":
    unittest.main()
