#!/usr/bin/env python3
"""项目归因与 Markdown 导出。"""
import sys
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import agy_switch as agy  # noqa: E402


class ProjectExtractionTest(unittest.TestCase):
    def test_picks_most_common_path(self):
        rows = [(b'\x0a$file:///home/me/proj-a',), (b'\x0a$file:///home/me/proj-b',),
                (b'\x0a$file:///home/me/proj-a',)]
        self.assertEqual(agy._agy_project_of(rows), "/home/me/proj-a")

    def test_percent_decoded(self):
        self.assertEqual(agy._agy_project_of([(b"file:///home/me/a%20b",)]), "/home/me/a b")

    def test_no_blob(self):
        self.assertEqual(agy._agy_project_of([]), "")
        self.assertEqual(agy._agy_project_of([(None,)]), "")


class ProjectAggregationTest(unittest.TestCase):
    def setUp(self):
        self._orig = (agy._agy_conv_dirs, agy._load_agy_conv_usage, agy.USAGE_CACHE_FILE)
        self.tmp = Path(__import__("tempfile").mkdtemp(prefix="agy-proj-"))
        agy.USAGE_CACHE_FILE = self.tmp / "usage-cache.json"
        agy._USAGE_DISK.update(loaded=False, dirty=False)
        (self.tmp / "conv.db").write_bytes(b"")
        agy._agy_conv_dirs = lambda: [str(self.tmp)]
        today = datetime.now().strftime("%Y-%m-%d")
        mu = {"in": 1_000_000, "cached": 0, "out": 0, "thoughts": 0, "runs": 1}
        agy._load_agy_conv_usage = lambda path: {
            "project": "/home/me/proj-a",
            "days": {today: {"in": 1_000_000, "cached": 0, "out": 0, "thoughts": 0,
                             "models": {"gemini-4-neon": mu}, "hours": [0] * 24}}}
        agy._AGY_USAGE_FILE_CACHE = {}
        agy._AGY_USAGE_AGG.clear()

    def tearDown(self):
        agy._agy_conv_dirs, agy._load_agy_conv_usage, agy.USAGE_CACHE_FILE = self._orig
        agy._USAGE_DISK.update(loaded=False, dirty=False)
        agy._AGY_USAGE_FILE_CACHE = {}
        agy._AGY_USAGE_AGG.clear()

    def test_project_rows(self):
        p = agy.agy_token_usage(7, force=True)
        self.assertEqual(p["projects"][0]["name"], "proj-a")
        self.assertEqual(p["projects"][0]["tokens"], 1_000_000)
        self.assertGreater(p["projects"][0]["cost"], 0)


class MarkdownExportTest(unittest.TestCase):
    def test_markdown_has_sections(self):
        data = {"days": 7, "total_tokens": 1_500_000, "cache_hit_rate": 90.0,
                "totals": {"cost": 1.23, "saved": 4.56, "runs": 3},
                "models": [{"model": "gemini-4-neon", "runs": 3, "in": 1000, "cached": 9000,
                            "out": 10, "thoughts": 5, "cost": 0.5}],
                "projects": [{"name": "proj-a", "runs": 2, "tokens": 5000, "cost": 0.4}],
                "days_data": {(datetime.now().strftime("%Y-%m-%d")): {"in": 1, "cached": 2,
                                                                      "out": 3, "cost": 0.1}},
                "day_labels": [datetime.now().strftime("%Y-%m-%d")]}
        md = agy._usage_markdown(data)
        for needle in ("# agy token 账本", "## 模型", "## 项目", "## 按天", "proj-a", "90.0%"):
            self.assertIn(needle, md)


if __name__ == "__main__":
    unittest.main()
