#!/usr/bin/env python3
"""服务层回归：只托管页面，不再保留页面反馈接口；缓存头允许 bfcache。"""
from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                "scripts"))
import serve  # noqa: E402


class ServeSurfaceTest(unittest.TestCase):
    def test_page_cache_control_allows_bfcache(self):
        self.assertNotIn("no-store", serve.PAGE_CACHE_CONTROL)
        self.assertIn("no-cache", serve.PAGE_CACHE_CONTROL)

    def test_feedback_api_removed(self):
        for name in ("feedback_of", "apply_label", "write_label",
                     "parse_feedback_code", "do_import", "do_show"):
            self.assertFalse(hasattr(serve, name), f"{name} 应已随页面反馈一起移除")
        self.assertFalse(hasattr(serve.Handler, "do_POST"))

    def test_idle_clock_resets_on_touch(self):
        serve.touch()
        before = serve.idle_seconds()
        self.assertGreaterEqual(before, 0)
        self.assertLess(before, 5)

    def test_side_port_uses_its_own_pid_file(self):
        self.assertEqual(serve.pid_path(serve.DEFAULT_PORT), serve.PID_PATH)
        other = serve.pid_path(serve.DEFAULT_PORT + 1)
        self.assertNotEqual(other, serve.PID_PATH)
        self.assertIn(str(serve.DEFAULT_PORT + 1), other)


if __name__ == "__main__":
    unittest.main(verbosity=2)
