#!/usr/bin/env python3
"""单行状态 + 用量磁盘缓存。"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import agy_switch as agy  # noqa: E402


class StatuslineTextTest(unittest.TestCase):
    def test_full_line(self):
        data = {"active": True, "email": "james@example.com", "id": "a1",
                "bucket": {"label": "5h", "remaining": 93},
                "today_tokens": 1_500_000, "today_cost": 3.2,
                "auto_switch": True, "watch": {}}
        line = agy.statusline_text(data=data)
        self.assertIn("james", line)
        self.assertIn("5h 93%", line)
        self.assertIn("今日 1.5M tok", line)
        self.assertIn("$3.20", line)
        self.assertIn("切号开", line)

    def test_no_active_account(self):
        self.assertIn("未选择账号", agy.statusline_text(data={"active": False}))

    def test_json_serializable(self):
        data = {"active": True, "email": "a@b.c", "id": "a1", "bucket": {"label": "周", "remaining": 5},
                "today_tokens": 10, "today_cost": 0.0, "auto_switch": False, "watch": {}}
        self.assertEqual(json.loads(json.dumps(data))["bucket"]["remaining"], 5)


class UsageDiskCacheTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="agy-usage-cache-"))
        self._file = agy.USAGE_CACHE_FILE
        agy.USAGE_CACHE_FILE = self.tmp / "usage-cache.json"
        self._cache = dict(agy._AGY_USAGE_FILE_CACHE)
        self._disk = dict(agy._USAGE_DISK)
        agy._AGY_USAGE_FILE_CACHE.clear()
        agy._USAGE_DISK.update(loaded=False, dirty=False)

    def tearDown(self):
        agy.USAGE_CACHE_FILE = self._file
        agy._AGY_USAGE_FILE_CACHE.clear()
        agy._AGY_USAGE_FILE_CACHE.update(self._cache)
        agy._USAGE_DISK.update(self._disk)

    def test_roundtrip_strips_events_and_prunes_missing(self):
        keep = self.tmp / "a.db"
        keep.write_bytes(b"x")
        gone = self.tmp / "gone.db"
        agy._AGY_USAGE_FILE_CACHE[str(keep)] = [1.0, 5, {
            "days": {"2026-11-26": {"in": 1, "out": 2, "cached": 0, "thoughts": 0,
                                   "models": {}, "hours": [0] * 24}},
            "events": [(1, "m", 1, 2, 0, 0, None, None)]}]
        agy._AGY_USAGE_FILE_CACHE[str(gone)] = [1.0, 5, {"days": {}, "events": []}]
        agy._USAGE_DISK["dirty"] = True
        agy._usage_disk_save()
        raw = json.loads(agy.USAGE_CACHE_FILE.read_text("utf-8"))
        self.assertIn(str(keep), raw["files"])
        self.assertNotIn(str(gone), raw["files"])
        self.assertNotIn("events", raw["files"][str(keep)][2])

        agy._AGY_USAGE_FILE_CACHE.clear()
        agy._USAGE_DISK.update(loaded=False, dirty=False)
        agy._usage_disk_ensure_loaded()
        restored = agy._AGY_USAGE_FILE_CACHE[str(keep)][2]
        self.assertIn("2026-11-26", restored["days"])
        self.assertNotIn("events", restored)


class StatuslineDataTest(unittest.TestCase):
    def setUp(self):
        self.saved = {n: getattr(agy, n) for n in
                      ("get_store", "cached_quotas", "agy_token_usage", "load_settings", "account_email")}
        agy.get_store = lambda: {"accounts": {"a1": {"id": "a1"}}, "active": "a1"}
        agy.cached_quotas = lambda store: {"a1": {"groups": [{"buckets": [
            {"id": "gemini-5h", "label": "Gemini 5 小时", "remaining": 0.8},
            {"id": "gemini-weekly", "label": "Gemini 每周", "remaining": 0.3}]}]}}
        agy.agy_token_usage = lambda days: {"days_data": {
            agy.datetime.now().strftime("%Y-%m-%d"): {"in": 100, "out": 20, "thoughts": 5, "cost": 0.5}}}
        agy.load_settings = lambda store: {"auto_switch": True}
        agy.account_email = lambda acct: "a1@example.com"

    def tearDown(self):
        for name, value in self.saved.items():
            setattr(agy, name, value)

    def test_picks_tightest_bucket(self):
        data = agy.statusline_data()
        self.assertEqual(data["bucket"]["label"], "周")
        self.assertEqual(data["bucket"]["remaining"], 30)
        self.assertEqual(data["today_tokens"], 125)
        self.assertTrue(data["auto_switch"])


if __name__ == "__main__":
    unittest.main()
