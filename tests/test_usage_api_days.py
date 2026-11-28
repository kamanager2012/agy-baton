#!/usr/bin/env python3
"""`/api/usage?days=` 的天数解析：all → 0（全部历史）、数字上限 3650、非法值回落 7。"""
import http.client
import http.server
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import agy_switch as agy  # noqa: E402

PATH_NAMES = ("CONFIG_DIR", "STORE_PATH", "LOCK_PATH", "LIVE_TOKEN", "BACKUP_DIR",
              "PROFILE_DIR", "LOGIN_FLOWS_PATH", "QUOTA_HISTORY_PATH")
TOKEN = "test-token-usage-api"


class UsageApiDaysTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="agy-switch-uapi-"))
        self._paths = {n: getattr(agy, n) for n in PATH_NAMES}
        agy.CONFIG_DIR = self.tmp
        agy.STORE_PATH = self.tmp / "accounts.json"
        agy.LOCK_PATH = self.tmp / "lock"
        agy.LIVE_TOKEN = self.tmp / "antigravity-oauth-token"
        agy.BACKUP_DIR = self.tmp / "backups"
        agy.PROFILE_DIR = self.tmp / "profiles"
        agy.LOGIN_FLOWS_PATH = self.tmp / "login_flows.json"
        agy.QUOTA_HISTORY_PATH = self.tmp / "quota_history.jsonl"
        agy._STORE_CACHE = None
        agy._STORE_MTIME_NS = -1
        agy.save_store(agy.empty_store())

        self.seen = []
        self.seen_hours = []
        self._orig = {
            "agy_token_usage": agy.agy_token_usage,
            "agy_token_usage_hours": agy.agy_token_usage_hours,
            "agy_token_events": agy.agy_token_events,
            "_all_calls": agy._all_calls,
            "_calls_stats": agy._calls_stats,
            "quota_history_trend": agy.quota_history_trend,
            "cached_quotas": agy.cached_quotas,
            "quota_stale_ids": agy.quota_stale_ids,
            "capture_live": agy.capture_live,
        }
        agy.agy_token_usage = lambda days=7, force=False: (
            self.seen.append(days) or
            {"ok": True, "days": days, "all": days <= 0, "totals": {"cost": 0, "saved": 0},
             "models": [], "day_labels": [], "days_data": {}, "hour_totals": [0] * 24,
             "total_tokens": 0, "cache_hit_rate": None, "model_labels": {}, "note": ""})
        agy.agy_token_usage_hours = lambda hours=24: (
            self.seen_hours.append(hours) or
            {"ok": True, "days": 1, "hours": hours, "all": False,
             "totals": {"cost": 0, "saved": 0, "runs": 0, "in": 0, "cached": 0, "out": 0, "thoughts": 0},
             "models": [], "day_labels": [], "days_data": {}, "hour_totals": [0] * 24,
             "total_tokens": 0, "cache_hit_rate": None, "model_labels": {}, "note": ""})
        agy.agy_token_events = lambda days=7, limit=120: {
            "ok": True, "days": days, "rows": [], "total": 0, "cost_by_day": {}}
        agy._all_calls = lambda: []
        agy._calls_stats = lambda calls, days: {"totals": {}, "accounts": {}, "days": [],
                                                "days_global": {}}
        agy.quota_history_trend = lambda days: {}
        agy.cached_quotas = lambda store: {}
        agy.quota_stale_ids = lambda store: []
        agy.capture_live = lambda store: None

        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), agy.UIHandler)
        self.srv.agy_token = TOKEN
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        for k, v in self._orig.items():
            setattr(agy, k, v)
        for k, v in self._paths.items():
            setattr(agy, k, v)
        agy._STORE_CACHE = None
        agy._STORE_MTIME_NS = -1

    def get(self, query: str):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            conn.request("GET", "/api/usage" + query, headers={agy.TOKEN_HEADER: TOKEN})
            r = conn.getresponse()
            return r.status, json.loads(r.read() or b"{}")
        finally:
            conn.close()

    def test_all_means_full_history(self):
        status, data = self.get("?days=all")
        self.assertEqual(status, 200)
        self.assertEqual(list(dict.fromkeys(self.seen)), [0])
        self.assertTrue(data["tokens"]["all"])

    def test_hours_mode(self):
        status, data = self.get("?hours=24")
        self.assertEqual(status, 200)
        self.assertEqual(list(dict.fromkeys(self.seen_hours)), [24])
        self.assertEqual(data["hours"], 24)
        self.assertEqual(data["tokens"]["hours"], 24)

    def test_numeric_and_cap(self):
        self.get("?days=14")
        self.get("?days=9999")
        self.get("?days=abc")
        self.assertEqual(list(dict.fromkeys(self.seen)), [14, 3650, 7])


if __name__ == "__main__":
    unittest.main()
