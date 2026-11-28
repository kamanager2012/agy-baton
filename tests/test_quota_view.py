#!/usr/bin/env python3
"""/api/state 的额度改为「先给缓存、后台刷新」后的回归测试。"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import agy_switch as agy  # noqa: E402


def make_account(aid: str, email: str) -> dict:
    return {
        "id": aid, "email": email, "created_at": 1,
        "credential": {"token": {"access_token": "ya29." + aid,
                                 "refresh_token": "1//fake",
                                 "expiry": agy.rfc3339(agy.now() + 3600)}},
    }


class QuotaViewTest(unittest.TestCase):
    def setUp(self):
        self._orig = {n: getattr(agy, n) for n in
                      ("record_quota_history", "_all_calls", "list_conversations",
                       "agy_daemon_status", "agy_version", "notify_if_enabled",
                       "read_live_credential", "agy_running", "_log_files",
                       "refresh_quota_in_background", "quota_all")}
        self._orig_cache = agy._quota_cache
        agy._quota_cache = {}
        self.refreshed = []
        agy.record_quota_history = lambda *a, **k: None
        agy._all_calls = lambda: []
        agy.list_conversations = lambda *a, **k: []
        agy.agy_daemon_status = lambda: {"running": False}
        agy.agy_version = lambda: "1.5.16"
        agy.notify_if_enabled = lambda *a, **k: False
        agy.read_live_credential = lambda: None
        agy.agy_running = lambda: []
        agy._log_files = lambda: []
        agy.refresh_quota_in_background = lambda: self.refreshed.append(1) or True
        self.quota_all_calls = []

        def fake_quota_all(store, force=False):
            self.quota_all_calls.append(force)
            return {a["id"]: {"plan": "pro", "groups": [], "models": [], "_ts": agy.now()}
                    for a in store["accounts"].values()}

        agy.quota_all = fake_quota_all

        self.store = agy.empty_store()
        self.store["accounts"]["a1"] = make_account("a1", "one@example.com")
        self.store["accounts"]["a2"] = make_account("a2", "two@example.com")

    def tearDown(self):
        for name, value in self._orig.items():
            setattr(agy, name, value)
        agy._quota_cache = self._orig_cache

    def test_warm_cache_serves_without_refresh(self):
        agy._quota_cache["a1"] = {"plan": "pro", "groups": [], "models": [], "_ts": agy.now()}
        agy._quota_cache["a2"] = {"plan": "pro", "groups": [], "models": [], "_ts": agy.now()}
        payload = agy.state_payload(self.store)
        self.assertFalse(payload["quota_pending"])
        self.assertEqual(self.refreshed, [])
        self.assertEqual(self.quota_all_calls, [])
        self.assertEqual(payload["accounts"][0]["quota"]["plan"], "pro")

    def test_stale_cache_returns_old_value_and_refreshes_in_background(self):
        stale = {"plan": "pro", "groups": [], "models": [], "_ts": agy.now() - agy.QUOTA_TTL - 5}
        agy._quota_cache["a1"] = dict(stale)
        agy._quota_cache["a2"] = dict(stale)
        payload = agy.state_payload(self.store)
        self.assertTrue(payload["quota_pending"])
        self.assertEqual(len(self.refreshed), 1)
        self.assertEqual(self.quota_all_calls, [])          # 请求线程不发网络请求
        self.assertEqual(payload["accounts"][0]["quota"]["plan"], "pro")

    def test_empty_cache_is_pending_but_not_blocking(self):
        payload = agy.state_payload(self.store)
        self.assertTrue(payload["quota_pending"])
        self.assertEqual(len(self.refreshed), 1)
        self.assertEqual(self.quota_all_calls, [])
        self.assertEqual(payload["accounts"][0]["quota"], {})

    def test_force_refresh_is_synchronous(self):
        payload = agy.state_payload(self.store, force_quota=True)
        self.assertFalse(payload["quota_pending"])
        self.assertEqual(self.quota_all_calls, [True])
        self.assertEqual(self.refreshed, [])

    def test_no_accounts_never_touches_quota(self):
        empty = agy.empty_store()
        payload = agy.state_payload(empty)
        self.assertFalse(payload["quota_pending"])
        self.assertEqual(self.refreshed, [])
        self.assertEqual(self.quota_all_calls, [])


if __name__ == "__main__":
    unittest.main()
