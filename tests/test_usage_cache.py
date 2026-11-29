#!/usr/bin/env python3
"""token 用量汇总：缓存节省金额 + 多窗口缓存（7 天与 91 天各自命中）。"""
import sys
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import agy_switch as agy  # noqa: E402


class UsageCacheTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="agy-switch-usage-"))
        (self.tmp / "conv.db").write_bytes(b"")
        self._orig = {"dirs": agy._agy_conv_dirs, "load": agy._load_agy_conv_usage,
                      "usage": agy.agy_token_usage, "cache": agy.USAGE_CACHE_FILE}
        self.calls = []

        def fake_load(path):
            self.calls.append(path)
            today = datetime.now().strftime("%Y-%m-%d")
            mu = {"in": 1_000_000, "cached": 10_000_000, "out": 0, "thoughts": 0, "runs": 1}
            return {"days": {today: {"in": 1_000_000, "cached": 10_000_000, "out": 0,
                                     "thoughts": 0, "models": {"gemini-4-neon": mu},
                                     "hours": [0] * 24}}}

        agy._agy_conv_dirs = lambda: [str(self.tmp)]
        agy._load_agy_conv_usage = fake_load
        agy.USAGE_CACHE_FILE = self.tmp / "usage-cache.json"
        agy._USAGE_DISK.update({"loaded": False, "dirty": False})
        agy._AGY_USAGE_FILE_CACHE = {}
        agy._AGY_USAGE_AGG.clear()

    def tearDown(self):
        agy._agy_conv_dirs = self._orig["dirs"]
        agy._load_agy_conv_usage = self._orig["load"]
        agy.agy_token_usage = self._orig["usage"]
        agy.USAGE_CACHE_FILE = self._orig["cache"]
        agy._USAGE_DISK.update({"loaded": False, "dirty": False})
        agy._AGY_USAGE_FILE_CACHE = {}
        agy._AGY_USAGE_AGG.clear()

    def test_saved_uses_cache_price_delta(self):
        p = agy.agy_token_usage(7, force=True)
        t = p["totals"]
        # gemini: pin=1.5, pcache=0.15 → cost = 1.5 + 10*0.15 = 3.0；saved = 10*(1.5-0.15) = 13.5
        self.assertAlmostEqual(t["cost"], 3.0, places=4)
        self.assertAlmostEqual(t["saved"], 13.5, places=4)
        self.assertAlmostEqual(p["models"][0]["saved"], 13.5, places=4)
        self.assertEqual(t["runs"], 1)

    def test_all_mode_spans_earliest_day(self):
        from datetime import timedelta
        d0 = (datetime.now() - timedelta(days=3)).strftime("%Y-%m-%d")
        d1 = datetime.now().strftime("%Y-%m-%d")
        mu = {"in": 1_000_000, "cached": 0, "out": 0, "thoughts": 0, "runs": 1}
        agy._load_agy_conv_usage = lambda path: {"days": {
            d0: {"in": 1_000_000, "cached": 0, "out": 0, "thoughts": 0,
                 "models": {"gemini-4-neon": mu}, "hours": [0] * 24},
            d1: {"in": 2_000_000, "cached": 0, "out": 0, "thoughts": 0,
                 "models": {"gemini-4-neon": mu}, "hours": [0] * 24}}}
        p = agy.agy_token_usage(0, force=True)
        self.assertTrue(p["all"])
        self.assertEqual(p["days"], 4)                 # 含首尾共 4 天
        self.assertEqual(len(p["day_labels"]), 4)
        self.assertEqual(p["totals"]["in"], 3_000_000)
        self.assertEqual(p["day_labels"][0], d0)

    def test_all_mode_cached_under_zero_key(self):
        p = agy.agy_token_usage(0, force=True)
        self.assertIs(agy._AGY_USAGE_AGG[0]["data"], p)
        self.assertIs(agy.agy_token_usage(0), p)
        self.assertEqual(len(self.calls), 1)

    def test_all_mode_does_not_pollute_numeric_window(self):
        from datetime import timedelta
        d0 = (datetime.now() - timedelta(days=3)).strftime("%Y-%m-%d")
        d1 = datetime.now().strftime("%Y-%m-%d")
        mu = {"in": 1, "cached": 0, "out": 0, "thoughts": 0, "runs": 1}
        agy._load_agy_conv_usage = lambda path: {"days": {
            d0: {"in": 1, "cached": 0, "out": 0, "thoughts": 0,
                 "models": {"gemini-4-neon": mu}, "hours": [0] * 24},
            d1: {"in": 1, "cached": 0, "out": 0, "thoughts": 0,
                 "models": {"gemini-4-neon": mu}, "hours": [0] * 24}}}
        agy.agy_token_usage(0, force=True)
        p4 = agy.agy_token_usage(4)
        self.assertFalse(p4["all"])
        self.assertEqual(p4["days"], 4)

    def test_event_reparse_updates_memory_cache(self):
        path = str(self.tmp / "conv.db")
        now = time.time()
        payload = {"days": {}, "events": [(now, "gemini-4-neon", 100, 50, 10, 5, 2.0, 0.5)]}
        calls = []
        agy.agy_token_usage = lambda days: {"totals": {"runs": 1}, "days_data": {}}
        agy._load_agy_conv_usage = lambda p: calls.append(p) or payload
        agy._AGY_USAGE_FILE_CACHE = {path: (now, 1, {"days": {}})}

        first = agy.agy_token_events(7, limit=10)
        second = agy.agy_token_events(7, limit=10)

        self.assertEqual(first["rows"], second["rows"])
        self.assertEqual(calls, [path])
        self.assertIn("events", agy._AGY_USAGE_FILE_CACHE[path][2])

    def test_model_performance_percentiles(self):
        rows = [
            {"model": "m1", "speed": 10, "dur": 4},
            {"model": "m1", "speed": 20, "dur": 2},
            {"model": "m1", "speed": 30, "dur": 1},
            {"model": "m1", "speed": None, "dur": None},
        ]
        perf = agy._model_performance(rows)[0]
        self.assertEqual(perf["samples"], 4)
        self.assertEqual(perf["speed_samples"], 3)
        self.assertEqual(perf["p50_tps"], 20.0)
        self.assertEqual(perf["p95_tps"], 30.0)
        self.assertEqual(perf["p50_seconds"], 2.0)

    def test_prewarm_covers_common_ranges(self):
        seen = []
        usage = agy.agy_token_usage
        events = agy.agy_token_events
        agy.agy_token_usage = lambda days, force=False: seen.append(("usage", days))
        agy.agy_token_events = lambda days, limit=200: seen.append(("events", days))
        try:
            agy._prewarm_usage_cache()
        finally:
            agy.agy_token_usage = usage
            agy.agy_token_events = events
        self.assertEqual([days for kind, days in seen if kind == "usage"],
                         [1, 7, 30])
        self.assertEqual([days for kind, days in seen if kind == "events"],
                         [1, 7, 30])

    def test_two_windows_cached_independently(self):
        p7 = agy.agy_token_usage(7, force=True)
        self.assertIs(agy.agy_token_usage(7), p7)            # 同窗口：命中缓存，不重算
        p91 = agy.agy_token_usage(91)                        # 另一个窗口：单独聚合
        self.assertIsNot(p91, p7)
        self.assertEqual(set(agy._AGY_USAGE_AGG), {7, 91})
        self.assertIs(agy.agy_token_usage(7), p7)            # 切回 7 天仍命中，不被 91 天挤掉


if __name__ == "__main__":
    unittest.main()
